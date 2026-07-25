"""Collector registry.

Owns the live-vs-simulated decision per telemetry source and exposes a single
facade (`TelemetryGateway`) that the agent and API layers depend on.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from ..core.config import settings
from ..models.domain import ClusterSnapshot, LogEntry, MetricSeries, Trace
from .base import ClusterCollector, LogsCollector, MetricsCollector, TracesCollector
from .simulated import (
    SimulatedClusterCollector,
    SimulatedLogsCollector,
    SimulatedMetricsCollector,
    SimulatedTracesCollector,
)
from .simulator import ClusterSimulator

log = logging.getLogger(__name__)


class TelemetryGateway:
    """Single entry point for every telemetry read in the application."""

    def __init__(self, scenario: str | None = None) -> None:
        self.simulator = ClusterSimulator(scenario or settings.simulated_scenario)
        self.cluster: ClusterCollector = SimulatedClusterCollector(self.simulator)
        self.metrics: MetricsCollector = SimulatedMetricsCollector(self.simulator)
        self.logs: LogsCollector = SimulatedLogsCollector(self.simulator)
        self.traces: TracesCollector = SimulatedTracesCollector(self.simulator)
        self._probed = False

    # -- wiring ---------------------------------------------------------
    async def initialise(self) -> None:
        """Probe live backends once at startup and swap in what is reachable."""
        if settings.data_source_mode == "simulated":
            self._probed = True
            return
        await asyncio.gather(
            self._try_cluster(), self._try_metrics(),
            self._try_logs(), self._try_traces(),
        )
        self._probed = True

    async def _try_cluster(self) -> None:
        try:
            from .live import KubernetesClusterCollector

            collector = KubernetesClusterCollector()
            if await collector.healthy():
                self.cluster = collector
                log.info("cluster collector: kubernetes")
                return
        except Exception as exc:  # noqa: BLE001 - fallback is intentional
            log.info("cluster collector: simulated (%s)", exc)

        try:
            from .docker import DockerComposeClusterCollector

            collector = DockerComposeClusterCollector()
            if await collector.healthy():
                self.cluster = collector
                log.info("cluster collector: docker compose")
        except Exception as exc:  # noqa: BLE001 - fallback is intentional
            log.info("cluster collector: simulated (%s)", exc)

    async def _try_metrics(self) -> None:
        try:
            from .live import PrometheusMetricsCollector

            collector = PrometheusMetricsCollector()
            if await collector.healthy():
                self.metrics = collector
                log.info("metrics collector: prometheus")
        except Exception as exc:  # noqa: BLE001
            log.info("metrics collector: simulated (%s)", exc)

    async def _try_logs(self) -> None:
        try:
            from .live import LokiLogsCollector

            collector = LokiLogsCollector()
            if await collector.healthy():
                self.logs = collector
                log.info("logs collector: loki")
        except Exception as exc:  # noqa: BLE001
            log.info("logs collector: simulated (%s)", exc)

    async def _try_traces(self) -> None:
        try:
            from .live import TempoTracesCollector

            collector = TempoTracesCollector()
            if await collector.healthy():
                self.traces = collector
                log.info("traces collector: tempo")
        except Exception as exc:  # noqa: BLE001
            log.info("traces collector: simulated (%s)", exc)

    # -- resilient reads ---------------------------------------------------
    async def get_snapshot(self) -> ClusterSnapshot:
        try:
            return await self.cluster.snapshot()
        except Exception as exc:  # noqa: BLE001
            log.warning("cluster read failed, using simulator: %s", exc)
            return await SimulatedClusterCollector(self.simulator).snapshot()

    async def get_metrics(self, service: str | None = None,
                          window: timedelta = timedelta(minutes=60)) -> list[MetricSeries]:
        try:
            return await self.metrics.query(service=service, window=window)
        except Exception as exc:  # noqa: BLE001
            log.warning("metrics read failed, using simulator: %s", exc)
            return await SimulatedMetricsCollector(self.simulator).query(
                service=service, window=window)

    async def get_logs(self, service: str | None = None, level: str | None = None,
                       limit: int = 80,
                       window: timedelta = timedelta(minutes=60)) -> list[LogEntry]:
        try:
            return await self.logs.query(service=service, level=level,
                                         limit=limit, window=window)
        except Exception as exc:  # noqa: BLE001
            log.warning("logs read failed, using simulator: %s", exc)
            return await SimulatedLogsCollector(self.simulator).query(
                service=service, level=level, limit=limit, window=window)

    async def get_traces(self, service: str | None = None,
                         limit: int = 12) -> list[Trace]:
        try:
            return await self.traces.query(service=service, limit=limit)
        except Exception as exc:  # noqa: BLE001
            log.warning("traces read failed, using simulator: %s", exc)
            return await SimulatedTracesCollector(self.simulator).query(
                service=service, limit=limit)

    # -- introspection -------------------------------------------------------
    def sources(self) -> dict[str, str]:
        return {"cluster": self.cluster.source, "metrics": self.metrics.source,
                "logs": self.logs.source, "traces": self.traces.source}

    def set_scenario(self, key: str) -> dict[str, str]:
        self.simulator.set_scenario(key)
        return self.simulator.describe()


_gateway: TelemetryGateway | None = None


def get_gateway() -> TelemetryGateway:
    global _gateway
    if _gateway is None:
        _gateway = TelemetryGateway()
    return _gateway
