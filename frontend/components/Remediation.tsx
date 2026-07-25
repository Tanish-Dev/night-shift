"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import type { AuditRecord, ImpactPrediction, RemediationAction } from "@/lib/types";
import { Empty, RISK_STYLE, STATUS_STYLE, timeOf } from "./ui";

/** Approval workflow card: risk, expected outcome, rollback, blast radius. */
function ActionCard({ action, approver, onChanged }: {
  action: RemediationAction;
  approver: string;
  onChanged: () => void;
}) {
  const [impact, setImpact] = useState<ImpactPrediction | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<string>("");
  const [error, setError] = useState<string>("");

  const pending = action.status === "proposed";

  const run = async (kind: "approve" | "reject" | "impact") => {
    setBusy(kind); setError("");
    try {
      if (kind === "impact") {
        setImpact(await api.impact(action.type, action.target));
      } else if (kind === "approve") {
        const res = await api.approve(action.id, approver, "approved from war room");
        setResult(res.result); onChanged();
      } else {
        await api.reject(action.id, approver, "rejected from war room");
        onChanged();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "request failed");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="border-b border-line/60 px-3 py-2.5">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-xs font-medium text-[#262a34]">
            {action.type.replace(/_/g, " ")}
          </div>
          <div className="mono mt-0.5 text-muted">
            {action.namespace}/{action.target}
          </div>
        </div>
        <div className="flex shrink-0 gap-1">
          <span className={`chip ${RISK_STYLE[action.risk]}`}>{action.risk} risk</span>
          <span className={`chip ${STATUS_STYLE[action.status] ?? ""}`}>
            {action.status}
          </span>
        </div>
      </div>

      <dl className="mono mt-2 space-y-1 text-muted">
        <div><span className="text-[#6b7280]">Why: </span>{action.rationale}</div>
        <div><span className="text-[#6b7280]">Expected: </span>{action.expected_outcome}</div>
        <div><span className="text-[#6b7280]">Rollback: </span>
          <code className="text-[#1d4ed8]">{action.rollback_strategy}</code>
        </div>
        <div><span className="text-[#6b7280]">Blast radius: </span>{action.blast_radius}</div>
      </dl>

      {impact && (
        <div className="mt-2 animate-fade-up rounded-lg border border-accent/25
                        bg-accent/5 px-2.5 py-2">
          <div className="mono flex items-center gap-2 text-accent">
            Impact prediction · {impact.risk} risk ·
            ~{impact.estimated_downtime_seconds}s disruption ·
            {" "}{Math.round(impact.confidence * 100)}% confidence
          </div>
          <div className="mt-1 text-[11px] leading-relaxed text-[#454b58]">
            {impact.summary}
          </div>
          <ul className="mono mt-1.5 space-y-0.5 text-muted">
            {impact.side_effects.map((s, i) => <li key={i}>· {s}</li>)}
          </ul>
        </div>
      )}

      {result && (
        <div className="mono mt-2 rounded-lg border border-ok/30 bg-ok/5 px-2.5
                        py-1.5 text-ok">
          {result}
        </div>
      )}
      {error && (
        <div className="mono mt-2 rounded-lg border border-crit/30 bg-crit/5 px-2.5
                        py-1.5 text-crit">
          {error}
        </div>
      )}

      <div className="mt-2 flex gap-1.5">
        <button className="btn !py-1 !text-[11px]" disabled={busy !== null}
                onClick={() => run("impact")}>
          {busy === "impact" ? "…" : "Predict impact"}
        </button>
        <button className="btn btn-primary !py-1 !text-[11px]"
                disabled={!pending || busy !== null}
                onClick={() => run("approve")}>
          {busy === "approve" ? "…" : "Approve & run"}
        </button>
        <button className="btn btn-danger !py-1 !text-[11px]"
                disabled={!pending || busy !== null}
                onClick={() => run("reject")}>
          Reject
        </button>
      </div>
      {action.dry_run && pending && (
        <p className="mono mt-1.5 text-muted">
          Dry-run mode: the command is logged and audited, not applied.
        </p>
      )}
    </div>
  );
}

export function RemediationPanel({ actions, approver, onChanged }: {
  actions: RemediationAction[]; approver: string; onChanged: () => void;
}) {
  if (actions.length === 0) {
    return <Empty>No remediation proposed. Actions appear after an investigation.</Empty>;
  }
  return (
    <div>
      {actions.map((action) => (
        <ActionCard key={action.id} action={action} approver={approver}
                    onChanged={onChanged} />
      ))}
    </div>
  );
}

const EVENT_TONE: Record<string, string> = {
  "action.approved": "text-ok",
  "action.executed": "text-ok",
  "action.rejected": "text-muted",
  "investigation.completed": "text-accent",
  "postmortem.generated": "text-[#7c3aed]",
  "runbook.generated": "text-[#7c3aed]",
};

export function AuditTrail({ records }: { records: AuditRecord[] }) {
  if (records.length === 0) return <Empty>The audit trail is empty.</Empty>;
  return (
    <div className="divide-y divide-line/60">
      {records.map((record) => (
        <div key={record.id} className="px-3 py-2">
          <div className="mono flex items-center gap-2">
            <span className={EVENT_TONE[record.event] ?? "text-[#262a34]"}>
              {record.event}
            </span>
            <span className="ml-auto text-muted">{timeOf(record.timestamp)}</span>
          </div>
          <div className="mono mt-0.5 flex flex-wrap gap-x-3 text-muted">
            <span>actor: {record.actor}</span>
            {record.approver && <span>approver: {record.approver}</span>}
            {record.target && <span>target: {record.target}</span>}
          </div>
          {record.question && (
            <div className="mono mt-1 line-clamp-1 text-muted">
              q: {record.question}
            </div>
          )}
          {record.result && (
            <div className="mono mt-0.5 line-clamp-2 text-[#454b58]">
              {record.result}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
