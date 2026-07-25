"use client";

import { useState } from "react";
import Link from "next/link";
import type { HealthOverview, Scenario } from "@/lib/types";

export type View = "overview" | "investigate" | "remediation" | "audit";

const NAV: { key: View; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "investigate", label: "Investigate" },
  { key: "remediation", label: "Remediation" },
  { key: "audit", label: "Audit" },
];

/** Global header: identity, primary nav, live cluster posture, demo scenario control. */
export function TopBar({
  health, scenarios, onScenarioChange, switching, onRefresh, view, onViewChange, onSearch,
}: {
  health: HealthOverview | null;
  scenarios: Scenario[];
  onScenarioChange: (key: string) => void;
  switching: boolean;
  onRefresh: () => void;
  view: View;
  onViewChange: (view: View) => void;
  onSearch: (query: string) => void;
}) {
  const [query, setQuery] = useState("");
  const critical = (health?.unhealthy_pods ?? 0) > 0 ||
    (health?.open_incidents ?? 0) > 0;

  return (
    <header className="flex shrink-0 items-center gap-3 border-b border-line
                       bg-surface px-5 py-3">
      <Link href="/" className="flex items-center gap-2.5" aria-label="SRE Copilot home">
        <div className="flex h-8 w-8 items-center justify-center rounded-full
                        bg-gradient-to-br from-brand to-brand-deep text-sm text-ink">
          ⎈
        </div>
        <div className="hidden leading-none sm:block">
          <div className="text-[13px] font-semibold text-ink">SRE Copilot</div>
          <div className="mono mt-0.5 text-muted">incident war room</div>
        </div>
      </Link>

      <nav className="ml-2 flex items-center gap-0.5 rounded-full bg-raised p-1">
        {NAV.map((n) => (
          <button key={n.key} onClick={() => onViewChange(n.key)}
                  className={view === n.key ? "nav-pill-active" : "nav-pill"}>
            {n.label}
          </button>
        ))}
      </nav>

      <div className="ml-2 hidden items-center gap-2 md:flex">
        <span className={`h-2 w-2 rounded-full
          ${critical ? "bg-crit animate-pulse2" : "bg-brand-deep"}`} />
        <span className="mono text-muted">
          {critical ? "incident in progress" : "all systems nominal"}
        </span>
      </div>

      <form
        className="mx-auto flex max-w-sm flex-1 items-center gap-2 rounded-full
                   border border-line bg-raised px-3 py-1.5"
        onSubmit={(e) => { e.preventDefault(); if (query.trim()) onSearch(query.trim()); }}
      >
        <span className="text-muted">⌕</span>
        <input
          value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder="Ask about a service or incident"
          className="w-full bg-transparent text-xs text-[#262a34] outline-none
                     placeholder:text-muted/70"
        />
      </form>

      <div className="flex items-center gap-1.5">
        <select
          value={health?.scenario.key ?? ""}
          disabled={switching}
          onChange={(e) => onScenarioChange(e.target.value)}
          className="mono hidden rounded-full border border-line bg-raised px-3 py-1.5
                     text-[#262a34] outline-none transition
                     hover:border-[#cdd1db] focus:border-accent/50
                     disabled:opacity-40 lg:block"
        >
          {scenarios.map((s) => (
            <option key={s.key} value={s.key}>{s.title}</option>
          ))}
        </select>
        <button className="btn !rounded-full !py-1.5" onClick={onRefresh}>⟳</button>
      </div>

      <div className="flex items-center gap-2 pl-1">
        <button className="relative flex h-8 w-8 items-center justify-center
                           rounded-full border border-line bg-raised text-xs">
          🔔
          {(health?.open_incidents ?? 0) > 0 && (
            <span className="absolute -right-0.5 -top-0.5 flex h-3.5 w-3.5
                             items-center justify-center rounded-full bg-crit
                             text-[8px] text-white">
              {health?.open_incidents}
            </span>
          )}
        </button>
        <div className="hidden items-center gap-2 sm:flex">
          <div className="flex h-8 w-8 items-center justify-center rounded-full
                          bg-ink text-xs text-white">SR</div>
          <div className="leading-none">
            <div className="text-[12px] font-medium text-ink">On-call</div>
            <div className="mono mt-0.5 text-muted">Engineer</div>
          </div>
        </div>
      </div>
    </header>
  );
}
