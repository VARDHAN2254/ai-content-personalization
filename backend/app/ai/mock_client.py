"""Deterministic offline MockLLMClient for local development and CI tests."""

from typing import TypeVar

from pydantic import BaseModel

from app.ai.client import PromptBundle, StructuredLLMResult

T = TypeVar("T", bound=BaseModel)


class MockLLMClient:
    """Returns pre-registered deterministic structured payloads with zero external calls."""

    def __init__(self, responses: dict[type[BaseModel], BaseModel] | None = None) -> None:
        self._responses: dict[type[BaseModel], BaseModel] = responses or {}
        self.calls: list[tuple[str, str]] = []

    def generate_structured(
        self,
        *,
        prompt_bundle: PromptBundle,
        response_model: type[T],
        timeout_s: int = 45,
        max_output_tokens: int = 4000,
    ) -> StructuredLLMResult[T]:
        _ = (timeout_s, max_output_tokens)
        self.calls.append((response_model.__name__, prompt_bundle.prompt_version))
        payload = self._responses.get(response_model)
        if payload is None:
            raise LookupError(f"No mock response registered for {response_model.__name__}.")
        validated = response_model.model_validate(payload.model_dump())
        return StructuredLLMResult(
            parsed_output=validated,
            provider="mock",
            model_id="mock-deterministic-v1",
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            estimated_cost_usd=0.0,
        )
