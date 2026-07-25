"use client";

import type {
  AuditRecord, HealthOverview, Incident, RemediationAction, Scenario,
} from "@/lib/types";
import { Empty, relative } from "./ui";

/* ------------------------------------------------------------------ */
/* Header: title + stacked insight cards + range control                */
/* ------------------------------------------------------------------ */
export function OverviewHeader({
  health, scenarios, switching, onScenarioChange, actions,
}: {
  health: HealthOverview | null;
  scenarios: Scenario[];
  switching: boolean;
  onScenarioChange: (key: string) => void;
  actions: RemediationAction[];
}) {
  const resolved = actions.filter((a) => a.status === "succeeded").length;
  const proposed = actions.filter((a) => a.status === "proposed").length;

  return (
    <div className="relative flex flex-wrap items-start justify-between gap-6 px-1">
      <div>
        <div className="mono mb-2 text-muted">Data based on live cluster telemetry</div>
        <h1 className="text-[40px] font-semibold leading-none tracking-tight text-ink">
          Overview Panel
        </h1>
      </div>

      <div className="flex items-start gap-4">
        <div className="relative hidden h-[104px] w-[220px] sm:block">
          <div className="insight-card absolute inset-0 z-20 flex flex-col justify-between">
            <div className="flex items-center gap-1.5 text-[11px] font-medium">
              <span>⚡</span><span>Automation Insights</span>
            </div>
            <div className="text-[13px] leading-snug">
              This cycle, the copilot auto-resolved{" "}
              <span className="font-semibold">{resolved} action{resolved === 1 ? "" : "s"}</span>
              {" "}and has <span className="font-semibold">{proposed} pending</span> for review.
            </div>
          </div>
          <div className="absolute inset-0 z-10 translate-x-3 translate-y-2 scale-[0.97]
                          rounded-2xl bg-brand/40" />
          <div className="absolute inset-0 z-0 translate-x-6 translate-y-4 scale-[0.94]
                          rounded-2xl bg-brand/20" />
        </div>

        <div className="flex items-center gap-1.5">
          <select
            value={health?.scenario.key ?? ""}
            disabled={switching}
            onChange={(e) => onScenarioChange(e.target.value)}
            className="mono rounded-full border border-line bg-surface px-3 py-2
                       text-[#262a34] outline-none transition
                       hover:border-[#cdd1db] focus:border-accent/50
                       disabled:opacity-40"
          >
            {scenarios.map((s) => (
              <option key={s.key} value={s.key}>{s.title}</option>
            ))}
          </select>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Stat cards: pods ready / services synced (donut) / anomalies         */
/* ------------------------------------------------------------------ */
function Segment({ pct, tone }: { pct: number; tone: string }) {
  return (
    <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-raised">
      <div className={`h-full rounded-full ${tone}`}
           style={{ width: `${Math.max(2, Math.min(100, pct))}%` }} />
    </div>
  );
}

function StatCard({ label, big, left, right, pct, tone }: {
  label: string; big: string;
  left: { value: string | number; hint: string };
  right: { value: string | number; hint: string };
  pct: number; tone: string;
}) {
  return (
    <div className="stat-card flex flex-col">
      <div className="mono flex items-center gap-1.5 text-muted">{label}</div>
      <div className="mt-3 text-3xl font-semibold tabular-nums text-ink">{big}</div>
      <div className="mt-4 flex items-center justify-between">
        <div>
          <div className="text-sm font-semibold tabular-nums text-ink">{left.value}</div>
          <div className="mono text-muted">{left.hint}</div>
        </div>
        <div className="text-right">
          <div className="text-sm font-semibold tabular-nums text-ink">{right.value}</div>
          <div className="mono text-muted">{right.hint}</div>
        </div>
      </div>
      <Segment pct={pct} tone={tone} />
    </div>
  );
}

function DonutCard({ label, pct, left, right }: {
  label: string; pct: number;
  left: { value: string | number; hint: string };
  right: { value: string | number; hint: string };
}) {
  return (
    <div className="stat-card flex flex-col">
      <div className="mono flex items-center gap-1.5 text-muted">{label}</div>
      <div className="mt-2 flex items-center gap-2">
        <div className="flex items-center justify-between text-sm font-semibold
                        tabular-nums text-ink">
          <span>{left.value}</span>
        </div>
        <span className="mono text-muted">{left.hint}</span>
        <span className="mono ml-auto text-muted">{right.hint}</span>
        <span className="text-sm font-semibold tabular-nums text-ink">{right.value}</span>
      </div>

      <div className="mx-auto mt-2 flex h-[104px] w-[104px] items-center justify-center
                      rounded-full"
           style={{
             background: `conic-gradient(#3fe36b ${pct * 3.6}deg, #eef0f4 0deg)`,
           }}>
        <div className="flex h-[76px] w-[76px] flex-col items-center justify-center
                        rounded-full bg-surface">
          <span className="text-xl font-semibold tabular-nums text-ink">{pct}%</span>
        </div>
      </div>
    </div>
  );
}

export function StatCards({ health }: { health: HealthOverview | null }) {
  if (!health) {
    return (
      <>
        <div className="stat-card"><Empty>Connecting…</Empty></div>
        <div className="stat-card"><Empty>Connecting…</Empty></div>
        <div className="stat-card"><Empty>Connecting…</Empty></div>
      </>
    );
  }

  const readyPct = health.total_pods
    ? Math.round((health.ready_pods / health.total_pods) * 100) : 100;
  const healthyServices = health.services.filter((s) => s.status === "healthy").length;
  const syncPct = health.services.length
    ? Math.round((healthyServices / health.services.length) * 100) : 100;
  const totalIncidents = health.incident_stats.total ?? health.open_incidents;
  const anomalyPct = totalIncidents
    ? Math.round((health.open_incidents / totalIncidents) * 100) : 0;

  return (
    <>
      <StatCard label="Pods Ready" big={`${readyPct}%`}
        left={{ value: health.ready_pods, hint: "Ready" }}
        right={{ value: health.unhealthy_pods, hint: "Unhealthy" }}
        pct={readyPct} tone={readyPct >= 90 ? "bg-brand" : readyPct >= 60 ? "bg-warn" : "bg-crit"} />

      <DonutCard label="Services Synced" pct={syncPct}
        left={{ value: healthyServices, hint: "Healthy" }}
        right={{ value: health.services.length - healthyServices, hint: "Degraded" }} />

      <StatCard label="Anomalies" big={`${anomalyPct}%`}
        left={{ value: health.open_incidents, hint: "Open" }}
        right={{ value: totalIncidents, hint: "Total" }}
        pct={anomalyPct} tone={anomalyPct > 0 ? "bg-crit" : "bg-brand"} />
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Chart cards: per-service load + audit activity trend                 */
/* ------------------------------------------------------------------ */
function BarChart({ bars, formatValue }: {
  bars: { label: string; value: number }[]; formatValue: (v: number) => string;
}) {
  const max = Math.max(1, ...bars.map((b) => b.value));
  return (
    <div className="flex h-[120px] items-end gap-2">
      {bars.map((b, i) => (
        <div key={i} className="flex flex-1 flex-col items-center gap-1.5">
          <div className="mono text-muted">{formatValue(b.value)}</div>
          <div className="flex w-full items-end justify-center">
            <div className="w-full max-w-[22px] rounded-t-md bg-ink/90 transition-all"
                 style={{ height: `${Math.max(4, (b.value / max) * 80)}px` }} />
          </div>
          <div className="mono truncate text-muted">{b.label}</div>
        </div>
      ))}
    </div>
  );
}

export function ChartsRow({ health, audit }: {
  health: HealthOverview | null; audit: AuditRecord[];
}) {
  const serviceBars = (health?.services ?? []).slice(0, 6).map((s) => ({
    label: s.name.length > 8 ? `${s.name.slice(0, 7)}…` : s.name,
    value: s.memory_limit_mi ? (s.memory_mi / s.memory_limit_mi) * 100 : 0,
  }));

  const buckets = new Map<string, number>();
  audit.forEach((r) => {
    const hour = new Date(r.timestamp).toLocaleTimeString([], { hour: "2-digit" });
    buckets.set(hour, (buckets.get(hour) ?? 0) + 1);
  });
  const activityBars = [...buckets.entries()].slice(-6).map(([label, value]) => ({ label, value }));

  return (
    <>
      <div className="stat-card">
        <div className="mono mb-1 flex items-center justify-between text-muted">
          <span>Service Memory Utilization</span>
          <span>↗</span>
        </div>
        {serviceBars.length === 0
          ? <Empty>No service data yet</Empty>
          : <BarChart bars={serviceBars} formatValue={(v) => `${v.toFixed(0)}%`} />}
      </div>

      <div className="stat-card">
        <div className="mono mb-1 flex items-center justify-between text-muted">
          <span>Copilot Activity</span>
          <span>↗</span>
        </div>
        {activityBars.length === 0
          ? <Empty>No activity recorded yet</Empty>
          : <BarChart bars={activityBars} formatValue={(v) => `${v}`} />}
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Footer: recent incidents as compact rows                             */
/* ------------------------------------------------------------------ */
export function FooterIncidents({ incidents, onInvestigate }: {
  incidents: Incident[]; onInvestigate: (incident: Incident) => void;
}) {
  const top = incidents.slice(0, 3);
  if (top.length === 0) {
    return (
      <div className="stat-card col-span-3">
        <Empty>No incidents detected. The cluster is steady.</Empty>
      </div>
    );
  }
  return (
    <>
      {top.map((incident) => (
        <button key={incident.id} onClick={() => onInvestigate(incident)}
                className="stat-card flex items-center justify-between gap-3
                           text-left transition hover:border-[#cdd1db]">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center
                             rounded-full bg-raised text-xs">👤</span>
            <div className="min-w-0">
              <div className="truncate text-[13px] font-medium text-ink">
                {incident.title}
              </div>
              <div className="mono truncate text-muted">
                {incident.service} · {relative(incident.started_at)}
              </div>
            </div>
          </div>
          <span className="shrink-0 text-muted">↗</span>
        </button>
      ))}
    </>
  );
}
