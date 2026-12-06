"""Official MCP SDK client manager running inside the ResearchPilot MCP Host."""

import asyncio
from dataclasses import dataclass, field
import json
import logging
from typing import Any

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from backend.mcp_client.config import MCPServerSpec
from backend.mcp_client.exceptions import (
    MCPConnectionError,
    MCPServerNotConnectedError,
    MCPToolExecutionError,
)

logger = logging.getLogger(__name__)


@dataclass
class DiscoveredTool:
    """Metadata for a tool discovered from an MCP server."""

    server_name: str
    name: str
    description: str | None
    input_schema: dict[str, Any]


@dataclass
class _ServerRuntime:
    """Tracks a single MCP server's background stdio session task."""

    spec: MCPServerSpec
    connected: bool = False
    error: str | None = None
    tools: list[DiscoveredTool] = field(default_factory=list)
    session: ClientSession | None = None
    _ready_event: asyncio.Event = field(default_factory=asyncio.Event)
    _stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    _task: asyncio.Task[None] | None = None


def _parse_call_tool_result(result: types.CallToolResult) -> Any:
    """Extract structured JSON or text content from an MCP CallToolResult."""
    if result.structured_content is not None:
        return result.structured_content

    text_chunks: list[str] = []
    for block in result.content:
        text = getattr(block, "text", None)
        if text is not None:
            text_chunks.append(text)

    if not text_chunks:
        return None
    if len(text_chunks) == 1:
        raw = text_chunks[0]
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
    return "\n".join(text_chunks)


