from mcp.server import MCPServer

from app.mcp.tools.cart import register_cart_tools
from app.mcp.tools.catalog import register_catalog_tools
from app.mcp.tools.orders import register_order_tools


def register_all_tools(mcp: MCPServer) -> None:
    """Register all Twiggy Genie mandatory and optional MCP tools."""
    register_catalog_tools(mcp)
    register_cart_tools(mcp)
    register_order_tools(mcp)
