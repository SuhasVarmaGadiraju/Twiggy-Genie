from app.agent.providers.base import (
    BaseLLMProvider,
    LLMMessage,
    LLMProviderError,
    LLMResponse,
    LLMToolCall,
    LLMUsage,
    ToolDefinition,
)
from app.agent.providers.gemini import GeminiProvider
from app.agent.providers.groq import GroqProvider
from app.core.config import Settings, get_settings


def get_llm_provider(settings: Settings | None = None) -> BaseLLMProvider:
    """Instantiate the configured LLM provider from environment settings."""
    cfg = settings or get_settings()
    if cfg.llm_provider == "gemini":
        return GeminiProvider(
            api_key=cfg.gemini_api_key,
            model=cfg.llm_model or "gemini-3.5-flash-lite",
        )
    if cfg.llm_provider == "groq":
        model = cfg.llm_model
        if not model or model.startswith("gemini-"):
            model = "llama-3.3-70b-versatile"
        return GroqProvider(api_key=cfg.groq_api_key, model=model)
    raise LLMProviderError(
        code="PROVIDER_NOT_CONFIGURED",
        message=f"Unsupported LLM provider '{cfg.llm_provider}'.",
        status_code=503,
    )


__all__ = [
    "BaseLLMProvider",
    "GeminiProvider",
    "GroqProvider",
    "LLMMessage",
    "LLMProviderError",
    "LLMResponse",
    "LLMToolCall",
    "LLMUsage",
    "ToolDefinition",
    "get_llm_provider",
]
