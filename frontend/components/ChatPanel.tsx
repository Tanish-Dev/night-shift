"use client";

import { useEffect, useRef } from "react";
import type { AgentStep, ExplanationLevel, Investigation } from "@/lib/types";
import { Empty, Markdown, Panel, timeOf } from "./ui";

export interface Turn {
  role: "user" | "assistant";
  content: string;
  investigation?: Investigation;
  pending?: boolean;
}

const NODE_LABEL: Record<string, string> = {
  triage: "Triaging request",
  collect: "Collecting telemetry",
  correlate: "Correlating evidence",
  hypothesise: "Ranking hypotheses",
  recommend: "Planning remediation",
  respond: "Composing answer",
};

const PIPELINE = ["triage", "collect", "correlate", "hypothesise",
                  "recommend", "respond"];

/** Live view of the agent's reasoning pipeline. */
function AgentTrace({ steps, running }: { steps: AgentStep[]; running: boolean }) {
  const done = new Set(steps.map((s) => s.node));
  const current = PIPELINE.find((n) => !done.has(n));

  return (
    <div className="rounded-lg border border-line bg-raised/60 p-2.5">
      {PIPELINE.map((node) => {
        const step = steps.find((s) => s.node === node);
        const isCurrent = running && node === current;
        return (
          <div key={node} className="flex items-start gap-2 py-[3px]">
            <span className={`mt-[5px] h-1.5 w-1.5 shrink-0 rounded-full
              ${step ? "bg-ok" : isCurrent ? "bg-accent animate-pulse2" : "bg-[#2a303c]"}`} />
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline gap-2">
                <span className={`text-[11px] font-medium
                  ${step ? "text-[#dfe3ec]" : isCurrent ? "text-accent" : "text-muted"}`}>
                  {NODE_LABEL[node] ?? node}
                </span>
                {step && (
                  <span className="mono ml-auto tabular-nums text-muted">
                    {step.duration_ms}ms{step.llm ? " · llm" : ""}
                  </span>
                )}
              </div>
              {step?.detail && (
                <div className="mono truncate text-muted">{step.detail}</div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

const SUGGESTIONS = [
  "Why is checkout failing?",
  "What is unhealthy right now?",
  "What changed in the last hour?",
  "Why did latency spike?",
];

export function ChatPanel({
  turns, running, level, onLevelChange, onAsk, liveSteps,
}: {
  turns: Turn[];
  running: boolean;
  level: ExplanationLevel;
  onLevelChange: (level: ExplanationLevel) => void;
  onAsk: (question: string) => void;
  liveSteps: AgentStep[];
}) {
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight, behavior: "smooth",
    });
  }, [turns, liveSteps]);

  const submit = () => {
    const value = inputRef.current?.value.trim();
    if (!value || running) return;
    onAsk(value);
    if (inputRef.current) inputRef.current.value = "";
  };

  return (
    <Panel
      title="AI Investigation"
      className="min-h-0"
      actions={
        <div className="flex items-center gap-1">
          {(["simple", "intermediate", "technical"] as ExplanationLevel[]).map((l) => (
            <button key={l} onClick={() => onLevelChange(l)}
              className={`rounded-md px-2 py-1 text-[10px] font-medium uppercase
                          tracking-wide transition
                          ${level === l
                            ? "bg-accent/15 text-accent"
                            : "text-muted hover:text-[#dfe3ec]"}`}>
              {l.slice(0, 4)}
            </button>
          ))}
        </div>
      }
    >
      <div className="flex h-full flex-col">
        <div ref={scrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
          {turns.length === 0 && !running && (
            <div className="flex h-full flex-col items-center justify-center gap-4 px-6">
              <div className="text-center">
                <div className="text-sm font-medium text-[#e6e9f0]">
                  Ask anything about the cluster
                </div>
                <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted">
                  Every answer is grounded in collected evidence, ranked by
                  confidence, and any suggested fix requires your approval.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-1.5">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => onAsk(s)}
                          className="btn !py-1 !text-[11px]">{s}</button>
                ))}
              </div>
            </div>
          )}

          {turns.map((turn, i) =>
            turn.role === "user" ? (
              <div key={i} className="flex justify-end animate-fade-up">
                <div className="max-w-[85%] rounded-xl rounded-br-sm bg-accent/15
                                px-3 py-2 text-xs leading-relaxed text-[#dfe6ff]">
                  {turn.content}
                </div>
              </div>
            ) : (
              <div key={i} className="animate-fade-up space-y-2">
                {turn.investigation && (
                  <AgentTrace steps={turn.investigation.steps} running={false} />
                )}
                <div className="rounded-xl rounded-bl-sm border border-line
                                bg-raised/50 px-3 py-2.5">
                  <Markdown text={turn.content} />
                  {turn.investigation && (
                    <div className="mono mt-2 flex flex-wrap items-center gap-2
                                    border-t border-line pt-2 text-muted">
                      <span>{timeOf(turn.investigation.created_at)}</span>
                      <span>·</span>
                      <span>{turn.investigation.duration_ms}ms</span>
                      <span>·</span>
                      <span>{turn.investigation.evidence.length} evidence</span>
                      <span>·</span>
                      <span className={turn.investigation.llm_used
                        ? "text-accent" : "text-muted"}>
                        {turn.investigation.llm_used ? "llm + rules" : "rule engine"}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            ),
          )}

          {running && (
            <div className="animate-fade-up">
              <AgentTrace steps={liveSteps} running />
            </div>
          )}
        </div>

        <div className="shrink-0 border-t border-line p-2.5">
          <div className="flex gap-2">
            <textarea
              ref={inputRef} rows={2} disabled={running}
              placeholder="Why is checkout failing?"
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
              }}
              className="min-h-0 flex-1 resize-none rounded-lg border border-line
                         bg-base px-3 py-2 text-xs leading-relaxed text-[#e6e9f0]
                         outline-none transition placeholder:text-muted/70
                         focus:border-accent/50 disabled:opacity-50"
            />
            <button onClick={submit} disabled={running}
                    className="btn btn-primary self-stretch !px-4">
              {running ? "…" : "Ask"}
            </button>
          </div>
          <p className="mono mt-1.5 text-muted">
            Enter to send · Shift+Enter for a new line
          </p>
        </div>
      </div>
    </Panel>
  );
}
