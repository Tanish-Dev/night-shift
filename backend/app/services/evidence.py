"""Turns raw telemetry into typed, citable Evidence objects."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..models.domain import (
    ClusterSnapshot,
    Evidence,
    EvidenceKind,
    LogEntry,
    MetricSeries,
    Severity,
    Trace,
    utcnow,
)


class EvidenceBuilder:
    """Builds the evidence bundle for one investigation."""

    def __init__(self, service: str | None = None,
                 services: set[str] | None = None,
                 max_items: int = 40) -> None:
        self.service = service
        self.services = services or ({service} if service else None)
        self.max_items = max_items
        self._items: list[Evidence] = []

    def _includes(self, service: str) -> bool:
        return self.services is None or service in self.services

    # -- accumulation ---------------------------------------------------
    def add(self, evidence: Evidence) -> Evidence:
        self._items.append(evidence)
        return evidence

    @property
    def items(self) -> list[Evidence]:
        order = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.MEDIUM: 2,
                 Severity.LOW: 3, Severity.INFO: 4}
        ranked = sorted(self._items, key=lambda e: (order[e.severity], -e.timestamp.timestamp()))
        return ranked[: self.max_items]

    def by_id(self) -> dict[str, Evidence]:
        return {e.id: e for e in self._items}

    # -- sources ----------------------------------------------------------
    def from_cluster(self, snapshot: ClusterSnapshot) -> list[Evidence]:
        added: list[Evidence] = []
        for pod in snapshot.pods:
            if not self._includes(pod.service):
                continue
            unhealthy = not pod.ready or pod.status_reason
            oom = any(c.last_termination_reason == "OOMKilled" for c in pod.containers)
            if not (unhealthy or oom or pod.restart_count >= 3):
                continue
            severity = Severity.CRITICAL if pod.status_reason in (
                "CrashLoopBackOff", "ImagePullBackOff") else Severity.HIGH
            added.append(self.add(Evidence(
                kind=EvidenceKind.POD, severity=severity, source=snapshot.source,
                timestamp=snapshot.collected_at,
                title=f"Pod {pod.name} is {pod.status_reason or pod.phase}",
                summary=(f"{pod.namespace}/{pod.name} · ready={pod.ready} · "
                         f"restarts={pod.restart_count} · "
                         f"memory={pod.memory_mi:.0f}Mi/"
                         f"{pod.memory_limit_mi or 0:.0f}Mi · node={pod.node}"),
                data=pod.model_dump(mode="json"))))

        for dep in snapshot.deployments:
            if not self._includes(dep.name):
                continue
            recent = (snapshot.collected_at - dep.last_updated) < timedelta(minutes=60)
            if not dep.healthy:
                added.append(self.add(Evidence(
                    kind=EvidenceKind.DEPLOYMENT, severity=Severity.HIGH,
                    source=snapshot.source, timestamp=snapshot.collected_at,
                    title=f"Deployment {dep.name} degraded "
                          f"({dep.replicas_ready}/{dep.replicas_desired} ready)",
                    summary=f"image={dep.image} · revision={dep.revision} · "
                            f"updated={dep.last_updated:%H:%M:%S}",
                    data=dep.model_dump(mode="json"))))
            if recent:
                added.append(self.add(Evidence(
                    kind=EvidenceKind.DEPLOYMENT, severity=Severity.MEDIUM,
                    source=snapshot.source, timestamp=dep.last_updated,
                    title=f"Recent rollout of {dep.name} (rev {dep.revision})",
                    summary=f"Rolled out at {dep.last_updated:%H:%M:%S} with image "
                            f"{dep.image}; previous revision {dep.previous_revision}",
                    data=dep.model_dump(mode="json"))))

        for event in snapshot.events:
            if event.type != "Warning":
                continue
            if self.service and self.service not in event.object_name:
                continue
            added.append(self.add(Evidence(
                kind=EvidenceKind.K8S_EVENT, severity=Severity.HIGH,
                source=snapshot.source, timestamp=event.timestamp,
                title=f"{event.reason} on {event.object_kind}/{event.object_name}",
                summary=f"{event.message} (x{event.count})",
                data=event.model_dump(mode="json"))))

        for node in snapshot.nodes:
            if node.conditions or not node.ready:
                added.append(self.add(Evidence(
                    kind=EvidenceKind.NODE, severity=Severity.HIGH,
                    source=snapshot.source, timestamp=snapshot.collected_at,
                    title=f"Node {node.name} reporting {', '.join(node.conditions) or 'NotReady'}",
                    summary=f"cpu={node.cpu_used_m}/{node.cpu_capacity_m}m · "
                            f"memory={node.memory_used_mi}/{node.memory_capacity_mi}Mi",
                    data=node.model_dump(mode="json"))))
        return added

    def from_metrics(self, series: list[MetricSeries]) -> list[Evidence]:
        added: list[Evidence] = []
        thresholds = {
            "http_request_error_rate": (0.05, Severity.CRITICAL, "error rate"),
            "http_request_duration_p95_ms": (None, Severity.HIGH, "p95 latency"),
            "container_memory_working_set_mi": (None, Severity.HIGH, "memory"),
            "container_cpu_usage_millicores": (None, Severity.MEDIUM, "CPU"),
        }
        for s in series:
            if s.name not in thresholds or not s.points:
                continue
            if not self._includes(s.service):
                continue
            absolute, severity, label = thresholds[s.name]
            delta = s.delta_ratio()
            latest, base = s.latest(), s.baseline()
            interesting = (absolute is not None and latest >= absolute) or delta >= 0.5
            if not interesting:
                continue
            # Ratios read better as percentage points than as a % change of a
            # near-zero baseline (0.2% -> 46% is not "a 23000% increase").
            if s.unit == "ratio":
                title = (f"{s.service} {label} is {latest * 100:.1f}% "
                         f"(baseline {base * 100:.1f}%)")
                summary = f"{s.name}: {base * 100:.2f}% → {latest * 100:.2f}%"
            else:
                title = f"{s.service} {label} up {delta * 100:.0f}% over baseline"
                summary = (f"{s.name}: baseline {base:.2f}{s.unit} → now "
                           f"{latest:.2f}{s.unit}")
            added.append(self.add(Evidence(
                kind=EvidenceKind.METRIC, severity=severity, source="metrics",
                timestamp=s.points[-1].timestamp, title=title, summary=summary,
                data={"series": s.name, "service": s.service, "unit": s.unit,
                      "baseline": round(base, 3), "latest": round(latest, 3),
                      "delta_ratio": round(delta, 3),
                      "points": [p.model_dump(mode="json") for p in s.points[-60:]]})))
        return added

    def from_logs(self, logs: list[LogEntry], max_groups: int = 6) -> list[Evidence]:
        groups: dict[tuple[str, str], list[LogEntry]] = {}
        for entry in logs:
            if entry.level not in ("error", "fatal", "warn"):
                continue
            if not self._includes(entry.service):
                continue
            groups.setdefault((entry.service, self._fingerprint(entry.message)), []).append(entry)

        added: list[Evidence] = []
        ranked = sorted(groups.items(), key=lambda kv: len(kv[1]), reverse=True)
        for (service, _fp), entries in ranked[:max_groups]:
            first = min(entries, key=lambda e: e.timestamp)
            worst = "fatal" if any(e.level == "fatal" for e in entries) else entries[0].level
            added.append(self.add(Evidence(
                kind=EvidenceKind.LOG,
                severity=Severity.CRITICAL if worst == "fatal" else Severity.HIGH,
                source="logs", timestamp=first.timestamp,
                title=f"{service}: {len(entries)}x {worst} — {self._truncate(first.message)}",
                summary=f"First seen {first.timestamp:%H:%M:%S} on pod {first.pod}. "
                        f"{len(entries)} occurrences in window.",
                data={"service": service, "count": len(entries), "level": worst,
                      "samples": [e.model_dump(mode="json") for e in entries[:5]]})))
        return added

    def from_traces(self, traces: list[Trace]) -> list[Evidence]:
        failing = [t for t in traces if t.status == "error"]
        if not failing:
            return []
        slowest = max(failing, key=lambda t: t.duration_ms)
        culprit = next((s for s in slowest.spans if s.status == "error"), None)
        return [self.add(Evidence(
            kind=EvidenceKind.TRACE, severity=Severity.HIGH, source="traces",
            timestamp=slowest.started_at,
            title=f"{len(failing)}/{len(traces)} sampled traces failing at "
                  f"{culprit.service if culprit else 'unknown'}",
            summary=f"Slowest failing trace {slowest.trace_id} took "
                    f"{slowest.duration_ms:.0f}ms through "
                    f"{' → '.join(s.service for s in slowest.spans)}",
            data={"failing": len(failing), "sampled": len(traces),
                  "trace": slowest.model_dump(mode="json")}))]

    # -- helpers -------------------------------------------------------------
    @staticmethod
    def _fingerprint(message: str) -> str:
        tokens = [t for t in message.split() if not any(ch.isdigit() for ch in t)]
        return " ".join(tokens[:8]).lower()

    @staticmethod
    def _truncate(message: str, limit: int = 90) -> str:
        return message if len(message) <= limit else message[: limit - 1] + "…"


def window_bounds(minutes: int = 60) -> tuple[datetime, datetime]:
    end = utcnow()
    return end - timedelta(minutes=minutes), end
