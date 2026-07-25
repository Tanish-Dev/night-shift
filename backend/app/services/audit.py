"""Append-only audit trail.

Records every question the copilot answers and every state transition an action
goes through, so an operator can reconstruct exactly who approved what and why.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.database import ActionRow, AuditRow, InvestigationRow
from ..models.domain import (
    AuditRecord,
    Investigation,
    RemediationAction,
    new_id,
    utcnow,
)


class AuditService:
    """Writes and reads the audit log. Never updates or deletes rows."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # -- writes ---------------------------------------------------------
    def record(self, event: str, *, actor: str = "sre-copilot", question: str = "",
               reasoning: str = "", action: RemediationAction | None = None,
               approver: str | None = None, result: str = "",
               evidence_ids: list[str] | None = None,
               payload: dict | None = None) -> AuditRecord:
        record = AuditRecord(
            actor=actor, event=event, question=question, reasoning=reasoning,
            evidence_ids=evidence_ids or [],
            action_id=action.id if action else None,
            action_type=action.type.value if action else None,
            target=f"{action.namespace}/{action.target}" if action else None,
            approver=approver, result=result, payload=payload or {})
        self.session.add(AuditRow(
            id=record.id, timestamp=record.timestamp, actor=record.actor,
            event=record.event, question=record.question, reasoning=record.reasoning,
            action_id=record.action_id, action_type=record.action_type,
            target=record.target, approver=record.approver, result=record.result,
            payload={**record.payload, "evidence_ids": record.evidence_ids}))
        self.session.commit()
        return record

    def log_investigation(self, investigation: Investigation,
                          incident_id: str | None = None) -> None:
        top = investigation.hypotheses[0] if investigation.hypotheses else None
        self.session.add(InvestigationRow(
            id=investigation.id, created_at=investigation.created_at,
            question=investigation.question, intent=investigation.intent.value,
            service=investigation.service, namespace=investigation.namespace,
            answer=investigation.answer, summary=investigation.summary,
            confidence=investigation.confidence, duration_ms=investigation.duration_ms,
            llm_used=int(investigation.llm_used), incident_id=incident_id,
            payload=investigation.model_dump(mode="json")))
        self.session.commit()
        self.record(
            "investigation.completed", question=investigation.question,
            reasoning=top.reasoning if top else investigation.summary,
            evidence_ids=[e.id for e in investigation.evidence],
            result=investigation.summary,
            payload={"investigation_id": investigation.id,
                     "confidence": investigation.confidence,
                     "llm_used": investigation.llm_used,
                     "duration_ms": investigation.duration_ms})

    def persist_action(self, action: RemediationAction,
                       investigation_id: str | None = None) -> None:
        existing = self.session.get(ActionRow, action.id)
        if existing is None:
            self.session.add(ActionRow(
                id=action.id, created_at=action.created_at, type=action.type.value,
                namespace=action.namespace, target=action.target,
                status=action.status.value, risk=action.risk.value,
                investigation_id=investigation_id,
                payload=action.model_dump(mode="json")))
        else:
            existing.status = action.status.value
            existing.payload = action.model_dump(mode="json")
        self.session.commit()

    def update_action(self, action_id: str, *, status: str,
                      approver: str | None = None, result: str = "") -> None:
        row = self.session.get(ActionRow, action_id)
        if row is None:
            return
        row.status = status
        if approver:
            row.approver = approver
        if result:
            row.result = result
        payload = dict(row.payload or {})
        payload["status"] = status
        row.payload = payload
        self.session.commit()

    # -- reads -------------------------------------------------------------
    def list_records(self, limit: int = 100, event: str | None = None
                     ) -> list[AuditRecord]:
        stmt = select(AuditRow).order_by(AuditRow.timestamp.desc()).limit(limit)
        if event:
            stmt = stmt.where(AuditRow.event == event)
        return [self._to_record(row) for row in self.session.scalars(stmt)]

    def get_action(self, action_id: str) -> RemediationAction | None:
        row = self.session.get(ActionRow, action_id)
        if row is None:
            return None
        return RemediationAction.model_validate(row.payload)

    def list_actions(self, limit: int = 50, status: str | None = None
                     ) -> list[RemediationAction]:
        stmt = select(ActionRow).order_by(ActionRow.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(ActionRow.status == status)
        return [RemediationAction.model_validate(row.payload)
                for row in self.session.scalars(stmt)]

    def get_investigation(self, investigation_id: str) -> Investigation | None:
        row = self.session.get(InvestigationRow, investigation_id)
        if row is None:
            return None
        return Investigation.model_validate(row.payload)

    def list_investigations(self, limit: int = 25) -> list[Investigation]:
        stmt = (select(InvestigationRow)
                .order_by(InvestigationRow.created_at.desc()).limit(limit))
        return [Investigation.model_validate(row.payload)
                for row in self.session.scalars(stmt)]

    @staticmethod
    def _to_record(row: AuditRow) -> AuditRecord:
        payload = dict(row.payload or {})
        return AuditRecord(
            id=row.id, timestamp=row.timestamp, actor=row.actor, event=row.event,
            question=row.question, reasoning=row.reasoning,
            evidence_ids=payload.pop("evidence_ids", []), action_id=row.action_id,
            action_type=row.action_type, target=row.target, approver=row.approver,
            result=row.result, payload=payload)


def new_audit_id() -> str:
    return new_id("aud")


__all__ = ["AuditService", "new_audit_id", "utcnow"]