class MCPClientManager:
    """Manages stdio MCP connections, tool discovery, and tool calls across servers."""

    def __init__(
        self,
        server_specs: list[MCPServerSpec],
        connect_timeout_seconds: float = 15.0,
    ) -> None:
        self._specs: dict[str, MCPServerSpec] = {spec.name: spec for spec in server_specs}
        self._runtimes: dict[str, _ServerRuntime] = {}
        self._connect_timeout_seconds = connect_timeout_seconds

    async def __aenter__(self) -> "MCPClientManager":
        await self.startup()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.shutdown()

    async def startup(self, raise_on_failure: bool = False) -> dict[str, bool]:
        """Start and connect to all configured MCP servers concurrently."""
        results: dict[str, bool] = {}
        tasks = [self.connect_server(name, raise_on_failure=raise_on_failure) for name in self._specs]
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        for name, outcome in zip(self._specs, outcomes):
            if isinstance(outcome, Exception):
                if raise_on_failure:
                    raise outcome
                results[name] = False
            else:
                results[name] = bool(outcome)
        return results

    async def connect_server(self, server_name: str, raise_on_failure: bool = True) -> bool:
        """Start a single MCP server over stdio, initialize its session, and discover tools."""
        spec = self._specs.get(server_name)
        if spec is None:
            raise MCPServerNotConnectedError(f"Unknown MCP server '{server_name}'.")

        existing = self._runtimes.get(server_name)
        if existing is not None and existing.connected:
            return True
        if existing is not None:
            await self._stop_runtime(existing)

        runtime = _ServerRuntime(spec=spec)
        self._runtimes[server_name] = runtime
        runtime._task = asyncio.create_task(
            self._run_server_session(runtime),
            name=f"mcp-session-{server_name}",
        )

        try:
            await asyncio.wait_for(
                runtime._ready_event.wait(),
                timeout=self._connect_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            runtime.connected = False
            runtime.error = (
                f"Timed out after {self._connect_timeout_seconds}s connecting to '{server_name}'."
            )
            await self._stop_runtime(runtime)
            if raise_on_failure:
                raise MCPConnectionError(runtime.error) from exc
            return False

        if not runtime.connected:
            await self._stop_runtime(runtime)
            if raise_on_failure:
                raise MCPConnectionError(
                    runtime.error or f"Failed to connect to MCP server '{server_name}'."
                )
            return False

        return True

    async def _run_server_session(self, runtime: _ServerRuntime) -> None:
        """Own the stdio_client and ClientSession context managers in a single task."""
        spec = runtime.spec
        params = StdioServerParameters(
            command=spec.command,
            args=spec.args,
            env=spec.env or None,
            cwd=str(spec.cwd),
        )
        try:
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools_result = await session.list_tools()
                    runtime.session = session
                    runtime.tools = [
                        DiscoveredTool(
                            server_name=spec.name,
                            name=tool.name,
                            description=tool.description,
                            input_schema=dict(tool.input_schema or {}),
                        )
                        for tool in tools_result.tools
                    ]
                    runtime.connected = True
                    runtime.error = None
                    runtime._ready_event.set()
                    await runtime._stop_event.wait()
        except Exception as exc:
            logger.warning("MCP server '%s' session failed: %s", spec.name, exc)
            runtime.connected = False
            runtime.error = str(exc)
        finally:
            runtime.session = None
            runtime.connected = False
            runtime._ready_event.set()

    async def _stop_runtime(self, runtime: _ServerRuntime) -> None:
        runtime._stop_event.set()
        if runtime._task is not None:
            try:
                await asyncio.wait_for(runtime._task, timeout=5.0)
            except asyncio.TimeoutError:
                runtime._task.cancel()
                await asyncio.gather(runtime._task, return_exceptions=True)
            except Exception:
                pass
            runtime._task = None
        runtime.session = None
        runtime.connected = False

    async def shutdown(self) -> None:
        """Cleanly shut down all active MCP client sessions and server subprocesses."""
        runtimes = list(self._runtimes.values())
        await asyncio.gather(*(self._stop_runtime(rt) for rt in runtimes), return_exceptions=True)

    async def discover_tools(
        self,
        server_name: str | None = None,
        refresh: bool = False,
    ) -> list[DiscoveredTool]:
        """Return tools discovered via MCP list_tools() for one or all connected servers."""
        target_names = [server_name] if server_name is not None else list(self._specs.keys())
        discovered: list[DiscoveredTool] = []

        for name in target_names:
            runtime = self._runtimes.get(name)
            if runtime is None or not runtime.connected or runtime.session is None:
                if server_name is not None:
                    raise MCPServerNotConnectedError(
                        f"MCP server '{name}' is not connected."
                    )
                continue

            if refresh:
                tools_result = await runtime.session.list_tools()
                runtime.tools = [
                    DiscoveredTool(
                        server_name=name,
                        name=tool.name,
                        description=tool.description,
                        input_schema=dict(tool.input_schema or {}),
                    )
                    for tool in tools_result.tools
                ]
            discovered.extend(runtime.tools)

        return discovered

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> Any:
        """Invoke a tool on a connected MCP server using its ClientSession."""
        runtime = self._runtimes.get(server_name)
        if runtime is None or not runtime.connected or runtime.session is None:
            raise MCPServerNotConnectedError(
                f"Cannot call '{tool_name}': MCP server '{server_name}' is not connected."
            )

        try:
            result = await runtime.session.call_tool(
                name=tool_name,
                arguments=arguments or {},
                read_timeout_seconds=timeout_seconds,
            )
        except Exception as exc:
            raise MCPToolExecutionError(
                f"MCP tool '{server_name}.{tool_name}' invocation failed: {exc}"
            ) from exc

        if not isinstance(result, types.CallToolResult):
            raise MCPToolExecutionError(
                f"Unexpected MCP response type for '{server_name}.{tool_name}': {type(result).__name__}"
            )

        parsed = _parse_call_tool_result(result)
        if result.is_error:
            raise MCPToolExecutionError(
                f"MCP tool '{server_name}.{tool_name}' returned an error: {parsed}"
            )
        return parsed

    def health_status(self) -> dict[str, dict[str, Any]]:
        """Summarize connection status and discovered tools for each configured server."""
        status: dict[str, dict[str, Any]] = {}
        for name in self._specs:
            runtime = self._runtimes.get(name)
            if runtime is None:
                status[name] = {
                    "name": name,
                    "connected": False,
                    "tools": [],
                    "error": "Not started",
                }
            else:
                status[name] = {
                    "name": name,
                    "connected": runtime.connected,
                    "tools": [t.name for t in runtime.tools] if runtime.connected else [],
                    "error": runtime.error,
                }
        return status
