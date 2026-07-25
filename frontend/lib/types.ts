// Mirrors backend/app/models/domain.py — keep in sync.

export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type ExplanationLevel = "simple" | "intermediate" | "technical";
export type ActionStatus =
  | "proposed" | "approved" | "rejected" | "executing" | "succeeded" | "failed";
export type RiskLevel = "low" | "medium" | "high";

export interface MetricPoint { timestamp: string; value: number; }

export interface MetricSeries {
  name: string; unit: string; service: string;
  labels: Record<string, string>; points: MetricPoint[];
}

export interface LogEntry {
  timestamp: string; level: string; service: string;
  namespace: string; pod: string; message: string;
}

export interface TraceSpan {
  span_id: string; parent_id: string | null; service: string;
  operation: string; duration_ms: number; status: string;
}

export interface Trace {
  trace_id: string; root_service: string; root_operation: string;
  started_at: string; duration_ms: number; status: string; spans: TraceSpan[];
}

export interface Evidence {
  id: string; kind: string; title: string; summary: string;
  source: string; severity: Severity; timestamp: string;
  data: Record<string, unknown>;
}

export interface Signal {
  type: string; service: string; namespace: string; severity: Severity;
  weight: number; detail: string; timestamp: string; evidence_ids: string[];
}

export interface TimelineEvent {
  timestamp: string; category: string; title: string; detail: string;
  severity: Severity; source: string; evidence_ids: string[];
}

export interface Hypothesis {
  id: string; title: string; confidence: number; category: string;
  reasoning: string; supporting_evidence_ids: string[];
  contradicting_evidence: string; recommended_action_types: string[];
}

export interface RemediationAction {
  id: string; type: string; namespace: string; target: string;
  params: Record<string, unknown>; rationale: string; risk: RiskLevel;
  expected_outcome: string; rollback_strategy: string; blast_radius: string;
  requires_approval: boolean; status: ActionStatus; dry_run: boolean;
  created_at: string;
}

export interface ImpactPrediction {
  action_type: string; target: string; summary: string;
  downstream_services: string[]; estimated_downtime_seconds: number;
  risk: RiskLevel; side_effects: string[]; confidence: number;
}

export interface ServiceNode {
  name: string; namespace: string; kind: string; health: string; tier: string;
}

export interface ServiceEdge {
  source: string; target: string; protocol: string;
  error_rate: number; latency_p95_ms: number; degraded: boolean;
}

export interface DependencyGraph {
  nodes: ServiceNode[]; edges: ServiceEdge[]; failing_chain: string[];
}

export interface AgentStep {
  node: string; detail: string; duration_ms: number; llm?: boolean;
}

export interface Investigation {
  id: string; question: string; intent: string; service: string | null;
  namespace: string; explanation_level: ExplanationLevel; answer: string;
  summary: string; confidence: number; signals: Signal[]; evidence: Evidence[];
  timeline: TimelineEvent[]; hypotheses: Hypothesis[];
  actions: RemediationAction[]; dependency_graph: DependencyGraph | null;
  steps: AgentStep[]; created_at: string; duration_ms: number; llm_used: boolean;
}

export interface Incident {
  id: string; title: string; service: string; namespace: string;
  severity: Severity; status: string; started_at: string; detected_at: string;
  resolved_at: string | null; summary: string; signal_types: string[];
  impacted_pods: string[];
}

export interface ServiceHealth {
  name: string; namespace: string; status: string;
  replicas_ready: number; replicas_desired: number; restarts: number;
  cpu_millicores: number; memory_mi: number; memory_limit_mi: number;
  error_rate: number; latency_p95_ms: number; image: string;
}

export interface HealthOverview {
  collected_at: string; source: string;
  scenario: Record<string, string>; sources: Record<string, string>;
  llm_provider: string; total_pods: number; ready_pods: number;
  unhealthy_pods: number; total_deployments: number;
  degraded_deployments: number; nodes: number;
  cluster_cpu_percent: number; cluster_memory_percent: number;
  services: ServiceHealth[]; open_incidents: number;
  incident_stats: Record<string, number>;
}

export interface AuditRecord {
  id: string; timestamp: string; actor: string; event: string;
  question: string; reasoning: string; evidence_ids: string[];
  action_id: string | null; action_type: string | null; target: string | null;
  approver: string | null; result: string; payload: Record<string, unknown>;
}

export interface Scenario { key: string; title: string; description: string; }
