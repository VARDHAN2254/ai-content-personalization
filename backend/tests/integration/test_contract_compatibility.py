"""TEST-CONTRACT-01: OpenAPI, Agent JSON Schema, DB Enum, and Error Envelope compatibility."""

import importlib.util
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from app.agents.mode_a_agents import VALIDATION_DISCLAIMER
from app.agents.schemas import (
    AdaptationOutput,
    DeliveryOutput,
    FeedbackAnalysisOutput,
    LessonSection,
    NormalizedObjective,
    PreferenceAnalysisOutput,
    PreferenceSnapshot,
    PreservedObjective,
    RecommendedPreferenceChanges,
    TargetWordRange,
    ValidationCheck,
    ValidationOutput,
)
from app.core.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi.yaml"
AGENT_SCHEMAS_DIR = REPO_ROOT / "contracts" / "agent-schemas"
MIGRATION_0001 = REPO_ROOT / "backend" / "alembic" / "versions" / "0001_initial_schema.py"

_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _load_openapi_spec() -> dict[str, Any]:
    doc: Any = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    return doc


def test_fastapi_routes_match_openapi_contract() -> None:
    spec = _load_openapi_spec()
    contract_ops: set[tuple[str, str]] = set()
    for path, item in spec["paths"].items():
        if not isinstance(item, dict):
            continue
        for method in item:
            if method.lower() in _HTTP_METHODS:
                contract_ops.add((method.upper(), str(path)))

    app = create_app(
        Settings(
            app_env="test",
            email_provider="memory",
            otp_hmac_keys_json='{"k1":"contract-test-only-pepper"}',
            otp_active_hmac_key_id="k1",
        )
    )
    runtime_spec = app.openapi()
    prefix = "/api/v1"
    implemented_ops: set[tuple[str, str]] = set()
    for path, item in runtime_spec["paths"].items():
        if not path.startswith(prefix):
            continue
        rel = path[len(prefix) :]
        for method in item:
            if method.lower() in _HTTP_METHODS:
                implemented_ops.add((method.upper(), rel))

    undocumented = sorted(implemented_ops - contract_ops)
    assert not undocumented, f"Undocumented FastAPI routes not in openapi.yaml: {undocumented}"
    # Confirm core implemented endpoints from Phases 2-6 are present.
    assert len(implemented_ops) >= 30


def _build_schema_registry() -> tuple[Registry[Any], dict[str, dict[str, Any]]]:
    loaded: dict[str, dict[str, Any]] = {}
    registry: Registry[Any] = Registry()
    for path in sorted(AGENT_SCHEMAS_DIR.glob("*.json")):
        doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        loaded[path.name] = doc
        registry = registry.with_resource(doc["$id"], Resource.from_contents(doc))
        registry = registry.with_resource(path.name, Resource.from_contents(doc))
    return registry, loaded


