"""Live collectors: Kubernetes API, Prometheus, Loki, Tempo.

Each implementation degrades to raising, and the registry catches the failure and
falls back to the simulator for that source only.
"""

from __future__ import annotations

import asyncio
import math
import logging
from datetime import datetime, timedelta, timezone

import httpx

from ..core.config import settings
from ..models.domain import (
    ClusterSnapshot,
    ContainerState,
    Deployment,
    K8sEvent,
    LogEntry,
    MetricPoint,
    MetricSeries,
    Node,
    Pod,
    Trace,
    TraceSpan,
    utcnow,
)
from .base import ClusterCollector, LogsCollector, MetricsCollector, TracesCollector

log = logging.getLogger(__name__)


def _to_dt(value) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    return utcnow()


def _quantity_to_mi(value: str | None) -> int | None:
    if not value:
        return None
    units = {"Ki": 1 / 1024, "Mi": 1, "Gi": 1024, "K": 1 / 1000, "M": 1, "G": 1000}
    for suffix, factor in units.items():
        if value.endswith(suffix):
            return int(float(value[: -len(suffix)]) * factor)
    try:
        return int(int(value) / (1024 * 1024))
    except ValueError:
        return None


def _quantity_to_millicores(value: str | None) -> int | None:
    if not value:
        return None
    if value.endswith("m"):
        return int(float(value[:-1]))
    try:
        return int(float(value) * 1000)
    except ValueError:
        return None


class KubernetesClusterCollector(ClusterCollector):
    """Reads real cluster state via the official Kubernetes client."""

    source = "kubernetes"

    def __init__(self) -> None:
        from kubernetes import client, config  # imported lazily

        if settings.kube_in_cluster:
            config.load_incluster_config()
        else:
            config.load_kube_config(context=settings.kube_context)
        self._core = client.CoreV1Api()
        self._apps = client.AppsV1Api()

    async def healthy(self) -> bool:
        try:
            await asyncio.to_thread(self._core.list_namespace, limit=1)
            return True
        except Exception:
            return False

    async def snapshot(self) -> ClusterSnapshot:
        core, apps = self._core, self._apps
        ns_list, pod_list, dep_list, node_list, ev_list = await asyncio.gather(
            asyncio.to_thread(core.list_namespace),
            asyncio.to_thread(core.list_pod_for_all_namespaces),
            asyncio.to_thread(apps.list_deployment_for_all_namespaces),
            asyncio.to_thread(core.list_node),
            asyncio.to_thread(core.list_event_for_all_namespaces, limit=200),
        )
        return ClusterSnapshot(
            source=self.source,
            namespaces=[n.metadata.name for n in ns_list.items],
            pods=[self._pod(p) for p in pod_list.items],
            deployments=[self._deployment(d) for d in dep_list.items],
            nodes=[self._node(n) for n in node_list.items],
            events=sorted((self._event(e) for e in ev_list.items),
                          key=lambda e: e.timestamp),
        )

    def _pod(self, p) -> Pod:
        st = p.status
        containers: list[ContainerState] = []
        restarts = 0
        reason: str | None = None
        for cs in st.container_statuses or []:
            restarts += cs.restart_count or 0
            term = (cs.last_state.terminated if cs.last_state else None)
            waiting = (cs.state.waiting if cs.state else None)
            if waiting and waiting.reason:
                reason = waiting.reason
            spec_c = next((c for c in p.spec.containers if c.name == cs.name), None)
            limits = (spec_c.resources.limits if spec_c and spec_c.resources else None) or {}
            containers.append(ContainerState(
                name=cs.name, ready=bool(cs.ready), restart_count=cs.restart_count or 0,
                last_termination_reason=term.reason if term else None,
                image=cs.image or "",
                memory_limit_mi=_quantity_to_mi(limits.get("memory")),
                cpu_limit_m=_quantity_to_millicores(limits.get("cpu")),
            ))
        labels = p.metadata.labels or {}
        started = _to_dt(p.status.start_time) if p.status.start_time else utcnow()
        return Pod(
            name=p.metadata.name, namespace=p.metadata.namespace,
            service=labels.get("app") or labels.get("app.kubernetes.io/name")
            or p.metadata.name.rsplit("-", 2)[0],
            phase=st.phase or "Unknown",
            ready=all(c.ready for c in containers) if containers else False,
            status_reason=reason or (st.reason if st.reason else None),
            restart_count=restarts, node=p.spec.node_name or "",
            age_seconds=int((utcnow() - started).total_seconds()),
            memory_limit_mi=next((c.memory_limit_mi for c in containers
                                  if c.memory_limit_mi), None),
            containers=containers,
        )

    def _deployment(self, d) -> Deployment:
        images = [c.image for c in d.spec.template.spec.containers]
        rev = int((d.metadata.annotations or {}).get(
            "deployment.kubernetes.io/revision", "1"))
        return Deployment(
            name=d.metadata.name, namespace=d.metadata.namespace,
            replicas_desired=d.spec.replicas or 0,
            replicas_ready=d.status.ready_replicas or 0,
            replicas_available=d.status.available_replicas or 0,
            image=images[0] if images else "", revision=rev,
            previous_revision=rev - 1 if rev > 1 else None,
            last_updated=_to_dt(d.metadata.creation_timestamp),
            strategy=(d.spec.strategy.type if d.spec.strategy else "RollingUpdate"),
        )

    def _node(self, n) -> Node:
        alloc = n.status.allocatable or {}
        conditions = [c.type for c in (n.status.conditions or [])
                      if c.status == "True" and c.type != "Ready"]
        ready = any(c.type == "Ready" and c.status == "True"
                    for c in (n.status.conditions or []))
        return Node(
            name=n.metadata.name, ready=ready,
            cpu_capacity_m=_quantity_to_millicores(alloc.get("cpu")) or 0,
            memory_capacity_mi=_quantity_to_mi(alloc.get("memory")) or 0,
            pod_capacity=int(alloc.get("pods", 110)), conditions=conditions,
        )

    def _event(self, e) -> K8sEvent:
        ts = e.last_timestamp or e.event_time or e.metadata.creation_timestamp
        return K8sEvent(
            timestamp=_to_dt(ts), type=e.type or "Normal", reason=e.reason or "",
            namespace=e.metadata.namespace or "", object_kind=e.involved_object.kind or "",
            object_name=e.involved_object.name or "", message=e.message or "",
            count=e.count or 1,
        )


