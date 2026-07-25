"use client";

import type { ReactElement, ReactNode } from "react";
import type { Severity } from "@/lib/types";

/** Shared presentational primitives. Keeps colour semantics in one place. */

export const SEVERITY_STYLE: Record<string, string> = {
  critical: "border-crit/40 bg-crit/10 text-crit",
  high: "border-warn/40 bg-warn/10 text-warn",
  medium: "border-accent/40 bg-accent/10 text-accent",
  low: "border-line bg-raised text-muted",
  info: "border-line bg-raised text-muted",
};

export const HEALTH_STYLE: Record<string, string> = {
  down: "border-crit/40 bg-crit/10 text-crit",
  degraded: "border-warn/40 bg-warn/10 text-warn",
  healthy: "border-ok/30 bg-ok/10 text-ok",
};

export const RISK_STYLE: Record<string, string> = {
  high: "border-crit/40 bg-crit/10 text-crit",
  medium: "border-warn/40 bg-warn/10 text-warn",
  low: "border-ok/30 bg-ok/10 text-ok",
};

export const STATUS_STYLE: Record<string, string> = {
  proposed: "border-accent/40 bg-accent/10 text-accent",
  approved: "border-ok/30 bg-ok/10 text-ok",
  succeeded: "border-ok/30 bg-ok/10 text-ok",
  executing: "border-warn/40 bg-warn/10 text-warn",
  rejected: "border-line bg-raised text-muted",
  failed: "border-crit/40 bg-crit/10 text-crit",
  open: "border-crit/40 bg-crit/10 text-crit",
  investigating: "border-warn/40 bg-warn/10 text-warn",
  mitigated: "border-accent/40 bg-accent/10 text-accent",
  resolved: "border-ok/30 bg-ok/10 text-ok",
};

export function Chip({ tone, children }: { tone: string; children: ReactNode }) {
  return <span className={`chip ${tone}`}>{children}</span>;
}

export function SeverityChip({ severity }: { severity: Severity | string }) {
  return <Chip tone={SEVERITY_STYLE[severity] ?? SEVERITY_STYLE.info}>{severity}</Chip>;
}

export function Panel({
  title, actions, children, className = "", bodyClass = "",
}: {
  title: string; actions?: ReactNode; children: ReactNode;
  className?: string; bodyClass?: string;
}) {
  return (
    <section className={`panel flex flex-col overflow-hidden ${className}`}>
      <header className="panel-header shrink-0">
        <h2 className="panel-title">{title}</h2>
        {actions}
      </header>
      <div className={`min-h-0 flex-1 overflow-y-auto ${bodyClass}`}>{children}</div>
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-full min-h-[80px] items-center justify-center px-4
                    py-6 text-center text-xs text-muted">
      {children}
    </div>
  );
}

export function Bar({ value, tone = "bg-accent" }: { value: number; tone?: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#eef0f4]">
      <div
        className={`h-full rounded-full transition-all duration-500 ${tone}`}
        style={{ width: `${Math.max(2, Math.min(100, value))}%` }}
      />
    </div>
  );
}

/** Confidence meter used by the hypothesis engine panel. */
export function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const tone = pct >= 70 ? "bg-crit" : pct >= 45 ? "bg-warn" : "bg-accent";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-[#eef0f4]">
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="mono tabular-nums text-[#262a34]">{pct}%</span>
    </div>
  );
}

export function Dot({ tone }: { tone: string }) {
  return <span className={`inline-block h-1.5 w-1.5 rounded-full ${tone}`} />;
}

export function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString([], {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });
}

export function relative(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

/** Minimal Markdown renderer — enough for our generated reports and answers.
 *
 * Safety: `inline` HTML-escapes `&`, `<` and `>` *before* inserting any markup,
 * so model- or log-derived text can never introduce tags. Only the spans this
 * function itself generates survive into the output.
 */
export function Markdown({ text }: { text: string }) {
  const inline = (s: string) =>
    s
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/`([^`]+)`/g,
        '<code class="rounded bg-[#eef0f4] px-1 py-0.5 font-mono text-[11px] ' +
        'text-[#1d4ed8]">$1</code>')
      .replace(/\*\*([^*]+)\*\*/g,
        '<strong class="font-semibold text-[#0d0e12]">$1</strong>')
      .replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, '<em class="italic">$1</em>')
      .replace(/\[(ev_[a-z0-9]+)\]/g,
        '<span class="rounded bg-accent/10 px-1 font-mono text-[10px] ' +
        'text-accent">$1</span>');

  const blocks: ReactElement[] = [];
  const lines = text.split("\n");
  let table: string[] = [];

  const flushTable = (key: number) => {
    if (table.length < 2) { table = []; return; }
    const rows = table
      .filter((r) => !/^\s*\|[\s:|-]+\|\s*$/.test(r))
      .map((r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
    const [head, ...body] = rows;
    blocks.push(
      <div key={`t${key}`} className="my-3 overflow-x-auto">
        <table className="w-full border-collapse text-xs">
          <thead>
            <tr>{head.map((c, i) => (
              <th key={i} className="border-b border-line px-2 py-1.5 text-left
                                     text-[10px] uppercase tracking-wide text-muted"
                  dangerouslySetInnerHTML={{ __html: inline(c) }} />
            ))}</tr>
          </thead>
          <tbody>{body.map((r, i) => (
            <tr key={i} className="border-b border-line/50">
              {r.map((c, j) => (
                <td key={j} className="px-2 py-1.5 align-top text-[#454b58]"
                    dangerouslySetInnerHTML={{ __html: inline(c) }} />
              ))}
            </tr>
          ))}</tbody>
        </table>
      </div>,
    );
    table = [];
  };

  lines.forEach((line, i) => {
    if (line.trim().startsWith("|")) { table.push(line); return; }
    flushTable(i);

    if (/^#{1,6}\s/.test(line)) {
      const level = line.match(/^#+/)![0].length;
      const size = level <= 1 ? "text-base" : level === 2 ? "text-sm" : "text-xs";
      blocks.push(
        <h3 key={i}
            className={`${size} mt-4 mb-1.5 font-semibold text-[#0d0e12]`}
            dangerouslySetInnerHTML={{ __html: inline(line.replace(/^#+\s*/, "")) }} />);
    } else if (/^[-*]\s/.test(line.trim())) {
      blocks.push(
        <div key={i} className="flex gap-2 py-0.5 text-xs leading-relaxed">
          <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-muted" />
          <span className="text-[#454b58]"
                dangerouslySetInnerHTML={{ __html: inline(line.replace(/^\s*[-*]\s/, "")) }} />
        </div>);
    } else if (/^\d+\.\s/.test(line.trim())) {
      blocks.push(
        <div key={i} className="flex gap-2 py-0.5 text-xs leading-relaxed">
          <span className="mono shrink-0 text-muted">{line.match(/^\s*(\d+)\./)![1]}.</span>
          <span className="text-[#454b58]"
                dangerouslySetInnerHTML={{ __html: inline(line.replace(/^\s*\d+\.\s/, "")) }} />
        </div>);
    } else if (line.trim() === "---") {
      blocks.push(<hr key={i} className="my-3 border-line" />);
    } else if (line.trim()) {
      blocks.push(
        <p key={i} className="py-1 text-xs leading-relaxed text-[#454b58]"
           dangerouslySetInnerHTML={{ __html: inline(line) }} />);
    }
  });
  flushTable(lines.length);

  return <div>{blocks}</div>;
}
