"""Deterministic incident simulator.

Provides a full, self-consistent observability surface (cluster state, metrics,
logs, traces, k8s events) without requiring a live cluster. Every scenario is a
subclass of :class:`Scenario` describing a fault injected at a known offset from
`now`, so demos are reproducible and the timeline always lines up.
"""

from __future__ import annotations

import hashlib
import math
import random
from abc import ABC, abstractmethod
from datetime import datetime, timedelta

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
from .topology import NAMESPACES, TOPOLOGY, ServiceSpec

STEP = timedelta(seconds=30)
WINDOW = timedelta(minutes=60)


def _rng(*seed_parts: object) -> random.Random:
    """Stable per-key RNG so repeated collections return the same shape."""
    key = "|".join(str(p) for p in seed_parts)
    digest = hashlib.sha256(key.encode()).hexdigest()[:16]
    return random.Random(int(digest, 16))


def _series_points(
    start: datetime,
    end: datetime,
    fn,
) -> list[MetricPoint]:
    points: list[MetricPoint] = []
    ts = start
    while ts <= end:
        points.append(MetricPoint(timestamp=ts, value=round(max(0.0, fn(ts)), 3)))
        ts += STEP
    return points


class Scenario(ABC):
    """Base class for an injected failure mode."""

    key: str = "base"
    title: str = "Base scenario"
    description: str = ""
    #: service the fault originates in
    culprit: str = ""
    #: minutes before `now` that the fault began
    fault_offset_minutes: int = 18
    #: minutes before `now` that the triggering deploy landed
    deploy_offset_minutes: int | None = None
    new_image: str | None = None

    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or utcnow()

    # -- timing helpers -------------------------------------------------
    @property
    def fault_at(self) -> datetime:
        return self.now - timedelta(minutes=self.fault_offset_minutes)

    @property
    def deploy_at(self) -> datetime | None:
        if self.deploy_offset_minutes is None:
            return None
        return self.now - timedelta(minutes=self.deploy_offset_minutes)

    def progress(self, ts: datetime) -> float:
        """0.0 before the fault, ramping to 1.0 over 10 minutes after it."""
        elapsed = (ts - self.fault_at).total_seconds()
        if elapsed <= 0:
            return 0.0
        return min(1.0, elapsed / 600.0)

    # -- overridable hooks ------------------------------------------------
    def mutate_pod(self, pod: Pod, spec: ServiceSpec) -> Pod:
        return pod

    def mutate_deployment(self, dep: Deployment, spec: ServiceSpec) -> Deployment:
        return dep

    @abstractmethod
    def extra_events(self) -> list[K8sEvent]: ...

    @abstractmethod
    def extra_logs(self) -> list[LogEntry]: ...

    def error_rate(self, service: str, ts: datetime) -> float:
        """Fraction of failing requests for a service at a point in time."""
        return 0.002

    def latency_p95(self, service: str, ts: datetime) -> float:
        base = {"postgres": 12, "redis": 2, "kafka": 8}.get(service, 120)
        return base * (1 + 0.05 * math.sin(ts.timestamp() / 180))


# ---------------------------------------------------------------------------
# Scenario: healthy baseline
# ---------------------------------------------------------------------------
class HealthyScenario(Scenario):
    key = "healthy"
    title = "Steady state"
    description = "All services nominal."
    culprit = ""

    def extra_events(self) -> list[K8sEvent]:
        return []

    def extra_logs(self) -> list[LogEntry]:
        return []


