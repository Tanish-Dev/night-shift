"""Cluster state, health overview and raw telemetry endpoints."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...agents.llm import get_llm
from ...collectors.registry import TelemetryGateway, get_gateway
from ...core.database import get_session
from ...models.schemas import (
    GraphResponse,
    HealthOverview,
    LogsResponse,
    MetricsResponse,
    ScenarioRequest,
    ScenarioResponse,
    ServiceHealth,
    SnapshotResponse,
    TracesResponse,
)
from ...services.dependencies import DependencyGraphService
from ...services.evidence import EvidenceBuilder
from ...services.incidents import IncidentService
from ...services.signals import SignalDetector

router = APIRouter(prefix="/cluster", tags=["cluster"])


def gateway() -> TelemetryGateway:
    return get_gateway()


@router.get("/health", response_model=HealthOverview)
async def health_overview(gw: TelemetryGateway = Depends(gateway),
                          session: Session = Depends(get_session)) -> HealthOverview:
    """Single call that powers the dashboard's top-level view."""
    snapshot = await gw.get_snapshot()
    series = await gw.get_metrics(window=timedelta(minutes=30))

    error_rates = {s.service: s.latest() for s in series
                   if s.name == "http_request_error_rate"}
    latencies = {s.service: s.latest() for s in series
                 if s.name == "http_request_duration_p95_ms"}

    services: list[ServiceHealth] = []
    for dep in snapshot.deployments:
        pods = snapshot.pods_for(dep.name)
        status = "healthy"
        if dep.replicas_ready == 0:
            status = "down"
        elif not dep.healthy or any(p.status_reason for p in pods):
            status = "degraded"
        elif error_rates.get(dep.name, 0) >= 0.05:
            status = "degraded"
        services.append(ServiceHealth(
            name=dep.name, namespace=dep.namespace, status=status,
            replicas_ready=dep.replicas_ready, replicas_desired=dep.replicas_desired,
            restarts=sum(p.restart_count for p in pods),
            cpu_millicores=round(sum(p.cpu_millicores for p in pods), 1),
            memory_mi=round(sum(p.memory_mi for p in pods), 1),
            memory_limit_mi=round(sum(p.memory_limit_mi or 0 for p in pods), 1),
            error_rate=round(error_rates.get(dep.name, 0.0), 4),
            latency_p95_ms=round(latencies.get(dep.name, 0.0), 1),
            image=dep.image))
    services.sort(key=lambda s: ({"down": 0, "degraded": 1, "healthy": 2}[s.status],
                                 s.name))

    cpu_cap = sum(n.cpu_capacity_m for n in snapshot.nodes) or 1
    mem_cap = sum(n.memory_capacity_mi for n in snapshot.nodes) or 1
    incident_service = IncidentService(session)
    stats = incident_service.stats()

    return HealthOverview(
        collected_at=snapshot.collected_at.isoformat(), source=snapshot.source,
        scenario=gw.simulator.describe(), sources=gw.sources(),
        llm_provider=get_llm().name,
        total_pods=len(snapshot.pods),
        ready_pods=sum(1 for p in snapshot.pods if p.ready),
        unhealthy_pods=len(snapshot.unhealthy_pods()),
        total_deployments=len(snapshot.deployments),
        degraded_deployments=sum(1 for d in snapshot.deployments if not d.healthy),
        nodes=len(snapshot.nodes),
        cluster_cpu_percent=round(
            sum(n.cpu_used_m for n in snapshot.nodes) / cpu_cap * 100, 1),
        cluster_memory_percent=round(
            sum(n.memory_used_mi for n in snapshot.nodes) / mem_cap * 100, 1),
        services=services, open_incidents=stats.get("open", 0), incident_stats=stats)


@router.get("/snapshot", response_model=SnapshotResponse)
async def snapshot(gw: TelemetryGateway = Depends(gateway)) -> SnapshotResponse:
    return SnapshotResponse(snapshot=await gw.get_snapshot())


@router.get("/metrics", response_model=MetricsResponse)
async def metrics(service: str | None = None,
                  minutes: int = Query(60, ge=5, le=180),
                  gw: TelemetryGateway = Depends(gateway)) -> MetricsResponse:
    series = await gw.get_metrics(service=service, window=timedelta(minutes=minutes))
    if service:
        series = [s for s in series if s.service == service]
    return MetricsResponse(series=series)


@router.get("/logs", response_model=LogsResponse)
async def logs(service: str | None = None, level: str | None = None,
               limit: int = Query(100, ge=1, le=500),
               minutes: int = Query(60, ge=5, le=180),
               gw: TelemetryGateway = Depends(gateway)) -> LogsResponse:
    entries = await gw.get_logs(service=service, level=level, limit=limit,
                                window=timedelta(minutes=minutes))
    return LogsResponse(entries=entries)


@router.get("/traces", response_model=TracesResponse)
async def traces(service: str | None = None, limit: int = Query(12, ge=1, le=50),
                 gw: TelemetryGateway = Depends(gateway)) -> TracesResponse:
    return TracesResponse(traces=await gw.get_traces(service=service, limit=limit))


@router.get("/graph", response_model=GraphResponse)
async def dependency_graph(gw: TelemetryGateway = Depends(gateway)) -> GraphResponse:
    snapshot = await gw.get_snapshot()
    series = await gw.get_metrics(window=timedelta(minutes=30))
    builder = EvidenceBuilder()
    builder.from_cluster(snapshot)
    builder.from_metrics(series)
    signals = SignalDetector().detect(snapshot, series, builder.items)
    return GraphResponse(graph=DependencyGraphService().build(snapshot, series, signals))


@router.get("/scenarios", response_model=ScenarioResponse)
async def list_scenarios(gw: TelemetryGateway = Depends(gateway)) -> ScenarioResponse:
    return ScenarioResponse(active=gw.simulator.describe(),
                            available=gw.simulator.available())


@router.post("/scenarios", response_model=ScenarioResponse)
async def set_scenario(request: ScenarioRequest,
                       gw: TelemetryGateway = Depends(gateway)) -> ScenarioResponse:
    """Switches the injected failure mode — used to drive the live demo."""
    active = gw.set_scenario(request.key)
    return ScenarioResponse(active=active, available=gw.simulator.available())
