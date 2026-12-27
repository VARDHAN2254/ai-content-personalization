"""Offline unit tests for opt-in staging adapters (Gemini, S3, Resend) and defaults."""

import io
import json
import logging

import boto3
import httpx
import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.agents.schemas import PreferenceAnalysisOutput
from app.ai.client import PromptBundle
from app.ai.factory import build_llm_client
from app.ai.gemini_client import GeminiAPIError, GeminiLLMClient
from app.api.documents import get_object_storage
from app.auth.dependencies import get_email_sender
from app.auth.email_sender import (
    InMemoryEmailSender,
    MailpitEmailSender,
    ResendEmailError,
    ResendEmailSender,
)
from app.core.config import Settings
from app.document_processing.s3_storage import S3ObjectStorageAdapter, build_s3_client_config
from app.document_processing.storage import LocalObjectStorageAdapter


def _sample_preference_json() -> str:
    return json.dumps(
        {
            "effective_level": "beginner",
            "explanation_style": "step_by_step",
            "preferred_language": "en",
            "target_length": "medium",
            "target_word_range": {"min_words": 300, "max_words": 700},
            "complexity_score": 2,
            "vocabulary_guidance": ["plain language", "define jargon"],
            "normalized_objectives": [
                {"objective_id": "obj_1", "text": "Understand recursion", "priority": "required"}
            ],
            "example_style_hint": "Use everyday analogies",
        }
    )


def _gemini_ok_response(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": text}]}}],
            "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 88},
        },
    )


def test_gemini_client_parses_structured_json_and_uses_header_auth(
    caplog: pytest.LogCaptureFixture,
) -> None:
    dummy_api_key = "test-gemini-key-never-log"
    sample_topic = "sensitive-user-topic-text"
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _gemini_ok_response(_sample_preference_json())

    client = GeminiLLMClient(
        api_key=dummy_api_key,
        model_id="gemini-3.8-flash",
        transport=httpx.MockTransport(handler),
    )
    bundle = PromptBundle(
        system_instructions="Return strict JSON matching schema.",
        untrusted_data=sample_topic,
    )
    with caplog.at_level(logging.DEBUG):
        result = client.generate_structured(
            prompt_bundle=bundle,
            response_model=PreferenceAnalysisOutput,
        )

    assert len(captured) == 1
    req = captured[0]
    assert req.headers.get("x-goog-api-key") == dummy_api_key
    assert dummy_api_key not in str(req.url)
    assert req.url.path.endswith("/models/gemini-3.8-flash:generateContent")

    payload = json.loads(req.content.decode("utf-8"))
    assert payload["generationConfig"]["responseMimeType"] == "application/json"
    assert payload["systemInstruction"]["parts"][0]["text"] == bundle.system_instructions
    assert payload["contents"][0]["parts"][0]["text"] == sample_topic

    assert result.provider == "gemini"
    assert result.model_id == "gemini-3.8-flash"
    assert result.input_tokens == 42
    assert result.output_tokens == 88
    assert result.parsed_output.effective_level == "beginner"
    assert dummy_api_key not in caplog.text
    assert sample_topic not in caplog.text


def test_gemini_client_retries_429_with_exponential_backoff() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        _ = request
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, text="rate limited")
        if attempts == 2:
            return httpx.Response(429, headers={"Retry-After": "1.5"}, text="still limited")
        return _gemini_ok_response(_sample_preference_json())

    client = GeminiLLMClient(
        api_key="dummy-key-value",
        model_id="gemini-3.8-flash-lite",
        max_retries=3,
        backoff_base_s=0.5,
        transport=httpx.MockTransport(handler),
        sleep_fn=sleeps.append,
    )
    result = client.generate_structured(
        prompt_bundle=PromptBundle(system_instructions="sys", untrusted_data="data"),
        response_model=PreferenceAnalysisOutput,
    )
    assert attempts == 3
    assert len(sleeps) == 2
    assert 0.5 <= sleeps[0] < 0.8
    assert sleeps[1] == 1.5
    assert result.parsed_output.complexity_score == 2