# ---------------------------------------------------------------------------
# Scenario: checkout memory leak -> OOMKilled -> CrashLoopBackOff
# ---------------------------------------------------------------------------
class CheckoutOOMScenario(Scenario):
    key = "checkout-oom"
    title = "checkout OOMKilled after v3.2.0 rollout"
    description = (
        "A memory leak shipped in checkout:3.2.0 exhausts the 512Mi container "
        "limit, producing OOMKills, a CrashLoopBackOff and a 5xx spike at the edge."
    )
    culprit = "checkout"
    fault_offset_minutes = 16
    deploy_offset_minutes = 22
    new_image = "shop/checkout:3.2.0"

    def mutate_pod(self, pod: Pod, spec: ServiceSpec) -> Pod:
        if pod.service != self.culprit:
            return pod
        idx = int(pod.name.rsplit("-", 1)[-1], 36) % 4
        prog = self.progress(self.now)
        # Two of four pods are in a crash loop, one is climbing, one is fresh.
        if idx in (0, 1):
            pod.phase = "Running"
            pod.ready = False
            pod.status_reason = "CrashLoopBackOff"
            pod.restart_count = 5 + idx + int(prog * 4)
            pod.memory_mi = spec.memory_limit_mi * 0.31
            pod.cpu_millicores = spec.cpu_limit_m * 0.22
            for c in pod.containers:
                c.ready = False
                c.restart_count = pod.restart_count
                c.last_termination_reason = "OOMKilled"
        elif idx == 2:
            pod.ready = True
            pod.restart_count = 2
            pod.memory_mi = spec.memory_limit_mi * (0.62 + 0.33 * prog)
            pod.cpu_millicores = spec.cpu_limit_m * 0.71
            for c in pod.containers:
                c.restart_count = 2
                c.last_termination_reason = "OOMKilled"
        else:
            pod.memory_mi = spec.memory_limit_mi * (0.44 + 0.25 * prog)
            pod.cpu_millicores = spec.cpu_limit_m * 0.58
        return pod

    def mutate_deployment(self, dep: Deployment, spec: ServiceSpec) -> Deployment:
        if dep.name != self.culprit:
            return dep
        dep.replicas_ready = 2
        dep.replicas_available = 2
        dep.image = self.new_image or dep.image
        dep.revision = 14
        dep.previous_revision = 13
        dep.last_updated = self.deploy_at or dep.last_updated
        return dep

    def extra_events(self) -> list[K8sEvent]:
        ev: list[K8sEvent] = []
        deploy_at = self.deploy_at or self.fault_at
        ev.append(K8sEvent(
            timestamp=deploy_at, type="Normal", reason="ScalingReplicaSet",
            namespace="shop", object_kind="Deployment", object_name="checkout",
            message="Scaled up replica set checkout-7d9f6c to 4 (image shop/checkout:3.2.0)",
        ))
        for i in range(2):
            base = self.fault_at + timedelta(minutes=i * 3)
            pod = f"checkout-7d9f6c-{'abcd'[i]}k2{i}"
            ev.append(K8sEvent(
                timestamp=base, type="Warning", reason="OOMKilling", namespace="shop",
                object_kind="Pod", object_name=pod, count=3 + i,
                message="Memory cgroup out of memory: Killed process (java) "
                        "total-vm:2841100kB, anon-rss:524288kB",
            ))
            ev.append(K8sEvent(
                timestamp=base + timedelta(seconds=95), type="Warning",
                reason="BackOff", namespace="shop", object_kind="Pod",
                object_name=pod, count=6 + i,
                message="Back-off restarting failed container checkout in pod",
            ))
            ev.append(K8sEvent(
                timestamp=base + timedelta(seconds=140), type="Warning",
                reason="Unhealthy", namespace="shop", object_kind="Pod",
                object_name=pod, count=4,
                message="Readiness probe failed: Get http://10.244.1.23:8080/healthz: "
                        "context deadline exceeded",
            ))
        ev.append(K8sEvent(
            timestamp=self.fault_at + timedelta(minutes=7), type="Warning",
            reason="FailedScheduling", namespace="shop", object_kind="Pod",
            object_name="checkout-7d9f6c-zz91",
            message="0/3 nodes are available: 1 Insufficient memory.",
        ))
        return ev

    def extra_logs(self) -> list[LogEntry]:
        logs: list[LogEntry] = []
        for i in range(2):
            pod = f"checkout-7d9f6c-{'abcd'[i]}k2{i}"
            base = self.fault_at + timedelta(minutes=i * 3)
            logs += [
                LogEntry(timestamp=base - timedelta(seconds=45), level="warn",
                         service="checkout", namespace="shop", pod=pod,
                         message="GC overhead: 8 full collections in 60s, heap 486Mi/512Mi"),
                LogEntry(timestamp=base - timedelta(seconds=12), level="error",
                         service="checkout", namespace="shop", pod=pod,
                         message="java.lang.OutOfMemoryError: Java heap space at "
                                 "com.shop.checkout.CartCache.load(CartCache.java:118)"),
                LogEntry(timestamp=base, level="fatal", service="checkout",
                         namespace="shop", pod=pod,
                         message="container terminated: reason=OOMKilled exitCode=137"),
                LogEntry(timestamp=base + timedelta(seconds=110), level="error",
                         service="checkout", namespace="shop", pod=pod,
                         message="startup aborted: previous instance did not release "
                                 "session lock, retrying (attempt 3)"),
            ]
        for i in range(6):
            logs.append(LogEntry(
                timestamp=self.fault_at + timedelta(minutes=2 + i * 2), level="error",
                service="frontend", namespace="shop", pod=f"frontend-5c8b-{i}xq",
                message="upstream checkout returned 503 (no healthy endpoints) "
                        "for POST /api/checkout/submit",
            ))
        for i in range(3):
            logs.append(LogEntry(
                timestamp=self.fault_at + timedelta(minutes=4 + i * 3), level="warn",
                service="payments", namespace="shop", pod=f"payments-9a1d-{i}pm",
                message="idle: inbound authorisation requests dropped 71% vs baseline",
            ))
        return logs

    def error_rate(self, service: str, ts: datetime) -> float:
        p = self.progress(ts)
        if p == 0:
            return 0.002
        if service == "checkout":
            return 0.002 + 0.46 * p
        if service in ("frontend", "api-gateway"):
            return 0.002 + 0.28 * p
        return 0.002

    def latency_p95(self, service: str, ts: datetime) -> float:
        base = super().latency_p95(service, ts)
        p = self.progress(ts)
        if service == "checkout":
            return base * (1 + 6.5 * p)
        if service in ("frontend", "api-gateway"):
            return base * (1 + 2.4 * p)
        return base


