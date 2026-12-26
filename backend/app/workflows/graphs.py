"""Independent LangGraph workflows for personalization_graph and feedback_graph."""

from typing import Literal, Protocol, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.schemas import (
    AdaptationOutput,
    DeliveryOutput,
    FeedbackAnalysisOutput,
    PreferenceAnalysisOutput,
    SourceType,
    ValidationOutput,
)

MAX_VALIDATION_REVISIONS = 1


class PersonalizationState(TypedDict, total=False):
    """State passed across Workflow A (personalization_graph) nodes."""

    workflow_run_id: UUID
    lesson_id: UUID
    source_type: SourceType
    revision_count: int
    workflow_step: str
    preference: PreferenceAnalysisOutput
    baseline_ready: bool
    baseline_title: str
    baseline_markdown: str
    baseline_sections_json: list[dict[str, object]]
    draft: AdaptationOutput
    validation: ValidationOutput
    delivery: DeliveryOutput
    delivery_agent_run_id: UUID | None
    validation_agent_run_id: UUID | None
    terminal_status: Literal["completed", "failed", "timed_out", "cancelled"]
    error_code: str | None


class PersonalizationNodeFn(Protocol):
    """Protocol matching LangGraph's _Node(state) signature for mypy strict checks."""

    def __call__(self, state: PersonalizationState) -> PersonalizationState: ...


class FeedbackState(TypedDict, total=False):
    """State passed across Workflow B (feedback_graph) — strictly independent."""

    workflow_run_id: UUID
    lesson_id: UUID
    feedback_id: UUID
    difficulty_rating: int
    clarity_rating: int
    usefulness_rating: int
    written_feedback: str | None
    analysis: FeedbackAnalysisOutput
    terminal_status: Literal["completed", "failed"]


class FeedbackNodeFn(Protocol):
    """Protocol matching LangGraph's _Node(state) signature for feedback_graph."""

    def __call__(self, state: FeedbackState) -> FeedbackState: ...


def route_after_validation(
    state: PersonalizationState,
) -> Literal["deliver", "revise", "fail"]:
    """Strict non-downgrade gate: failed validation NEVER converts to passed_with_warnings."""
    if state.get("terminal_status") in {"cancelled", "timed_out", "failed"}:
        return "fail"
    validation = state.get("validation")
    if validation is None:
        return "fail"
    if validation.overall_status in {"passed", "passed_with_warnings"}:
        return "deliver"
    if validation.safety_block:
        return "fail"
    if state.get("revision_count", 0) < MAX_VALIDATION_REVISIONS:
        return "revise"
    return "fail"


def _preference_node(state: PersonalizationState) -> PersonalizationState:
    return {**state, "workflow_step": "analyzing_preferences"}


def _prepare_baseline_node(state: PersonalizationState) -> PersonalizationState:
    return {**state, "workflow_step": "preparing_baseline"}


def _adaptation_node(state: PersonalizationState) -> PersonalizationState:
    return {**state, "workflow_step": "adapting"}


def _validation_node(state: PersonalizationState) -> PersonalizationState:
    return {**state, "workflow_step": "validating"}


def _revise_node(state: PersonalizationState) -> PersonalizationState:
    return {
        **state,
        "workflow_step": "revising",
        "revision_count": state.get("revision_count", 0) + 1,
    }


def _fail_node(state: PersonalizationState) -> PersonalizationState:
    if state.get("terminal_status") in {"cancelled", "timed_out"}:
        return state
    return {
        **state,
        "workflow_step": "failed",
        "terminal_status": "failed",
        "error_code": state.get("error_code") or "VALIDATION_FAILED",
    }


def _deliver_node(state: PersonalizationState) -> PersonalizationState:
    return {**state, "workflow_step": "delivering", "terminal_status": "completed"}


def _feedback_analyze_node(state: FeedbackState) -> FeedbackState:
    """Placeholder node implemented in Phase 6 (never mutates learner_profiles)."""
    return {**state, "terminal_status": "completed"}


def build_personalization_graph(
    *,
    preference_node: PersonalizationNodeFn | None = None,
    prepare_baseline_node: PersonalizationNodeFn | None = None,
    adaptation_node: PersonalizationNodeFn | None = None,
    validation_node: PersonalizationNodeFn | None = None,
    revise_node: PersonalizationNodeFn | None = None,
    delivery_node: PersonalizationNodeFn | None = None,
    fail_node: PersonalizationNodeFn | None = None,
) -> CompiledStateGraph[
    PersonalizationState, None, PersonalizationState, PersonalizationState
]:
    """Compile Workflow A (Mode A & Mode B shared pipeline)."""
    graph: StateGraph[
        PersonalizationState, None, PersonalizationState, PersonalizationState
    ] = StateGraph(PersonalizationState)
    graph.add_node("preference_agent", preference_node or _preference_node)
    graph.add_node("prepare_baseline", prepare_baseline_node or _prepare_baseline_node)
    graph.add_node("adaptation_agent", adaptation_node or _adaptation_node)
    graph.add_node("validation_agent", validation_node or _validation_node)
    graph.add_node("revise", revise_node or _revise_node)
    graph.add_node("delivery_agent", delivery_node or _deliver_node)
    graph.add_node("fail", fail_node or _fail_node)

    graph.add_edge(START, "preference_agent")
    graph.add_edge("preference_agent", "prepare_baseline")
    graph.add_edge("prepare_baseline", "adaptation_agent")
    graph.add_edge("adaptation_agent", "validation_agent")
    graph.add_conditional_edges(
        "validation_agent",
        route_after_validation,
        {"deliver": "delivery_agent", "revise": "revise", "fail": "fail"},
    )
    graph.add_edge("revise", "adaptation_agent")
    graph.add_edge("delivery_agent", END)
    graph.add_edge("fail", END)
    return graph.compile()


def build_feedback_graph(
    *,
    feedback_node: FeedbackNodeFn | None = None,
) -> CompiledStateGraph[FeedbackState, None, FeedbackState, FeedbackState]:
    """Compile independent Workflow B (feedback_graph)."""
    graph: StateGraph[FeedbackState, None, FeedbackState, FeedbackState] = StateGraph(
        FeedbackState
    )
    graph.add_node("feedback_agent", feedback_node or _feedback_analyze_node)
    graph.add_edge(START, "feedback_agent")
    graph.add_edge("feedback_agent", END)
    return graph.compile()
