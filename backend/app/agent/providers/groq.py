import json
from typing import Any

from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncGroq,
    AuthenticationError,
    RateLimitError,
)

from app.agent.providers.base import (
    BaseLLMProvider,
    LLMMessage,
    LLMProviderError,
    LLMResponse,
    LLMToolCall,
    LLMUsage,
    ToolDefinition,
)


def _to_groq_messages(
    system_prompt: str, messages: list[LLMMessage]
) -> list[dict[str, Any]]:
    formatted: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for msg in messages:
        if msg.role == "user":
            formatted.append({"role": "user", "content": msg.content or ""})
        elif msg.role == "assistant":
            entry: dict[str, Any] = {
                "role": "assistant",
                "content": msg.content or "",
            }
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            formatted.append(entry)
        elif msg.role == "tool":
            formatted.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id or "",
                    "name": msg.tool_name or "",
                    "content": msg.content or "",
                }
            )
    return formatted


def _to_groq_tools(tools: list[ToolDefinition]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.input_schema,
            },
        }
        for tool in tools
    ]


class GroqProvider(BaseLLMProvider):
    """Groq tool-calling provider using the official groq Python SDK."""

    provider_name = "groq"

    def __init__(
        self, *, api_key: str, model: str = "llama-3.3-70b-versatile"
    ) -> None:
        if not api_key:
            raise LLMProviderError(
                code="PROVIDER_NOT_CONFIGURED",
                message="GROQ_API_KEY is not configured.",
                status_code=503,
            )
        self.model_name = model
        self._client = AsyncGroq(api_key=api_key)

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
        timeout_seconds: float,
    ) -> LLMResponse:
        payload_messages = _to_groq_messages(system_prompt, messages)
        groq_tools = _to_groq_tools(tools)

        try:
            kwargs: dict[str, Any] = {
                "model": self.model_name,
                "messages": payload_messages,
                "temperature": 0.2,
                "timeout": timeout_seconds,
            }
            if groq_tools:
                kwargs["tools"] = groq_tools
                kwargs["tool_choice"] = "auto"
            resp = await self._client.chat.completions.create(**kwargs)
        except AuthenticationError as exc:
            raise LLMProviderError(
                code="PROVIDER_AUTH_ERROR",
                message="Invalid Groq API credentials.",
                status_code=502,
            ) from exc
        except RateLimitError as exc:
            raise LLMProviderError(
                code="PROVIDER_RATE_LIMITED",
                message="Groq rate limit exceeded. Please try again shortly.",
                status_code=429,
            ) from exc
        except APITimeoutError as exc:
            raise LLMProviderError(
                code="PROVIDER_TIMEOUT",
                message="Groq request timed out.",
                status_code=504,
            ) from exc
        except (APIConnectionError, APIStatusError) as exc:
            raise LLMProviderError(
                code="PROVIDER_UNAVAILABLE",
                message="Groq provider is currently unavailable.",
                status_code=502,
            ) from exc

        choices = getattr(resp, "choices", None) or []
        if not choices:
            raise LLMProviderError(
                code="PROVIDER_MALFORMED_RESPONSE",
                message="Groq returned an empty response.",
                status_code=502,
            )

        message = choices[0].message
        tool_calls: list[LLMToolCall] = []
        for tc in getattr(message, "tool_calls", None) or []:
            raw_args = tc.function.arguments or "{}"
            try:
                parsed_args = json.loads(raw_args)
                if not isinstance(parsed_args, dict):
                    raise ValueError("Tool arguments must be a JSON object.")
            except (json.JSONDecodeError, ValueError) as exc:
                raise LLMProviderError(
                    code="PROVIDER_MALFORMED_RESPONSE",
                    message=f"Model returned malformed tool arguments for '{tc.function.name}'.",
                    status_code=502,
                ) from exc
            tool_calls.append(
                LLMToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=parsed_args,
                )
            )

        usage_obj = getattr(resp, "usage", None)
        usage = LLMUsage(
            input_tokens=getattr(usage_obj, "prompt_tokens", None),
            output_tokens=getattr(usage_obj, "completion_tokens", None),
        )
        return LLMResponse(
            text=(getattr(message, "content", None) or "").strip(),
            tool_calls=tool_calls,
            usage=usage,
            provider=self.provider_name,
            model=self.model_name,
            finish_reason=getattr(choices[0], "finish_reason", None),
        )
