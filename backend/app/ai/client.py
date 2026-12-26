"""Provider-agnostic LLMClient protocol and structured result type."""

from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class PromptBundle:
    """Separates trusted system instructions from delimited untrusted data."""

    system_instructions: str
    untrusted_data: str
    prompt_version: str = "v1"


@dataclass(frozen=True)
class StructuredLLMResult(Generic[T]):
    """Validated structured LLM result with token/cost/latency telemetry."""

    parsed_output: T
    provider: str
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    estimated_cost_usd: float


class LLMClient(Protocol):
    """Narrow adapter interface isolating vendor SDKs from workflow logic."""

    def generate_structured(
        self,
        *,
        prompt_bundle: PromptBundle,
        response_model: type[T],
        timeout_s: int = 45,
        max_output_tokens: int = 4000,
    ) -> StructuredLLMResult[T]: ...
