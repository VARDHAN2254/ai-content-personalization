"""Pydantic v2 models synced with contracts/agent-schemas/*.json (BACK-02B)."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

LearningLevel = Literal["beginner", "intermediate", "advanced"]
ExplanationStyle = Literal[
    "concise", "step_by_step", "analogy_rich", "socratic", "example_driven"
]
ContentLength = Literal["short", "medium", "long"]
SourceType = Literal["topic", "document"]
ValidationOverallStatus = Literal["passed", "passed_with_warnings", "failed"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NormalizedObjective(_StrictModel):
    objective_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=240)
    priority: Literal["required", "optional"]


class TargetWordRange(_StrictModel):
    min_words: int = Field(ge=100)
    max_words: int = Field(ge=150, le=4000)


class PreferenceAnalysisOutput(_StrictModel):
    effective_level: LearningLevel
    explanation_style: ExplanationStyle
    preferred_language: str = Field(min_length=2, max_length=16)
    target_length: ContentLength
    target_word_range: TargetWordRange | None = None
    complexity_score: int = Field(ge=1, le=5)
    vocabulary_guidance: list[str] = Field(min_length=1, max_length=10)
    normalized_objectives: list[NormalizedObjective] = Field(max_length=10)
    example_style_hint: str = Field(min_length=1, max_length=300)


class LessonSection(_StrictModel):
    section_index: int = Field(ge=0)
    heading: str = Field(min_length=1, max_length=300)
    body_markdown: str = Field(min_length=1, max_length=15000)
    key_takeaways: list[str] = Field(max_length=8)
    examples: list[str] = Field(max_length=6)
    source_section_indices: list[int]


class PreservedObjective(_StrictModel):
    objective_id: str = Field(min_length=1, max_length=64)
    section_indices: list[int] = Field(min_length=1)


class AdaptationOutput(_StrictModel):
    lesson_title: str = Field(min_length=1, max_length=300)
    sections: list[LessonSection] = Field(min_length=1, max_length=30)
    preserved_objectives: list[PreservedObjective]
    assumptions_or_notes: list[str] | None = Field(default=None, max_length=10)


class ValidationCheck(_StrictModel):
    check_name: str = Field(min_length=1, max_length=100)
    kind: Literal["deterministic", "ai_assisted"]
    passed: bool
    severity: Literal["info", "warning", "error"]
    message: str = Field(min_length=1, max_length=400)


class UnsupportedClaim(_StrictModel):
    section_index: int = Field(ge=0)
    excerpt: str = Field(max_length=400)
    reason: str = Field(max_length=400)
    severity: Literal["low", "high"]


class ValidationOutput(_StrictModel):
    workflow_run_id: UUID
    attempt_number: int = Field(ge=1, le=2)
    overall_status: ValidationOverallStatus
    objective_coverage_score: float | None = Field(default=None, ge=0.0, le=1.0)
    source_consistency_score: float | None = Field(default=None, ge=0.0, le=1.0)
    difficulty_alignment_score: float | None = Field(default=None, ge=0.0, le=1.0)
    checks: list[ValidationCheck] = Field(min_length=1)
    unsupported_claims: list[UnsupportedClaim]
    revision_instructions: list[str] = Field(max_length=10)
    safety_block: bool = False
    disclaimer: str = Field(min_length=10, max_length=300)


class PreferenceSnapshot(_StrictModel):
    learning_level: LearningLevel
    explanation_style: ExplanationStyle
    preferred_language: str = Field(max_length=16)
    content_length: ContentLength
    learning_objectives: list[str] = Field(max_length=10)


class DeliveryOutput(_StrictModel):
    lesson_title: str = Field(min_length=1, max_length=300)
    content_markdown: str = Field(min_length=1, max_length=100_000)
    structured_sections: list[LessonSection] = Field(min_length=1)
    preference_snapshot: PreferenceSnapshot
    revision_count: int = Field(ge=0, le=1)
    validation_status: Literal["passed", "passed_with_warnings"]
    warning_notice: str | None = Field(default=None, max_length=400)


class RecommendedPreferenceChanges(_StrictModel):
    learning_level: LearningLevel | None = None
    explanation_style: ExplanationStyle | None = None
    content_length: ContentLength | None = None


class FeedbackAnalysisOutput(_StrictModel):
    has_recommendation: bool
    summary: str = Field(min_length=1, max_length=600)
    recommended_changes: RecommendedPreferenceChanges
    rationale: str | None = Field(default=None, max_length=600)
    confidence: float = Field(ge=0.0, le=1.0)
    requires_user_confirmation: Literal[True] = True
