"""Remediation approval workflow.

An action moves proposed → approved → executing → succeeded/failed. Execution is
only reachable from `approved`, and every transition is written to the audit log.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ...collectors.registry import TelemetryGateway, get_gateway
from ...core.database import get_session
from ...models.domain import ActionStatus, ImpactPrediction
from ...models.schemas import (
    ActionListResponse,
    ActionResponse,
    ApprovalRequest,
    ImpactRequest,
    RejectionRequest,
)
from ...services.audit import AuditService
from ...services.remediation import ActionExecutor, ImpactPredictor

router = APIRouter(prefix="/actions", tags=["actions"])


def gateway() -> TelemetryGateway:
    return get_gateway()


@router.get("", response_model=ActionListResponse)
async def list_actions(status: str | None = None, limit: int = 50,
                       session: Session = Depends(get_session)) -> ActionListResponse:
    return ActionListResponse(
        actions=AuditService(session).list_actions(limit=limit, status=status))


@router.get("/{action_id}", response_model=ActionResponse)
async def get_action(action_id: str,
                     session: Session = Depends(get_session)) -> ActionResponse:
    action = AuditService(session).get_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="action not found")
    return ActionResponse(action=action, command=ActionExecutor().command_for(action))


@router.post("/{action_id}/approve", response_model=ActionResponse)
async def approve_action(action_id: str, request: ApprovalRequest,
                         session: Session = Depends(get_session)) -> ActionResponse:
    """Approves and immediately executes. Dry-run unless explicitly disabled."""
    audit = AuditService(session)
    action = audit.get_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="action not found")
    if action.status not in (ActionStatus.PROPOSED, ActionStatus.REJECTED):
        raise HTTPException(status_code=409,
                            detail=f"action is already {action.status.value}")

    action.status = ActionStatus.APPROVED
    if request.dry_run is not None:
        action.dry_run = request.dry_run
    audit.update_action(action_id, status=ActionStatus.APPROVED.value,
                        approver=request.approver)
    audit.record("action.approved", actor=request.approver, action=action,
                 approver=request.approver, reasoning=request.reason,
                 result=f"approved (dry_run={action.dry_run})")

    executor = ActionExecutor(dry_run=action.dry_run)
    command = executor.command_for(action)
    audit.update_action(action_id, status=ActionStatus.EXECUTING.value)

    status, result = await executor.execute(action)
    action.status = status
    audit.persist_action(action)
    audit.update_action(action_id, status=status.value, approver=request.approver,
                        result=result)
    audit.record("action.executed", actor=request.approver, action=action,
                 approver=request.approver, result=result,
                 payload={"command": command, "dry_run": action.dry_run})

    return ActionResponse(action=action, command=command, result=result)


@router.post("/{action_id}/reject", response_model=ActionResponse)
async def reject_action(action_id: str, request: RejectionRequest,
                        session: Session = Depends(get_session)) -> ActionResponse:
    audit = AuditService(session)
    action = audit.get_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="action not found")
    if action.status != ActionStatus.PROPOSED:
        raise HTTPException(status_code=409,
                            detail=f"action is already {action.status.value}")

    action.status = ActionStatus.REJECTED
    audit.persist_action(action)
    audit.update_action(action_id, status=ActionStatus.REJECTED.value,
                        approver=request.approver, result=request.reason)
    audit.record("action.rejected", actor=request.approver, action=action,
                 approver=request.approver, reasoning=request.reason,
                 result="rejected")
    return ActionResponse(action=action, command=ActionExecutor().command_for(action),
                          result="rejected")


@router.post("/impact", response_model=ImpactPrediction)
async def predict_impact(request: ImpactRequest,
                         gw: TelemetryGateway = Depends(gateway)) -> ImpactPrediction:
    """'What happens if I do this?' — evaluated before any approval."""
    snapshot = await gw.get_snapshot()
    return ImpactPredictor().predict(request.action_type, request.service, snapshot)
