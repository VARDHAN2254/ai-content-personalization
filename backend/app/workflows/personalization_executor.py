"""Executes claimed Mode A personalization jobs via LangGraph & durable job_runner."""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.agents.mode_a_agents import (
    VALIDATION_DISCLAIMER,
    run_adaptation_agent,
    run_baseline_generator,
    run_delivery_agent,
    run_preference_agent,
    run_validation_agent,
)
from app.agents.schemas import PreferenceSnapshot
from app.ai.client import LLMClient
from app.models.entities import AgentRun, LearnerProfile, Lesson
from app.workflows.graphs import PersonalizationState, build_personalization_graph
from app.workflows.job_runner import (
    ClaimedJob,
    claim_next_job,
    is_cancel_requested,
    mark_job_cancelled,
    persist_completed_lesson_tx,
    persist_failed_validation_tx,
    schedule_retry_or_fail,
    update_job_step,
)


class _LeaseLostError(RuntimeError):
    """Raised internally when CAS lease_token check fails (zombie worker abort)."""


class _JobCancelledError(RuntimeError):
    """Raised internally when cooperative cancellation is detected."""


class _WorkflowTimeoutError(TimeoutError):
    """Raised internally when total workflow wall-clock deadline is exceeded."""


def _record_agent_run(
    *,
    db: Session,
    lesson_id: UUID,
    workflow_run_id: UUID,
    agent_name: str,
    status: str,
    attempt_number: int,
    model_provider: str | None = None,
    model_id: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    latency_ms: int = 0,
    output_summary: dict[str, Any] | None = None,
    error_code: str | None = None,
) -> UUID:
    now = datetime.now(UTC)
    run = AgentRun(
        lesson_id=lesson_id,
        feedback_id=None,
        workflow_run_id=workflow_run_id,
        agent_name=agent_name,
        status=status,
        attempt_number=attempt_number,
        model_provider=model_provider,
        model_id=model_id,
        input_tokens=max(0, input_tokens),
        output_tokens=max(0, output_tokens),
        estimated_cost_usd=Decimal(f"{max(0.0, estimated_cost_usd):.6f}"),
        latency_ms=max(0, latency_ms),
        output_summary=output_summary,
        error_code=error_code,
        started_at=now,
        completed_at=now,
    )
    db.add(run)
    db.commit()
    return run.id


def _effective_preferences(
    profile: LearnerProfile | None, overrides: dict[str, Any] | None
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "learning_level": profile.learning_level if profile else "beginner",
        "explanation_style": profile.explanation_style if profile else "step_by_step",
        "preferred_language": profile.preferred_language if profile else "en",
        "content_length": profile.content_length if profile else "medium",
        "learning_objectives": list(profile.learning_objectives) if profile else [],
    }
    if overrides:
        for key in (
            "learning_level",
            "explanation_style",
            "preferred_language",
            "content_length",
            "learning_objectives",
        ):
            val = overrides.get(key)
            if val is not None:
                base[key] = val
    return base


