"use client";

import type { Incident } from "@/lib/types";
import { Empty, Panel, SEVERITY_STYLE, STATUS_STYLE, relative } from "./ui";

export function IncidentFeed({
  incidents, selected, onSelect, onInvestigate, onPostmortem, busy,
}: {
  incidents: Incident[];
  selected: string | null;
  onSelect: (incident: Incident) => void;
  onInvestigate: (incident: Incident) => void;
  onPostmortem: (incident: Incident) => void;
  busy: boolean;
}) {
  return (
    <Panel title="Incident Feed"
      actions={<span className="mono text-muted">{incidents.length} active</span>}>
      {incidents.length === 0 ? (
        <Empty>No incidents detected. The cluster is steady.</Empty>
      ) : (
        <ul>
          {incidents.map((incident) => (
            <li key={incident.id}
                className={`border-b border-line/60 px-3 py-2.5 transition
                            hover:bg-raised
                            ${selected === incident.id ? "bg-raised" : ""}`}>
              <button className="w-full text-left"
                      onClick={() => onSelect(incident)}>
                <div className="flex items-center gap-2">
                  <span className={`chip ${SEVERITY_STYLE[incident.severity]}`}>
                    {incident.severity}
                  </span>
                  <span className={`chip ${STATUS_STYLE[incident.status] ?? ""}`}>
                    {incident.status}
                  </span>
                  <span className="mono ml-auto shrink-0 text-muted">
                    {relative(incident.started_at)}
                  </span>
                </div>
                <div className="mt-1.5 text-xs font-medium leading-snug text-[#e6e9f0]">
                  {incident.title}
                </div>
                <div className="mono mt-1 line-clamp-2 text-muted">
                  {incident.summary}
                </div>
                {incident.impacted_pods.length > 0 && (
                  <div className="mono mt-1 text-muted">
                    {incident.impacted_pods.length} pod(s) impacted
                  </div>
                )}
              </button>

              <div className="mt-2 flex gap-1.5">
                <button className="btn btn-primary !py-1 !text-[11px]"
                        disabled={busy}
                        onClick={() => onInvestigate(incident)}>
                  Investigate
                </button>
                <button className="btn !py-1 !text-[11px]" disabled={busy}
                        onClick={() => onPostmortem(incident)}>
                  Postmortem
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