class PrometheusMetricsCollector(MetricsCollector):
    source = "prometheus"

    # Kubernetes kubelet/cAdvisor metrics (pods in k8s)
    K8S_QUERIES = {
        "container_memory_working_set_mi":
            'sum by (app) (container_memory_working_set_bytes{container!=""}) / 1024 / 1024',
        "container_cpu_usage_millicores":
            'sum by (app) (rate(container_cpu_usage_seconds_total{container!=""}[2m])) * 1000',
        "http_request_error_rate":
            'sum by (app) (rate(http_requests_total{status=~"5.."}[2m]))'
            ' / clamp_min(sum by (app) (rate(http_requests_total[2m])), 0.001)',
        "http_request_duration_p95_ms":
            'histogram_quantile(0.95, sum by (app, le)'
            ' (rate(http_request_duration_seconds_bucket[2m]))) * 1000',
        "http_requests_per_second":
            'sum by (app) (rate(http_requests_total[2m]))',
    }

    # OTel span metrics are generated from the real traces and are consistent
    # across the many languages used by Astronomy Shop.
    OTEL_QUERIES = {
        "http_request_error_rate":
            'sum by (service_name) (rate(traces_span_metrics_calls_total'
            '{status_code="STATUS_CODE_ERROR"}[2m]))'
            ' / clamp_min(sum by (service_name) '
            '(rate(traces_span_metrics_calls_total[2m])), 0.001)',
        "http_request_duration_p95_ms":
            'histogram_quantile(0.95, sum by (service_name, le)'
            ' (rate(traces_span_metrics_duration_milliseconds_bucket[2m])))',
        "http_requests_per_second":
            'sum by (service_name) '
            '(rate(traces_span_metrics_calls_total[2m]))',
    }

    UNITS = {
        "container_memory_working_set_mi": "Mi",
        "container_cpu_usage_millicores": "m",
        "http_request_error_rate": "ratio",
        "http_request_duration_p95_ms": "ms",
        "http_requests_per_second": "rps",
    }

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or settings.prometheus_url).rstrip("/")

    async def healthy(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                r = await c.get(f"{self.base_url}/-/ready")
                return r.status_code < 500
        except Exception:
            return False

    async def query(self, service: str | None = None,
                    window: timedelta = timedelta(minutes=60)) -> list[MetricSeries]:
        end = utcnow()
        start = end - window
        # Try k8s kubelet queries first; fall back to OTel semconv if empty.
        out = await self._run_queries(self.K8S_QUERIES, start, end, service, "app")
        if not out:
            out = await self._run_queries(
                self.OTEL_QUERIES, start, end, service, "service_name")
        if not out:
            raise RuntimeError("prometheus returned no series")
        return out

    async def _run_queries(self, queries: dict, start: datetime, end: datetime,
                           service: str | None, label_key: str) -> list[MetricSeries]:
        out: list[MetricSeries] = []
        async with httpx.AsyncClient(timeout=15) as client:
            for name, expr in queries.items():
                if service:
                    expr = f'{expr} and on({label_key}) ({{{label_key}=~".*{service}.*"}})'
                try:
                    r = await client.get(
                        f"{self.base_url}/api/v1/query_range",
                        params={"query": expr, "start": start.timestamp(),
                                "end": end.timestamp(), "step": "30s"})
                    r.raise_for_status()
                    payload = r.json()
                    if payload.get("status") != "success":
                        raise RuntimeError(payload.get("error") or "Prometheus query failed")
                except Exception as exc:
                    log.warning("Prometheus query %s failed: %s", name, exc)
                    continue
                for result in payload.get("data", {}).get("result", []):
                    labels = result.get("metric", {})
                    svc = (labels.get(label_key) or labels.get("app")
                           or labels.get("service_name") or labels.get("job")
                           or service or "")
                    if svc.startswith("opentelemetry-demo/"):
                        svc = svc.split("/", 1)[1]
                    values = result.get("values", [])
                    if not values:
                        continue
                    points: list[MetricPoint] = []
                    for timestamp, value in values:
                        try:
                            number = float(value)
                        except (TypeError, ValueError):
                            continue
                        if not math.isfinite(number):
                            continue
                        points.append(MetricPoint(
                            timestamp=datetime.fromtimestamp(
                                float(timestamp), tz=timezone.utc),
                            value=number))
                    if not points:
                        continue
                    out.append(MetricSeries(
                        name=name, unit=self.UNITS.get(name, ""),
                        service=svc, labels=labels, points=points))
        return out

class LokiLogsCollector(LogsCollector):
    source = "loki"

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or settings.loki_url).rstrip("/")

    async def healthy(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                return (await c.get(f"{self.base_url}/ready")).status_code < 500
        except Exception:
            return False

    async def query(self, service: str | None = None, level: str | None = None,
                    limit: int = 80,
                    window: timedelta = timedelta(minutes=60)) -> list[LogEntry]:
        end = utcnow()
        start = end - window
        # We use regex matching on service_name (OTel) and fallback to app (K8s).
        # Loki LogQL doesn't easily support OR across label keys in the stream selector,
        # so we rely on the backend pipeline to map app -> service_name if needed.
        selector = f'{{service_name=~".*{service}.*"}}' if service else '{service_name=~".+"}'
        if level in ("error", "warn"):
            selector += ' |~ "(?i)(error|fatal|panic|exception)"' if level == "error" \
                else ' |~ "(?i)(warn|error|fatal)"'
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(f"{self.base_url}/loki/api/v1/query_range",
                                 params={"query": selector, "limit": limit,
                                         "start": int(start.timestamp() * 1e9),
                                         "end": int(end.timestamp() * 1e9),
                                         "direction": "backward"})
            payload = r.json()
        entries: list[LogEntry] = []
        for stream in payload.get("data", {}).get("result", []):
            labels = stream.get("stream", {})
            for ns_ts, line in stream.get("values", []):
                entries.append(LogEntry(
                    timestamp=datetime.fromtimestamp(int(ns_ts) / 1e9, tz=timezone.utc),
                    level=labels.get("level", "info"),
                    service=labels.get("app", service or ""),
                    namespace=labels.get("namespace", "default"),
                    pod=labels.get("pod", ""), message=line))
        if not entries:
            raise RuntimeError("loki returned no entries")
        entries.sort(key=lambda e: e.timestamp, reverse=True)
        return entries[:limit]


class TempoTracesCollector(TracesCollector):
    source = "tempo"

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or settings.tempo_url).rstrip("/")

    async def healthy(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                return (await c.get(f"{self.base_url}/ready")).status_code < 500
        except Exception:
            return False

    async def query(self, service: str | None = None, limit: int = 12) -> list[Trace]:
        params = {"limit": limit}
        if service:
            params["tags"] = f"service.name={service}"
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(f"{self.base_url}/api/search", params=params)
            payload = r.json()
        traces: list[Trace] = []
        for item in payload.get("traces", []):
            started = datetime.fromtimestamp(
                int(item.get("startTimeUnixNano", 0)) / 1e9, tz=timezone.utc)
            traces.append(Trace(
                trace_id=item.get("traceID", ""),
                root_service=item.get("rootServiceName", service or ""),
                root_operation=item.get("rootTraceName", ""),
                started_at=started,
                duration_ms=float(item.get("durationMs", 0)),
                spans=[TraceSpan(span_id=item.get("traceID", "")[:8], service=
                                 item.get("rootServiceName", ""),
                                 operation=item.get("rootTraceName", ""),
                                 duration_ms=float(item.get("durationMs", 0)))]))
        if not traces:
            raise RuntimeError("tempo returned no traces")
        return traces
