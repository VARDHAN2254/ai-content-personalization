"""Offline Golden-Set deterministic evaluation suite (human rubric pending DEC-02)."""

from scripts.eval_golden_set import run_golden_set_eval


def test_golden_set_deterministic_eval_passes_all_cases() -> None:
    report = run_golden_set_eval()
    assert report["mode"] == "offline_mock"
    assert report["qualitative_human_review_status"] == "pending_dec_02_live_llm"
    assert report["total_cases"] >= 4
    assert report["passed_deterministic_checks"] == report["total_cases"]
