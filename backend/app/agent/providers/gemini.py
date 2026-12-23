import asyncio
import uuid
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from app.agent.providers.base import (
    BaseLLMProvider,
    LLMMessage,
    LLMProviderError,
    LLMResponse,
    LLMToolCall,
    LLMUsage,
    ToolDefinition,
)


def _to_gemini_contents(messages: list[LLMMessage]) -> list[genai_types.Content]:
    contents: list[genai_types.Content] = []
    for msg in messages:
        if msg.role == "user":
            contents.append(
                genai_types.Content(
                    role="user",
                    parts=[genai_types.Part.from_text(text=msg.content or "")],
                )
            )
        elif msg.role == "assistant":
            parts: list[genai_types.Part] = []
            if msg.content:
                parts.append(genai_types.Part.from_text(text=msg.content))
            for tc in msg.tool_calls:
                parts.append(
                    genai_types.Part(
                        function_call=genai_types.FunctionCall(
                            id=tc.id,
                            name=tc.name,
                            args=tc.arguments,
                        ),
                        thought_signature=tc.thought_signature,
                    )
                )
            if parts:
                contents.append(genai_types.Content(role="model", parts=parts))
        elif msg.role == "tool":
            contents.append(
                genai_types.Content(
                    role="user",
                    parts=[
                        genai_types.Part.from_function_response(
                            name=msg.tool_name or "tool",
                            response={"result": msg.content or ""},
                        )
                    ],
                )
            )
    return contents


def _to_gemini_tools(tools: list[ToolDefinition]) -> list[genai_types.Tool]:
    if not tools:
        return []
    declarations = [
        genai_types.FunctionDeclaration(
            name=tool.name,
            description=tool.description,
            parameters_json_schema=tool.input_schema,
        )
        for tool in tools
    ]
    return [genai_types.Tool(function_declarations=declarations)]


class GeminiProvider(BaseLLMProvider):
    """Google Gemini provider using the official google-genai SDK."""

    provider_name = "gemini"

    def __init__(self, *, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        if not api_key:
            raise LLMProviderError(
                code="PROVIDER_NOT_CONFIGURED",
                message="GEMINI_API_KEY is not configured.",
                status_code=503,
            )
        self.model_name = model
        self._client = genai.Client(api_key=api_key)

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
        timeout_seconds: float,
    ) -> LLMResponse:
        contents = _to_gemini_contents(messages)
        gemini_tools = _to_gemini_tools(tools)
        config = genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=gemini_tools or None,
            temperature=0.2,
        )

        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                ),
                timeout=timeout_seconds,
            )
        except TimeoutError as exc:
            raise LLMProviderError(
                code="PROVIDER_TIMEOUT",
                message="Gemini request timed out.",
                status_code=504,
            ) from exc
        except genai_errors.APIError as exc:
            status = getattr(exc, "code", None)
            if status in (401, 403):
                raise LLMProviderError(
                    code="PROVIDER_AUTH_ERROR",
                    message="Invalid Gemini API credentials.",
                    status_code=502,
                ) from exc
            if status == 429:
                raise LLMProviderError(
                    code="PROVIDER_RATE_LIMITED",
                    message="Gemini rate limit exceeded. Please try again shortly.",
                    status_code=429,
                ) from exc
            raise LLMProviderError(
                code="PROVIDER_UNAVAILABLE",
                message=f"Gemini provider error (status {status or 'unknown'}).",
                status_code=502,
            ) from exc
        except Exception as exc:
            raise LLMProviderError(
                code="PROVIDER_UNAVAILABLE",
                message="Failed to reach Gemini provider.",
                status_code=502,
            ) from exc

        text_parts: list[str] = []
        tool_calls: list[LLMToolCall] = []

        candidates = getattr(response, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None):
            parts = candidates[0].content.parts or []
            for part in parts:
                if getattr(part, "text", None):
                    text_parts.append(part.text)
                fc = getattr(part, "function_call", None)
                if fc is not None and getattr(fc, "name", None):
                    args = dict(fc.args) if getattr(fc, "args", None) else {}
                    tool_calls.append(
                        LLMToolCall(
                            id=getattr(fc, "id", None) or f"call_{uuid.uuid4().hex[:12]}",
                            name=fc.name,
                            arguments=args,
                            thought_signature=getattr(part, "thought_signature", None),
                        )
                    )

        usage_meta = getattr(response, "usage_metadata", None)
        usage = LLMUsage(
            input_tokens=getattr(usage_meta, "prompt_token_count", None),
            output_tokens=getattr(usage_meta, "candidates_token_count", None),
        )
        finish_reason = (
            str(candidates[0].finish_reason)
            if candidates and getattr(candidates[0], "finish_reason", None)
            else None
        )

        return LLMResponse(
            text="".join(text_parts).strip(),
            tool_calls=tool_calls,
            usage=usage,
            provider=self.provider_name,
            model=self.model_name,
            finish_reason=finish_reason,
        )
