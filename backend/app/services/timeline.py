"""Incident timeline reconstruction.

Merges deployments, Kubernetes events, metric inflection points and log bursts
into a single ordered narrative.
"""

from __future__ import annotations

from datetime import timedelta

from ..models.domain import (
    ClusterSnapshot,
    Evidence,
    LogEntry,
    MetricSeries,
    Severity,
    TimelineEvent,
)


class TimelineBuilder:
    """Builds the ordered incident narrative from all telemetry sources."""

    #: metric -> (human label, relative jump that counts as an inflection)
    WATCHED = {
        "container_memory_working_set_mi": ("memory climbed", 0.35),
        "container_cpu_usage_millicores": ("CPU spiked", 0.6),
        "http_request_error_rate": ("error rate rose", 1.0),
        "http_request_duration_p95_ms": ("p95 latency spiked", 0.8),
        "http_requests_per_second": ("throughput dropped", -0.35),
    }

    def build(self, snapshot: ClusterSnapshot, series: list[MetricSeries],
              logs: list[LogEntry], evidence: list[Evidence],
              service: str | None = None) -> list[TimelineEvent]:
        events: list[TimelineEvent] = []
        events += self._from_deployments(snapshot, service)
        events += self._from_k8s_events(snapshot, service)
        events += self._from_metrics(series, service)
        events += self._from_logs(logs, service)
        events += self._impact_marker(series, service)

        events.sort(key=lambda e: e.timestamp)
        return self._collapse(events)

    # -- sources ----------------------------------------------------------
    def _from_deployments(self, snapshot: ClusterSnapshot,
                          service: str | None) -> list[TimelineEvent]:
        out: list[TimelineEvent] = []
        for dep in snapshot.deployments:
            if service and dep.name != service:
                continue
            if snapshot.collected_at - dep.last_updated > timedelta(minutes=90):
                continue
            out.append(TimelineEvent(
                timestamp=dep.last_updated, category="deployment",
                title=f"Deployment {dep.name} rolled out (rev {dep.revision})",
                detail=f"Image {dep.image}; previous revision "
                       f"{dep.previous_revision or 'n/a'}",
                severity=Severity.MEDIUM, source="kubernetes"))
        return out

    def _from_k8s_events(self, snapshot: ClusterSnapshot,
                         service: str | None) -> list[TimelineEvent]:
        severity_map = {
            "OOMKilling": Severity.CRITICAL, "Failed": Severity.CRITICAL,
            "BackOff": Severity.HIGH, "ImagePullBackOff": Severity.CRITICAL,
            "Unhealthy": Severity.HIGH, "FailedScheduling": Severity.HIGH,
        }
        out: list[TimelineEvent] = []
        for event in snapshot.events:
            if event.type != "Warning" and event.reason != "ScalingReplicaSet":
                continue
            if service and service not in event.object_name:
                continue
            out.append(TimelineEvent(
                timestamp=event.timestamp, category="k8s_event",
                title=f"{event.reason}: {event.object_kind}/{event.object_name}",
                detail=event.message,
                severity=severity_map.get(event.reason, Severity.MEDIUM),
                source="kubernetes"))
        return out

    def _from_metrics(self, series: list[MetricSeries],
                      service: str | None) -> list[TimelineEvent]:
        out: list[TimelineEvent] = []
        for s in series:
            if s.name not in self.WATCHED or len(s.points) < 8:
                continue
            if service and s.service != service:
                continue
            label, threshold = self.WATCHED[s.name]
            point = self._inflection(s, threshold)
            if point is None:
                continue
            out.append(TimelineEvent(
                timestamp=point.timestamp, category="metric",
                title=f"{s.service} {label}",
                detail=f"{s.name} moved from {s.baseline():.2f}{s.unit} to "
                       f"{s.latest():.2f}{s.unit}",
                severity=Severity.HIGH if threshold > 0 else Severity.MEDIUM,
                source="metrics"))
        return out

    def _from_logs(self, logs: list[LogEntry],
                   service: str | None) -> list[TimelineEvent]:
        errors = [entry for entry in logs if entry.level in ("error", "fatal")]
        if service:
            errors = [entry for entry in errors if entry.service == service]
        if not errors:
            return []
        errors.sort(key=lambda entry: entry.timestamp)
        first = errors[0]
        out = [TimelineEvent(
            timestamp=first.timestamp, category="log",
            title=f"First {first.level} log from {first.service}",
            detail=first.message, severity=Severity.HIGH, source="logs")]
        by_service: dict[str, LogEntry] = {}
        for entry in errors:
            by_service.setdefault(entry.service, entry)
        for svc, entry in by_service.items():
            if svc == first.service:
                continue
            out.append(TimelineEvent(
                timestamp=entry.timestamp, category="log",
                title=f"Errors began propagating to {svc}",
                detail=entry.message, severity=Severity.HIGH, source="logs"))
        return out

    def _impact_marker(self, series: list[MetricSeries],
                       service: str | None) -> list[TimelineEvent]:
        """Marks the moment customer-facing error rate crossed the SLO."""
        edge = [s for s in series
                if s.name == "http_request_error_rate"
                and s.service in ("api-gateway", "frontend")]
        for s in edge:
            for point in s.points:
                if point.value >= 0.05:
                    return [TimelineEvent(
                        timestamp=point.timestamp, category="impact",
                        title="Customer impact began",
                        detail=f"{s.service} error rate crossed the 5% SLO burn "
                               f"threshold, peaking at {s.latest() * 100:.1f}%",
                        severity=Severity.CRITICAL, source="metrics")]
        return []

    # -- helpers -------------------------------------------------------------
    @staticmethod
    def _inflection(series: MetricSeries, threshold: float):
        """First point whose value deviates from baseline past `threshold`."""
        base = series.baseline()
        if base <= 0:
            return None
        for point in series.points:
            change = (point.value - base) / base
            if (threshold > 0 and change >= threshold) or \
               (threshold < 0 and change <= threshold):
                return point
        return None

    @staticmethod
    def _collapse(events: list[TimelineEvent], window_seconds: int = 20
                  ) -> list[TimelineEvent]:
        """Drop near-duplicate entries so the narrative stays readable."""
        out: list[TimelineEvent] = []
        for event in events:
            duplicate = any(
                prior.title == event.title
                and abs((prior.timestamp - event.timestamp).total_seconds()) < window_seconds
                for prior in out)
            if not duplicate:
                out.append(event)
        return out
