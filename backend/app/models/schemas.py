"""Request/response schemas for the HTTP API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .domain import (
    ActionType,
    ClusterSnapshot,
    DependencyGraph,
    ExplanationLevel,
    Incident,
    IncidentStatus,
    Investigation,
    LogEntry,
    MetricSeries,
    RemediationAction,
    Severity,
    Trace,
)


# --------------------------------------------------------------------------
# Chat / investigation
# --------------------------------------------------------------------------
class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    explanation_level: ExplanationLevel = ExplanationLevel.TECHNICAL
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
    incident_id: str | None = None


class ChatResponse(BaseModel):
    investigation: Investigation
    incidents: list[Incident] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Cluster & telemetry
# --------------------------------------------------------------------------
class ServiceHealth(BaseModel):
    name: str
    namespace: str
    status: str
    replicas_ready: int
    replicas_desired: int
    restarts: int
    cpu_millicores: float
    memory_mi: float
    memory_limit_mi: float
    error_rate: float = 0.0
    latency_p95_ms: float = 0.0
    image: str = ""


class HealthOverview(BaseModel):
    collected_at: str
    source: str
    scenario: dict[str, str]
    sources: dict[str, str]
    llm_provider: str
    total_pods: int
    ready_pods: int
    unhealthy_pods: int
    total_deployments: int
    degraded_deployments: int
    nodes: int
    cluster_cpu_percent: float
    cluster_memory_percent: float
    services: list[ServiceHealth]
    open_incidents: int
    incident_stats: dict[str, int]


class MetricsResponse(BaseModel):
    series: list[MetricSeries]


class LogsResponse(BaseModel):
    entries: list[LogEntry]


class TracesResponse(BaseModel):
    traces: list[Trace]


class SnapshotResponse(BaseModel):
    snapshot: ClusterSnapshot


class GraphResponse(BaseModel):
    graph: DependencyGraph


# --------------------------------------------------------------------------
# Actions & approval
# --------------------------------------------------------------------------
class ApprovalRequest(BaseModel):
    approver: str = Field(min_length=1, max_length=128)
    reason: str = ""
    dry_run: bool | None = None


class RejectionRequest(BaseModel):
    approver: str = Field(min_length=1, max_length=128)
    reason: str = ""


class ActionResponse(BaseModel):
    action: RemediationAction
    command: str
    result: str = ""


class ActionListResponse(BaseModel):
    actions: list[RemediationAction]


class ImpactRequest(BaseModel):
    action_type: ActionType
    service: str


# --------------------------------------------------------------------------
# Incidents & reports
# --------------------------------------------------------------------------
class IncidentListResponse(BaseModel):
    incidents: list[Incident]
    stats: dict[str, int]


class IncidentStatusRequest(BaseModel):
    status: IncidentStatus


class PostmortemResponse(BaseModel):
    incident_id: str | None = None
    investigation_id: str
    markdown: str


class RunbookResponse(BaseModel):
    id: str
    title: str
    service: str
    trigger: str
    content: str


class AuditListResponse(BaseModel):
    records: list[dict[str, Any]]


# --------------------------------------------------------------------------
# Simulation control
# --------------------------------------------------------------------------
class ScenarioRequest(BaseModel):
    key: str


class ScenarioResponse(BaseModel):
    active: dict[str, str]
    available: list[dict[str, str]]


class SeverityCount(BaseModel):
    severity: Severity
    count: int