def test_gemini_client_exhausts_retries_and_sanitizes_errors() -> None:
    dummy_api_key = "fake-gemini-key-xyz"
    sample_body = "private-lesson-body"
    raw_vendor_error = "vendor-echo-error-body"
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        _ = request
        attempts += 1
        return httpx.Response(429, text=raw_vendor_error)

    client = GeminiLLMClient(
        api_key=dummy_api_key,
        model_id="gemini-3.8-flash",
        max_retries=2,
        backoff_base_s=0.0,
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(GeminiAPIError) as exc_info:
        client.generate_structured(
            prompt_bundle=PromptBundle(system_instructions="sys", untrusted_data=sample_body),
            response_model=PreferenceAnalysisOutput,
        )

    assert attempts == 3
    assert exc_info.value.status_code == 429
    msg = str(exc_info.value)
    assert dummy_api_key not in msg
    assert sample_body not in msg
    assert raw_vendor_error not in msg


def test_gemini_client_rejects_bad_400_without_retry_and_validates_init() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        _ = request
        attempts += 1
        return httpx.Response(400, text="bad request body")

    client = GeminiLLMClient(
        api_key="dummy-key",
        model_id="gemini-3.8-flash",
        max_retries=3,
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(GeminiAPIError) as exc_info:
        client.generate_structured(
            prompt_bundle=PromptBundle(system_instructions="sys", untrusted_data="data"),
            response_model=PreferenceAnalysisOutput,
        )
    assert attempts == 1
    assert exc_info.value.status_code == 400
    assert "bad request body" not in str(exc_info.value)

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiLLMClient(api_key="   ", model_id="gemini-3.8-flash")
    with pytest.raises(ValueError, match="model"):
        GeminiLLMClient(api_key="dummy", model_id="../evil/path")


def test_gemini_client_fails_closed_on_schema_mismatch() -> None:
    client = GeminiLLMClient(
        api_key="dummy-key",
        model_id="gemini-3.8-flash",
        transport=httpx.MockTransport(lambda _: _gemini_ok_response('{"unexpected": true}')),
    )
    with pytest.raises(GeminiAPIError, match="schema validation"):
        client.generate_structured(
            prompt_bundle=PromptBundle(system_instructions="sys", untrusted_data="data"),
            response_model=PreferenceAnalysisOutput,
        )


def test_s3_storage_config_enforces_path_style_and_sigv4() -> None:
    cfg = build_s3_client_config()
    assert cfg.signature_version == "s3v4"
    assert cfg.s3 == {"addressing_style": "path"}


def test_s3_storage_adapter_crud_and_missing_key_handling() -> None:
    cfg = build_s3_client_config()
    dummy_s3_val = "dummy-value-not-real"
    raw_client = boto3.client(
        "s3",
        endpoint_url="https://s3.example.test",
        region_name="aws-us-east-1",
        aws_access_key_id="dummy-access",
        aws_secret_access_key=dummy_s3_val,
        config=cfg,
    )
    adapter = S3ObjectStorageAdapter(
        bucket="private-docs-test",
        endpoint_url="https://s3.example.test",
        region="aws-us-east-1",
        access_key_id="dummy-access",
        secret_access_key=dummy_s3_val,
        client=raw_client,
    )
    assert adapter.client_config.signature_version == "s3v4"
    assert adapter.client_config.s3 == {"addressing_style": "path"}

    key = "docs/user-1/doc-1.txt"
    payload = b"hello private storage"

    with Stubber(raw_client) as stubber:
        # put_object must NOT include public ACLs
        stubber.add_response(
            "put_object",
            {"ETag": '"abc123"'},
            {
                "Bucket": "private-docs-test",
                "Key": key,
                "Body": payload,
                "ContentType": "text/plain",
            },
        )
        stubber.add_response(
            "get_object",
            {"Body": StreamingBody(io.BytesIO(payload), len(payload))},
            {"Bucket": "private-docs-test", "Key": key},
        )
        stubber.add_client_error(
            "get_object",
            service_error_code="NoSuchKey",
            service_message="Not found",
            http_status_code=404,
            expected_params={"Bucket": "private-docs-test", "Key": "docs/user-1/missing.txt"},
        )
        stubber.add_response(
            "head_object",
            {"ContentLength": len(payload)},
            {"Bucket": "private-docs-test", "Key": key},
        )
        stubber.add_client_error(
            "head_object",
            service_error_code="404",
            service_message="Not found",
            http_status_code=404,
            expected_params={"Bucket": "private-docs-test", "Key": "docs/user-1/missing.txt"},
        )
        # delete_object when present -> head_object + delete_object -> True
        stubber.add_response(
            "head_object",
            {"ContentLength": len(payload)},
            {"Bucket": "private-docs-test", "Key": key},
        )
        stubber.add_response(
            "delete_object",
            {},
            {"Bucket": "private-docs-test", "Key": key},
        )
        # delete_object when absent -> head_object (404) -> False
        stubber.add_client_error(
            "head_object",
            service_error_code="NoSuchKey",
            service_message="Not found",
            http_status_code=404,
            expected_params={"Bucket": "private-docs-test", "Key": "docs/user-1/missing.txt"},
        )

        adapter.put_bytes(key=key, data=payload, content_type="text/plain")
        assert adapter.get_bytes(key=key) == payload
        with pytest.raises(FileNotFoundError):
            adapter.get_bytes(key="docs/user-1/missing.txt")
        assert adapter.exists(key=key) is True
        assert adapter.exists(key="docs/user-1/missing.txt") is False
        assert adapter.delete_object(key=key) is True
        assert adapter.delete_object(key="docs/user-1/missing.txt") is False

        stubber.assert_no_pending_responses()

    with pytest.raises(ValueError, match="traversal"):
        adapter.put_bytes(key="../escape.txt", data=b"x", content_type="text/plain")
    with pytest.raises(ValueError, match="S3_BUCKET"):
        S3ObjectStorageAdapter(
            bucket="",
            endpoint_url="https://s3.example.test",
            region="aws-us-east-1",
            access_key_id="a",
            secret_access_key=dummy_s3_val,
        )
    with pytest.raises(ValueError, match="AWS_SECRET_ACCESS_KEY"):
        S3ObjectStorageAdapter(
            bucket="b",
            endpoint_url="https://s3.example.test",
            region="aws-us-east-1",
            access_key_id="a",
            secret_access_key="",
        )


def test_resend_email_sender_happy_path_and_no_secret_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    dummy_api_key = "re_test_dummy_key_never_log"
    otp_code = "482910"
    recipient = "learner@example.com"
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"id": "msg_123"})

    sender = ResendEmailSender(
        api_key=dummy_api_key,
        from_address="no-reply@example.com",
        transport=httpx.MockTransport(handler),
    )
    with caplog.at_level(logging.DEBUG):
        sender.send_otp(to_email=recipient, purpose="login", code=otp_code, ttl_minutes=10)

    assert len(captured) == 1
    req = captured[0]
    assert str(req.url) == "https://api.resend.com/emails"
    assert req.headers.get("authorization") == f"Bearer {dummy_api_key}"
    body = json.loads(req.content.decode("utf-8"))
    assert body["from"] == "no-reply@example.com"
    assert body["to"] == [recipient]
    assert otp_code in body["text"]
    assert otp_code not in caplog.text
    assert dummy_api_key not in caplog.text


