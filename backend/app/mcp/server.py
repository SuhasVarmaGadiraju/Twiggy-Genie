from mcp.server import MCPServer
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.applications import Starlette

from app.core.config import get_settings
from app.mcp.auth import TwiggyTokenVerifier
from app.mcp.tools import register_all_tools


def create_mcp_server() -> MCPServer:
    """Create and configure the authenticated Twiggy Genie MCPServer."""
    settings = get_settings()
    base_url = f"http://{settings.backend_host}:{settings.backend_port}"

    server = MCPServer(
        name="twiggy-genie",
        title="Twiggy Genie Commerce MCP Server",
        description=(
            "Authenticated Model Context Protocol server for Twiggy Genie "
            "restaurant discovery, deterministic dietary/allergen/budget guardrails, "
            "cart management, and secure order confirmation & tracking."
        ),
        version="0.1.0",
        token_verifier=TwiggyTokenVerifier(),
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(base_url),
            resource_server_url=AnyHttpUrl(settings.mcp_server_url),
            validate_token_resource=False,
        ),
        debug=settings.debug,
    )
    register_all_tools(server)
    return server


def create_mcp_http_app(server: MCPServer) -> Starlette:
    """Build the stateless Streamable HTTP Starlette app mounted at /mcp."""
    settings = get_settings()
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=settings.mcp_allowed_host_list,
        allowed_origins=settings.mcp_allowed_origin_list,
        validate_host=True,
        validate_origin=True,
    )
    return server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        transport_security=transport_security,
        host=settings.backend_host,
    )


mcp_server = create_mcp_server()
mcp_http_app = create_mcp_http_app(mcp_server)
