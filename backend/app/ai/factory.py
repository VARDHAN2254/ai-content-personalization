"""Factory for opt-in live LLMClient adapters (offline mock stays default)."""

from app.ai.client import LLMClient
from app.ai.gemini_client import GeminiLLMClient
from app.core.config import Settings


def build_llm_client(
    settings: Settings,
    *,
    use_light_model: bool = False,
) -> LLMClient | None:
    """Return configured live LLMClient, or None when LLM_PROVIDER=mock."""
    if settings.llm_provider == "gemini":
        model_id = (
            settings.gemini_model_light.strip()
            if use_light_model and settings.gemini_model_light.strip()
            else settings.gemini_model_default.strip()
        )
        return GeminiLLMClient(
            api_key=settings.gemini_api_key,
            model_id=model_id,
            timeout_s=settings.gemini_timeout_seconds,
        )
    return None