def test_resend_email_sender_retries_5xx_and_fails_fast_on_4xx() -> None:
    dummy_api_key = "re_dummy_value"
    otp_code = "991122"
    recipient = "sample-recipient@example.com"
    attempts = 0
    sleeps: list[float] = []

    def retry_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        _ = request
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, text="temporary outage")
        return httpx.Response(200, json={"id": "msg_ok"})

    sender = ResendEmailSender(
        api_key=dummy_api_key,
        from_address="no-reply@example.com",
        max_retries=2,
        backoff_base_s=0.1,
        transport=httpx.MockTransport(retry_handler),
        sleep_fn=sleeps.append,
    )
    sender.send_otp(to_email=recipient, purpose="login", code=otp_code, ttl_minutes=10)
    assert attempts == 2
    assert len(sleeps) == 1

    fail_attempts = 0

    def bad_handler(request: httpx.Request) -> httpx.Response:
        nonlocal fail_attempts
        _ = request
        fail_attempts += 1
        return httpx.Response(422, text="invalid domain body")

    bad_sender = ResendEmailSender(
        api_key=dummy_api_key,
        from_address="no-reply@example.com",
        max_retries=2,
        transport=httpx.MockTransport(bad_handler),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ResendEmailError) as exc_info:
        bad_sender.send_otp(to_email=recipient, purpose="login", code=otp_code, ttl_minutes=10)
    assert fail_attempts == 1
    assert exc_info.value.status_code == 422
    msg = str(exc_info.value)
    assert otp_code not in msg
    assert dummy_api_key not in msg
    assert recipient not in msg
    assert "invalid domain body" not in msg

    with pytest.raises(ValueError, match="RESEND_API_KEY"):
        ResendEmailSender(api_key="", from_address="no-reply@example.com")