def test_agent_pydantic_outputs_validate_against_json_schemas() -> None:
    registry, schemas = _build_schema_registry()
    run_id = uuid4()

    samples: list[tuple[str, dict[str, Any]]] = [
        (
            "preference_agent.schema.json",
            PreferenceAnalysisOutput(
                effective_level="beginner",
                explanation_style="step_by_step",
                preferred_language="en",
                target_length="medium",
                target_word_range=TargetWordRange(min_words=400, max_words=900),
                complexity_score=2,
                vocabulary_guidance=["Define terms on first use"],
                normalized_objectives=[
                    NormalizedObjective(
                        objective_id="obj_1", text="Define recursion", priority="required"
                    )
                ],
                example_style_hint="Use concrete everyday analogies.",
            ).model_dump(mode="json"),
        ),
        (
            "adaptation_agent.schema.json",
            AdaptationOutput(
                lesson_title="Intro to Recursion",
                sections=[
                    LessonSection(
                        section_index=0,
                        heading="Base Case",
                        body_markdown="Every recursive function needs a stopping condition.",
                        key_takeaways=["Define a base case"],
                        examples=["Factorial of 0 is 1."],
                        source_section_indices=[0],
                    )
                ],
                preserved_objectives=[
                    PreservedObjective(objective_id="obj_1", section_indices=[0])
                ],
                assumptions_or_notes=["Offline contract test."],
            ).model_dump(mode="json"),
        ),
        (
            "validation_agent.schema.json",
            ValidationOutput(
                workflow_run_id=run_id,
                attempt_number=1,
                overall_status="passed",
                objective_coverage_score=1.0,
                source_consistency_score=1.0,
                difficulty_alignment_score=0.9,
                checks=[
                    ValidationCheck(
                        check_name="canary_leak_check",
                        kind="deterministic",
                        passed=True,
                        severity="info",
                        message="No canary leak detected.",
                    )
                ],
                unsupported_claims=[],
                revision_instructions=[],
                safety_block=False,
                disclaimer=VALIDATION_DISCLAIMER,
            ).model_dump(mode="json"),
        ),
        (
            "delivery_agent.schema.json",
            DeliveryOutput(
                lesson_title="Intro to Recursion",
                content_markdown="# Intro to Recursion\n\nBody text.",
                structured_sections=[
                    LessonSection(
                        section_index=0,
                        heading="Base Case",
                        body_markdown="Stopping condition.",
                        key_takeaways=["Stop safely"],
                        examples=["n == 0"],
                        source_section_indices=[0],
                    )
                ],
                preference_snapshot=PreferenceSnapshot(
                    learning_level="beginner",
                    explanation_style="step_by_step",
                    preferred_language="en",
                    content_length="medium",
                    learning_objectives=["Define recursion"],
                ),
                revision_count=0,
                validation_status="passed",
                warning_notice=None,
            ).model_dump(mode="json"),
        ),
        (
            "feedback_agent.schema.json",
            FeedbackAnalysisOutput(
                has_recommendation=True,
                summary="Suggest easier level.",
                recommended_changes=RecommendedPreferenceChanges(learning_level="beginner"),
                rationale="Difficulty rating was 5/5.",
                confidence=0.8,
                requires_user_confirmation=True,
            ).model_dump(mode="json"),
        ),
    ]

    for filename, payload in samples:
        validator = Draft202012Validator(schemas[filename], registry=registry)
        validator.validate(payload)


def test_db_migration_enums_match_openapi_enums() -> None:
    spec = _load_openapi_spec()
    openapi_schemas = spec["components"]["schemas"]

    mod_spec = importlib.util.spec_from_file_location("migration_0001", MIGRATION_0001)
    assert mod_spec is not None and mod_spec.loader is not None
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    db_enums = dict(mod._ENUM_DEFS)  # type: ignore[attr-defined]

    mapping = {
        "user_role": "UserRole",
        "user_status": "UserStatus",
        "auth_provider": "AuthProvider",
        "otp_purpose": "OtpPurpose",
        "learning_level": "LearningLevel",
        "explanation_style": "ExplanationStyle",
        "content_length": "ContentLength",
        "lesson_source_type": "LessonSourceType",
        "document_format": "DocumentFormat",
        "document_status": "DocumentStatus",
        "workflow_status": "WorkflowStatus",
        "job_status": "JobStatus",
        "job_resource_type": "JobResourceType",
        "job_type": "JobType",
        "agent_name": "AgentName",
        "validation_overall_status": "ValidationOverallStatus",
        "recommendation_status": "RecommendationStatus",
        "progress_status": "ProgressStatus",
    }
    for db_name, api_name in mapping.items():
        assert list(db_enums[db_name]) == list(openapi_schemas[api_name]["enum"]), (
            f"Enum drift detected between DB '{db_name}' and OpenAPI '{api_name}'"
        )


def test_standard_error_envelope_shape_on_http_errors() -> None:
    app = create_app(
        Settings(
            app_env="test",
            email_provider="memory",
            otp_hmac_keys_json='{"k1":"contract-test-only-pepper"}',
            otp_active_hmac_key_id="k1",
        )
    )
    client = TestClient(app)

    # 404 unknown route
    r404 = client.get("/api/v1/does-not-exist")
    assert r404.status_code == 404
    err404 = r404.json()["error"]
    assert {"code", "message", "request_id", "details"} <= set(err404.keys())

    # 401 unauthenticated protected endpoint
    r401 = client.get("/api/v1/auth/me")
    assert r401.status_code == 401
    err401 = r401.json()["error"]
    assert {"code", "message", "request_id", "details"} <= set(err401.keys())

    # 403 missing CSRF on pre-auth mutating endpoint
    r403 = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "user@example.com", "purpose": "login"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert r403.status_code == 403
    assert r403.json()["error"]["code"] == "CSRF_INVALID"

    # 422 validation error (invalid email / extra field)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r422 = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "not-an-email", "purpose": "login"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://localhost:5173"},
    )
    assert r422.status_code == 422
    err422 = r422.json()["error"]
    assert {"code", "message", "request_id", "details"} <= set(err422.keys())
