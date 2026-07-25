"use client";

import { useState } from "react";
import type {
  DependencyGraph, Evidence, Hypothesis, TimelineEvent,
} from "@/lib/types";
import {
  ConfidenceBar, Empty, SEVERITY_STYLE, SeverityChip, timeOf,
} from "./ui";

/* ------------------------------------------------------------------ */
/* Hypothesis engine                                                    */
/* ------------------------------------------------------------------ */
export function HypothesisList({ hypotheses, evidence }: {
  hypotheses: Hypothesis[]; evidence: Evidence[];
}) {
  const [open, setOpen] = useState<string | null>(hypotheses[0]?.id ?? null);
  const byId = new Map(evidence.map((e) => [e.id, e]));

  if (hypotheses.length === 0) {
    return <Empty>Run an investigation to rank root-cause hypotheses.</Empty>;
  }

  return (
    <div className="divide-y divide-line/60">
      {hypotheses.map((h, i) => {
        const expanded = open === h.id;
        return (
          <div key={h.id} className="px-3 py-2.5">
            <button className="w-full text-left"
                    onClick={() => setOpen(expanded ? null : h.id)}>
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-2">
                  <span className="mono mt-0.5 shrink-0 rounded bg-raised px-1.5
                                   py-0.5 text-muted">
                    H{i + 1}
                  </span>
                  <span className="text-xs font-medium leading-snug text-[#262a34]">
                    {h.title}
                  </span>
                </div>
                <div className="shrink-0"><ConfidenceBar value={h.confidence} /></div>
              </div>
              <div className="mono mt-1.5 flex items-center gap-2 text-muted">
                <span className="rounded bg-raised px-1.5 py-0.5">{h.category}</span>
                <span>{h.supporting_evidence_ids.length} evidence</span>
                <span className="ml-auto">{expanded ? "collapse" : "expand"}</span>
              </div>
            </button>

            {expanded && (
              <div className="mt-2 space-y-2 animate-fade-up">
                <p className="text-xs leading-relaxed text-[#454b58]">{h.reasoning}</p>

                {h.contradicting_evidence && (
                  <p className="rounded-lg border border-warn/30 bg-warn/5 px-2.5
                                py-1.5 text-[11px] leading-relaxed text-warn">
                    {h.contradicting_evidence}
                  </p>
                )}

                {h.supporting_evidence_ids.length > 0 && (
                  <div className="space-y-1">
                    <div className="mono text-muted">Supporting evidence</div>
                    {h.supporting_evidence_ids.slice(0, 6).map((id) => {
                      const e = byId.get(id);
                      return (
                        <div key={id}
                             className="rounded-lg border border-line bg-raised/50
                                        px-2.5 py-1.5">
                          <div className="mono flex items-center gap-2">
                            <span className="text-accent">{id}</span>
                            {e && <span className="text-muted">{e.kind}</span>}
                          </div>
                          {e && (
                            <div className="mt-0.5 text-[11px] text-[#454b58]">
                              {e.title}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                {h.recommended_action_types.length > 0 && (
                  <div className="mono flex flex-wrap gap-1.5">
                    {h.recommended_action_types.map((a) => (
                      <span key={a} className="rounded border border-accent/30
                                               bg-accent/10 px-1.5 py-0.5 text-accent">
                        {a.replace(/_/g, " ")}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Timeline                                                             */
/* ------------------------------------------------------------------ */
const CATEGORY_TONE: Record<string, string> = {
  deployment: "bg-accent",
  k8s_event: "bg-warn",
  metric: "bg-[#7c3aed]",
  log: "bg-crit",
  impact: "bg-crit",
};

export function Timeline({ events }: { events: TimelineEvent[] }) {
  if (events.length === 0) {
    return <Empty>No timeline reconstructed yet.</Empty>;
  }
  return (
    <div className="relative px-3 py-3">
      <div className="absolute bottom-3 left-[68px] top-3 w-px bg-line" />
      {events.map((event, i) => (
        <div key={i} className="relative flex gap-3 py-1.5 animate-fade-up">
          <div className="mono w-12 shrink-0 pt-0.5 text-right tabular-nums text-muted">
            {timeOf(event.timestamp)}
          </div>
          <div className="relative z-10 flex w-[13px] shrink-0 justify-center pt-[7px]">
            <span className={`h-[7px] w-[7px] rounded-full ring-4 ring-surface
                              ${CATEGORY_TONE[event.category] ?? "bg-muted"}`} />
          </div>
          <div className="min-w-0 flex-1 pb-1">
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium leading-snug text-[#262a34]">
                {event.title}
              </span>
              {event.severity === "critical" && (
                <span className={`chip ${SEVERITY_STYLE.critical}`}>crit</span>
              )}
            </div>
            {event.detail && (
              <div className="mono mt-0.5 line-clamp-2 text-muted">{event.detail}</div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Evidence                                                             */
/* ------------------------------------------------------------------ */
export function EvidenceList({ evidence }: { evidence: Evidence[] }) {
  const [kind, setKind] = useState<string>("all");
  const kinds = ["all", ...Array.from(new Set(evidence.map((e) => e.kind)))];
  const shown = kind === "all" ? evidence : evidence.filter((e) => e.kind === kind);

  if (evidence.length === 0) {
    return <Empty>Evidence appears here once an investigation runs.</Empty>;
  }

  return (
    <div>
      <div className="sticky top-0 z-10 flex flex-wrap gap-1 border-b border-line
                      bg-surface px-3 py-2">
        {kinds.map((k) => (
          <button key={k} onClick={() => setKind(k)}
            className={`mono rounded px-1.5 py-0.5 transition
              ${kind === k ? "bg-accent/15 text-accent" : "text-muted hover:text-[#262a34]"}`}>
            {k}
          </button>
        ))}
      </div>
      <div className="divide-y divide-line/60">
        {shown.map((e) => (
          <div key={e.id} className="px-3 py-2.5">
            <div className="mono flex items-center gap-2">
              <span className="text-accent">{e.id}</span>
              <SeverityChip severity={e.severity} />
              <span className="ml-auto text-muted">{timeOf(e.timestamp)}</span>
            </div>
            <div className="mt-1 text-xs font-medium leading-snug text-[#262a34]">
              {e.title}
            </div>
            <div className="mono mt-1 leading-relaxed text-muted">{e.summary}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Dependency graph                                                     */
/* ------------------------------------------------------------------ */
const TIER_ORDER = ["edge", "app", "data"];

export function DependencyGraphView({ graph, onSelect }: {
  graph: DependencyGraph | null; onSelect?: (service: string) => void;
}) {
  if (!graph || graph.nodes.length === 0) {
    return <Empty>Dependency graph unavailable.</Empty>;
  }

  const columns = TIER_ORDER.map((tier) => ({
    tier, nodes: graph.nodes.filter((n) => n.tier === tier),
  })).filter((c) => c.nodes.length > 0);

  const failing = new Set(graph.failing_chain);
  const degradedTargets = new Set(
    graph.edges.filter((e) => e.degraded).map((e) => `${e.source}->${e.target}`));

  const tone = (health: string) =>
    health === "down" ? "border-crit bg-crit/10 text-crit"
      : health === "degraded" ? "border-warn/60 bg-warn/10 text-warn"
      : "border-line bg-raised text-[#454b58]";

  return (
    <div className="p-3">
      {graph.failing_chain.length > 0 && (
        <div className="mb-3 rounded-lg border border-crit/30 bg-crit/5 px-3 py-2">
          <div className="mono text-crit">Failing dependency chain</div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            {graph.failing_chain.map((service, i) => (
              <span key={service} className="flex items-center gap-1.5">
                {i > 0 && <span className="text-muted">→</span>}
                <span className="mono rounded border border-crit/40 bg-crit/10
                                 px-1.5 py-0.5 text-crit">
                  {service}
                </span>
              </span>
            ))}
            <span className="text-muted">→</span>
            <span className="mono text-muted">users</span>
          </div>
        </div>
      )}

      <div className="grid gap-3" style={{
        gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))`,
      }}>
        {columns.map((column) => (
          <div key={column.tier} className="space-y-2">
            <div className="mono text-center uppercase tracking-[0.14em] text-muted">
              {column.tier}
            </div>
            {column.nodes.map((node) => {
              const outgoing = graph.edges.filter((e) => e.source === node.name);
              return (
                <button key={node.name} onClick={() => onSelect?.(node.name)}
                  className={`w-full rounded-lg border px-2.5 py-2 text-left
                              transition hover:brightness-125 ${tone(node.health)}
                              ${failing.has(node.name) ? "ring-1 ring-crit/40" : ""}`}>
                  <div className="truncate text-xs font-medium">{node.name}</div>
                  <div className="mono mt-0.5 flex items-center gap-1.5 opacity-70">
                    <span>{node.kind}</span>
                    {node.health !== "healthy" && <span>· {node.health}</span>}
                  </div>
                  {outgoing.length > 0 && (
                    <div className="mono mt-1.5 space-y-0.5 opacity-70">
                      {outgoing.slice(0, 3).map((e) => (
                        <div key={e.target}
                             className={degradedTargets.has(`${e.source}->${e.target}`)
                               ? "text-crit" : ""}>
                          → {e.target}
                          {e.latency_p95_ms > 0 &&
                            ` ${e.latency_p95_ms.toFixed(0)}ms`}
                        </div>
                      ))}
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