def test_offline_defaults_and_opt_in_factory_wiring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OBJECT_STORAGE_PROVIDER", raising=False)
    monkeypatch.delenv("EMAIL_PROVIDER", raising=False)
    defaults = Settings()
    assert defaults.llm_provider == "mock"
    assert defaults.object_storage_provider == "local"
    assert defaults.email_provider == "mailpit"
    assert build_llm_client(defaults) is None
    assert isinstance(get_email_sender(defaults), MailpitEmailSender)
    assert isinstance(get_object_storage(defaults), LocalObjectStorageAdapter)

    stub_settings = Settings(email_provider="stub")
    assert isinstance(get_email_sender(stub_settings), InMemoryEmailSender)

    gemini_settings = Settings(
        llm_provider="gemini",
        gemini_api_key="dummy-key",
        gemini_model_default="gemini-3.8-flash",
        gemini_model_light="gemini-3.8-flash-lite",
    )
    default_client = build_llm_client(gemini_settings)
    light_client = build_llm_client(gemini_settings, use_light_model=True)
    assert isinstance(default_client, GeminiLLMClient)
    assert default_client.model_id == "gemini-3.8-flash"
    assert isinstance(light_client, GeminiLLMClient)
    assert light_client.model_id == "gemini-3.8-flash-lite"

    resend_settings = Settings(email_provider="resend", resend_api_key="re_dummy")
    assert isinstance(get_email_sender(resend_settings), ResendEmailSender)


def test_config_fail_fast_only_when_live_provider_selected() -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        Settings(llm_provider="gemini", gemini_api_key="")

    with pytest.raises(ValueError, match="OBJECT_STORAGE_PROVIDER=s3"):
        Settings(object_storage_provider="s3", s3_bucket="bucket-only")

    with pytest.raises(ValueError, match="RESEND_API_KEY"):
        Settings(email_provider="resend", resend_api_key="")

    with pytest.raises(ValueError, match="EMAIL_PROVIDER"):
        Settings(
            app_env="staging",
            app_debug=False,
            cookie_secure=True,
            session_cookie_name="__Host-session",
            csrf_cookie_name="__Host-csrf",
            oidc_flow_cookie_name="__Host-oidc_flow",
            email_provider="stub",
            otp_active_hmac_key_id="k1",
            otp_hmac_keys_json='{"k1":"test-placeholder-pepper-not-real"}',
        )

    dummy_s3_val = "dummy-value-not-real"
    with pytest.raises(ValueError, match="HTTPS"):
        Settings(
            app_env="production",
            app_debug=False,
            cookie_secure=True,
            session_cookie_name="__Host-session",
            csrf_cookie_name="__Host-csrf",
            oidc_flow_cookie_name="__Host-oidc_flow",
            email_provider="resend",
            resend_api_key="re_dummy",
            object_storage_provider="s3",
            s3_bucket="private-bucket",
            aws_endpoint_url_s3="http://insecure-endpoint.local",
            aws_region="aws-us-east-1",
            aws_access_key_id="dummy-id",
            aws_secret_access_key=dummy_s3_val,
            otp_active_hmac_key_id="k1",
            otp_hmac_keys_json='{"k1":"test-placeholder-pepper-not-real"}',
        )
