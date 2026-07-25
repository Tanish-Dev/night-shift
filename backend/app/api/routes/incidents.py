"""Incident feed, postmortem and runbook endpoints."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ...agents.graph import InvestigationWorkflow, get_workflow
from ...collectors.registry import TelemetryGateway, get_gateway
from ...core.database import RunbookRow, get_session
from ...models.domain import new_id
from ...models.schemas import (
    IncidentListResponse,
    IncidentStatusRequest,
    PostmortemResponse,
    RunbookResponse,
)
from ...services.audit import AuditService
from ...services.evidence import EvidenceBuilder
from ...services.incidents import IncidentService
from ...services.reports import PostmortemGenerator, RunbookGenerator
from ...services.signals import SignalDetector

router = APIRouter(prefix="/incidents", tags=["incidents"])


def gateway() -> TelemetryGateway:
    return get_gateway()


def workflow() -> InvestigationWorkflow:
    return get_workflow()


@router.get("", response_model=IncidentListResponse)
async def list_incidents(status: str | None = None, limit: int = 50,
                         session: Session = Depends(get_session)
                         ) -> IncidentListResponse:
    service = IncidentService(session)
    return IncidentListResponse(incidents=service.list(limit=limit, status=status),
                                stats=service.stats())


@router.post("/scan", response_model=IncidentListResponse)
async def scan_for_incidents(gw: TelemetryGateway = Depends(gateway),
                             session: Session = Depends(get_session)
                             ) -> IncidentListResponse:
    """Runs detection against current telemetry and upserts the incident feed."""
    snapshot = await gw.get_snapshot()
    series = await gw.get_metrics(window=timedelta(minutes=30))
    builder = EvidenceBuilder()
    builder.from_cluster(snapshot)
    builder.from_metrics(series)
    signals = SignalDetector().detect(snapshot, series, builder.items)

    service = IncidentService(session)
    service.detect(snapshot, signals, series)
    return IncidentListResponse(incidents=service.list(), stats=service.stats())


@router.get("/{incident_id}")
async def get_incident(incident_id: str,
                       session: Session = Depends(get_session)) -> dict:
    incident = IncidentService(session).get(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")
    return incident.model_dump(mode="json")


@router.patch("/{incident_id}/status")
async def set_incident_status(incident_id: str, request: IncidentStatusRequest,
                              session: Session = Depends(get_session)) -> dict:
    incident = IncidentService(session).set_status(incident_id, request.status)
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")
    AuditService(session).record(
        "incident.status_changed", result=request.status.value,
        payload={"incident_id": incident_id})
    return incident.model_dump(mode="json")


@router.post("/{incident_id}/postmortem", response_model=PostmortemResponse)
async def generate_postmortem(incident_id: str,
                              investigation_id: str | None = None,
                              wf: InvestigationWorkflow = Depends(workflow),
                              session: Session = Depends(get_session)
                              ) -> PostmortemResponse:
    """One-click incident report. Investigates first if none is supplied."""
    incident_service = IncidentService(session)
    incident = incident_service.get(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")

    audit = AuditService(session)
    investigation = (audit.get_investigation(investigation_id)
                     if investigation_id else None)
    if investigation is None:
        investigation = await wf.run(
            f"Perform a full root cause analysis of the {incident.service} incident: "
            f"{incident.title}")
        audit.log_investigation(investigation, incident_id=incident_id)

    markdown = await PostmortemGenerator().generate(investigation, incident)
    audit.record("postmortem.generated", question=investigation.question,
                 result=f"postmortem for {incident_id}",
                 payload={"incident_id": incident_id,
                          "investigation_id": investigation.id})
    return PostmortemResponse(incident_id=incident_id,
                              investigation_id=investigation.id, markdown=markdown)


@router.get("/{incident_id}/postmortem.md")
async def download_postmortem(incident_id: str,
                              wf: InvestigationWorkflow = Depends(workflow),
                              session: Session = Depends(get_session)) -> Response:
    result = await generate_postmortem(incident_id, None, wf, session)
    return Response(
        content=result.markdown, media_type="text/markdown",
        headers={"Content-Disposition":
                 f'attachment; filename="postmortem-{incident_id}.md"'})


@router.post("/{incident_id}/runbook", response_model=RunbookResponse)
async def generate_runbook(incident_id: str, investigation_id: str | None = None,
                           wf: InvestigationWorkflow = Depends(workflow),
                           session: Session = Depends(get_session)) -> RunbookResponse:
    """Turns an investigation into a reusable runbook and stores it."""
    incident = IncidentService(session).get(incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")

    audit = AuditService(session)
    investigation = (audit.get_investigation(investigation_id)
                     if investigation_id else None)
    if investigation is None:
        investigation = await wf.run(
            f"How do I diagnose and fix: {incident.title}?")
        audit.log_investigation(investigation, incident_id=incident_id)

    runbook = await RunbookGenerator().generate(investigation)
    runbook_id = new_id("rb")
    session.add(RunbookRow(id=runbook_id, title=runbook["title"],
                           service=runbook["service"], trigger=runbook["trigger"],
                           content=runbook["content"],
                           investigation_id=investigation.id))
    session.commit()
    audit.record("runbook.generated", result=runbook["title"],
                 payload={"runbook_id": runbook_id, "incident_id": incident_id})
    return RunbookResponse(id=runbook_id, **runbook)


@router.get("/runbooks/all")
async def list_runbooks(session: Session = Depends(get_session)) -> dict:
    rows = session.query(RunbookRow).order_by(RunbookRow.created_at.desc()).all()
    return {"runbooks": [{"id": r.id, "title": r.title, "service": r.service,
                          "trigger": r.trigger, "content": r.content,
                          "created_at": r.created_at.isoformat()} for r in rows]}
