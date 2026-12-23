from dataclasses import dataclass
import time
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.agent.providers.base import ToolDefinition

ALLOWED_MCP_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "update_cart_item",
        "remove_from_cart",
        "clear_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)


@dataclass
class MCPToolExecutionResult:
    """Structured result returned by executing an MCP tool over Streamable HTTP."""

    tool_name: str
    is_error: bool
    structured_content: dict[str, Any]
    duration_ms: int


class TwiggyMCPClient:
    """Official MCP Streamable HTTP client forwarding the user's Bearer JWT."""

    def __init__(
        self,
        *,
        mcp_url: str,
        bearer_token: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._mcp_url = mcp_url
        self._bearer_token = bearer_token
        self._timeout_seconds = timeout_seconds
        self._http_client: httpx2.AsyncClient | None = None
        self._transport_cm: Any = None
        self._session_cm: Any = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> "TwiggyMCPClient":
        self._http_client = httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {self._bearer_token}"},
            timeout=self._timeout_seconds,
        )
        await self._http_client.__aenter__()
        try:
            self._transport_cm = streamable_http_client(
                self._mcp_url,
                http_client=self._http_client,
            )
            read_stream, write_stream = await self._transport_cm.__aenter__()
            self._session_cm = ClientSession(read_stream, write_stream)
            self._session = await self._session_cm.__aenter__()
            await self._session.initialize()
            return self
        except Exception:
            await self.__aexit__(None, None, None)
            raise

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._session_cm is not None:
            try:
                await self._session_cm.__aexit__(exc_type, exc_val, exc_tb)
            finally:
                self._session_cm = None
                self._session = None
        if self._transport_cm is not None:
            try:
                await self._transport_cm.__aexit__(exc_type, exc_val, exc_tb)
            finally:
                self._transport_cm = None
        if self._http_client is not None:
            try:
                await self._http_client.__aexit__(exc_type, exc_val, exc_tb)
            finally:
                self._http_client = None

    async def list_tools(self) -> list[ToolDefinition]:
        """Discover tools and schemas directly from the live MCP server."""
        if self._session is None:
            raise RuntimeError("MCP client session is not initialized.")
        result = await self._session.list_tools()
        definitions: list[ToolDefinition] = []
        for tool in result.tools:
            if tool.name in ALLOWED_MCP_TOOLS:
                definitions.append(
                    ToolDefinition(
                        name=tool.name,
                        description=tool.description or "",
                        input_schema=tool.input_schema or {"type": "object"},
                    )
                )
        return definitions

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> MCPToolExecutionResult:
        """Execute an authorized MCP tool and return structured content + timing."""
        if self._session is None:
            raise RuntimeError("MCP client session is not initialized.")
        if name not in ALLOWED_MCP_TOOLS:
            return MCPToolExecutionResult(
                tool_name=name,
                is_error=True,
                structured_content={
                    "error": {
                        "code": "UNKNOWN_TOOL",
                        "message": f"Tool '{name}' is not authorized.",
                        "details": {"tool_name": name},
                    }
                },
                duration_ms=0,
            )

        start = time.perf_counter()
        result = await self._session.call_tool(name, arguments)
        duration_ms = int((time.perf_counter() - start) * 1000)

        structured = dict(result.structured_content or {})
        return MCPToolExecutionResult(
            tool_name=name,
            is_error=bool(result.is_error),
            structured_content=structured,
            duration_ms=duration_ms,
        )