# ---------------------------------------------------------------------------
# Scenario: payments latency from DB connection pool saturation
# ---------------------------------------------------------------------------
class PaymentsLatencyScenario(Scenario):
    key = "payments-latency"
    title = "payments latency spike — postgres pool saturation"
    description = (
        "A slow query on postgres saturates the payments connection pool; "
        "p95 latency climbs 8x and checkout begins timing out."
    )
    culprit = "postgres"
    fault_offset_minutes = 14

    def mutate_pod(self, pod: Pod, spec: ServiceSpec) -> Pod:
        prog = self.progress(self.now)
        if pod.service == "postgres":
            pod.cpu_millicores = spec.cpu_limit_m * (0.35 + 0.6 * prog)
            pod.memory_mi = spec.memory_limit_mi * 0.68
        elif pod.service == "payments":
            pod.cpu_millicores = spec.cpu_limit_m * (0.3 + 0.15 * prog)
            pod.memory_mi = spec.memory_limit_mi * (0.5 + 0.2 * prog)
        return pod

    def extra_events(self) -> list[K8sEvent]:
        return [
            K8sEvent(timestamp=self.fault_at + timedelta(minutes=m), type="Warning",
                     reason="Unhealthy", namespace="shop", object_kind="Pod",
                     object_name=f"payments-9a1d-{m}pm", count=2,
                     message="Readiness probe failed: HTTP 503 (db pool exhausted)")
            for m in (4, 9)
        ]

    def extra_logs(self) -> list[LogEntry]:
        logs: list[LogEntry] = []
        for i in range(6):
            logs.append(LogEntry(
                timestamp=self.fault_at + timedelta(minutes=i * 2), level="error",
                service="payments", namespace="shop", pod=f"payments-9a1d-{i%3}pm",
                message="HikariPool-1 - Connection is not available, request timed "
                        "out after 30000ms (active=20, idle=0, waiting=37)"))
        for i in range(4):
            logs.append(LogEntry(
                timestamp=self.fault_at + timedelta(minutes=1 + i * 3), level="warn",
                service="postgres", namespace="shop", pod="postgres-0",
                message="duration: 24831.442 ms  statement: SELECT * FROM "
                        "payment_events WHERE created_at > $1 ORDER BY created_at"))
        for i in range(4):
            logs.append(LogEntry(
                timestamp=self.fault_at + timedelta(minutes=3 + i * 3), level="error",
                service="checkout", namespace="shop", pod=f"checkout-7d9f6c-{i}k2",
                message="payments.Authorize deadline exceeded after 30s"))
        return logs

    def error_rate(self, service: str, ts: datetime) -> float:
        p = self.progress(ts)
        if p == 0:
            return 0.002
        return {"payments": 0.002 + 0.31 * p, "checkout": 0.002 + 0.19 * p,
                "frontend": 0.002 + 0.11 * p}.get(service, 0.002)

    def latency_p95(self, service: str, ts: datetime) -> float:
        base = super().latency_p95(service, ts)
        p = self.progress(ts)
        mult = {"postgres": 1 + 40 * p, "payments": 1 + 7.5 * p,
                "checkout": 1 + 3.2 * p, "frontend": 1 + 1.5 * p}.get(service, 1.0)
        return base * mult


