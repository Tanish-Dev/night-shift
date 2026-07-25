"""Heuristic hypothesis engine.

Maps detected signal combinations onto ranked root-cause hypotheses. This runs
unconditionally: when an LLM is configured its output is merged on top, but the
system never depends on the model being available or well-behaved.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models.domain import ActionType, Hypothesis, Signal, SignalType


@dataclass(frozen=True)
class Rule:
    """A root-cause pattern expressed over detected signals."""

    key: str
    title: str
    category: str
    required: tuple[SignalType, ...]
    boosters: tuple[SignalType, ...] = ()
    base_confidence: float = 0.5
    reasoning: str = ""
    actions: tuple[ActionType, ...] = ()
    contradicted_by: tuple[SignalType, ...] = field(default_factory=tuple)


RULES: tuple[Rule, ...] = (
    Rule(
        key="service-unavailable",
        title="{service} is unavailable because its container stopped or failed health checks",
        category="runtime-error",
        required=(SignalType.DEPENDENCY_FAILURE,),
        boosters=(SignalType.REPLICA_SHORTFALL, SignalType.ERROR_RATE_SPIKE,
                  SignalType.LATENCY_SPIKE),
        base_confidence=0.78,
        reasoning=("The service has no healthy runtime instance, so callers cannot "
                   "complete requests that depend on it. This is direct workload "
                   "state, not an inference from downstream symptoms."),
        actions=(ActionType.RESTART_DEPLOYMENT,),
    ),
    Rule(
        key="memory-leak-regression",
        title="Memory leak introduced by the most recent {service} rollout",
        category="bad-deploy",
        required=(SignalType.OOM_KILLED, SignalType.RECENT_DEPLOY),
        boosters=(SignalType.CRASH_LOOP, SignalType.MEMORY_PRESSURE,
                  SignalType.ERROR_RATE_SPIKE, SignalType.RESTART_STORM),
        base_confidence=0.62,
        reasoning=("Containers are being OOMKilled and the working set climbs "
                   "monotonically after each restart, which is the signature of a "
                   "leak rather than a traffic spike. The rollout immediately "
                   "precedes the first kill, so the new revision is the change "
                   "that introduced it."),
        actions=(ActionType.ROLLBACK_DEPLOYMENT, ActionType.INCREASE_MEMORY),
    ),
    Rule(
        key="undersized-memory-limit",
        title="{service} memory limit is undersized for current traffic",
        category="capacity",
        required=(SignalType.OOM_KILLED,),
        boosters=(SignalType.MEMORY_PRESSURE, SignalType.NODE_PRESSURE),
        base_confidence=0.4,
        reasoning=("The container reaches its limit under normal operation. If no "
                   "code change correlates with onset, the limit itself is the "
                   "binding constraint."),
        actions=(ActionType.INCREASE_MEMORY, ActionType.SCALE_DEPLOYMENT),
        contradicted_by=(SignalType.RECENT_DEPLOY,),
    ),
    Rule(
        key="bad-image-tag",
        title="{service} was rolled out with an image tag that cannot be pulled",
        category="bad-deploy",
        required=(SignalType.IMAGE_PULL_ERROR,),
        boosters=(SignalType.RECENT_DEPLOY, SignalType.REPLICA_SHORTFALL),
        base_confidence=0.7,
        reasoning=("Pods are stuck before start-up with a registry pull failure, so "
                   "no application code is running. This is a supply-chain/manifest "
                   "problem, not a runtime fault."),
        actions=(ActionType.ROLLBACK_DEPLOYMENT,),
    ),
    Rule(
        key="crash-loop-startup",
        title="{service} fails during start-up and is stuck in CrashLoopBackOff",
        category="runtime-error",
        required=(SignalType.CRASH_LOOP,),
        boosters=(SignalType.RESTART_STORM, SignalType.REPLICA_SHORTFALL,
                  SignalType.PROBE_FAILURE),
        base_confidence=0.45,
        reasoning=("The kubelet keeps restarting the container with growing backoff. "
                   "Combined with fatal start-up logs this points at a configuration "
                   "or dependency failure at boot."),
        actions=(ActionType.ROLLBACK_DEPLOYMENT, ActionType.RESTART_DEPLOYMENT),
    ),
    Rule(
        key="downstream-dependency-saturation",
        title="{service} is the latency bottleneck in the request path",
        category="dependency",
        required=(SignalType.LATENCY_SPIKE,),
        boosters=(SignalType.ERROR_RATE_SPIKE, SignalType.CPU_SATURATION,
                  SignalType.DEPENDENCY_FAILURE),
        base_confidence=0.42,
        reasoning=("Latency rises across the whole call chain while callers' own "
                   "resource usage stays flat, so the time is spent waiting on "
                   "this hop rather than in the callers' local work. Saturation "
                   "here back-pressures every upstream service."),
        actions=(ActionType.SCALE_DEPLOYMENT, ActionType.RESTART_DEPLOYMENT),
    ),
    Rule(
        key="capacity-shortfall",
        title="{service} has insufficient healthy replicas for offered load",
        category="capacity",
        required=(SignalType.REPLICA_SHORTFALL,),
        boosters=(SignalType.ERROR_RATE_SPIKE, SignalType.CPU_SATURATION,
                  SignalType.LATENCY_SPIKE),
        base_confidence=0.38,
        reasoning=("Ready replicas are below the desired count, so surviving pods "
                   "absorb the full request volume and shed load."),
        actions=(ActionType.SCALE_DEPLOYMENT,),
    ),
    Rule(
        key="node-pressure",
        title="Node-level resource pressure is evicting or throttling {service}",
        category="infrastructure",
        required=(SignalType.NODE_PRESSURE,),
        boosters=(SignalType.MEMORY_PRESSURE, SignalType.RESTART_STORM),
        base_confidence=0.35,
        reasoning=("A node reports a pressure condition; the kubelet will begin "
                   "evicting pods before application-level limits are reached."),
        actions=(ActionType.DRAIN_NODE, ActionType.SCALE_DEPLOYMENT),
    ),
)


class HypothesisEngine:
    """Scores rules against the detected signals and ranks the results."""

    BOOSTER_WEIGHT = 0.09
    CONTRADICTION_PENALTY = 0.25
    MAX_CONFIDENCE = 0.94

    def rank(self, signals: list[Signal], service: str | None = None,
             limit: int = 4) -> list[Hypothesis]:
        present = {s.type for s in signals}
        by_type: dict[SignalType, list[Signal]] = {}
        for s in signals:
            by_type.setdefault(s.type, []).append(s)

        results: list[Hypothesis] = []
        for rule in RULES:
            if not set(rule.required).issubset(present):
                continue
            matched = [s for t in rule.required + rule.boosters
                       for s in by_type.get(t, [])]
            detected_subject = self._subject(rule, by_type)
            subject = (detected_subject if detected_subject != "the affected service"
                       else service or detected_subject)
            confidence = rule.base_confidence
            hits = [b for b in rule.boosters if b in present]
            confidence += self.BOOSTER_WEIGHT * len(hits)
            confidence += 0.05 * max(0.0, max((s.weight for s in matched), default=0) - 0.8)
            contradictions = [c for c in rule.contradicted_by if c in present]
            confidence -= self.CONTRADICTION_PENALTY * len(contradictions)
            confidence = round(max(0.05, min(self.MAX_CONFIDENCE, confidence)), 2)

            results.append(Hypothesis(
                title=rule.title.format(service=subject),
                confidence=confidence, category=rule.category,
                reasoning=self._reasoning(rule, matched, hits),
                supporting_evidence_ids=list({eid for s in matched
                                              for eid in s.evidence_ids}),
                contradicting_evidence=(
                    "Weakened by: " + ", ".join(c.value for c in contradictions)
                    if contradictions else ""),
                recommended_action_types=list(rule.actions)))

        results.sort(key=lambda h: h.confidence, reverse=True)
        return self._normalise(results[:limit])

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _subject(rule: Rule, by_type: dict[SignalType, list[Signal]]) -> str:
        for t in rule.required:
            for s in by_type.get(t, []):
                if s.service and s.service != "cluster":
                    return s.service
        return "the affected service"

    @staticmethod
    def _reasoning(rule: Rule, matched: list[Signal], hits: list[SignalType]) -> str:
        facts = "; ".join(dict.fromkeys(s.detail for s in matched if s.detail))[:900]
        corroboration = (f" Corroborated by {len(hits)} independent signal(s): "
                         f"{', '.join(h.value for h in hits)}." if hits else "")
        return f"{rule.reasoning}{corroboration} Observed: {facts}"

    @staticmethod
    def _normalise(hypotheses: list[Hypothesis]) -> list[Hypothesis]:
        """Keep ranked hypotheses separated so the UI reads unambiguously."""
        for i, h in enumerate(hypotheses):
            if i and h.confidence >= hypotheses[i - 1].confidence:
                h.confidence = round(max(0.05, hypotheses[i - 1].confidence - 0.08), 2)
        return hypotheses
