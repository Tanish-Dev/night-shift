"use client";

import type { HealthOverview, ServiceHealth } from "@/lib/types";
import { Bar, Empty, HEALTH_STYLE, Panel } from "./ui";

function StatTile({ label, value, hint, tone = "text-[#0d0e12]" }: {
  label: string; value: string | number; hint?: string; tone?: string;
}) {
  return (
    <div className="rounded-lg border border-line bg-raised px-3 py-2">
      <div className="text-[10px] uppercase tracking-[0.12em] text-muted">{label}</div>
      <div className={`mt-1 text-lg font-semibold tabular-nums ${tone}`}>{value}</div>
      {hint && <div className="mono mt-0.5 text-muted">{hint}</div>}
    </div>
  );
}

function ServiceRow({ service, active, onSelect }: {
  service: ServiceHealth; active: boolean; onSelect: (name: string) => void;
}) {
  const memPct = service.memory_limit_mi
    ? (service.memory_mi / service.memory_limit_mi) * 100 : 0;
  // Aggregate memory across replicas can look healthy while the service is
  // failing (dead pods use nothing), so service status wins over the ratio.
  const tone = service.status === "down" || memPct >= 85 ? "bg-crit"
    : service.status === "degraded" || memPct >= 65 ? "bg-warn"
    : "bg-ok";

  return (
    <button
      onClick={() => onSelect(service.name)}
      className={`w-full border-b border-line/60 px-3 py-2.5 text-left transition
                  hover:bg-raised ${active ? "bg-raised" : ""}`}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 truncate">
          <span className={`chip ${HEALTH_STYLE[service.status] ?? HEALTH_STYLE.healthy}`}>
            {service.status}
          </span>
          <span className="truncate text-xs font-medium text-[#262a34]">
            {service.name}
          </span>
        </div>
        <span className="mono shrink-0 tabular-nums text-muted">
          {service.replicas_ready}/{service.replicas_desired}
        </span>
      </div>

      <div className="mt-2 flex items-center gap-3">
        <div className="flex-1"><Bar value={memPct} tone={tone} /></div>
        <span className="mono w-20 shrink-0 text-right tabular-nums text-muted">
          {service.memory_mi.toFixed(0)}Mi
        </span>
      </div>

      <div className="mono mt-1.5 flex items-center gap-3 text-muted">
        <span className={service.error_rate >= 0.05 ? "text-crit" : ""}>
          err {(service.error_rate * 100).toFixed(1)}%
        </span>
        <span>p95 {service.latency_p95_ms.toFixed(0)}ms</span>
        {service.restarts > 0 && (
          <span className="text-warn">↻ {service.restarts}</span>
        )}
      </div>
    </button>
  );
}

export function SystemHealth({ health, selected, onSelect }: {
  health: HealthOverview | null;
  selected: string | null;
  onSelect: (name: string) => void;
}) {
  return (
    <Panel title="System Health" className="min-h-0"
      actions={health && (
        <span className="mono text-muted">
          {health.ready_pods}/{health.total_pods} pods ready
        </span>
      )}>
      {!health ? (
        <Empty>Connecting to cluster…</Empty>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 p-3">
            <StatTile
              label="Unhealthy pods" value={health.unhealthy_pods}
              tone={health.unhealthy_pods > 0 ? "text-crit" : "text-ok"}
              hint={`${health.degraded_deployments} degraded deploys`} />
            <StatTile
              label="Open incidents" value={health.open_incidents}
              tone={health.open_incidents > 0 ? "text-crit" : "text-ok"}
              hint={`${health.incident_stats.total ?? 0} total`} />
            <StatTile
              label="Cluster CPU" value={`${health.cluster_cpu_percent}%`}
              hint={`${health.nodes} nodes`} />
            <StatTile
              label="Cluster memory" value={`${health.cluster_memory_percent}%`}
              tone={health.cluster_memory_percent > 80 ? "text-warn" : "text-[#0d0e12]"}
              hint={`${health.total_deployments} deployments`} />
          </div>

          <div className="border-t border-line">
            {health.services.map((service) => (
              <ServiceRow
                key={service.name} service={service}
                active={selected === service.name} onSelect={onSelect} />
            ))}
          </div>
        </>
      )}
    </Panel>
  );
}