# ---------------------------------------------------------------------------
# Scenario: bad image tag -> ImagePullBackOff
# ---------------------------------------------------------------------------
class CartImagePullScenario(Scenario):
    key = "cart-imagepull"
    title = "cart stuck in ImagePullBackOff"
    description = "cart:1.9.3 was rolled out with a tag that does not exist in the registry."
    culprit = "cart"
    fault_offset_minutes = 11
    deploy_offset_minutes = 12
    new_image = "shop/cart:1.9.3"

    def mutate_pod(self, pod: Pod, spec: ServiceSpec) -> Pod:
        if pod.service != self.culprit:
            return pod
        idx = int(pod.name.rsplit("-", 1)[-1], 36) % 3
        if idx < 2:
            pod.phase = "Pending"
            pod.ready = False
            pod.status_reason = "ImagePullBackOff"
            pod.cpu_millicores = 0
            pod.memory_mi = 0
            for c in pod.containers:
                c.ready = False
                c.image = self.new_image or c.image
        return pod

    def mutate_deployment(self, dep: Deployment, spec: ServiceSpec) -> Deployment:
        if dep.name != self.culprit:
            return dep
        dep.replicas_ready = 1
        dep.replicas_available = 1
        dep.image = self.new_image or dep.image
        dep.revision = 9
        dep.previous_revision = 8
        dep.last_updated = self.deploy_at or dep.last_updated
        return dep

    def extra_events(self) -> list[K8sEvent]:
        ev = [K8sEvent(
            timestamp=self.deploy_at or self.fault_at, type="Normal",
            reason="ScalingReplicaSet", namespace="shop", object_kind="Deployment",
            object_name="cart", message="Scaled up replica set cart-6b2e to 3 "
                                        "(image shop/cart:1.9.3)")]
        for i in range(2):
            ev += [
                K8sEvent(timestamp=self.fault_at + timedelta(minutes=i), type="Warning",
                         reason="Failed", namespace="shop", object_kind="Pod",
                         object_name=f"cart-6b2e-{i}v7", count=5,
                         message="Failed to pull image \"shop/cart:1.9.3\": "
                                 "manifest unknown: manifest tagged by \"1.9.3\" is not found"),
                K8sEvent(timestamp=self.fault_at + timedelta(minutes=i, seconds=40),
                         type="Warning", reason="ImagePullBackOff", namespace="shop",
                         object_kind="Pod", object_name=f"cart-6b2e-{i}v7", count=8,
                         message="Back-off pulling image \"shop/cart:1.9.3\""),
            ]
        return ev

    def extra_logs(self) -> list[LogEntry]:
        return [
            LogEntry(timestamp=self.fault_at + timedelta(minutes=i), level="error",
                     service="frontend", namespace="shop", pod=f"frontend-5c8b-{i}xq",
                     message="cart service degraded: 1/3 endpoints ready, "
                             "shedding cart reads")
            for i in range(5)
        ]

    def error_rate(self, service: str, ts: datetime) -> float:
        p = self.progress(ts)
        if p == 0:
            return 0.002
        return {"cart": 0.002 + 0.55 * p, "frontend": 0.002 + 0.14 * p}.get(service, 0.002)


