import type {
  AuditRecord, DependencyGraph, ExplanationLevel, HealthOverview,
  ImpactPrediction, Incident, Investigation, LogEntry, MetricSeries,
  RemediationAction, Scenario, Trace,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}/api${path}`, {
    ...init,
    cache: "no-store",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText);
    throw new ApiError(detail || res.statusText, res.status);
  }
  return res.json() as Promise<T>;
}

export interface ChatResponse {
  investigation: Investigation;
  incidents: Incident[];
}

export const api = {
  health: () => request<HealthOverview>("/cluster/health"),

  graph: () => request<{ graph: DependencyGraph }>("/cluster/graph")
    .then((r) => r.graph),

  metrics: (service?: string, minutes = 60) =>
    request<{ series: MetricSeries[] }>(
      `/cluster/metrics?minutes=${minutes}${service ? `&service=${service}` : ""}`,
    ).then((r) => r.series),

  logs: (service?: string, level?: string, limit = 80) =>
    request<{ entries: LogEntry[] }>(
      `/cluster/logs?limit=${limit}${service ? `&service=${service}` : ""}` +
      `${level ? `&level=${level}` : ""}`,
    ).then((r) => r.entries),

  traces: (service?: string) =>
    request<{ traces: Trace[] }>(
      `/cluster/traces${service ? `?service=${service}` : ""}`,
    ).then((r) => r.traces),

  scenarios: () =>
    request<{ active: Scenario; available: Scenario[] }>("/cluster/scenarios"),

  setScenario: (key: string) =>
    request<{ active: Scenario; available: Scenario[] }>("/cluster/scenarios", {
      method: "POST",
      body: JSON.stringify({ key }),
    }),

  chat: (question: string, explanationLevel: ExplanationLevel = "technical",
         history: { role: string; content: string }[] = []) =>
    request<ChatResponse>("/chat", {
      method: "POST",
      body: JSON.stringify({
        question, explanation_level: explanationLevel, history,
      }),
    }),

  incidents: () =>
    request<{ incidents: Incident[]; stats: Record<string, number> }>("/incidents"),

  scanIncidents: () =>
    request<{ incidents: Incident[]; stats: Record<string, number> }>(
      "/incidents/scan", { method: "POST" }),

  setIncidentStatus: (id: string, status: string) =>
    request<Incident>(`/incidents/${id}/status`, {
      method: "PATCH", body: JSON.stringify({ status }),
    }),

  postmortem: (incidentId: string, investigationId?: string) =>
    request<{ markdown: string; investigation_id: string }>(
      `/incidents/${incidentId}/postmortem` +
      `${investigationId ? `?investigation_id=${investigationId}` : ""}`,
      { method: "POST" }),

  runbook: (incidentId: string, investigationId?: string) =>
    request<{ id: string; title: string; content: string }>(
      `/incidents/${incidentId}/runbook` +
      `${investigationId ? `?investigation_id=${investigationId}` : ""}`,
      { method: "POST" }),

  actions: (status?: string) =>
    request<{ actions: RemediationAction[] }>(
      `/actions${status ? `?status=${status}` : ""}`).then((r) => r.actions),

  approve: (id: string, approver: string, reason = "") =>
    request<{ action: RemediationAction; command: string; result: string }>(
      `/actions/${id}/approve`, {
        method: "POST", body: JSON.stringify({ approver, reason }),
      }),

  reject: (id: string, approver: string, reason = "") =>
    request<{ action: RemediationAction; command: string; result: string }>(
      `/actions/${id}/reject`, {
        method: "POST", body: JSON.stringify({ approver, reason }),
      }),

  impact: (actionType: string, service: string) =>
    request<ImpactPrediction>("/actions/impact", {
      method: "POST",
      body: JSON.stringify({ action_type: actionType, service }),
    }),

  audit: (limit = 100) =>
    request<{ records: AuditRecord[] }>(`/audit?limit=${limit}`)
      .then((r) => r.records),
};

/** Opens the streaming investigation socket used by the war room. */
export function openInvestigationSocket(
  onMessage: (msg: Record<string, unknown>) => void,
  onError?: () => void,
): WebSocket {
  const url = API_BASE.replace(/^http/, "ws") + "/api/ws/investigate";
  const socket = new WebSocket(url);
  socket.onmessage = (event) => {
    try {
      onMessage(JSON.parse(event.data));
    } catch {
      /* ignore malformed frames */
    }
  };
  socket.onerror = () => onError?.();
  return socket;
}
