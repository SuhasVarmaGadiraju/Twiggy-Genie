from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class ToolDefinition:
    """MCP tool definition discovered from the MCP server."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class LLMToolCall:
    """Tool call requested by an LLM."""

    id: str
    name: str
    arguments: dict[str, Any]
    thought_signature: bytes | None = None


@dataclass
class LLMMessage:
    """Provider-agnostic conversational message."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None


@dataclass(frozen=True)
class LLMUsage:
    """Actual token usage reported by the LLM provider (None if unavailable)."""

    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass
class LLMResponse:
    """Normalized response from an LLM provider."""

    text: str
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    usage: LLMUsage = field(default_factory=LLMUsage)
    provider: str = ""
    model: str = ""
    finish_reason: str | None = None


class LLMProviderError(Exception):
    """Structured error raised on LLM provider failures."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 502,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class BaseLLMProvider(ABC):
    """Abstract base class for configurable tool-calling LLM providers."""

    provider_name: str
    model_name: str

    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
        timeout_seconds: float,
    ) -> LLMResponse:
        """Generate a single assistant turn (text and/or tool calls)."""
