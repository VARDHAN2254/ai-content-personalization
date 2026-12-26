"""Unit tests for BACK-05 LangGraph skeletons, MockLLMClient, and validation safety gates."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.agents.schemas import (
    FeedbackAnalysisOutput,
    PreferenceAnalysisOutput,
    ValidationCheck,
    ValidationOutput,
)
from app.ai.client import PromptBundle
from app.ai.mock_client import MockLLMClient
from app.workflows.graphs import (
    build_feedback_graph,
    build_personalization_graph,
    route_after_validation,
)


def _validation(status: str, *, safety_block: bool = False) -> ValidationOutput:
    return ValidationOutput(
        workflow_run_id=uuid4(),
        attempt_number=1,
        overall_status=status,  # type: ignore[arg-type]
        checks=[
            ValidationCheck(
                check_name="schema_check",
                kind="deterministic",
                passed=(status != "failed"),
                severity="error" if status == "failed" else "info",
                message="Check result.",
            )
        ],
        unsupported_claims=[],
        revision_instructions=[],
        safety_block=safety_block,
        disclaimer="Automated validation does not guarantee factual correctness.",
    )


def test_failed_validation_never_converts_to_warning_and_respects_retry_cap() -> None:
    assert (
        route_after_validation({"validation": _validation("passed"), "revision_count": 0})
        == "deliver"
    )
    assert (
        route_after_validation(
            {"validation": _validation("passed_with_warnings"), "revision_count": 0}
        )
        == "deliver"
    )
    assert (
        route_after_validation({"validation": _validation("failed"), "revision_count": 0})
        == "revise"
    )
    assert (
        route_after_validation({"validation": _validation("failed"), "revision_count": 1})
        == "fail"
    )
    assert (
        route_after_validation(
            {"validation": _validation("failed", safety_block=True), "revision_count": 0}
        )
        == "fail"
    )


def test_mock_llm_client_returns_validated_structured_output() -> None:
    sample = PreferenceAnalysisOutput(
        effective_level="beginner",
        explanation_style="analogy_rich",
        preferred_language="en",
        target_length="short",
        complexity_score=2,
        vocabulary_guidance=["Define jargon before use"],
        normalized_objectives=[],
        example_style_hint="Use everyday analogies",
    )
    client = MockLLMClient({PreferenceAnalysisOutput: sample})
    result = client.generate_structured(
        prompt_bundle=PromptBundle(system_instructions="sys", untrusted_data="topic"),
        response_model=PreferenceAnalysisOutput,
    )
    assert result.provider == "mock"
    assert result.input_tokens == 0
    assert result.parsed_output.effective_level == "beginner"


def test_feedback_agent_schema_forbids_silent_auto_confirmation() -> None:
    with pytest.raises(ValidationError):
        FeedbackAnalysisOutput(
            has_recommendation=True,
            summary="Too easy.",
            recommended_changes={"learning_level": "intermediate"},  # type: ignore[arg-type]
            confidence=0.8,
            requires_user_confirmation=False,  # type: ignore[arg-type]
        )


def test_separate_graphs_compile_cleanly() -> None:
    assert build_personalization_graph() is not None
    fb_graph = build_feedback_graph()
    out = fb_graph.invoke(
        {"workflow_run_id": uuid4(), "lesson_id": uuid4(), "feedback_id": uuid4()}
    )
    assert out["terminal_status"] == "completed"
