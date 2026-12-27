"""Offline deterministic Golden-Set evaluation runner (DEC-02 / DEC-08 pending human review).

Qualitative rubric scoring (difficulty alignment, style fidelity, factual grounding)
requires human dual-review once a live LLM provider is selected under DEC-02.
"""

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.agents.mode_a_agents import (
    ModeADefaultMockLLMClient,
    run_adaptation_agent,
    run_baseline_generator,
    run_delivery_agent,
    run_preference_agent,
    run_validation_agent,
)
from app.agents.schemas import PreferenceSnapshot

DEFAULT_FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "golden_set.json"


def run_golden_set_eval(fixture_path: Path = DEFAULT_FIXTURE) -> dict[str, Any]:
    cases: list[dict[str, Any]] = json.loads(fixture_path.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    passed = 0

    for case in cases:
        run_id = uuid4()
        src_count: int | None = case.get("source_section_count")
        client = ModeADefaultMockLLMClient(
            topic=case["topic"],
            title_hint=case["title"],
            learning_objectives=list(case["learning_objectives"]),
            learning_level=case["learning_level"],
            explanation_style=case["explanation_style"],
            preferred_language=case["preferred_language"],
            content_length=case["content_length"],
            workflow_run_id=run_id,
            source_section_count=src_count,
        )
        pref_res = run_preference_agent(
            llm_client=client,
            topic=case["topic"],
            learning_objectives=list(case["learning_objectives"]),
            preferences={"learning_level": case["learning_level"]},
        )
        base_res = run_baseline_generator(
            llm_client=client,
            topic=case["topic"],
            title_hint=case["title"],
            normalized_objectives=pref_res.parsed_output.normalized_objectives,
        )
        adapt_res = run_adaptation_agent(
            llm_client=client,
            baseline_markdown=base_res.parsed_output.baseline_markdown,
            preference=pref_res.parsed_output,
        )
        val_res = run_validation_agent(
            llm_client=client,
            workflow_run_id=run_id,
            attempt_number=1,
            topic_input=case["topic"],
            preference=pref_res.parsed_output,
            draft=adapt_res.parsed_output,
            source_section_count=src_count,
        )
        val = val_res.parsed_output
        ok = (
            val.overall_status == case["expected_status"]
            and not val.safety_block
            and bool(val.disclaimer)
            and (val.objective_coverage_score == 1.0)
        )
        if ok:
            delivery = run_delivery_agent(
                draft=adapt_res.parsed_output,
                validation=val,
                preference_snapshot=PreferenceSnapshot(
                    learning_level=case["learning_level"],
                    explanation_style=case["explanation_style"],
                    preferred_language=case["preferred_language"],
                    content_length=case["content_length"],
                    learning_objectives=list(case["learning_objectives"]),
                ),
                revision_count=0,
            )
            ok = bool(delivery.content_markdown)
        if ok:
            passed += 1
        results.append(
            {
                "id": case["id"],
                "mode": case["mode"],
                "actual_status": val.overall_status,
                "expected_status": case["expected_status"],
                "objective_coverage_score": val.objective_coverage_score,
                "passed_deterministic_checks": ok,
            }
        )

    return {
        "mode": "offline_mock",
        "total_cases": len(cases),
        "passed_deterministic_checks": passed,
        "qualitative_human_review_status": "pending_dec_02_live_llm",
        "results": results,
    }


def main() -> None:
    report = run_golden_set_eval()
    print(json.dumps(report, indent=2))
    if report["passed_deterministic_checks"] != report["total_cases"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
