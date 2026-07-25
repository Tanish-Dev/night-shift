"""Collector interfaces.

Each collector abstracts one telemetry domain. Implementations are either
`live` (talking to a real backend) or `simulated`. The registry decides which
to use per-source, so a partially available stack still works.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import timedelta

from ..models.domain import ClusterSnapshot, LogEntry, MetricSeries, Trace


class Collector(ABC):
    name: str = "collector"
    source: str = "simulated"

    async def healthy(self) -> bool:
        """Whether the backing system is reachable."""
        return True


class ClusterCollector(Collector):
    name = "cluster"

    @abstractmethod
    async def snapshot(self) -> ClusterSnapshot: ...


class MetricsCollector(Collector):
    name = "metrics"

    @abstractmethod
    async def query(self, service: str | None = None,
                    window: timedelta = timedelta(minutes=60)) -> list[MetricSeries]: ...


class LogsCollector(Collector):
    name = "logs"

    @abstractmethod
    async def query(self, service: str | None = None, level: str | None = None,
                    limit: int = 80,
                    window: timedelta = timedelta(minutes=60)) -> list[LogEntry]: ...


class TracesCollector(Collector):
    name = "traces"

    @abstractmethod
    async def query(self, service: str | None = None,
                    limit: int = 12) -> list[Trace]: ...
