"""Agent graph nodes.

Each node is a pure-ish async step: it reads the state, does one job, and returns
a partial state update. Every node is defensive — an LLM failure downgrades that
step to its deterministic equivalent rather than failing the run.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from ..collectors.registry import TelemetryGateway
from ..collectors.topology import TOPOLOGY, upstream_chain
from ..core.config import settings
from ..models.domain import (
    ActionType,
    ExplanationLevel,
    Hypothesis,
    Intent,
    Severity,
)
from ..services.dependencies import DependencyGraphService
from ..services.evidence import EvidenceBuilder
from ..services.hypotheses import HypothesisEngine
from ..services.remediation import RemediationPlanner
from ..services.signals import SignalDetector
from ..services.timeline import TimelineBuilder
from . import prompts
from .llm import LLMUnavailable, get_llm
from .state import AgentState

log = logging.getLogger(__name__)


def _step(state: AgentState, name: str, detail: str, started: float,
          **extra) -> dict:
    entry = {"node": name, "detail": detail,
             "duration_ms": int((time.perf_counter() - started) * 1000), **extra}
    return {"steps": [*state.get("steps", []), entry]}


class InvestigationNodes:
    """Bundles the node implementations with their collaborators."""

    def __init__(self, gateway: TelemetryGateway) -> None:
        self.gateway = gateway
        self.detector = SignalDetector()
        self.timeline_builder = TimelineBuilder()
        self.hypothesis_engine = HypothesisEngine()
        self.planner = RemediationPlanner()
        self.graph_service = DependencyGraphService()
        self.llm = get_llm()

    # -- 1. triage --------------------------------------------------------
    async def triage(self, state: AgentState) -> dict:
        started = time.perf_counter()
        question = state["question"]
        result = self._heuristic_triage(question)
        used_llm = False

        if self.llm.available:
            try:
                parsed = await self.llm.complete_json(
                    prompts.TRIAGE_SYSTEM, f"Request: {question}")
                result = self._merge_triage(result, parsed)
                used_llm = True
            except (LLMUnavailable, Exception) as exc:  # noqa: BLE001
                log.info("triage fell back to heuristics: %s", exc)

        return {**result, "llm_used": state.get("llm_used", False) or used_llm,
                **_step(state, "triage",
                        f"intent={result['intent'].value} "
                        f"service={result['service'] or 'cluster-wide'}",
                        started, llm=used_llm)}

    def _heuristic_triage(self, question: str) -> dict:
        q = question.lower()
        intent = Intent.INVESTIGATE
        if any(k in q for k in ("postmortem", "post-mortem", "incident report", "write up")):
            intent = Intent.POSTMORTEM
        elif any(k in q for k in ("what happens if", "impact of", "safe to", "if i restart",
                                  "if i scale", "before i")):
            intent = Intent.IMPACT
        elif any(k in q for k in ("restart", "roll back", "rollback", "scale to",
                                  "fix it", "remediate")):
            intent = Intent.ACTION
        elif any(k in q for k in ("failing", "failure", "failed", "root cause",
                                  "why is", "why did", "errors", "incident")):
            # Questions such as "what is the root cause?" are investigations,
            # not requests to explain a term.
            intent = Intent.INVESTIGATE
        elif any(k in q for k in ("status", "healthy", "unhealthy", "what's broken",
                                  "whats broken", "overview", "how is the cluster",
                                  "anything wrong", "all good", "broken", "wrong with")):
            # Checked before EXPLAIN: "what is unhealthy?" is a status question,
            # not a request to explain a term.
            intent = Intent.STATUS
        elif any(k in q for k in ("explain", "what does", "what is", "meaning of",
                                  "what do you mean")):
            intent = Intent.EXPLAIN

        service = next((name for name in TOPOLOGY if name in q), None)
        window = 60
        for phrase, minutes in (("last 5", 5), ("last 10", 10), ("last 15", 15),
                                ("last 30", 30), ("last hour", 60), ("last 2 hours", 120),
                                ("last two hours", 120)):
            if phrase in q:
                window = minutes
                break

        needs = ["cluster", "metrics", "logs", "traces"]
        if intent == Intent.STATUS:
            needs = ["cluster", "metrics"]
        elif intent == Intent.EXPLAIN:
            needs = ["cluster"]

        return {"intent": intent, "service": service,
                "namespace": TOPOLOGY[service].namespace if service else "shop",
                "window_minutes": window, "needs": needs,
                "restated_question": question}

    @staticmethod
    def _merge_triage(base: dict, parsed: dict) -> dict:
        out = dict(base)
        try:
            if parsed.get("intent"):
                parsed_intent = Intent(parsed["intent"])
                # Do not let an LLM reinterpret an incident/root-cause question
                # as a dictionary-style explanation and skip live telemetry.
                if not (base.get("intent") == Intent.INVESTIGATE
                        and parsed_intent == Intent.EXPLAIN):
                    out["intent"] = parsed_intent
        except ValueError:
            pass
        service = parsed.get("service")
        if service and service in TOPOLOGY:
            out["service"] = service
            out["namespace"] = TOPOLOGY[service].namespace
        if isinstance(parsed.get("window_minutes"), int):
            out["window_minutes"] = max(5, min(180, parsed["window_minutes"]))
        needs = parsed.get("needs")
        if isinstance(needs, list) and needs:
            out["needs"] = [n for n in needs
                            if n in ("cluster", "metrics", "logs", "traces")] or out["needs"]
        if parsed.get("restated_question"):
            out["restated_question"] = parsed["restated_question"]
        return out

    # -- 2. collect ---------------------------------------------------------
    async def collect(self, state: AgentState) -> dict:
        started = time.perf_counter()
        service = state.get("service")
        window = timedelta(minutes=state.get("window_minutes", 60))
        needs = set(state.get("needs", []))

        async def maybe(flag: str, factory, default):
            """Only issues the query when the plan asked for that source."""
            if flag not in needs:
                return default
            return await factory()

        snapshot, metrics, logs, traces = await asyncio.gather(
            maybe("cluster", self.gateway.get_snapshot, None),
            maybe("metrics",
                  lambda: self.gateway.get_metrics(service=None, window=window), []),
            maybe("logs",
                  lambda: self.gateway.get_logs(service=service, limit=120,
                                                window=window), []),
            maybe("traces",
                  lambda: self.gateway.get_traces(service=service, limit=12), []),
        )
        if snapshot is None:
            snapshot = await self.gateway.get_snapshot()

        detail = (f"{len(snapshot.pods)} pods, {len(metrics)} series, "
                  f"{len(logs)} log lines, {len(traces)} traces "
                  f"[{', '.join(f'{k}={v}' for k, v in self.gateway.sources().items())}]")
        return {"snapshot": snapshot, "metrics": metrics, "logs": logs,
                "traces": traces, **_step(state, "collect", detail, started)}

    # -- 3. correlate --------------------------------------------------------
    async def correlate(self, state: AgentState) -> dict:
        started = time.perf_counter()
        snapshot = state["snapshot"]
        service = state.get("service")

        scope = ({service, *upstream_chain(service)} if service else None)
        builder = EvidenceBuilder(
            service=service, services=scope,
            max_items=settings.max_evidence_items)
        builder.from_cluster(snapshot)
        builder.from_metrics(state.get("metrics", []))
        builder.from_logs(state.get("logs", []))
        builder.from_traces(state.get("traces", []))
        evidence = builder.items

        signals = self.detector.detect(snapshot, state.get("metrics", []), evidence)
        if service:
            signals = [s for s in signals
                       if s.service == "cluster" or s.service in (scope or {service})]

        timeline = self.timeline_builder.build(
            snapshot, state.get("metrics", []), state.get("logs", []), evidence,
            service=service)
        graph = self.graph_service.build(snapshot, state.get("metrics", []), signals)

        # If no explicit service was requested, adopt the failing chain's root.
        inferred = service
        if not inferred and graph.failing_chain:
            inferred = graph.failing_chain[0]
        elif not inferred and signals:
            inferred = next((s.service for s in signals if s.service != "cluster"), None)

        return {"evidence": evidence, "signals": signals, "timeline": timeline,
                "dependency_graph": graph, "service": inferred,
                **_step(state, "correlate",
                        f"{len(evidence)} evidence items, {len(signals)} signals, "
                        f"{len(timeline)} timeline events", started)}

    # -- 4. hypothesise --------------------------------------------------------
    async def hypothesise(self, state: AgentState) -> dict:
        started = time.perf_counter()
        signals = state.get("signals", [])
        service = state.get("service")
        baseline = self.hypothesis_engine.rank(signals, service=service)
        hypotheses, used_llm = baseline, False

        if self.llm.available and signals:
            try:
                context = prompts.build_investigation_context(
                    state["question"], state["snapshot"], signals,
                    state.get("evidence", []), state.get("timeline", []),
                    baseline, service)
                parsed = await self.llm.complete_json(prompts.HYPOTHESIS_SYSTEM, context)
                refined = self._parse_hypotheses(parsed, state)
                if refined:
                    hypotheses, used_llm = refined, True
            except (LLMUnavailable, Exception) as exc:  # noqa: BLE001
                log.info("hypothesis step fell back to rule engine: %s", exc)

        confidence = hypotheses[0].confidence if hypotheses else 0.0
        return {"hypotheses": hypotheses, "confidence": confidence,
                "llm_used": state.get("llm_used", False) or used_llm,
                **_step(state, "hypothesise",
                        f"{len(hypotheses)} ranked hypotheses, top confidence "
                        f"{confidence:.0%}", started, llm=used_llm)}

    def _parse_hypotheses(self, parsed, state: AgentState) -> list[Hypothesis]:
        raw = parsed.get("hypotheses") if isinstance(parsed, dict) else parsed
        if not isinstance(raw, list):
            return []
        valid_ids = {e.id for e in state.get("evidence", [])}
        out: list[Hypothesis] = []
        for item in raw[:4]:
            if not isinstance(item, dict) or not item.get("title"):
                continue
            try:
                confidence = float(item.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5
            actions: list[ActionType] = []
            for a in item.get("recommended_action_types", []) or []:
                try:
                    actions.append(ActionType(a))
                except ValueError:
                    continue
            out.append(Hypothesis(
                title=str(item["title"])[:200],
                confidence=round(max(0.05, min(0.95, confidence)), 2),
                category=str(item.get("category", "unknown")),
                reasoning=str(item.get("reasoning", ""))[:1500],
                # Drop hallucinated citations.
                supporting_evidence_ids=[i for i in item.get(
                    "supporting_evidence_ids", []) or [] if i in valid_ids],
                contradicting_evidence=str(item.get("contradicting_evidence", ""))[:500],
                recommended_action_types=actions))
        out.sort(key=lambda h: h.confidence, reverse=True)
        return out

    # -- 5. recommend ------------------------------------------------------------
    async def recommend(self, state: AgentState) -> dict:
        started = time.perf_counter()
        actions = self.planner.plan(
            state.get("hypotheses", []), state.get("signals", []),
            state["snapshot"])
        return {"actions": actions,
                **_step(state, "recommend",
                        f"{len(actions)} action(s) proposed, all gated on approval",
                        started)}

    # -- 6. respond ---------------------------------------------------------------
    async def respond(self, state: AgentState) -> dict:
        started = time.perf_counter()
        level = state.get("explanation_level", ExplanationLevel.TECHNICAL)
        answer, used_llm = self._deterministic_answer(state), False

        if self.llm.available:
            try:
                context = prompts.build_investigation_context(
                    state["question"], state["snapshot"], state.get("signals", []),
                    state.get("evidence", []), state.get("timeline", []),
                    state.get("hypotheses", []), state.get("service"))
                context += (f"\n=== PROPOSED ACTIONS ===\n"
                            f"{prompts.render_actions(state.get('actions', []))}\n"
                            f"\nSTYLE: {prompts.EXPLANATION_STYLE[level]}")
                system = (prompts.EXPLAIN_SYSTEM
                          if state.get("intent") == Intent.EXPLAIN
                          else prompts.ANSWER_SYSTEM)
                text = await self.llm.complete(system, context)
                if text and text.strip():
                    answer, used_llm = text.strip(), True
            except (LLMUnavailable, Exception) as exc:  # noqa: BLE001
                log.info("answer step fell back to template: %s", exc)

        top = state.get("hypotheses", [])
        summary = (f"{top[0].title} ({top[0].confidence:.0%} confidence)"
                   if top else "No anomalies detected in the requested window.")
        return {"answer": answer, "summary": summary,
                "llm_used": state.get("llm_used", False) or used_llm,
                **_step(state, "respond",
                        f"answer composed at {level.value} level", started, llm=used_llm)}

    def _deterministic_answer(self, state: AgentState) -> str:
        """Template answer used when no LLM is configured."""
        hypotheses = state.get("hypotheses", [])
        evidence = state.get("evidence", [])
        timeline = state.get("timeline", [])
        actions = state.get("actions", [])
        service = state.get("service") or "the cluster"

        snapshot = state.get("snapshot")
        if not hypotheses:
            if snapshot is None:
                # Explain-only path: no telemetry was collected by design.
                return ("I need telemetry to answer that. Ask me about a specific "
                        "service or say 'what is unhealthy?' and I will collect "
                        "cluster state, metrics, logs and traces first.")
            unhealthy = snapshot.unhealthy_pods()
            if not unhealthy:
                return ("**Bottom line** — Everything is healthy. "
                        f"{len(snapshot.pods)} pods across "
                        f"{len(snapshot.deployments)} deployments are Ready, no "
                        "Warning events in the window, and error rates are at "
                        "baseline.")
            return ("**Bottom line** — No high-confidence root cause yet, but "
                    f"{len(unhealthy)} pod(s) are not Ready: "
                    + ", ".join(p.name for p in unhealthy[:5]))

        top = hypotheses[0]
        parts = [f"**Bottom line** — {top.title} (confidence {top.confidence:.0%}). "
                 f"{top.reasoning.split('.')[0]}."]

        critical = [e for e in evidence
                    if e.severity in (Severity.CRITICAL, Severity.HIGH)][:6]
        if critical:
            parts.append("\n**What I found**")
            parts += [f"- {e.title} [{e.id}] — {e.summary}" for e in critical]

        if timeline:
            parts.append("\n**Timeline**")
            parts += [f"- {e.timestamp:%H:%M:%S} — {e.title}" for e in timeline[:10]]

        if len(hypotheses) > 1:
            parts.append("\n**Other hypotheses**")
            parts += [f"- {h.confidence:.0%} — {h.title}" for h in hypotheses[1:]]

        if actions:
            a = actions[0]
            parts.append(
                f"\n**Recommended next step** — `{a.type.value}` on "
                f"{a.namespace}/{a.target} (risk: {a.risk.value}). "
                f"{a.expected_outcome} Rollback: {a.rollback_strategy} "
                f"Requires explicit approval before execution.")
        parts.append(f"\n_Investigated {service}; "
                     f"{len(evidence)} evidence items collected._")
        return "\n".join(parts)
