"""Agent state passed between graph nodes."""

from __future__ import annotations

from typing import Any, TypedDict

from ..models.domain import (
    ClusterSnapshot,
    Evidence,
    ExplanationLevel,
    Hypothesis,
    Intent,
    LogEntry,
    MetricSeries,
    RemediationAction,
    Signal,
    TimelineEvent,
    Trace,
)


class AgentState(TypedDict, total=False):
    """Mutable working set for one investigation run."""

    # -- input
    question: str
    explanation_level: ExplanationLevel
    history: list[dict[str, str]]

    # -- triage output
    intent: Intent
    service: str | None
    namespace: str
    window_minutes: int
    needs: list[str]
    restated_question: str

    # -- collected telemetry
    snapshot: ClusterSnapshot | None
    metrics: list[MetricSeries]
    logs: list[LogEntry]
    traces: list[Trace]

    # -- analysis
    evidence: list[Evidence]
    signals: list[Signal]
    timeline: list[TimelineEvent]
    hypotheses: list[Hypothesis]
    actions: list[RemediationAction]
    dependency_graph: Any

    # -- output
    answer: str
    summary: str
    confidence: float
    steps: list[dict[str, Any]]
    llm_used: bool
    errors: list[str]


def initial_state(question: str, explanation_level: ExplanationLevel,
                  history: list[dict[str, str]] | None = None) -> AgentState:
    return AgentState(
        question=question, explanation_level=explanation_level,
        history=history or [], intent=Intent.INVESTIGATE, service=None,
        namespace="shop", window_minutes=60,
        needs=["cluster", "metrics", "logs", "traces"], restated_question=question,
        snapshot=None, metrics=[], logs=[], traces=[], evidence=[], signals=[],
        timeline=[], hypotheses=[], actions=[], dependency_graph=None,
        answer="", summary="", confidence=0.0, steps=[], llm_used=False, errors=[],
    )
