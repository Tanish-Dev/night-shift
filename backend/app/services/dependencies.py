"""Service dependency graph with health overlay and failing-chain detection."""

from __future__ import annotations

from ..collectors.topology import TOPOLOGY, impact_chain, upstream_chain
from ..models.domain import (
    ClusterSnapshot,
    DependencyGraph,
    MetricSeries,
    ServiceEdge,
    ServiceNode,
    Signal,
)


class DependencyGraphService:
    """Overlays live health onto the static topology."""

    DEGRADED_ERROR_RATE = 0.05

    def build(self, snapshot: ClusterSnapshot, series: list[MetricSeries],
              signals: list[Signal] | None = None) -> DependencyGraph:
        health = self._health_by_service(snapshot, signals or [])
        error_rates = self._latest(series, "http_request_error_rate")
        latencies = self._latest(series, "http_request_duration_p95_ms")

        nodes = [ServiceNode(name=spec.name, namespace=spec.namespace, kind=spec.kind,
                             tier=spec.tier, health=health.get(spec.name, "healthy"))
                 for spec in TOPOLOGY.values()]

        edges: list[ServiceEdge] = []
        for spec in TOPOLOGY.values():
            for dep in spec.depends_on:
                err = error_rates.get(dep, 0.0)
                edges.append(ServiceEdge(
                    source=spec.name, target=dep,
                    error_rate=round(err, 4),
                    latency_p95_ms=round(latencies.get(dep, 0.0), 1),
                    degraded=err >= self.DEGRADED_ERROR_RATE
                    or health.get(dep, "healthy") != "healthy"))

        return DependencyGraph(nodes=nodes, edges=edges,
                               failing_chain=self._failing_chain(health))

    def blast_radius(self, service: str) -> dict[str, list[str]]:
        """Who is affected by, and what this service depends on."""
        return {"affects": impact_chain(service), "depends_on": upstream_chain(service)}

    # -- helpers -------------------------------------------------------
    @staticmethod
    def _health_by_service(snapshot: ClusterSnapshot,
                           signals: list[Signal]) -> dict[str, str]:
        health: dict[str, str] = {}
        for dep in snapshot.deployments:
            if dep.replicas_ready == 0:
                health[dep.name] = "down"
            elif not dep.healthy:
                health[dep.name] = "degraded"
        for pod in snapshot.pods:
            if pod.status_reason in ("CrashLoopBackOff", "ImagePullBackOff"):
                health.setdefault(pod.service, "degraded")
        for signal in signals:
            if signal.severity.value in ("critical", "high") and signal.service in TOPOLOGY:
                health.setdefault(signal.service, "degraded")
        return health

    @staticmethod
    def _latest(series: list[MetricSeries], name: str) -> dict[str, float]:
        return {s.service: s.latest() for s in series if s.name == name and s.points}

    @staticmethod
    def _failing_chain(health: dict[str, str]) -> list[str]:
        """Deepest unhealthy service, then the path back out to the edge."""
        unhealthy = [name for name, state in health.items() if state != "healthy"]
        if not unhealthy:
            return []
        # The root is the unhealthy service with the fewest unhealthy dependencies.
        root = min(unhealthy, key=lambda n: sum(
            1 for dep in TOPOLOGY[n].depends_on if dep in health) if n in TOPOLOGY else 99)
        chain = [root]
        for caller in impact_chain(root):
            chain.append(caller)
        return chain
