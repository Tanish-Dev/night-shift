"""Audit trail endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...core.database import get_session
from ...models.schemas import AuditListResponse
from ...services.audit import AuditService

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=AuditListResponse)
async def list_audit(limit: int = Query(100, ge=1, le=500), event: str | None = None,
                     session: Session = Depends(get_session)) -> AuditListResponse:
    records = AuditService(session).list_records(limit=limit, event=event)
    return AuditListResponse(records=[r.model_dump(mode="json") for r in records])
