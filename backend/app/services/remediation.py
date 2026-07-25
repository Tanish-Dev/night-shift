"""Remediation planning, impact prediction and gated execution.

Nothing here mutates a cluster without an explicit approval transition, and every
transition is written to the audit trail by the caller.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from ..collectors.topology import TOPOLOGY, impact_chain
from ..core.config import settings
from ..models.domain import (
    ActionStatus,
    ActionType,
    ClusterSnapshot,
    Hypothesis,
    ImpactPrediction,
    RemediationAction,
    RiskLevel,
    Signal,
    SignalType,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ActionTemplate:
    risk: RiskLevel
    expected_outcome: str
    rollback_strategy: str
    downtime_seconds: int
    kubectl: str


TEMPLATES: dict[ActionType, ActionTemplate] = {
    ActionType.ROLLBACK_DEPLOYMENT: ActionTemplate(
        risk=RiskLevel.MEDIUM,
        expected_outcome=("Pods return to the last known-good revision; the "
                          "regression is removed within one rolling update."),
        rollback_strategy="kubectl rollout undo deployment/{target} --to-revision={revision}",
        downtime_seconds=45,
        kubectl="kubectl -n {namespace} rollout undo deployment/{target}"),
    ActionType.RESTART_DEPLOYMENT: ActionTemplate(
        risk=RiskLevel.LOW,
        expected_outcome=("Pods are recreated with fresh state; clears transient "
                          "leaks, stuck connections and wedged threads."),
        rollback_strategy="No rollback needed; the same revision is redeployed.",
        downtime_seconds=30,
        kubectl="kubectl -n {namespace} rollout restart deployment/{target}"),
    ActionType.SCALE_DEPLOYMENT: ActionTemplate(
        risk=RiskLevel.LOW,
        expected_outcome="Additional replicas absorb load and restore headroom.",
        rollback_strategy="kubectl -n {namespace} scale deployment/{target} --replicas={from_replicas}",
        downtime_seconds=0,
        kubectl="kubectl -n {namespace} scale deployment/{target} --replicas={replicas}"),
    ActionType.INCREASE_MEMORY: ActionTemplate(
        risk=RiskLevel.MEDIUM,
        expected_outcome=("The container gets headroom above its working set, "
                          "stopping OOMKills. Mitigates the symptom, not a leak."),
        rollback_strategy="Re-apply the previous resource limits and roll the deployment.",
        downtime_seconds=45,
        kubectl=("kubectl -n {namespace} set resources deployment/{target} "
                 "--limits=memory={memory_mi}Mi")),
    ActionType.DELETE_POD: ActionTemplate(
        risk=RiskLevel.LOW,
        expected_outcome="The ReplicaSet recreates the pod on a healthy node.",
        rollback_strategy="None required; the controller reconciles automatically.",
        downtime_seconds=15,
        kubectl="kubectl -n {namespace} delete pod {target}"),
    ActionType.DRAIN_NODE: ActionTemplate(
        risk=RiskLevel.HIGH,
        expected_outcome="Workloads are rescheduled away from the pressured node.",
        rollback_strategy="kubectl uncordon {target}",
        downtime_seconds=120,
        kubectl="kubectl drain {target} --ignore-daemonsets --delete-emptydir-data"),
}


class RemediationPlanner:
    """Turns ranked hypotheses into concrete, parameterised actions."""

    def plan(self, hypotheses: list[Hypothesis], signals: list[Signal],
             snapshot: ClusterSnapshot, service: str | None = None,
             limit: int = 4) -> list[RemediationAction]:
        actions: list[RemediationAction] = []
        seen: set[tuple[ActionType, str]] = set()

        for hyp in hypotheses:
            subject = service or self._subject(hyp, signals)
            if not subject:
                continue
            for action_type in hyp.recommended_action_types:
                key = (action_type, subject)
                if key in seen:
                    continue
                seen.add(key)
                action = self._materialise(action_type, subject, snapshot, hyp)
                if action:
                    actions.append(action)
        return actions[:limit]

    def _materialise(self, action_type: ActionType, service: str,
                     snapshot: ClusterSnapshot,
                     hypothesis: Hypothesis) -> RemediationAction | None:
        template = TEMPLATES[action_type]
        dep = next((d for d in snapshot.deployments if d.name == service), None)
        namespace = dep.namespace if dep else (
            TOPOLOGY[service].namespace if service in TOPOLOGY else "default")
        params: dict[str, object] = {}
        target = service

        if action_type == ActionType.ROLLBACK_DEPLOYMENT:
            if not dep or not dep.previous_revision:
                return None
            params = {"revision": dep.previous_revision,
                      "from_image": dep.image, "current_revision": dep.revision}
        elif action_type == ActionType.SCALE_DEPLOYMENT:
            current = dep.replicas_desired if dep else 2
            params = {"from_replicas": current, "replicas": current + max(2, current // 2)}
        elif action_type == ActionType.INCREASE_MEMORY:
            pods = snapshot.pods_for(service)
            current_limit = next((p.memory_limit_mi for p in pods if p.memory_limit_mi), 512)
            params = {"from_memory_mi": int(current_limit),
                      "memory_mi": int(current_limit * 2)}
        elif action_type == ActionType.DELETE_POD:
            pod = next((p for p in snapshot.pods_for(service) if not p.ready), None)
            if not pod:
                return None
            target, namespace = pod.name, pod.namespace
        elif action_type == ActionType.DRAIN_NODE:
            node = next((n for n in snapshot.nodes if n.conditions), None)
            if not node:
                return None
            target, namespace = node.name, "kube-system"

        affected = impact_chain(service)
        return RemediationAction(
            type=action_type, namespace=namespace, target=target, params=params,
            rationale=f"Addresses: {hypothesis.title} "
                      f"(confidence {hypothesis.confidence:.0%})",
            risk=template.risk,
            expected_outcome=template.expected_outcome,
            rollback_strategy=self._format(template.rollback_strategy, namespace,
                                           target, params),
            blast_radius=(f"{len(affected)} downstream service(s): "
                          f"{', '.join(affected)}" if affected
                          else "No downstream callers."),
            requires_approval=settings.require_approval,
            dry_run=settings.dry_run_actions,
        )

    @staticmethod
    def _subject(hypothesis: Hypothesis, signals: list[Signal]) -> str | None:
        for signal in signals:
            if signal.service and signal.service != "cluster":
                return signal.service
        return None

    @staticmethod
    def _format(template: str, namespace: str, target: str,
                params: dict[str, object]) -> str:
        try:
            return template.format(namespace=namespace, target=target, **params)
        except KeyError:
            return template


class ImpactPredictor:
    """Answers 'what happens if I do this?' before the action runs."""

    def predict(self, action_type: ActionType, service: str,
                snapshot: ClusterSnapshot) -> ImpactPrediction:
        template = TEMPLATES[action_type]
        downstream = impact_chain(service)
        dep = next((d for d in snapshot.deployments if d.name == service), None)
        ready = dep.replicas_ready if dep else 0
        desired = dep.replicas_desired if dep else 0

        side_effects: list[str] = []
        risk = template.risk
        downtime = template.downtime_seconds

        if action_type in (ActionType.RESTART_DEPLOYMENT,
                           ActionType.ROLLBACK_DEPLOYMENT):
            if ready <= 1:
                risk = RiskLevel.HIGH
                downtime = max(downtime, 90)
                side_effects.append(
                    f"Only {ready} replica is ready — a rolling update will drop "
                    f"{service} to zero capacity briefly.")
            else:
                side_effects.append(
                    f"Rolling update keeps {ready - 1} replica(s) serving; "
                    f"in-flight requests on the recycled pod are reset.")
        if action_type == ActionType.ROLLBACK_DEPLOYMENT:
            side_effects.append(
                "Any bug fixes shipped in the current revision are also reverted.")
        if action_type == ActionType.SCALE_DEPLOYMENT:
            side_effects.append(
                "New pods increase load on downstream dependencies "
                f"({', '.join(TOPOLOGY[service].depends_on) if service in TOPOLOGY else 'none'}) "
                "and consume node capacity.")
        if action_type == ActionType.INCREASE_MEMORY:
            side_effects.append(
                "Pods are recreated to apply the new limit; scheduling may fail "
                "if nodes lack the additional memory.")
        if action_type == ActionType.DRAIN_NODE:
            side_effects.append(
                "All pods on the node are evicted simultaneously; PodDisruptionBudgets "
                "may block or slow the drain.")

        if downstream:
            side_effects.append(
                f"Callers may observe elevated errors for ~{downtime}s: "
                f"{', '.join(downstream)}.")

        return ImpactPrediction(
            action_type=action_type, target=service,
            summary=(f"{action_type.value.replace('_', ' ').title()} on {service} "
                     f"({ready}/{desired} replicas ready). {template.expected_outcome}"),
            downstream_services=downstream,
            estimated_downtime_seconds=downtime, risk=risk,
            side_effects=side_effects,
            confidence=0.85 if dep else 0.6)


class ActionExecutor:
    """Executes approved actions. Honours dry-run and never bypasses approval."""

    def __init__(self, dry_run: bool | None = None) -> None:
        self.dry_run = settings.dry_run_actions if dry_run is None else dry_run

    def command_for(self, action: RemediationAction) -> str:
        if (action.namespace == settings.docker_compose_project
                and action.type == ActionType.RESTART_DEPLOYMENT):
            return f"docker start {action.target}"
        template = TEMPLATES[action.type]
        try:
            return template.kubectl.format(
                namespace=action.namespace, target=action.target, **action.params)
        except KeyError:
            return template.kubectl

    async def execute(self, action: RemediationAction) -> tuple[ActionStatus, str]:
        if action.status != ActionStatus.APPROVED:
            return ActionStatus.FAILED, (
                f"Refused: action is {action.status.value}, not approved.")

        command = self.command_for(action)
        if self.dry_run or action.dry_run:
            await asyncio.sleep(0.4)
            return ActionStatus.SUCCEEDED, f"[dry-run] would execute: {command}"

        try:
            result = await self._apply(action)
            return ActionStatus.SUCCEEDED, result
        except Exception as exc:  # noqa: BLE001 - surfaced to the audit trail
            log.exception("action execution failed")
            return ActionStatus.FAILED, f"execution failed: {exc}"

    async def _apply(self, action: RemediationAction) -> str:
        if action.namespace == settings.docker_compose_project:
            if action.type != ActionType.RESTART_DEPLOYMENT:
                raise RuntimeError(
                    f"{action.type.value} is not supported for Docker Compose")
            process = await asyncio.create_subprocess_exec(
                "docker", "start", action.target,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()
            if process.returncode:
                raise RuntimeError(
                    stderr.decode(errors="replace").strip()
                    or f"docker start {action.target} failed")
            return f"started Docker Compose service {action.target}"

        from kubernetes import client, config

        if settings.kube_in_cluster:
            config.load_incluster_config()
        else:
            config.load_kube_config(context=settings.kube_context)
        apps = client.AppsV1Api()
        core = client.CoreV1Api()
        ns, target = action.namespace, action.target

        if action.type == ActionType.SCALE_DEPLOYMENT:
            replicas = int(action.params["replicas"])
            await asyncio.to_thread(
                apps.patch_namespaced_deployment_scale, target, ns,
                {"spec": {"replicas": replicas}})
            return f"scaled {ns}/{target} to {replicas} replicas"

        if action.type == ActionType.RESTART_DEPLOYMENT:
            from datetime import datetime, timezone

            stamp = datetime.now(timezone.utc).isoformat()
            await asyncio.to_thread(
                apps.patch_namespaced_deployment, target, ns,
                {"spec": {"template": {"metadata": {"annotations": {
                    "kubectl.kubernetes.io/restartedAt": stamp}}}}})
            return f"restarted {ns}/{target}"

        if action.type == ActionType.INCREASE_MEMORY:
            memory = f"{int(action.params['memory_mi'])}Mi"
            await asyncio.to_thread(
                apps.patch_namespaced_deployment, target, ns,
                {"spec": {"template": {"spec": {"containers": [
                    {"name": target, "resources": {"limits": {"memory": memory}}}]}}}})
            return f"set memory limit of {ns}/{target} to {memory}"

        if action.type == ActionType.DELETE_POD:
            await asyncio.to_thread(core.delete_namespaced_pod, target, ns)
            return f"deleted pod {ns}/{target}"

        if action.type == ActionType.ROLLBACK_DEPLOYMENT:
            # Rollback is intentionally delegated to kubectl semantics.
            raise RuntimeError(
                "rollback requires `kubectl rollout undo`; run: "
                f"kubectl -n {ns} rollout undo deployment/{target}")

        if action.type == ActionType.DRAIN_NODE:
            await asyncio.to_thread(
                core.patch_node, target, {"spec": {"unschedulable": True}})
            return f"cordoned node {target} (eviction must be completed by an operator)"

        raise RuntimeError(f"unsupported action type {action.type}")


SIGNAL_TO_ACTION_HINT: dict[SignalType, ActionType] = {
    SignalType.OOM_KILLED: ActionType.INCREASE_MEMORY,
    SignalType.CRASH_LOOP: ActionType.ROLLBACK_DEPLOYMENT,
    SignalType.IMAGE_PULL_ERROR: ActionType.ROLLBACK_DEPLOYMENT,
    SignalType.REPLICA_SHORTFALL: ActionType.SCALE_DEPLOYMENT,
    SignalType.NODE_PRESSURE: ActionType.DRAIN_NODE,
}
