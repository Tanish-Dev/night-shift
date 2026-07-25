"""Live Docker Compose workload collector.

The hackathon demo runs the OpenTelemetry Astronomy Shop with Docker Compose,
not Kubernetes.  This collector translates Compose container state into the
same snapshot model used by the investigation engine so a stopped service is
real evidence instead of being hidden by the healthy simulator fallback.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from ..core.config import settings
from ..models.domain import (
    ClusterSnapshot,
    ContainerState,
    Deployment,
    Node,
    Pod,
    utcnow,
)
from .base import ClusterCollector


class DockerComposeClusterCollector(ClusterCollector):
    """Reads one Compose project's containers through the Docker CLI."""

    source = "docker"

    def __init__(self, project: str | None = None) -> None:
        self.project = project or settings.docker_compose_project

    async def _run(self, *args: str) -> str:
        process = await asyncio.create_subprocess_exec(
            "docker", *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode:
            detail = stderr.decode(errors="replace").strip()
            raise RuntimeError(detail or f"docker {' '.join(args)} failed")
        return stdout.decode()

    async def _containers(self) -> list[dict]:
        raw_ids = await self._run(
            "ps", "-aq",
            "--filter", f"label=com.docker.compose.project={self.project}",
        )
        ids = raw_ids.split()
        if not ids:
            return []
        payload = await self._run("inspect", *ids)
        parsed = json.loads(payload)
        return parsed if isinstance(parsed, list) else []

    async def healthy(self) -> bool:
        try:
            return bool(await self._containers())
        except Exception:
            return False

    async def snapshot(self) -> ClusterSnapshot:
        containers = await self._containers()
        if not containers:
            raise RuntimeError(
                f"no containers found for Docker Compose project {self.project!r}")

        pods: list[Pod] = []
        deployments: list[Deployment] = []
        now = utcnow()

        for item in containers:
            config = item.get("Config") or {}
            labels = config.get("Labels") or {}
            service = labels.get("com.docker.compose.service")
            if not service:
                continue

            state = item.get("State") or {}
            running = bool(state.get("Running"))
            health_status = (state.get("Health") or {}).get("Status")
            ready = running and health_status not in ("unhealthy", "starting")
            status_reason = None
            if not running:
                status_reason = (
                    state.get("Error") or
                    f"ContainerExited({state.get('ExitCode', 'unknown')})")
            elif health_status == "unhealthy":
                status_reason = "HealthCheckFailed"
            elif health_status == "starting":
                status_reason = "HealthCheckStarting"

            name = (item.get("Name") or service).lstrip("/")
            image = config.get("Image") or ""
            created_raw = item.get("Created")
            try:
                created = datetime.fromisoformat(
                    str(created_raw).replace("Z", "+00:00")).astimezone(timezone.utc)
            except (TypeError, ValueError):
                created = now

            container = ContainerState(
                name=name,
                ready=ready,
                restart_count=int(item.get("RestartCount") or 0),
                last_termination_reason=status_reason,
                image=image,
            )
            pods.append(Pod(
                name=name,
                namespace=self.project,
                service=service,
                phase="Running" if running else "Failed",
                ready=ready,
                status_reason=status_reason,
                restart_count=container.restart_count,
                node="docker-desktop",
                age_seconds=max(0, int((now - created).total_seconds())),
                containers=[container],
            ))
            deployments.append(Deployment(
                name=service,
                namespace=self.project,
                replicas_desired=1,
                replicas_ready=1 if ready else 0,
                replicas_available=1 if ready else 0,
                image=image,
                revision=1,
                last_updated=created,
                strategy="Docker Compose",
            ))

        if not deployments:
            raise RuntimeError(
                f"Docker Compose project {self.project!r} has no service containers")

        return ClusterSnapshot(
            source=self.source,
            namespaces=[self.project],
            pods=pods,
            deployments=deployments,
            nodes=[Node(
                name="docker-desktop",
                ready=True,
                pod_count=len(pods),
            )],
            events=[],
        )