def execute_claimed_personalization_job(
    *,
    db_factory: sessionmaker[Session],
    job: ClaimedJob,
    llm_client_factory: Callable[[Lesson, dict[str, Any], UUID], LLMClient],
    preference_overrides: dict[str, Any] | None = None,
    llm_timeout_s: int = 45,
    workflow_timeout_s: int = 120,
) -> str:
    """Execute one claimed Mode A personalization job through LangGraph with CAS guards."""
    if job.lesson_id is None:
        with db_factory() as db:
            schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=None,
                error_code="INVALID_JOB_TARGET",
                error_message="Personalization job missing lesson target.",
                retryable=False,
            )
        return "failed"

    lesson_id = job.lesson_id
    deadline = time.monotonic() + workflow_timeout_s

    with db_factory() as db:
        lesson = db.get(Lesson, lesson_id)
        if lesson is None:
            schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=None,
                error_code="LESSON_NOT_FOUND",
                error_message="Lesson no longer exists.",
                retryable=False,
            )
            return "failed"
        profile = (
            db.query(LearnerProfile)
            .filter(LearnerProfile.user_id == job.owner_user_id)
            .one_or_none()
        )
        eff_prefs = _effective_preferences(profile, preference_overrides)
        topic_input = lesson.topic_input or lesson.title
        existing_baseline_md = lesson.baseline_content
        existing_baseline_sections = lesson.baseline_sections_json
        lesson_source_type = lesson.source_type
        title_hint = lesson.title
        llm_client = llm_client_factory(lesson, eff_prefs, job.workflow_run_id)

    def _guard_step(step: str) -> None:
        if time.monotonic() > deadline:
            raise _WorkflowTimeoutError(f"Workflow exceeded {workflow_timeout_s}s deadline.")
        with db_factory() as db:
            if is_cancel_requested(db=db, job_id=job.id, lease_token=job.lease_token):
                raise _JobCancelledError()
            ok = update_job_step(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                workflow_step=step,
                lesson_id=lesson_id,
            )
            if not ok:
                raise _LeaseLostError(f"Lost worker lease before step '{step}'.")

    def _pref_node(state: PersonalizationState) -> PersonalizationState:
        _guard_step("analyzing_preferences")
        res = run_preference_agent(
            llm_client=llm_client,
            topic=topic_input,
            learning_objectives=list(eff_prefs["learning_objectives"]),
            preferences=eff_prefs,
            timeout_s=llm_timeout_s,
        )
        with db_factory() as db:
            _record_agent_run(
                db=db,
                lesson_id=lesson_id,
                workflow_run_id=job.workflow_run_id,
                agent_name="preference_agent",
                status="succeeded",
                attempt_number=1,
                model_provider=res.provider,
                model_id=res.model_id,
                input_tokens=res.input_tokens,
                output_tokens=res.output_tokens,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=res.latency_ms,
                output_summary={
                    "effective_level": res.parsed_output.effective_level,
                    "style": res.parsed_output.explanation_style,
                    "objectives_count": len(res.parsed_output.normalized_objectives),
                },
            )
        return {**state, "workflow_step": "analyzing_preferences", "preference": res.parsed_output}

    def _baseline_node(state: PersonalizationState) -> PersonalizationState:
        _guard_step("preparing_baseline")
        if existing_baseline_md:
            secs = (
                list(existing_baseline_sections)
                if isinstance(existing_baseline_sections, list)
                else []
            )
            return {
                **state,
                "workflow_step": "preparing_baseline",
                "baseline_ready": True,
                "baseline_title": title_hint,
                "baseline_markdown": existing_baseline_md,
                "baseline_sections_json": secs,
            }
        pref = state["preference"]
        res = run_baseline_generator(
            llm_client=llm_client,
            topic=topic_input,
            title_hint=title_hint,
            normalized_objectives=pref.normalized_objectives,
            timeout_s=llm_timeout_s,
        )
        return {
            **state,
            "workflow_step": "preparing_baseline",
            "baseline_ready": True,
            "baseline_title": res.parsed_output.title,
            "baseline_markdown": res.parsed_output.baseline_markdown,
            "baseline_sections_json": [s.model_dump() for s in res.parsed_output.sections],
        }

    def _adapt_node(state: PersonalizationState) -> PersonalizationState:
        _guard_step("adapting")
        rev_count = state.get("revision_count", 0)
        attempt_num = min(rev_count + 1, 2)
        prev_val = state.get("validation")
        rev_notes = prev_val.revision_instructions if prev_val else None
        res = run_adaptation_agent(
            llm_client=llm_client,
            baseline_markdown=state["baseline_markdown"],
            preference=state["preference"],
            revision_instructions=rev_notes,
            timeout_s=llm_timeout_s,
        )
        with db_factory() as db:
            _record_agent_run(
                db=db,
                lesson_id=lesson_id,
                workflow_run_id=job.workflow_run_id,
                agent_name="adaptation_agent",
                status="succeeded",
                attempt_number=attempt_num,
                model_provider=res.provider,
                model_id=res.model_id,
                input_tokens=res.input_tokens,
                output_tokens=res.output_tokens,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=res.latency_ms,
                output_summary={
                    "sections_count": len(res.parsed_output.sections),
                    "preserved_objectives": len(res.parsed_output.preserved_objectives),
                },
            )
        return {**state, "workflow_step": "adapting", "draft": res.parsed_output}

    def _validate_node(state: PersonalizationState) -> PersonalizationState:
        _guard_step("validating")
        attempt_num = min(state.get("revision_count", 0) + 1, 2)
        source_sec_count = (
            len(state.get("baseline_sections_json", []))
            if lesson_source_type == "document"
            else None
        )
        res = run_validation_agent(
            llm_client=llm_client,
            workflow_run_id=job.workflow_run_id,
            attempt_number=attempt_num,
            topic_input=state.get("baseline_markdown") or topic_input,
            preference=state["preference"],
            draft=state["draft"],
            source_section_count=source_sec_count,
            timeout_s=llm_timeout_s,
        )
        with db_factory() as db:
            val_run_id = _record_agent_run(
                db=db,
                lesson_id=lesson_id,
                workflow_run_id=job.workflow_run_id,
                agent_name="validation_agent",
                status="succeeded",
                attempt_number=attempt_num,
                model_provider=res.provider,
                model_id=res.model_id,
                input_tokens=res.input_tokens,
                output_tokens=res.output_tokens,
                estimated_cost_usd=res.estimated_cost_usd,
                latency_ms=res.latency_ms,
                output_summary={
                    "overall_status": res.parsed_output.overall_status,
                    "safety_block": res.parsed_output.safety_block,
                    "checks_count": len(res.parsed_output.checks),
                },
            )
        return {
            **state,
            "workflow_step": "validating",
            "validation": res.parsed_output,
            "validation_agent_run_id": val_run_id,
        }

    def _revise_node(state: PersonalizationState) -> PersonalizationState:
        _guard_step("revising")
        return {
            **state,
            "workflow_step": "revising",
            "revision_count": state.get("revision_count", 0) + 1,
        }

    def _deliver_node(state: PersonalizationState) -> PersonalizationState:
        _guard_step("delivering")
        pref = state["preference"]
        snap = PreferenceSnapshot(
            learning_level=pref.effective_level,
            explanation_style=pref.explanation_style,
            preferred_language=pref.preferred_language,
            content_length=pref.target_length,
            learning_objectives=[o.text[:200] for o in pref.normalized_objectives][:10],
        )
        delivery = run_delivery_agent(
            draft=state["draft"],
            validation=state["validation"],
            preference_snapshot=snap,
            revision_count=state.get("revision_count", 0),
        )
        with db_factory() as db:
            deliv_run_id = _record_agent_run(
                db=db,
                lesson_id=lesson_id,
                workflow_run_id=job.workflow_run_id,
                agent_name="delivery_agent",
                status="succeeded",
                attempt_number=1,
                model_provider="deterministic",
                model_id="delivery-formatter-v1",
                output_summary={"validation_status": delivery.validation_status},
            )
        return {
            **state,
            "workflow_step": "delivering",
            "delivery": delivery,
            "delivery_agent_run_id": deliv_run_id,
            "terminal_status": "completed",
        }

    def _fail_node(state: PersonalizationState) -> PersonalizationState:
        return {
            **state,
            "workflow_step": "failed",
            "terminal_status": "failed",
            "error_code": "VALIDATION_FAILED",
        }

    graph = build_personalization_graph(
        preference_node=_pref_node,
        prepare_baseline_node=_baseline_node,
        adaptation_node=_adapt_node,
        validation_node=_validate_node,
        revise_node=_revise_node,
        delivery_node=_deliver_node,
        fail_node=_fail_node,
    )

    initial_state: PersonalizationState = {
        "workflow_run_id": job.workflow_run_id,
        "lesson_id": lesson_id,
        "source_type": "document" if lesson_source_type == "document" else "topic",
        "revision_count": 0,
        "workflow_step": "pending",
    }

    try:
        raw_state = graph.invoke(initial_state)
        if not isinstance(raw_state, dict):
            raise RuntimeError("Workflow graph returned non-dict terminal state.")
        final_state = cast(PersonalizationState, raw_state)
    except _LeaseLostError:
        return "lease_lost"
    except _JobCancelledError:
        with db_factory() as db:
            mark_job_cancelled(
                db=db, job_id=job.id, lease_token=job.lease_token, lesson_id=lesson_id
            )
        return "cancelled"
    except (_WorkflowTimeoutError, TimeoutError):
        with db_factory() as db:
            status = schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=lesson_id,
                error_code="WORKFLOW_TIMEOUT",
                error_message="Content generation timed out.",
                retryable=True,
                terminal_status="timed_out",
            )
        return status or "lease_lost"
    except ValidationError:
        with db_factory() as db:
            schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=lesson_id,
                error_code="AI_OUTPUT_SCHEMA_INVALID",
                error_message="Model output failed structured schema validation.",
                retryable=False,
            )
        return "failed"
    except Exception:
        with db_factory() as db:
            status = schedule_retry_or_fail(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=lesson_id,
                error_code="AI_PROVIDER_ERROR",
                error_message="Temporary error while generating lesson content.",
                retryable=True,
            )
        return status or "lease_lost"

    validation = final_state.get("validation")
    if (
        final_state.get("terminal_status") == "completed"
        and "delivery" in final_state
        and validation is not None
    ):
        delivery = final_state["delivery"]
        with db_factory() as db:
            pv = persist_completed_lesson_tx(
                db=db,
                job_id=job.id,
                lease_token=job.lease_token,
                lesson_id=lesson_id,
                workflow_run_id=job.workflow_run_id,
                lesson_title=delivery.lesson_title,
                baseline_content=final_state.get("baseline_markdown"),
                baseline_sections_json=final_state.get("baseline_sections_json"),
                content_markdown=delivery.content_markdown,
                structured_sections=[s.model_dump() for s in delivery.structured_sections],
                preference_snapshot=delivery.preference_snapshot.model_dump(),
                revision_count=delivery.revision_count,
                delivery_agent_run_id=final_state.get("delivery_agent_run_id"),
                validation_agent_run_id=final_state.get("validation_agent_run_id"),
                validation_attempt_number=validation.attempt_number,
                validation_overall_status=validation.overall_status,
                objective_coverage_score=validation.objective_coverage_score,
                source_consistency_score=validation.source_consistency_score,
                difficulty_alignment_score=validation.difficulty_alignment_score,
                validation_checks=[c.model_dump() for c in validation.checks],
                unsupported_claims=[u.model_dump() for u in validation.unsupported_claims],
                disclaimer=validation.disclaimer,
            )
            if pv is None:
                return "cancelled"
        return "completed"

    # Strict non-downgrade failure path: never expose rejected draft bodies or canary text.
    with db_factory() as db:
        ok = persist_failed_validation_tx(
            db=db,
            job_id=job.id,
            lease_token=job.lease_token,
            lesson_id=lesson_id,
            workflow_run_id=job.workflow_run_id,
            validation_agent_run_id=final_state.get("validation_agent_run_id"),
            validation_attempt_number=validation.attempt_number if validation else 1,
            objective_coverage_score=validation.objective_coverage_score if validation else None,
            source_consistency_score=validation.source_consistency_score if validation else None,
            difficulty_alignment_score=(
                validation.difficulty_alignment_score if validation else None
            ),
            validation_checks=[c.model_dump() for c in validation.checks] if validation else [],
            unsupported_claims=(
                [u.model_dump() for u in validation.unsupported_claims] if validation else []
            ),
            disclaimer=validation.disclaimer if validation else VALIDATION_DISCLAIMER,
        )
    return "failed" if ok else "lease_lost"


def run_worker_once(
    *,
    db_factory: sessionmaker[Session],
    worker_id: str,
    llm_client_factory: Callable[[Lesson, dict[str, Any], UUID], LLMClient],
    llm_timeout_s: int = 45,
    workflow_timeout_s: int = 120,
) -> str | None:
    """Claim and process a single queued/retry_scheduled job, returning terminal status."""
    with db_factory() as db:
        claimed = claim_next_job(db=db, worker_id=worker_id)
    if claimed is None:
        return None
    return execute_claimed_personalization_job(
        db_factory=db_factory,
        job=claimed,
        llm_client_factory=llm_client_factory,
        llm_timeout_s=llm_timeout_s,
        workflow_timeout_s=workflow_timeout_s,
    )
