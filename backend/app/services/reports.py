"""Postmortem and runbook generation.

Both generators build a complete deterministic Markdown document first, then ask
the LLM to rewrite it if one is configured. The deterministic version is always a
valid, shippable artefact.
"""

from __future__ import annotations

import logging

from ..agents import prompts
from ..agents.llm import LLMUnavailable, get_llm
from ..models.domain import (
    Incident,
    Investigation,
    Severity,
    TimelineEvent,
    new_id,
    utcnow,
)

log = logging.getLogger(__name__)


class PostmortemGenerator:
    """Produces a blameless post-incident review in Markdown."""

    async def generate(self, investigation: Investigation,
                       incident: Incident | None = None) -> str:
        deterministic = self.render(investigation, incident)
        llm = get_llm()
        if not llm.available:
            return deterministic
        try:
            context = self._context(investigation, incident, deterministic)
            text = await llm.complete(prompts.POSTMORTEM_SYSTEM, context)
            return text.strip() or deterministic
        except (LLMUnavailable, Exception) as exc:  # noqa: BLE001
            log.info("postmortem fell back to template: %s", exc)
            return deterministic

    def _context(self, investigation: Investigation, incident: Incident | None,
                 draft: str) -> str:
        return f"""Rewrite and deepen the following draft post-incident review.
Keep every fact; improve the analysis, contributing factors and action items.

INCIDENT: {incident.title if incident else investigation.summary}
SEVERITY: {incident.severity.value if incident else 'high'}
SERVICE: {investigation.service or 'unknown'}

=== SIGNALS ===
{prompts.render_signals(investigation.signals)}

=== EVIDENCE ===
{prompts.render_evidence(investigation.evidence)}

=== TIMELINE ===
{prompts.render_timeline(investigation.timeline)}

=== RANKED HYPOTHESES ===
{prompts.render_hypotheses(investigation.hypotheses)}

=== ACTIONS TAKEN OR PROPOSED ===
{prompts.render_actions(investigation.actions)}

=== DRAFT ===
{draft}
"""

    # -- deterministic renderer ------------------------------------------
    def render(self, investigation: Investigation,
               incident: Incident | None = None) -> str:
        top = investigation.hypotheses[0] if investigation.hypotheses else None
        service = investigation.service or "unknown-service"
        title = incident.title if incident else (
            top.title if top else f"{service} degradation")
        timeline = investigation.timeline
        start = timeline[0].timestamp if timeline else investigation.created_at
        end = timeline[-1].timestamp if timeline else investigation.created_at
        duration = max(1, int((end - start).total_seconds() // 60))
        severity = incident.severity if incident else Severity.HIGH

        lines = [
            f"# Post-Incident Review: {title}",
            "",
            f"| Field | Value |",
            f"| --- | --- |",
            f"| Incident ID | `{incident.id if incident else new_id('inc')}` |",
            f"| Service | `{service}` |",
            f"| Severity | **{severity.value.upper()}** |",
            f"| Detected | {investigation.created_at:%Y-%m-%d %H:%M:%S} UTC |",
            f"| Duration | ~{duration} minutes |",
            f"| Status | {incident.status.value if incident else 'investigating'} |",
            f"| Report generated | {utcnow():%Y-%m-%d %H:%M:%S} UTC |",
            "",
            "## Summary",
            "",
            (top.title + ". " + top.reasoning) if top else investigation.summary
            or "No root cause was established.",
            "",
            "## Impact",
            "",
        ]

        impact = self._impact_section(investigation)
        lines += impact or ["- Impact could not be quantified from available telemetry."]

        lines += ["", "## Timeline", "", "| Time (UTC) | Event | Source |",
                  "| --- | --- | --- |"]
        lines += [f"| {e.timestamp:%H:%M:%S} | {self._escape(e.title)} | {e.source} |"
                  for e in timeline] or ["| — | No timeline events | — |"]

        lines += ["", "## Root Cause", ""]
        if top:
            lines += [f"**{top.title}** — confidence {top.confidence:.0%}", "",
                      top.reasoning]
            if top.contradicting_evidence:
                lines += ["", f"_Caveat: {top.contradicting_evidence}_"]
        else:
            lines.append("Root cause not established.")

        lines += ["", "### Alternative hypotheses considered", ""]
        alternatives = investigation.hypotheses[1:]
        lines += [f"- **{h.confidence:.0%}** — {h.title}: {h.reasoning[:280]}"
                  for h in alternatives] or ["- None; the evidence was unambiguous."]

        lines += ["", "## Contributing Factors", ""]
        lines += self._contributing_factors(investigation)

        lines += ["", "## Detection", "",
                  f"Detected automatically by SRE Copilot from "
                  f"{len(investigation.signals)} correlated signal(s) across "
                  f"{len({e.kind for e in investigation.evidence})} telemetry "
                  f"source(s). Time from first symptom to detection: "
                  f"~{duration} minutes.", "",
                  "**Supporting evidence**", ""]
        lines += [f"- `{e.id}` [{e.kind.value}] {e.title} — {e.summary}"
                  for e in investigation.evidence[:12]]

        lines += ["", "## Resolution", ""]
        if investigation.actions:
            lines += [f"- `{a.type.value}` on `{a.namespace}/{a.target}` "
                      f"(risk: {a.risk.value}) — {a.expected_outcome} "
                      f"Rollback: {a.rollback_strategy}"
                      for a in investigation.actions]
        else:
            lines.append("- No remediation action was required.")

        lines += ["", "## Lessons Learned", ""]
        lines += self._lessons(investigation)

        lines += ["", "## Action Items", "", "| Action | Type | Priority |",
                  "| --- | --- | --- |"]
        lines += [f"| {a} | {t} | {p} |" for a, t, p in self._action_items(investigation)]

        lines += ["", "---", "",
                  "_Generated by SRE Copilot. This review is blameless: it examines "
                  "systems and processes, not individuals._"]
        return "\n".join(lines)

    # -- section builders ---------------------------------------------------
    @staticmethod
    def _impact_section(investigation: Investigation) -> list[str]:
        out: list[str] = []
        for e in investigation.evidence:
            data = e.data or {}
            if data.get("series") == "http_request_error_rate":
                out.append(f"- `{data['service']}` error rate rose from "
                           f"{float(data['baseline']) * 100:.2f}% to "
                           f"{float(data['latest']) * 100:.2f}% "
                           f"(evidence `{e.id}`).")
            elif data.get("series") == "http_request_duration_p95_ms":
                out.append(f"- `{data['service']}` p95 latency rose from "
                           f"{float(data['baseline']):.0f}ms to "
                           f"{float(data['latest']):.0f}ms (evidence `{e.id}`).")
        impacted = [e for e in investigation.evidence if e.kind.value == "pod"]
        if impacted:
            out.append(f"- {len(impacted)} pod(s) became unavailable: "
                       + ", ".join(f"`{e.data.get('name')}`" for e in impacted[:6]) + ".")
        customer = [t for t in investigation.timeline if t.category == "impact"]
        if customer:
            out.append(f"- Customer-visible impact began at "
                       f"{customer[0].timestamp:%H:%M:%S} UTC — {customer[0].detail}")
        return out

    @staticmethod
    def _contributing_factors(investigation: Investigation) -> list[str]:
        factors: list[str] = []
        types = {s.type.value for s in investigation.signals}
        if "recent_deploy" in types:
            factors.append("- A rollout reached 100% of replicas before regression "
                           "signals were evaluated; there was no progressive delivery "
                           "gate on memory or error-rate SLOs.")
        if "oom_killed" in types or "memory_pressure" in types:
            factors.append("- Container memory limits left no headroom over the "
                           "steady-state working set, so a modest regression became "
                           "an immediate OOMKill.")
        if "crash_loop" in types:
            factors.append("- Readiness and liveness probes did not distinguish a "
                           "start-up failure from a transient blip, so backoff "
                           "escalated instead of halting the rollout.")
        if "replica_shortfall" in types:
            factors.append("- No PodDisruptionBudget or surge capacity protected "
                           "minimum serving replicas during the disruption.")
        if "image_pull_error" in types:
            factors.append("- The deployment manifest referenced an image tag that "
                           "was never verified to exist in the registry.")
        if "latency_spike" in types:
            factors.append("- Downstream calls lacked a circuit breaker or bounded "
                           "timeout, so a slow dependency saturated caller threads.")
        if not factors:
            factors.append("- No systemic contributing factors were identified.")
        return factors

    @staticmethod
    def _lessons(investigation: Investigation) -> list[str]:
        types = {s.type.value for s in investigation.signals}
        lessons = ["- Correlating the deploy timestamp with the first symptom "
                   "identified the change window immediately; this correlation "
                   "should be automatic on every alert."]
        if "oom_killed" in types:
            lessons.append("- Working-set trend, not just current usage, is the "
                           "leading indicator of an OOMKill. Alert on the slope.")
        if "recent_deploy" in types:
            lessons.append("- Rollouts need an automatic health gate that halts and "
                           "reverses on SLO burn rather than relying on human watch.")
        if "latency_spike" in types:
            lessons.append("- Latency attribution across the call chain shortened "
                           "diagnosis; distributed tracing coverage must stay complete.")
        lessons.append("- Every conclusion in this review is backed by cited "
                       "evidence ids, which made the investigation reproducible.")
        return lessons

    @staticmethod
    def _action_items(investigation: Investigation) -> list[tuple[str, str, str]]:
        types = {s.type.value for s in investigation.signals}
        items: list[tuple[str, str, str]] = []
        service = investigation.service or "the service"
        if "oom_killed" in types:
            items += [
                (f"Profile the {service} heap and fix the retention path identified "
                 "in the OOM stack trace", "Corrective", "P0"),
                (f"Raise the {service} memory limit to 2x steady-state working set "
                 "and add a container_memory_working_set alert at 80%", "Preventive", "P1"),
            ]
        if "recent_deploy" in types:
            items.append(("Add an automated rollout gate that aborts on SLO burn "
                          "within the first 10 minutes", "Preventive", "P1"))
        if "image_pull_error" in types:
            items.append(("Add a CI check that resolves every image tag against the "
                          "registry before the manifest is applied", "Preventive", "P0"))
        if "latency_spike" in types:
            items.append(("Add bounded timeouts and a circuit breaker on the "
                          "downstream dependency", "Preventive", "P1"))
        if "replica_shortfall" in types:
            items.append((f"Define a PodDisruptionBudget for {service} with "
                          "minAvailable set to quorum", "Preventive", "P2"))
        items.append(("Convert this investigation into a runbook and link it from "
                      "the alert annotation", "Process", "P2"))
        items.append(("Review detection latency and add an alert on the earliest "
                      "signal in the timeline", "Detective", "P2"))
        return items

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("|", "\\|")


class RunbookGenerator:
    """Converts a completed investigation into a reusable runbook."""

    COMMANDS = {
        "oom_killed": [
            ("kubectl -n {ns} get pods -l app={svc} -o wide",
             "shows restart counts climbing"),
            ("kubectl -n {ns} describe pod <pod> | grep -A5 'Last State'",
             "confirms `Reason: OOMKilled`, `Exit Code: 137`"),
            ("kubectl -n {ns} top pods -l app={svc}",
             "working set sitting at or near the limit"),
        ],
        "crash_loop": [
            ("kubectl -n {ns} logs <pod> --previous | tail -50",
             "the fatal error from the crashed instance"),
            ("kubectl -n {ns} get events --field-selector involvedObject.name=<pod>",
             "BackOff events with an increasing count"),
        ],
        "image_pull_error": [
            ("kubectl -n {ns} describe pod <pod> | grep -i 'failed to pull'",
             "the exact registry error and tag"),
            ("kubectl -n {ns} get deploy {svc} -o jsonpath='{{.spec.template.spec.containers[0].image}}'",
             "the tag that was actually rolled out"),
        ],
        "latency_spike": [
            ("kubectl -n {ns} top pods -l app={svc}",
             "flat CPU means the time is spent waiting, not computing"),
            ("promql: histogram_quantile(0.95, sum by (app, le) "
             "(rate(http_request_duration_seconds_bucket[2m])))",
             "which hop in the chain owns the latency"),
        ],
        "error_rate_spike": [
            ("promql: sum by (app) (rate(http_requests_total{{status=~\"5..\"}}[2m]))",
             "which service is originating the 5xx"),
            ("logql: {{app=\"{svc}\"}} |~ \"(?i)error\" | line_format \"{{{{.message}}}}\"",
             "the dominant error message"),
        ],
    }

    async def generate(self, investigation: Investigation) -> dict[str, str]:
        deterministic = self.render(investigation)
        title = (investigation.hypotheses[0].title if investigation.hypotheses
                 else f"Investigating {investigation.service or 'a degraded service'}")
        llm = get_llm()
        content = deterministic
        if llm.available:
            try:
                text = await llm.complete(
                    prompts.RUNBOOK_SYSTEM,
                    f"INVESTIGATION QUESTION: {investigation.question}\n\n"
                    f"=== SIGNALS ===\n{prompts.render_signals(investigation.signals)}\n\n"
                    f"=== EVIDENCE ===\n{prompts.render_evidence(investigation.evidence)}\n\n"
                    f"=== ACTIONS ===\n{prompts.render_actions(investigation.actions)}\n\n"
                    f"=== DRAFT ===\n{deterministic}")
                content = text.strip() or deterministic
            except (LLMUnavailable, Exception) as exc:  # noqa: BLE001
                log.info("runbook fell back to template: %s", exc)
        return {"title": title, "content": content,
                "service": investigation.service or "unknown",
                "trigger": ", ".join(sorted({s.type.value
                                             for s in investigation.signals}))}

    def render(self, investigation: Investigation) -> str:
        svc = investigation.service or "<service>"
        ns = investigation.namespace or "default"
        types = [s.type.value for s in investigation.signals]
        top = investigation.hypotheses[0] if investigation.hypotheses else None

        lines = [f"# Runbook: {top.title if top else f'{svc} degradation'}", "",
                 "## Applies When", ""]
        lines += [f"- Signal `{t}` is detected on `{svc}`" for t in dict.fromkeys(types)] \
            or ["- Manual investigation of this service."]
        lines += ["", "## Diagnosis Steps", ""]

        step = 1
        for signal_type in dict.fromkeys(types):
            for command, expect in self.COMMANDS.get(signal_type, []):
                lines.append(f"{step}. `{command.format(ns=ns, svc=svc)}`")
                lines.append(f"   - Confirms: {expect}")
                step += 1
        if step == 1:
            lines += [f"1. `kubectl -n {ns} get pods -l app={svc} -o wide`",
                      "   - Confirms: overall pod health and restart counts"]

        lines += ["", "## Remediation", "",
                  "_Ordered least to most destructive. Stop at the first that works._", ""]
        for i, action in enumerate(investigation.actions, start=1):
            lines += [f"{i}. **{action.type.value}** on `{action.namespace}/{action.target}` "
                      f"(risk: {action.risk.value})",
                      f"   - Expected: {action.expected_outcome}",
                      f"   - Rollback: `{action.rollback_strategy}`",
                      f"   - Blast radius: {action.blast_radius}"]
        if not investigation.actions:
            lines.append("1. Escalate to the service owner; no safe automated "
                         "remediation is defined.")

        lines += ["", "## Verification", "",
                  f"- `kubectl -n {ns} rollout status deployment/{svc}` returns "
                  "successfully",
                  f"- All `{svc}` pods report `Ready` with a stable restart count "
                  "for 5 minutes",
                  "- Error rate returns below the 5% SLO threshold and p95 latency "
                  "returns to baseline",
                  "", "## Escalation", "",
                  f"- If unresolved after 15 minutes, page the `{svc}` service owner.",
                  "- If the failure spans multiple services, declare a major incident "
                  "and open a war room.",
                  "", "---", f"_Generated by SRE Copilot from investigation "
                  f"`{investigation.id}` at {utcnow():%Y-%m-%d %H:%M} UTC._"]
        return "\n".join(lines)


def timeline_to_markdown(timeline: list[TimelineEvent]) -> str:
    rows = "\n".join(f"| {e.timestamp:%H:%M:%S} | {e.title} | {e.source} |"
                     for e in timeline)
    return f"| Time | Event | Source |\n| --- | --- | --- |\n{rows}"
