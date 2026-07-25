"use client";

import type { HealthOverview, Scenario } from "@/lib/types";

/** Global header: identity, live cluster posture, demo scenario control. */
export function TopBar({
  health, scenarios, onScenarioChange, switching, onRefresh,
}: {
  health: HealthOverview | null;
  scenarios: Scenario[];
  onScenarioChange: (key: string) => void;
  switching: boolean;
  onRefresh: () => void;
}) {
  const critical = (health?.unhealthy_pods ?? 0) > 0 ||
    (health?.open_incidents ?? 0) > 0;

  return (
    <header className="flex shrink-0 items-center gap-4 border-b border-line
                       bg-surface px-4 py-2.5">
      <div className="flex items-center gap-2.5">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg
                        bg-accent/15 text-sm">
          ⎈
        </div>
        <div>
          <div className="text-[13px] font-semibold leading-none text-[#0d0e12]">
            SRE Copilot
          </div>
          <div className="mono mt-0.5 leading-none text-muted">
            AI incident war room
          </div>
        </div>
      </div>

      <div className="ml-2 flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full
          ${critical ? "bg-crit animate-pulse2" : "bg-ok"}`} />
        <span className="mono text-muted">
          {critical ? "incident in progress" : "all systems nominal"}
        </span>
      </div>

      <div className="mono ml-auto flex items-center gap-3 text-muted">
        {health && (
          <>
            <span>pods {health.ready_pods}/{health.total_pods}</span>
            <span>cpu {health.cluster_cpu_percent}%</span>
            <span>mem {health.cluster_memory_percent}%</span>
            <span className="rounded border border-line bg-raised px-1.5 py-0.5">
              {health.sources.cluster}
            </span>
            <span className={`rounded border px-1.5 py-0.5
              ${health.llm_provider === "heuristic"
                ? "border-line bg-raised"
                : "border-accent/30 bg-accent/10 text-accent"}`}>
              {health.llm_provider}
            </span>
          </>
        )}
      </div>

      <div className="flex items-center gap-1.5">
        <select
          value={health?.scenario.key ?? ""}
          disabled={switching}
          onChange={(e) => onScenarioChange(e.target.value)}
          className="mono rounded-lg border border-line bg-raised px-2 py-1.5
                     text-[#262a34] outline-none transition
                     hover:border-[#cdd1db] focus:border-accent/50
                     disabled:opacity-40"
        >
          {scenarios.map((s) => (
            <option key={s.key} value={s.key}>{s.title}</option>
          ))}
        </select>
        <button className="btn !py-1.5" onClick={onRefresh}>Refresh</button>
      </div>
    </header>
  );
}
