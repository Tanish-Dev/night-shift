"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, openInvestigationSocket } from "@/lib/api";
import type {
  AgentStep, AuditRecord, DependencyGraph, ExplanationLevel, HealthOverview,
  Incident, Investigation, RemediationAction, Scenario,
} from "@/lib/types";
import { TopBar, type View } from "@/components/TopBar";
import { SystemHealth } from "@/components/SystemHealth";
import { IncidentFeed } from "@/components/IncidentFeed";
import { ChatPanel, type Turn } from "@/components/ChatPanel";
import {
  DependencyGraphView, EvidenceList, HypothesisList, Timeline,
} from "@/components/Analysis";
import { AuditTrail, RemediationPanel } from "@/components/Remediation";
import { ReportModal } from "@/components/ReportModal";
import { Panel } from "@/components/ui";
import {
  ChartsRow, FooterIncidents, OverviewHeader, StatCards,
} from "@/components/Overview";

const TABS = ["Hypotheses", "Timeline", "Evidence", "Graph", "Fixes", "Audit"] as const;
type Tab = (typeof TABS)[number];

const POLL_INTERVAL_MS = 15_000;
const APPROVER = "on-call-engineer";

export default function WarRoom() {
  const [health, setHealth] = useState<HealthOverview | null>(null);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [graph, setGraph] = useState<DependencyGraph | null>(null);
  const [audit, setAudit] = useState<AuditRecord[]>([]);
  const [actions, setActions] = useState<RemediationAction[]>([]);

  const [turns, setTurns] = useState<Turn[]>([]);
  const [investigation, setInvestigation] = useState<Investigation | null>(null);
  const [liveSteps, setLiveSteps] = useState<AgentStep[]>([]);
  const [running, setRunning] = useState(false);
  const [level, setLevel] = useState<ExplanationLevel>("technical");

  const [view, setView] = useState<View>("overview");
  const [tab, setTab] = useState<Tab>("Hypotheses");
  const [selectedService, setSelectedService] = useState<string | null>(null);
  const [selectedIncident, setSelectedIncident] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);
  const [report, setReport] = useState<
    { title: string; markdown: string; filename: string; loading: boolean } | null
  >(null);

  const socketRef = useRef<WebSocket | null>(null);

  /* ---------------- data loading ---------------- */
  const refresh = useCallback(async () => {
    const [h, inc, g, a, acts] = await Promise.allSettled([
      api.health(), api.scanIncidents(), api.graph(), api.audit(60), api.actions(),
    ]);
    if (h.status === "fulfilled") setHealth(h.value);
    if (inc.status === "fulfilled") setIncidents(inc.value.incidents);
    if (g.status === "fulfilled") setGraph(g.value);
    if (a.status === "fulfilled") setAudit(a.value);
    if (acts.status === "fulfilled") setActions(acts.value);
  }, []);

  useEffect(() => {
    api.scenarios().then((r) => setScenarios(r.available)).catch(() => {});
    refresh();
    const timer = setInterval(refresh, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  /* ---------------- streaming investigation ---------------- */
  const ask = useCallback((question: string) => {
    if (running) return;
    setRunning(true);
    setLiveSteps([]);
    setTurns((prev) => [...prev, { role: "user", content: question }]);
    setTab("Hypotheses");
    setView("investigate");

    const finish = (inv: Investigation) => {
      setInvestigation(inv);
      setLiveSteps(inv.steps);
      setSelectedService(inv.service ?? null);
      setTurns((prev) => [...prev,
        { role: "assistant", content: inv.answer, investigation: inv }]);
      setRunning(false);
      refresh();
    };

    const fallback = () => {
      api.chat(question, level)
        .then((res) => finish(res.investigation))
        .catch((error) => {
          setTurns((prev) => [...prev, {
            role: "assistant",
            content: `**Investigation failed** — ${String(error)}\n\nIs the ` +
              "backend running on port 8000?",
          }]);
          setRunning(false);
        });
    };

    // Prefer the websocket so each agent step renders as it lands; if the
    // socket is unavailable, fall back to the single-shot REST call.
    let settled = false;
    try {
      const socket = openInvestigationSocket((msg) => {
        if (msg.type === "step") {
          setLiveSteps((msg.steps as AgentStep[]) ?? []);
        } else if (msg.type === "complete") {
          settled = true;
          finish(msg.investigation as Investigation);
          socket.close();
        } else if (msg.type === "error") {
          settled = true;
          socket.close();
          fallback();
        }
      }, () => { if (!settled) { settled = true; fallback(); } });

      socket.onopen = () => socket.send(JSON.stringify({
        question, explanation_level: level,
        history: turns.slice(-6).map((t) => ({ role: t.role, content: t.content })),
      }));
      socket.onclose = () => { if (!settled) { settled = true; fallback(); } };
      socketRef.current = socket;
    } catch {
      fallback();
    }
  }, [running, level, turns, refresh]);

  /* ---------------- incident actions ---------------- */
  const investigateIncident = (incident: Incident) => {
    setSelectedIncident(incident.id);
    ask(`Perform a root cause analysis of: ${incident.title}`);
  };

  const openPostmortem = async (incident: Incident) => {
    setSelectedIncident(incident.id);
    setReport({ title: `Postmortem — ${incident.title}`, markdown: "",
                filename: `postmortem-${incident.id}.md`, loading: true });
    try {
      const res = await api.postmortem(incident.id, investigation?.id);
      setReport({ title: `Postmortem — ${incident.title}`, markdown: res.markdown,
                  filename: `postmortem-${incident.id}.md`, loading: false });
      refresh();
    } catch (error) {
      setReport({ title: "Postmortem failed", markdown: `\`\`\`\n${error}\n\`\`\``,
                  filename: "error.md", loading: false });
    }
  };

  const openRunbook = async () => {
    const incident = incidents.find((i) => i.id === selectedIncident) ?? incidents[0];
    if (!incident) return;
    setReport({ title: "Generating runbook…", markdown: "",
                filename: "runbook.md", loading: true });
    try {
      const res = await api.runbook(incident.id, investigation?.id);
      setReport({ title: res.title, markdown: res.content,
                  filename: `runbook-${res.id}.md`, loading: false });
      refresh();
    } catch (error) {
      setReport({ title: "Runbook failed", markdown: `\`\`\`\n${error}\n\`\`\``,
                  filename: "error.md", loading: false });
    }
  };

  const changeScenario = async (key: string) => {
    setSwitching(true);
    try {
      await api.setScenario(key);
      setInvestigation(null);
      setTurns([]);
      await refresh();
    } finally {
      setSwitching(false);
    }
  };

  /* ---------------- render ---------------- */
  const evidence = investigation?.evidence ?? [];
  const pendingActions = actions.filter((a) => a.status === "proposed");
  // Show the current investigation's proposals (with any status updates the
  // server has since applied), not every action ever proposed this session.
  const displayActions = investigation?.actions.length
    ? investigation.actions.map(
        (proposed) => actions.find((a) => a.id === proposed.id) ?? proposed)
    : pendingActions;

  const tabCount: Record<Tab, number> = {
    Hypotheses: investigation?.hypotheses.length ?? 0,
    Timeline: investigation?.timeline.length ?? 0,
    Evidence: evidence.length,
    Graph: graph?.nodes.length ?? 0,
    Fixes: displayActions.length,
    Audit: audit.length,
  };

  return (
    <main className="flex h-screen flex-col overflow-hidden bg-base">
      <TopBar health={health} scenarios={scenarios} switching={switching}
              onScenarioChange={changeScenario} onRefresh={refresh}
              view={view} onViewChange={setView} onSearch={ask} />

      {view === "overview" && (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6">
          <OverviewHeader health={health} scenarios={scenarios} switching={switching}
                          onScenarioChange={changeScenario} actions={actions} />

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 xl:col-span-3">
              <StatCards health={health} />
            </div>
            <div className="min-h-[420px] xl:row-span-3">
              <ChatPanel turns={turns} running={running} level={level}
                         onLevelChange={setLevel} onAsk={ask} liveSteps={liveSteps} />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:col-span-3">
              <ChartsRow health={health} audit={audit} />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 xl:col-span-3">
              <FooterIncidents incidents={incidents} onInvestigate={investigateIncident} />
            </div>
          </div>
        </div>
      )}

      {view === "investigate" && (
        <div className="grid min-h-0 flex-1 gap-3 p-3
                        lg:grid-cols-[340px_minmax(0,1fr)_minmax(0,1.05fr)]">
          <SystemHealth health={health} selected={selectedService}
                        onSelect={(name) => {
                          setSelectedService(name);
                          ask(`Investigate the ${name} service`);
                        }} />

          <ChatPanel turns={turns} running={running} level={level}
                     onLevelChange={setLevel} onAsk={ask} liveSteps={liveSteps} />

          <div className="grid min-h-0 grid-rows-[minmax(0,1.3fr)_minmax(0,1fr)] gap-3">
            <Panel
              title={investigation
                ? `Analysis — ${investigation.service ?? "cluster"}`
                : "Analysis"}
              actions={
                <div className="flex items-center gap-1.5">
                  {investigation && (
                    <span className="mono text-muted">
                      {Math.round(investigation.confidence * 100)}% confidence
                    </span>
                  )}
                  <button className="btn !py-1 !text-[11px]" onClick={openRunbook}
                          disabled={!investigation && incidents.length === 0}>
                    Runbook
                  </button>
                </div>
              }
            >
              <div className="flex h-full flex-col">
                <nav className="sticky top-0 z-10 flex shrink-0 gap-0.5 border-b
                                border-line bg-surface px-2 py-1.5">
                  {TABS.map((t) => (
                    <button key={t} onClick={() => setTab(t)}
                      className={`relative rounded-md px-2.5 py-1 text-[11px] font-medium
                                  transition
                                  ${tab === t
                                    ? "bg-raised text-[#0d0e12]"
                                    : "text-muted hover:text-[#262a34]"}`}>
                      {t}
                      {tabCount[t] > 0 && (
                        <span className="mono ml-1.5 text-muted">{tabCount[t]}</span>
                      )}
                    </button>
                  ))}
                </nav>

                <div className="min-h-0 flex-1 overflow-y-auto">
                  {tab === "Hypotheses" && (
                    <HypothesisList hypotheses={investigation?.hypotheses ?? []}
                                    evidence={evidence} />
                  )}
                  {tab === "Timeline" && <Timeline events={investigation?.timeline ?? []} />}
                  {tab === "Evidence" && <EvidenceList evidence={evidence} />}
                  {tab === "Graph" && (
                    <DependencyGraphView graph={investigation?.dependency_graph ?? graph}
                                         onSelect={(s) => ask(`Investigate ${s}`)} />
                  )}
                  {tab === "Fixes" && (
                    <RemediationPanel actions={displayActions} approver={APPROVER}
                                      onChanged={refresh} />
                  )}
                  {tab === "Audit" && <AuditTrail records={audit} />}
                </div>
              </div>
            </Panel>

            <IncidentFeed incidents={incidents} selected={selectedIncident}
                          busy={running} onSelect={(i) => setSelectedIncident(i.id)}
                          onInvestigate={investigateIncident}
                          onPostmortem={openPostmortem} />
          </div>
        </div>
      )}

      {view === "remediation" && (
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <Panel title="Remediation"
                 actions={<span className="mono text-muted">
                   {displayActions.length} action(s)
                 </span>}>
            <RemediationPanel actions={displayActions} approver={APPROVER}
                              onChanged={refresh} />
          </Panel>
        </div>
      )}

      {view === "audit" && (
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <Panel title="Audit Trail"
                 actions={<span className="mono text-muted">{audit.length} events</span>}>
            <AuditTrail records={audit} />
          </Panel>
        </div>
      )}

      {report && (
        <ReportModal {...report} onClose={() => setReport(null)} />
      )}
    </main>
  );
}
