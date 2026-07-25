"""Core domain model.

These are transport- and storage-agnostic value objects shared by the
collectors, the agent graph and the API layer.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


# --------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------
class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class IncidentStatus(str, Enum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATED = "mitigated"
    RESOLVED = "resolved"


class EvidenceKind(str, Enum):
    LOG = "log"
    METRIC = "metric"
    K8S_EVENT = "k8s_event"
    POD = "pod"
    DEPLOYMENT = "deployment"
    TRACE = "trace"
    NODE = "node"


class SignalType(str, Enum):
    OOM_KILLED = "oom_killed"
    CRASH_LOOP = "crash_loop"
    IMAGE_PULL_ERROR = "image_pull_error"
    RESTART_STORM = "restart_storm"
    RECENT_DEPLOY = "recent_deploy"
    CPU_SATURATION = "cpu_saturation"
    MEMORY_PRESSURE = "memory_pressure"
    ERROR_RATE_SPIKE = "error_rate_spike"
    LATENCY_SPIKE = "latency_spike"
    REPLICA_SHORTFALL = "replica_shortfall"
    DEPENDENCY_FAILURE = "dependency_failure"
    NODE_PRESSURE = "node_pressure"
    PROBE_FAILURE = "probe_failure"


class ActionType(str, Enum):
    RESTART_DEPLOYMENT = "restart_deployment"
    ROLLBACK_DEPLOYMENT = "rollback_deployment"
    SCALE_DEPLOYMENT = "scale_deployment"
    INCREASE_MEMORY = "increase_memory"
    DELETE_POD = "delete_pod"
    DRAIN_NODE = "drain_node"


class ActionStatus(str, Enum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTING = "executing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ExplanationLevel(str, Enum):
    SIMPLE = "simple"
    INTERMEDIATE = "intermediate"
    TECHNICAL = "technical"


class Intent(str, Enum):
    INVESTIGATE = "investigate"
    STATUS = "status"
    EXPLAIN = "explain"
    IMPACT = "impact"
    ACTION = "action"
    POSTMORTEM = "postmortem"


# --------------------------------------------------------------------------
# Cluster state
# --------------------------------------------------------------------------
class ContainerState(BaseModel):
    name: str
    ready: bool = True
    restart_count: int = 0
    last_termination_reason: str | None = None
    image: str = ""
    memory_limit_mi: int | None = None
    cpu_limit_m: int | None = None


class Pod(BaseModel):
    name: str
    namespace: str
    service: str = ""
    phase: str = "Running"
    ready: bool = True
    status_reason: str | None = None
    restart_count: int = 0
    node: str = ""
    age_seconds: int = 0
    cpu_millicores: float = 0.0
    memory_mi: float = 0.0
    memory_limit_mi: float | None = None
    containers: list[ContainerState] = Field(default_factory=list)

    @property
    def memory_utilisation(self) -> float:
        if not self.memory_limit_mi:
            return 0.0
        return self.memory_mi / self.memory_limit_mi


class Deployment(BaseModel):
    name: str
    namespace: str
    replicas_desired: int = 1
    replicas_ready: int = 1
    replicas_available: int = 1
    image: str = ""
    revision: int = 1
    previous_revision: int | None = None
    last_updated: datetime = Field(default_factory=utcnow)
    strategy: str = "RollingUpdate"

    @property
    def healthy(self) -> bool:
        return self.replicas_ready >= self.replicas_desired


class Node(BaseModel):
    name: str
    ready: bool = True
    cpu_capacity_m: int = 4000
    cpu_used_m: int = 0
    memory_capacity_mi: int = 8192
    memory_used_mi: int = 0
    pod_capacity: int = 110
    pod_count: int = 0
    conditions: list[str] = Field(default_factory=list)


class K8sEvent(BaseModel):
    timestamp: datetime
    type: str = "Normal"
    reason: str = ""
    namespace: str = ""
    object_kind: str = "Pod"
    object_name: str = ""
    message: str = ""
    count: int = 1


class ClusterSnapshot(BaseModel):
    collected_at: datetime = Field(default_factory=utcnow)
    source: str = "simulated"
    nodes: list[Node] = Field(default_factory=list)
    namespaces: list[str] = Field(default_factory=list)
    deployments: list[Deployment] = Field(default_factory=list)
    pods: list[Pod] = Field(default_factory=list)
    events: list[K8sEvent] = Field(default_factory=list)

    def pods_for(self, service: str) -> list[Pod]:
        return [p for p in self.pods if p.service == service]

    def unhealthy_pods(self) -> list[Pod]:
        return [p for p in self.pods if not p.ready or p.phase not in ("Running", "Succeeded")]


# --------------------------------------------------------------------------
# Telemetry
# --------------------------------------------------------------------------
class MetricPoint(BaseModel):
    timestamp: datetime
    value: float


class MetricSeries(BaseModel):
    name: str
    unit: str = ""
    service: str = ""
    labels: dict[str, str] = Field(default_factory=dict)
    points: list[MetricPoint] = Field(default_factory=list)

    def latest(self) -> float:
        return self.points[-1].value if self.points else 0.0

    def baseline(self, fraction: float = 0.3) -> float:
        if not self.points:
            return 0.0
        cutoff = max(1, int(len(self.points) * fraction))
        head = [p.value for p in self.points[:cutoff]]
        return sum(head) / len(head)

    def delta_ratio(self) -> float:
        base = self.baseline()
        if base <= 0:
            return 0.0
        return (self.latest() - base) / base


class LogEntry(BaseModel):
    timestamp: datetime
    level: str = "info"
    service: str = ""
    namespace: str = "default"
    pod: str = ""
    message: str = ""


class TraceSpan(BaseModel):
    span_id: str
    parent_id: str | None = None
    service: str
    operation: str
    duration_ms: float
    status: str = "ok"


class Trace(BaseModel):
    trace_id: str
    root_service: str
    root_operation: str
    started_at: datetime
    duration_ms: float
    status: str = "ok"
    spans: list[TraceSpan] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Investigation artefacts
# --------------------------------------------------------------------------
class Evidence(BaseModel):
    id: str = Field(default_factory=lambda: new_id("ev"))
    kind: EvidenceKind
    title: str
    summary: str
    source: str = ""
    severity: Severity = Severity.INFO
    timestamp: datetime = Field(default_factory=utcnow)
    data: dict[str, Any] = Field(default_factory=dict)


class Signal(BaseModel):
    """A deterministic, rule-detected observation used to ground the LLM."""

    type: SignalType
    service: str
    namespace: str = "default"
    severity: Severity = Severity.MEDIUM
    weight: float = 0.5
    detail: str = ""
    timestamp: datetime = Field(default_factory=utcnow)
    evidence_ids: list[str] = Field(default_factory=list)


class TimelineEvent(BaseModel):
    timestamp: datetime
    category: str
    title: str
    detail: str = ""
    severity: Severity = Severity.INFO
    source: str = ""
    evidence_ids: list[str] = Field(default_factory=list)


class Hypothesis(BaseModel):
    id: str = Field(default_factory=lambda: new_id("hyp"))
    title: str
    confidence: float = 0.5
    category: str = "unknown"
    reasoning: str = ""
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence: str = ""
    recommended_action_types: list[ActionType] = Field(default_factory=list)


class RemediationAction(BaseModel):
    id: str = Field(default_factory=lambda: new_id("act"))
    type: ActionType
    namespace: str
    target: str
    params: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""
    risk: RiskLevel = RiskLevel.MEDIUM
    expected_outcome: str = ""
    rollback_strategy: str = ""
    blast_radius: str = ""
    requires_approval: bool = True
    status: ActionStatus = ActionStatus.PROPOSED
    dry_run: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class ImpactPrediction(BaseModel):
    action_type: ActionType
    target: str
    summary: str
    downstream_services: list[str] = Field(default_factory=list)
    estimated_downtime_seconds: int = 0
    risk: RiskLevel = RiskLevel.MEDIUM
    side_effects: list[str] = Field(default_factory=list)
    confidence: float = 0.7


class ServiceNode(BaseModel):
    name: str
    namespace: str = "default"
    kind: str = "service"
    health: str = "healthy"
    tier: str = "app"


class ServiceEdge(BaseModel):
    source: str
    target: str
    protocol: str = "http"
    error_rate: float = 0.0
    latency_p95_ms: float = 0.0
    degraded: bool = False


class DependencyGraph(BaseModel):
    nodes: list[ServiceNode] = Field(default_factory=list)
    edges: list[ServiceEdge] = Field(default_factory=list)
    failing_chain: list[str] = Field(default_factory=list)


class Investigation(BaseModel):
    id: str = Field(default_factory=lambda: new_id("inv"))
    question: str
    intent: Intent = Intent.INVESTIGATE
    service: str | None = None
    namespace: str = "default"
    explanation_level: ExplanationLevel = ExplanationLevel.TECHNICAL
    answer: str = ""
    summary: str = ""
    confidence: float = 0.0
    signals: list[Signal] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    actions: list[RemediationAction] = Field(default_factory=list)
    dependency_graph: DependencyGraph | None = None
    steps: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    duration_ms: int = 0
    llm_used: bool = False


class Incident(BaseModel):
    id: str = Field(default_factory=lambda: new_id("inc"))
    title: str
    service: str
    namespace: str = "default"
    severity: Severity = Severity.HIGH
    status: IncidentStatus = IncidentStatus.OPEN
    started_at: datetime = Field(default_factory=utcnow)
    detected_at: datetime = Field(default_factory=utcnow)
    resolved_at: datetime | None = None
    summary: str = ""
    signal_types: list[SignalType] = Field(default_factory=list)
    impacted_pods: list[str] = Field(default_factory=list)


class AuditRecord(BaseModel):
    id: str = Field(default_factory=lambda: new_id("aud"))
    timestamp: datetime = Field(default_factory=utcnow)
    actor: str = "sre-copilot"
    event: str = ""
    question: str = ""
    reasoning: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    action_id: str | None = None
    action_type: str | None = None
    target: str | None = None
    approver: str | None = None
    result: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
