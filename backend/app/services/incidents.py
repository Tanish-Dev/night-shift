"""Incident detection and lifecycle management.

Incidents are derived from detected signals rather than declared by hand: a
correlated group of high-severity signals on one service becomes one incident,
and repeat detections update the existing record instead of creating duplicates.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.domain import (
    ClusterSnapshot,
    Incident,
    IncidentStatus,
    MetricSeries,
    Severity,
    Signal,
    SignalType,
    utcnow,
)
from ..core.database import IncidentRow

#: signals that on their own justify opening an incident
INCIDENT_WORTHY = {
    SignalType.OOM_KILLED, SignalType.CRASH_LOOP, SignalType.IMAGE_PULL_ERROR,
    SignalType.ERROR_RATE_SPIKE, SignalType.NODE_PRESSURE,
    SignalType.REPLICA_SHORTFALL, SignalType.LATENCY_SPIKE,
    SignalType.DEPENDENCY_FAILURE,
}

TITLES = {
    SignalType.OOM_KILLED: "{service} pods are being OOMKilled",
    SignalType.CRASH_LOOP: "{service} is in CrashLoopBackOff",
    SignalType.IMAGE_PULL_ERROR: "{service} cannot pull its container image",
    SignalType.ERROR_RATE_SPIKE: "{service} error rate breached SLO",
    SignalType.LATENCY_SPIKE: "{service} latency degraded",
    SignalType.REPLICA_SHORTFALL: "{service} is running below desired replicas",
    SignalType.DEPENDENCY_FAILURE: "{service} service is unavailable",
    SignalType.NODE_PRESSURE: "Node resource pressure in the cluster",
}

SEVERITY_RANK = {Severity.CRITICAL: 4, Severity.HIGH: 3, Severity.MEDIUM: 2,
                 Severity.LOW: 1, Severity.INFO: 0}

#: How causal a signal is. Structural failures (a container being killed) are
#: root causes; error-rate and latency spikes are usually their propagation, so
#: the feed must not bury the real incident under its own downstream symptoms.
CAUSALITY_RANK = {
    SignalType.OOM_KILLED: 5,
    SignalType.IMAGE_PULL_ERROR: 5,
    SignalType.DEPENDENCY_FAILURE: 5,
    SignalType.CRASH_LOOP: 4,
    SignalType.NODE_PRESSURE: 4,
    SignalType.REPLICA_SHORTFALL: 3,
    SignalType.ERROR_RATE_SPIKE: 2,
    SignalType.LATENCY_SPIKE: 1,
}


def incident_priority(incident: Incident) -> tuple[int, int, float]:
    """Sort key: most causal first, then most severe, then most recent."""
    causality = max((CAUSALITY_RANK.get(t, 0) for t in incident.signal_types),
                    default=0)
    return causality, SEVERITY_RANK[incident.severity], incident.started_at.timestamp()


class IncidentService:
    """Detects, correlates and persists incidents."""

    #: an open incident for the same service is reused within this window
    CORRELATION_WINDOW = timedelta(minutes=90)

    def __init__(self, session: Session) -> None:
        self.session = session

    # -- detection -------------------------------------------------------
    def detect(self, snapshot: ClusterSnapshot, signals: list[Signal],
               series: list[MetricSeries] | None = None) -> list[Incident]:
        grouped: dict[str, list[Signal]] = {}
        for signal in signals:
            if signal.type not in INCIDENT_WORTHY:
                continue
            grouped.setdefault(signal.service, []).append(signal)

        incidents: list[Incident] = []
        for service, service_signals in grouped.items():
            incidents.append(self._upsert(service, service_signals, snapshot))
        incidents.sort(key=incident_priority, reverse=True)
        return incidents

    def _upsert(self, service: str, signals: list[Signal],
                snapshot: ClusterSnapshot) -> Incident:
        # Title from the most *causal* signal, not the loudest one: an
        # ImagePullBackOff explains the error-rate spike, never the reverse.
        primary = max(signals, key=lambda s: (CAUSALITY_RANK.get(s.type, 0), s.weight))
        severity = max((s.severity for s in signals), key=lambda s: SEVERITY_RANK[s])
        started = min(s.timestamp for s in signals)
        impacted = [p.name for p in snapshot.pods_for(service)
                    if not p.ready or p.status_reason]

        existing = self._find_open(service, started)
        summary = "; ".join(dict.fromkeys(s.detail for s in signals))[:900]

        if existing is not None:
            incident = Incident.model_validate(existing.payload)
            incident.title = TITLES.get(
                primary.type, "{service} degraded").format(service=service)
            incident.severity = severity
            incident.summary = summary
            incident.signal_types = sorted({s.type for s in signals},
                                           key=lambda t: t.value)
            incident.impacted_pods = impacted
            existing.title = incident.title
            existing.severity = severity.value
            existing.summary = summary
            existing.payload = incident.model_dump(mode="json")
            self.session.commit()
            return incident

        incident = Incident(
            title=TITLES.get(primary.type, "{service} degraded").format(service=service),
            service=service, namespace=primary.namespace, severity=severity,
            status=IncidentStatus.OPEN, started_at=started, detected_at=utcnow(),
            summary=summary,
            signal_types=sorted({s.type for s in signals}, key=lambda t: t.value),
            impacted_pods=impacted)
        self.session.add(IncidentRow(
            id=incident.id, title=incident.title, service=incident.service,
            namespace=incident.namespace, severity=incident.severity.value,
            status=incident.status.value, started_at=incident.started_at,
            detected_at=incident.detected_at, summary=incident.summary,
            payload=incident.model_dump(mode="json")))
        self.session.commit()
        return incident

    def _find_open(self, service: str, started) -> IncidentRow | None:
        stmt = (select(IncidentRow)
                .where(IncidentRow.service == service,
                       IncidentRow.status.in_([IncidentStatus.OPEN.value,
                                               IncidentStatus.INVESTIGATING.value]))
                .order_by(IncidentRow.started_at.desc()).limit(1))
        row = self.session.scalars(stmt).first()
        if row is None:
            return None
        age = utcnow() - row.started_at.replace(tzinfo=row.started_at.tzinfo
                                                or started.tzinfo)
        return row if age <= self.CORRELATION_WINDOW else None

    # -- lifecycle ----------------------------------------------------------
    def get(self, incident_id: str) -> Incident | None:
        row = self.session.get(IncidentRow, incident_id)
        return Incident.model_validate(row.payload) if row else None

    def list(self, limit: int = 50, status: str | None = None) -> list[Incident]:
        stmt = (select(IncidentRow)
                .order_by(IncidentRow.detected_at.desc()).limit(limit))
        if status:
            stmt = stmt.where(IncidentRow.status == status)
        incidents = [Incident.model_validate(row.payload)
                     for row in self.session.scalars(stmt)]
        incidents.sort(key=incident_priority, reverse=True)
        return incidents

    def set_status(self, incident_id: str, status: IncidentStatus) -> Incident | None:
        row = self.session.get(IncidentRow, incident_id)
        if row is None:
            return None
        incident = Incident.model_validate(row.payload)
        incident.status = status
        if status == IncidentStatus.RESOLVED:
            incident.resolved_at = utcnow()
            row.resolved_at = incident.resolved_at
        row.status = status.value
        row.payload = incident.model_dump(mode="json")
        self.session.commit()
        return incident

    def stats(self) -> dict[str, int]:
        incidents = self.list(limit=200)
        return {
            "total": len(incidents),
            "open": sum(1 for i in incidents if i.status == IncidentStatus.OPEN),
            "investigating": sum(1 for i in incidents
                                 if i.status == IncidentStatus.INVESTIGATING),
            "resolved": sum(1 for i in incidents
                            if i.status == IncidentStatus.RESOLVED),
            "critical": sum(1 for i in incidents if i.severity == Severity.CRITICAL),
        }
