"""Exceptions for the ResearchPilot MCP client module."""


class MCPClientError(Exception):
    """Base error for MCP host/client operations."""


class MCPConnectionError(MCPClientError):
    """Raised when connecting to or initializing an MCP server fails."""


class MCPServerNotConnectedError(MCPClientError):
    """Raised when invoking a tool on an unknown or disconnected MCP server."""


class MCPToolExecutionError(MCPClientError):
    """Raised when an MCP tool call fails or returns an MCP error result."""