SCENARIOS: dict[str, type[Scenario]] = {
    s.key: s for s in (HealthyScenario, CheckoutOOMScenario,
                       PaymentsLatencyScenario, CartImagePullScenario)
}


class ClusterSimulator:
    """Generates a coherent observability surface for the active scenario."""

    def __init__(self, scenario_key: str = "checkout-oom") -> None:
        self.set_scenario(scenario_key)

    # -- lifecycle ------------------------------------------------------
    def set_scenario(self, scenario_key: str) -> None:
        cls = SCENARIOS.get(scenario_key, HealthyScenario)
        self.scenario_key = cls.key
        self._scenario_cls = cls

    @property
    def scenario(self) -> Scenario:
        # Rebuilt per access so `now` always tracks wall clock.
        return self._scenario_cls()

    def describe(self) -> dict[str, str]:
        s = self.scenario
        return {"key": s.key, "title": s.title, "description": s.description,
                "culprit": s.culprit}

    @staticmethod
    def available() -> list[dict[str, str]]:
        return [{"key": c.key, "title": c.title, "description": c.description}
                for c in SCENARIOS.values()]

    # -- cluster state ----------------------------------------------------
    def snapshot(self) -> ClusterSnapshot:
        sc = self.scenario
        now = sc.now
        pods: list[Pod] = []
        deployments: list[Deployment] = []

        for spec in TOPOLOGY.values():
            dep = Deployment(
                name=spec.name, namespace=spec.namespace,
                replicas_desired=spec.replicas, replicas_ready=spec.replicas,
                replicas_available=spec.replicas, image=spec.image,
                revision=7, last_updated=now - timedelta(days=3),
            )
            deployments.append(sc.mutate_deployment(dep, spec))

            rng = _rng(spec.name, "pods")
            suffix = rng.choice(["7d9f6c", "5c8b", "9a1d", "6b2e", "4f7a"])
            if spec.name == "checkout":
                suffix = "7d9f6c"
            elif spec.name == "cart":
                suffix = "6b2e"
            elif spec.name == "payments":
                suffix = "9a1d"
            elif spec.name == "frontend":
                suffix = "5c8b"
            for i in range(spec.replicas):
                if spec.kind in ("database", "cache", "broker"):
                    name = f"{spec.name}-{i}"
                elif spec.name == "checkout":
                    name = f"checkout-7d9f6c-{'abcd'[i]}k2{i}"
                elif spec.name == "cart":
                    name = f"cart-6b2e-{i}v7"
                elif spec.name == "payments":
                    name = f"payments-9a1d-{i}pm"
                elif spec.name == "frontend":
                    name = f"frontend-5c8b-{i}xq"
                else:
                    name = f"{spec.name}-{suffix}-{i}n{i}"
                r = _rng(name, "usage")
                pod = Pod(
                    name=name, namespace=spec.namespace, service=spec.name,
                    node=f"kind-worker{(i % 2) + 1}",
                    age_seconds=int((now - (now - timedelta(days=3))).total_seconds()),
                    cpu_millicores=round(spec.cpu_limit_m * r.uniform(0.18, 0.42), 1),
                    memory_mi=round(spec.memory_limit_mi * r.uniform(0.35, 0.55), 1),
                    memory_limit_mi=spec.memory_limit_mi,
                    containers=[ContainerState(
                        name=spec.name, image=spec.image,
                        memory_limit_mi=spec.memory_limit_mi,
                        cpu_limit_m=spec.cpu_limit_m)],
                )
                pods.append(sc.mutate_pod(pod, spec))

        nodes = self._nodes(pods)
        events = sorted(self._base_events(now) + sc.extra_events(),
                        key=lambda e: e.timestamp)
        return ClusterSnapshot(
            collected_at=now, source="simulated", nodes=nodes,
            namespaces=NAMESPACES, deployments=deployments, pods=pods, events=events,
        )

    def _nodes(self, pods: list[Pod]) -> list[Node]:
        nodes: list[Node] = []
        for i in range(1, 4):
            name = f"kind-worker{i}" if i < 3 else "kind-control-plane"
            on_node = [p for p in pods if p.node == name]
            cpu_used = int(sum(p.cpu_millicores for p in on_node)) + 320
            mem_used = int(sum(p.memory_mi for p in on_node)) + 900
            conditions = []
            if mem_used > 6800:
                conditions.append("MemoryPressure")
            nodes.append(Node(
                name=name, ready=True, cpu_used_m=cpu_used,
                memory_used_mi=mem_used, pod_count=len(on_node) or 6,
                conditions=conditions,
            ))
        return nodes

    def _base_events(self, now: datetime) -> list[K8sEvent]:
        return [
            K8sEvent(timestamp=now - timedelta(minutes=52), type="Normal",
                     reason="Pulled", namespace="shop", object_kind="Pod",
                     object_name="catalog-4f7a-0n0",
                     message="Successfully pulled image \"shop/catalog:2.1.0\""),
            K8sEvent(timestamp=now - timedelta(minutes=44), type="Normal",
                     reason="Scheduled", namespace="monitoring", object_kind="Pod",
                     object_name="prometheus-0",
                     message="Successfully assigned monitoring/prometheus-0 to kind-worker1"),
        ]

    # -- metrics ------------------------------------------------------------
    def metrics(self, service: str | None = None,
                window: timedelta = WINDOW) -> list[MetricSeries]:
        sc = self.scenario
        end = sc.now
        start = end - window
        services = [service] if service else list(TOPOLOGY)
        out: list[MetricSeries] = []

        for svc in services:
            spec = TOPOLOGY.get(svc)
            if spec is None:
                continue
            r = _rng(svc, "metrics")
            noise = lambda ts, amp=1.0: amp * math.sin(ts.timestamp() / 90 + r.random())

            out.append(MetricSeries(
                name="container_memory_working_set_mi", unit="Mi", service=svc,
                labels={"namespace": spec.namespace},
                points=_series_points(start, end, lambda ts, s=spec, sv=svc:
                    self._memory_at(sv, s, ts))))
            out.append(MetricSeries(
                name="container_cpu_usage_millicores", unit="m", service=svc,
                labels={"namespace": spec.namespace},
                points=_series_points(start, end, lambda ts, s=spec, sv=svc:
                    self._cpu_at(sv, s, ts))))
            out.append(MetricSeries(
                name="http_request_error_rate", unit="ratio", service=svc,
                labels={"namespace": spec.namespace},
                points=_series_points(start, end,
                    lambda ts, sv=svc: sc.error_rate(sv, ts) + 0.001 * abs(noise(ts)))))
            out.append(MetricSeries(
                name="http_request_duration_p95_ms", unit="ms", service=svc,
                labels={"namespace": spec.namespace},
                points=_series_points(start, end,
                    lambda ts, sv=svc: sc.latency_p95(sv, ts) + noise(ts, 3))))
            out.append(MetricSeries(
                name="http_requests_per_second", unit="rps", service=svc,
                labels={"namespace": spec.namespace},
                points=_series_points(start, end, lambda ts, sv=svc:
                    self._throughput_at(sv, ts))))
        return out

    def _memory_at(self, svc: str, spec: ServiceSpec, ts: datetime) -> float:
        sc = self.scenario
        r = _rng(svc, "mem")
        base = spec.memory_limit_mi * (0.38 + 0.06 * r.random())
        wobble = spec.memory_limit_mi * 0.02 * math.sin(ts.timestamp() / 120)
        if isinstance(sc, CheckoutOOMScenario) and svc == "checkout":
            p = sc.progress(ts)
            leaked = spec.memory_limit_mi * 0.62 * p
            # sawtooth: memory resets on each OOM kill
            if p > 0.55:
                leaked = spec.memory_limit_mi * 0.62 * ((p - 0.55) / 0.45)
            return min(spec.memory_limit_mi * 0.99, base + leaked) + wobble
        if isinstance(sc, PaymentsLatencyScenario) and svc == "payments":
            return base + spec.memory_limit_mi * 0.2 * sc.progress(ts) + wobble
        return base + wobble

    def _cpu_at(self, svc: str, spec: ServiceSpec, ts: datetime) -> float:
        sc = self.scenario
        r = _rng(svc, "cpu")
        base = spec.cpu_limit_m * (0.2 + 0.12 * r.random())
        wobble = spec.cpu_limit_m * 0.05 * math.sin(ts.timestamp() / 75)
        p = sc.progress(ts)
        if svc == sc.culprit and p:
            if isinstance(sc, CheckoutOOMScenario):
                base += spec.cpu_limit_m * 0.55 * p  # GC thrash
            elif isinstance(sc, PaymentsLatencyScenario):
                base += spec.cpu_limit_m * 0.6 * p
        return base + wobble

    def _throughput_at(self, svc: str, ts: datetime) -> float:
        sc = self.scenario
        r = _rng(svc, "rps")
        base = 40 + 180 * r.random()
        daily = 1 + 0.1 * math.sin(ts.timestamp() / 600)
        p = sc.progress(ts)
        if p and svc in (sc.culprit, "checkout") and sc.culprit:
            return base * daily * (1 - 0.6 * p)
        return base * daily

    # -- logs ----------------------------------------------------------------
    def logs(self, service: str | None = None, limit: int = 80,
             level: str | None = None, window: timedelta = WINDOW) -> list[LogEntry]:
        sc = self.scenario
        end = sc.now
        start = end - window
        logs = list(sc.extra_logs())

        for svc in TOPOLOGY:
            r = _rng(svc, "logs")
            for i in range(6):
                ts = start + (end - start) * (i / 6.0) + timedelta(seconds=r.randint(0, 240))
                logs.append(LogEntry(
                    timestamp=ts, level="info", service=svc, namespace="shop",
                    pod=f"{svc}-{r.choice(['a', 'b', 'c'])}1",
                    message=r.choice([
                        f"handled 200 GET /{svc}/health in {r.randint(1, 9)}ms",
                        f"{svc}: processed batch of {r.randint(10, 400)} records",
                        f"{svc}: connection pool active={r.randint(1, 12)} idle={r.randint(1, 8)}",
                    ])))
        if service:
            logs = [entry for entry in logs if entry.service == service]
        if level:
            wanted = {"error": {"error", "fatal"}, "warn": {"warn", "error", "fatal"}}
            logs = [entry for entry in logs if entry.level in wanted.get(level, {level})]
        logs = [entry for entry in logs if start <= entry.timestamp <= end]
        logs.sort(key=lambda entry: entry.timestamp, reverse=True)
        return logs[:limit]

    # -- traces ----------------------------------------------------------------
    def traces(self, service: str | None = None, limit: int = 12) -> list[Trace]:
        sc = self.scenario
        out: list[Trace] = []
        for i in range(limit):
            ts = sc.now - timedelta(seconds=i * 47)
            r = _rng("trace", i)
            failing = sc.progress(ts) > 0.2 and i % 3 != 2
            chain = ["api-gateway", "frontend", "checkout", "payments", "postgres"]
            spans: list[TraceSpan] = []
            total = 0.0
            parent: str | None = None
            status = "ok"
            for depth, svc in enumerate(chain):
                dur = sc.latency_p95(svc, ts) * r.uniform(0.6, 1.1)
                span_status = "ok"
                if failing and svc == sc.culprit:
                    span_status = "error"
                    status = "error"
                    dur *= 2.2
                span_id = f"{i:02d}{depth}"
                spans.append(TraceSpan(span_id=span_id, parent_id=parent, service=svc,
                                       operation=f"{svc}.handle", duration_ms=round(dur, 2),
                                       status=span_status))
                parent = span_id
                total += dur
            trace = Trace(trace_id=f"tr-{_rng('t', i).getrandbits(48):012x}",
                          root_service="api-gateway", root_operation="POST /api/checkout",
                          started_at=ts, duration_ms=round(total, 2), status=status,
                          spans=spans)
            if service and service not in {s.service for s in spans}:
                continue
            out.append(trace)
        return out
