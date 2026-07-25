"""Simulator-backed collector implementations."""

from __future__ import annotations

from datetime import timedelta

from ..models.domain import ClusterSnapshot, LogEntry, MetricSeries, Trace
from .base import ClusterCollector, LogsCollector, MetricsCollector, TracesCollector
from .simulator import ClusterSimulator


class SimulatedClusterCollector(ClusterCollector):
    source = "simulated"

    def __init__(self, sim: ClusterSimulator) -> None:
        self.sim = sim

    async def snapshot(self) -> ClusterSnapshot:
        return self.sim.snapshot()


class SimulatedMetricsCollector(MetricsCollector):
    source = "simulated"

    def __init__(self, sim: ClusterSimulator) -> None:
        self.sim = sim

    async def query(self, service: str | None = None,
                    window: timedelta = timedelta(minutes=60)) -> list[MetricSeries]:
        return self.sim.metrics(service=service, window=window)


class SimulatedLogsCollector(LogsCollector):
    source = "simulated"

    def __init__(self, sim: ClusterSimulator) -> None:
        self.sim = sim

    async def query(self, service: str | None = None, level: str | None = None,
                    limit: int = 80,
                    window: timedelta = timedelta(minutes=60)) -> list[LogEntry]:
        return self.sim.logs(service=service, level=level, limit=limit, window=window)


class SimulatedTracesCollector(TracesCollector):
    source = "simulated"

    def __init__(self, sim: ClusterSimulator) -> None:
        self.sim = sim

    async def query(self, service: str | None = None, limit: int = 12) -> list[Trace]:
        return self.sim.traces(service=service, limit=limit)
