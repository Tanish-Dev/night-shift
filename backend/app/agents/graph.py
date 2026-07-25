"""The SRE Copilot investigation workflow.

    triage → collect → correlate → hypothesise → recommend → respond

`triage` may short-circuit straight to `respond` for pure explain requests that
need no telemetry. Built on LangGraph, with a sequential fallback runner so the
service still starts if LangGraph is unavailable.
"""

from __future__ import annotations

import logging
import time

from ..collectors.registry import TelemetryGateway, get_gateway
from ..models.domain import (
    ExplanationLevel,
    Intent,
    Investigation,
)
from .nodes import InvestigationNodes
from .state import AgentState, initial_state

log = logging.getLogger(__name__)


#: Tokens that mark a question as containing pasted output to explain rather
#: than a question about the live cluster.
_PASTED_ARTEFACT_MARKERS = ("\n", "apiVersion:", "kind:", "Error:", "error:",
                            "Warning ", "Exit Code", "exit code", "Traceback",
                            "$ kubectl", "NAME  ", "0/1", "1/1")


def _route_after_triage(state: AgentState) -> str:
    """Only questions containing pasted output skip telemetry collection.

    Anything phrased as a question about the cluster must be answered from
    evidence, so it always goes through the full analysis path.
    """
    if state.get("intent") != Intent.EXPLAIN or state.get("service"):
        return "collect"
    question = state.get("question", "")
    is_pasted = any(marker in question for marker in _PASTED_ARTEFACT_MARKERS)
    return "respond" if is_pasted else "collect"


class InvestigationWorkflow:
    """Compiles and runs the agent graph."""

    def __init__(self, gateway: TelemetryGateway | None = None) -> None:
        self.gateway = gateway or get_gateway()
        self.nodes = InvestigationNodes(self.gateway)
        self._graph = self._compile()

    def _compile(self):
        try:
            from langgraph.graph import END, START, StateGraph
        except ImportError:  # pragma: no cover - fallback path
            log.warning("langgraph unavailable; using sequential runner")
            return None

        builder = StateGraph(AgentState)
        builder.add_node("triage", self.nodes.triage)
        builder.add_node("collect", self.nodes.collect)
        builder.add_node("correlate", self.nodes.correlate)
        builder.add_node("hypothesise", self.nodes.hypothesise)
        builder.add_node("recommend", self.nodes.recommend)
        builder.add_node("respond", self.nodes.respond)

        builder.add_edge(START, "triage")
        builder.add_conditional_edges("triage", _route_after_triage,
                                      {"collect": "collect", "respond": "respond"})
        builder.add_edge("collect", "correlate")
        builder.add_edge("correlate", "hypothesise")
        builder.add_edge("hypothesise", "recommend")
        builder.add_edge("recommend", "respond")
        builder.add_edge("respond", END)
        return builder.compile()

    # -- execution ------------------------------------------------------
    async def run(self, question: str,
                  explanation_level: ExplanationLevel = ExplanationLevel.TECHNICAL,
                  history: list[dict[str, str]] | None = None) -> Investigation:
        started = time.perf_counter()
        state = initial_state(question, explanation_level, history)

        if self._graph is not None:
            final: AgentState = await self._graph.ainvoke(state)
        else:
            final = await self._run_sequential(state)

        return self._to_investigation(final, started)

    async def _run_sequential(self, state: AgentState) -> AgentState:
        state.update(await self.nodes.triage(state))
        if _route_after_triage(state) == "collect":
            for node in (self.nodes.collect, self.nodes.correlate,
                         self.nodes.hypothesise, self.nodes.recommend):
                state.update(await node(state))
        state.update(await self.nodes.respond(state))
        return state

    async def stream(self, question: str,
                     explanation_level: ExplanationLevel = ExplanationLevel.TECHNICAL,
                     history: list[dict[str, str]] | None = None):
        """Yields (node_name, partial_state) as the investigation progresses.

        Powers the live 'war room' view — the UI shows each step as it lands.
        """
        started = time.perf_counter()
        state = initial_state(question, explanation_level, history)

        if self._graph is None:
            state.update(await self.nodes.triage(state))
            yield "triage", dict(state)
            if _route_after_triage(state) == "collect":
                for name, node in (("collect", self.nodes.collect),
                                   ("correlate", self.nodes.correlate),
                                   ("hypothesise", self.nodes.hypothesise),
                                   ("recommend", self.nodes.recommend)):
                    state.update(await node(state))
                    yield name, dict(state)
            state.update(await self.nodes.respond(state))
            yield "respond", dict(state)
        else:
            async for chunk in self._graph.astream(state):
                for node_name, update in chunk.items():
                    state.update(update)
                    yield node_name, dict(state)

        yield "complete", self._to_investigation(state, started).model_dump(mode="json")

    # -- mapping ----------------------------------------------------------
    @staticmethod
    def _to_investigation(state: AgentState, started: float) -> Investigation:
        return Investigation(
            question=state.get("question", ""),
            intent=state.get("intent", Intent.INVESTIGATE),
            service=state.get("service"),
            namespace=state.get("namespace", "shop"),
            explanation_level=state.get("explanation_level",
                                        ExplanationLevel.TECHNICAL),
            answer=state.get("answer", ""),
            summary=state.get("summary", ""),
            confidence=state.get("confidence", 0.0),
            signals=state.get("signals", []),
            evidence=state.get("evidence", []),
            timeline=state.get("timeline", []),
            hypotheses=state.get("hypotheses", []),
            actions=state.get("actions", []),
            dependency_graph=state.get("dependency_graph"),
            steps=state.get("steps", []),
            duration_ms=int((time.perf_counter() - started) * 1000),
            llm_used=state.get("llm_used", False),
        )


_workflow: InvestigationWorkflow | None = None


def get_workflow() -> InvestigationWorkflow:
    global _workflow
    if _workflow is None:
        _workflow = InvestigationWorkflow()
    return _workflow
