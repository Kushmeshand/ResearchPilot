"""ResearchPilot MCP Client package."""

from backend.mcp_client.client import DiscoveredTool, MCPClientManager
from backend.mcp_client.config import MCPServerSpec, build_default_server_specs
from backend.mcp_client.exceptions import (
    MCPClientError,
    MCPConnectionError,
    MCPServerNotConnectedError,
    MCPToolExecutionError,
)

__all__ = [
    "DiscoveredTool",
    "MCPClientError",
    "MCPClientManager",
    "MCPConnectionError",
    "MCPServerNotConnectedError",
    "MCPServerSpec",
    "MCPToolExecutionError",
    "build_default_server_specs",
]
