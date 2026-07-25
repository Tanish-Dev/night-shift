"""Deterministic signal detection.

Rule-based detectors run *before* the LLM. They give the model a factual,
pre-digested view of what is wrong, and they let the system produce a credible
answer even when no LLM key is configured.
"""

from __future__ import annotations

from datetime import timedelta

from ..models.domain import (
    ClusterSnapshot,
    Evidence,
    EvidenceKind,
    MetricSeries,
    Severity,
    Signal,
    SignalType,
)


class SignalDetector:
    """Applies detection rules across cluster state and metrics."""

    RESTART_STORM_THRESHOLD = 3
    CPU_SATURATION_RATIO = 0.85
    MEMORY_PRESSURE_RATIO = 0.85
    ERROR_RATE_THRESHOLD = 0.05
    LATENCY_DELTA_THRESHOLD = 1.0

    def detect(self, snapshot: ClusterSnapshot, series: list[MetricSeries],
               evidence: list[Evidence]) -> list[Signal]:
        index = self._index_evidence(evidence)
        signals: list[Signal] = []
        signals += self._from_pods(snapshot, index)
        signals += self._from_deployments(snapshot, index)
        signals += self._from_nodes(snapshot, index)
        signals += self._from_metrics(series, index)
        signals.sort(key=lambda s: s.weight, reverse=True)
        return signals

    # -- rules -----------------------------------------------------------
    def _from_pods(self, snapshot: ClusterSnapshot,
                   index: dict[str, list[str]]) -> list[Signal]:
        signals: list[Signal] = []
        for pod in snapshot.pods:
            ev = index.get(f"pod:{pod.name}", [])
            if any(c.last_termination_reason == "OOMKilled" for c in pod.containers):
                signals.append(Signal(
                    type=SignalType.OOM_KILLED, service=pod.service,
                    namespace=pod.namespace, severity=Severity.CRITICAL, weight=0.95,
                    timestamp=snapshot.collected_at, evidence_ids=ev,
                    detail=f"{pod.name} container was terminated with reason OOMKilled "
                           f"(limit {pod.memory_limit_mi or 0:.0f}Mi)."))
            if pod.status_reason == "CrashLoopBackOff":
                signals.append(Signal(
                    type=SignalType.CRASH_LOOP, service=pod.service,
                    namespace=pod.namespace, severity=Severity.CRITICAL, weight=0.9,
                    timestamp=snapshot.collected_at, evidence_ids=ev,
                    detail=f"{pod.name} is in CrashLoopBackOff after "
                           f"{pod.restart_count} restarts."))
            if pod.status_reason in ("ImagePullBackOff", "ErrImagePull"):
                signals.append(Signal(
                    type=SignalType.IMAGE_PULL_ERROR, service=pod.service,
                    namespace=pod.namespace, severity=Severity.CRITICAL, weight=0.92,
                    timestamp=snapshot.collected_at, evidence_ids=ev,
                    detail=f"{pod.name} cannot pull its image "
                           f"({pod.containers[0].image if pod.containers else 'unknown'})."))
            if pod.status_reason and (
                    pod.status_reason.startswith("ContainerExited")
                    or pod.status_reason == "HealthCheckFailed"):
                signals.append(Signal(
                    type=SignalType.DEPENDENCY_FAILURE, service=pod.service,
                    namespace=pod.namespace, severity=Severity.CRITICAL, weight=0.94,
                    timestamp=snapshot.collected_at, evidence_ids=ev,
                    detail=f"{pod.name} is unavailable: {pod.status_reason}."))
            if pod.restart_count >= self.RESTART_STORM_THRESHOLD and \
                    pod.status_reason != "CrashLoopBackOff":
                signals.append(Signal(
                    type=SignalType.RESTART_STORM, service=pod.service,
                    namespace=pod.namespace, severity=Severity.HIGH, weight=0.7,
                    timestamp=snapshot.collected_at, evidence_ids=ev,
                    detail=f"{pod.name} restarted {pod.restart_count} times."))
            if pod.memory_limit_mi and pod.memory_utilisation >= self.MEMORY_PRESSURE_RATIO:
                signals.append(Signal(
                    type=SignalType.MEMORY_PRESSURE, service=pod.service,
                    namespace=pod.namespace, severity=Severity.HIGH, weight=0.75,
                    timestamp=snapshot.collected_at, evidence_ids=ev,
                    detail=f"{pod.name} is at {pod.memory_utilisation * 100:.0f}% of its "
                           f"memory limit and will be OOMKilled soon."))
        return self._dedupe(signals)

    def _from_deployments(self, snapshot: ClusterSnapshot,
                          index: dict[str, list[str]]) -> list[Signal]:
        signals: list[Signal] = []
        for dep in snapshot.deployments:
            ev = index.get(f"deployment:{dep.name}", [])
            age = snapshot.collected_at - dep.last_updated
            if age < timedelta(minutes=60):
                signals.append(Signal(
                    type=SignalType.RECENT_DEPLOY, service=dep.name,
                    namespace=dep.namespace, severity=Severity.MEDIUM,
                    weight=0.6 if age < timedelta(minutes=30) else 0.4,
                    timestamp=dep.last_updated, evidence_ids=ev,
                    detail=f"{dep.name} was rolled out {int(age.total_seconds() // 60)}m ago "
                           f"to revision {dep.revision} ({dep.image})."))
            if not dep.healthy:
                signals.append(Signal(
                    type=SignalType.REPLICA_SHORTFALL, service=dep.name,
                    namespace=dep.namespace, severity=Severity.HIGH, weight=0.72,
                    timestamp=snapshot.collected_at, evidence_ids=ev,
                    detail=f"{dep.name} has {dep.replicas_ready}/{dep.replicas_desired} "
                           f"replicas ready; capacity is reduced."))
        return signals

    def _from_nodes(self, snapshot: ClusterSnapshot,
                    index: dict[str, list[str]]) -> list[Signal]:
        signals: list[Signal] = []
        for node in snapshot.nodes:
            if node.conditions or not node.ready:
                signals.append(Signal(
                    type=SignalType.NODE_PRESSURE, service="cluster",
                    namespace="kube-system", severity=Severity.HIGH, weight=0.65,
                    timestamp=snapshot.collected_at,
                    evidence_ids=index.get(f"node:{node.name}", []),
                    detail=f"Node {node.name}: "
                           f"{', '.join(node.conditions) or 'NotReady'}."))
        return signals

    def _from_metrics(self, series: list[MetricSeries],
                      index: dict[str, list[str]]) -> list[Signal]:
        signals: list[Signal] = []
        for s in series:
            if not s.points:
                continue
            ev = index.get(f"metric:{s.service}:{s.name}", [])
            latest, delta = s.latest(), s.delta_ratio()
            if s.name == "http_request_error_rate" and latest >= self.ERROR_RATE_THRESHOLD:
                signals.append(Signal(
                    type=SignalType.ERROR_RATE_SPIKE, service=s.service,
                    severity=Severity.CRITICAL, weight=min(0.95, 0.6 + latest),
                    timestamp=s.points[-1].timestamp, evidence_ids=ev,
                    detail=f"{s.service} error rate is {latest * 100:.1f}% "
                           f"(baseline {s.baseline() * 100:.1f}%)."))
            elif s.name == "http_request_duration_p95_ms" and delta >= self.LATENCY_DELTA_THRESHOLD:
                signals.append(Signal(
                    type=SignalType.LATENCY_SPIKE, service=s.service,
                    severity=Severity.HIGH, weight=min(0.9, 0.45 + delta / 8),
                    timestamp=s.points[-1].timestamp, evidence_ids=ev,
                    detail=f"{s.service} p95 latency rose {delta * 100:.0f}% to "
                           f"{latest:.0f}ms."))
            elif s.name == "container_cpu_usage_millicores" and delta >= 0.8:
                signals.append(Signal(
                    type=SignalType.CPU_SATURATION, service=s.service,
                    severity=Severity.MEDIUM, weight=0.55,
                    timestamp=s.points[-1].timestamp, evidence_ids=ev,
                    detail=f"{s.service} CPU usage rose {delta * 100:.0f}% to "
                           f"{latest:.0f}m."))
        return signals

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _index_evidence(evidence: list[Evidence]) -> dict[str, list[str]]:
        """Maps `kind:key` -> evidence ids so signals can cite their source."""
        index: dict[str, list[str]] = {}
        for e in evidence:
            data = e.data or {}
            if e.kind == EvidenceKind.POD and data.get("name"):
                index.setdefault(f"pod:{data['name']}", []).append(e.id)
            elif e.kind == EvidenceKind.DEPLOYMENT and data.get("name"):
                index.setdefault(f"deployment:{data['name']}", []).append(e.id)
            elif e.kind == EvidenceKind.NODE and data.get("name"):
                index.setdefault(f"node:{data['name']}", []).append(e.id)
            elif e.kind == EvidenceKind.METRIC:
                key = f"metric:{data.get('service')}:{data.get('series')}"
                index.setdefault(key, []).append(e.id)
            elif e.kind == EvidenceKind.LOG and data.get("service"):
                index.setdefault(f"log:{data['service']}", []).append(e.id)
        return index

    @staticmethod
    def _dedupe(signals: list[Signal]) -> list[Signal]:
        """Collapse identical (type, service) pairs, keeping the strongest."""
        best: dict[tuple[SignalType, str], Signal] = {}
        counts: dict[tuple[SignalType, str], int] = {}
        for s in signals:
            key = (s.type, s.service)
            counts[key] = counts.get(key, 0) + 1
            if key not in best or s.weight > best[key].weight:
                best[key] = s
        for key, signal in best.items():
            if counts[key] > 1:
                signal.detail += f" ({counts[key]} pods affected)"
                signal.evidence_ids = list({
                    eid for s in signals
                    if (s.type, s.service) == key for eid in s.evidence_ids})
        return list(best.values())
