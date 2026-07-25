"""Natural-language investigation endpoints (request/response and streaming)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from ...agents.graph import InvestigationWorkflow, get_workflow
from ...core.database import get_session, session_scope
from ...models.domain import ExplanationLevel, Investigation
from ...models.schemas import ChatRequest, ChatResponse
from ...services.audit import AuditService
from ...services.incidents import IncidentService

router = APIRouter(tags=["chat"])


def workflow() -> InvestigationWorkflow:
    return get_workflow()


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest,
               wf: InvestigationWorkflow = Depends(workflow),
               session: Session = Depends(get_session)) -> ChatResponse:
    """Runs a full investigation and returns the grounded answer."""
    investigation = await wf.run(
        request.question, explanation_level=request.explanation_level,
        history=[m.model_dump() for m in request.history])

    audit = AuditService(session)
    audit.log_investigation(investigation, incident_id=request.incident_id)
    for action in investigation.actions:
        audit.persist_action(action, investigation_id=investigation.id)

    incidents = []
    if investigation.signals:
        snapshot = await wf.gateway.get_snapshot()
        incidents = IncidentService(session).detect(snapshot, investigation.signals)

    return ChatResponse(investigation=investigation, incidents=incidents)


@router.get("/investigations")
async def list_investigations(limit: int = 25,
                              session: Session = Depends(get_session)) -> dict:
    return {"investigations": [i.model_dump(mode="json")
                               for i in AuditService(session).list_investigations(limit)]}


@router.get("/investigations/{investigation_id}")
async def get_investigation(investigation_id: str,
                            session: Session = Depends(get_session)) -> dict:
    investigation = AuditService(session).get_investigation(investigation_id)
    if investigation is None:
        raise HTTPException(status_code=404, detail="investigation not found")
    return investigation.model_dump(mode="json")


@router.websocket("/ws/investigate")
async def investigate_stream(websocket: WebSocket) -> None:
    """Streams each agent step to the war-room canvas as it completes."""
    await websocket.accept()
    wf = get_workflow()
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {"question": raw}

            question = (payload.get("question") or "").strip()
            if not question:
                await websocket.send_json({"type": "error",
                                           "message": "question is required"})
                continue
            try:
                level = ExplanationLevel(payload.get("explanation_level", "technical"))
            except ValueError:
                level = ExplanationLevel.TECHNICAL

            await websocket.send_json({"type": "started", "question": question})
            investigation_payload = None
            async for node, state in wf.stream(question, explanation_level=level,
                                               history=payload.get("history") or []):
                if node == "complete":
                    investigation_payload = state
                    await websocket.send_json({"type": "complete",
                                               "investigation": state})
                else:
                    await websocket.send_json({
                        "type": "step", "node": node,
                        "steps": state.get("steps", []),
                        "signals": [s.model_dump(mode="json")
                                    for s in state.get("signals", [])],
                        "evidence": [e.model_dump(mode="json")
                                     for e in state.get("evidence", [])],
                        "timeline": [t.model_dump(mode="json")
                                     for t in state.get("timeline", [])],
                        "hypotheses": [h.model_dump(mode="json")
                                       for h in state.get("hypotheses", [])],
                    })

            if investigation_payload:
                with session_scope() as session:
                    audit = AuditService(session)
                    investigation = Investigation.model_validate(investigation_payload)
                    audit.log_investigation(investigation)
                    for action in investigation.actions:
                        audit.persist_action(action, investigation_id=investigation.id)
                    if investigation.signals:
                        snapshot = await wf.gateway.get_snapshot()
                        IncidentService(session).detect(snapshot, investigation.signals)
    except WebSocketDisconnect:
        return
