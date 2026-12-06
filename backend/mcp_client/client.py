"""Official MCP SDK client manager running inside the ResearchPilot MCP Host."""

import asyncio
from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import tempfile
import time
from typing import IO, Any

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
    """Tracks a single MCP server's background stdio session task and diagnostics."""

    spec: MCPServerSpec
    connected: bool = False
    error: str | None = None
    stderr_tail: str | None = None
    tools: list[DiscoveredTool] = field(default_factory=list)
    session: ClientSession | None = None
    connected_at: float | None = None
    _stopping: bool = False
    _ready_event: asyncio.Event = field(default_factory=asyncio.Event)
    _stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    _task: asyncio.Task[None] | None = None
    _stderr_file: IO[str] | None = None


def _format_exception(exc: BaseException) -> str:
    """Recursively unwrap ExceptionGroup/BaseExceptionGroup into a concise diagnostic string."""
    sub_exceptions = getattr(exc, "exceptions", None)
    if sub_exceptions:
        parts = [_format_exception(sub) for sub in sub_exceptions]
        unique_parts = list(dict.fromkeys(p for p in parts if p))
        if unique_parts:
            return "; ".join(unique_parts)
    detail = str(exc).strip()
    return f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__


def _read_stderr_tail(stderr_file: IO[str] | None, max_chars: int = 1500) -> str | None:
    """Read captured subprocess stderr output safely."""
    if stderr_file is None:
        return None
    try:
        stderr_file.flush()
        stderr_file.seek(0)
        content = stderr_file.read().strip()
        if not content:
            return None
        if len(content) > max_chars:
            return "...\n" + content[-max_chars:]
        return content
    except Exception:
        return None


def _close_stderr_file(stderr_file: IO[str] | None) -> None:
    if stderr_file is None:
        return
    try:
        stderr_file.close()
    except Exception:
        pass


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
        connect_timeout_seconds: float = 45.0,
    ) -> None:
        self._specs: dict[str, MCPServerSpec] = {spec.name: spec for spec in server_specs}
        self._runtimes: dict[str, _ServerRuntime] = {}
        self._locks: dict[str, asyncio.Lock] = {
            spec.name: asyncio.Lock() for spec in server_specs
        }
        self._connect_timeout_seconds = connect_timeout_seconds

    async def __aenter__(self) -> "MCPClientManager":
        await self.startup()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.shutdown()

    async def startup(self, raise_on_failure: bool = False) -> dict[str, bool]:
        """Start and connect to all configured MCP servers sequentially to avoid CPU spikes."""
        results: dict[str, bool] = {}
        for name in self._specs:
            try:
                results[name] = await self.connect_server(
                    name,
                    raise_on_failure=raise_on_failure,
                )
            except Exception:
                if raise_on_failure:
                    raise
                results[name] = False
        return results

    async def connect_server(self, server_name: str, raise_on_failure: bool = True) -> bool:
        """Start a single MCP server over stdio, initialize its session, and discover tools."""
        spec = self._specs.get(server_name)
        if spec is None:
            raise MCPServerNotConnectedError(f"Unknown MCP server '{server_name}'.")

        lock = self._locks.setdefault(server_name, asyncio.Lock())
        async with lock:
            existing = self._runtimes.get(server_name)
            if existing is not None and existing.connected and existing.session is not None:
                return True
            if existing is not None:
                await self._stop_runtime(existing)

            stderr_file = tempfile.TemporaryFile(
                mode="w+",
                encoding="utf-8",
                errors="replace",
            )
            runtime = _ServerRuntime(spec=spec, _stderr_file=stderr_file)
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
                stderr_tail = _read_stderr_tail(runtime._stderr_file)
                runtime.connected = False
                runtime.stderr_tail = stderr_tail
                timeout_msg = (
                    f"Timed out after {self._connect_timeout_seconds}s connecting to '{server_name}'."
                )
                if stderr_tail:
                    timeout_msg = f"{timeout_msg} stderr: {stderr_tail}"
                runtime.error = timeout_msg
                logger.error("MCP server '%s' timed out on startup: %s", server_name, timeout_msg)
                await self._stop_runtime(runtime, preserve_error=True)
                if raise_on_failure:
                    raise MCPConnectionError(runtime.error) from exc
                return False

            if not runtime.connected:
                if runtime.error is None:
                    stderr_tail = _read_stderr_tail(runtime._stderr_file)
                    runtime.stderr_tail = stderr_tail
                    runtime.error = (
                        f"MCP server '{server_name}' exited before completing handshake."
                        + (f" stderr: {stderr_tail}" if stderr_tail else "")
                    )
                await self._stop_runtime(runtime, preserve_error=True)
                if raise_on_failure:
                    raise MCPConnectionError(runtime.error)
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
            async with stdio_client(params, errlog=runtime._stderr_file) as (read_stream, write_stream):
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
                    runtime.stderr_tail = None
                    runtime.connected_at = time.monotonic()
                    runtime._ready_event.set()
                    await runtime._stop_event.wait()
        except BaseException as exc:
            stderr_tail = _read_stderr_tail(runtime._stderr_file)
            runtime.stderr_tail = stderr_tail
            if not runtime._stopping:
                formatted = _format_exception(exc)
                error_msg = formatted + (f" | stderr: {stderr_tail}" if stderr_tail else "")
                runtime.error = error_msg
                logger.error("MCP server '%s' session failed: %s", spec.name, error_msg)
            if isinstance(exc, asyncio.CancelledError) and runtime._stopping:
                raise
        finally:
            runtime.session = None
            runtime.connected = False
            runtime.connected_at = None
            if not runtime._stopping and runtime.error is None:
                stderr_tail = _read_stderr_tail(runtime._stderr_file)
                runtime.stderr_tail = stderr_tail
                runtime.error = (
                    f"MCP server '{spec.name}' terminated unexpectedly."
                    + (f" | stderr: {stderr_tail}" if stderr_tail else "")
                )
            runtime._ready_event.set()
            _close_stderr_file(runtime._stderr_file)
            runtime._stderr_file = None

    async def _stop_runtime(
        self,
        runtime: _ServerRuntime,
        *,
        preserve_error: bool = False,
    ) -> None:
        saved_error = runtime.error
        saved_stderr = runtime.stderr_tail
        runtime._stopping = True
        runtime._stop_event.set()
        if runtime._task is not None:
            try:
                await asyncio.wait_for(runtime._task, timeout=5.0)
            except asyncio.TimeoutError:
                runtime._task.cancel()
                await asyncio.gather(runtime._task, return_exceptions=True)
            except BaseException:
                pass
            runtime._task = None
        _close_stderr_file(runtime._stderr_file)
        runtime._stderr_file = None
        runtime.session = None
        runtime.connected = False
        runtime.connected_at = None
        if preserve_error and saved_error is not None:
            runtime.error = saved_error
        if preserve_error and saved_stderr is not None:
            runtime.stderr_tail = saved_stderr

    async def shutdown(self) -> None:
        """Cleanly shut down all active MCP client sessions and server subprocesses."""
        runtimes = list(self._runtimes.values())
        await asyncio.gather(*(self._stop_runtime(rt) for rt in runtimes), return_exceptions=True)

    async def _ensure_connected(self, server_name: str) -> ClientSession:
        runtime = self._runtimes.get(server_name)
        if runtime is None or not runtime.connected or runtime.session is None:
            await self.connect_server(server_name, raise_on_failure=True)
            runtime = self._runtimes.get(server_name)
        if runtime is None or not runtime.connected or runtime.session is None:
            raise MCPServerNotConnectedError(
                f"MCP server '{server_name}' is not connected."
            )
        return runtime.session

    async def discover_tools(
        self,
        server_name: str | None = None,
        refresh: bool = False,
    ) -> list[DiscoveredTool]:
        """Return tools discovered via MCP list_tools() for one or all connected servers."""
        target_names = [server_name] if server_name is not None else list(self._specs.keys())
        discovered: list[DiscoveredTool] = []

        for name in target_names:
            try:
                session = await self._ensure_connected(name)
            except MCPConnectionError:
                if server_name is not None:
                    raise
                continue

            runtime = self._runtimes[name]
            if refresh or not runtime.tools:
                tools_result = await session.list_tools()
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
        """Invoke a tool on a connected MCP server using its ClientSession (auto-reconnecting if needed)."""
        if server_name not in self._specs:
            raise MCPServerNotConnectedError(f"Unknown MCP server '{server_name}'.")

        try:
            session = await self._ensure_connected(server_name)
        except MCPConnectionError as exc:
            raise MCPServerNotConnectedError(
                f"Cannot call '{tool_name}': {exc}"
            ) from exc

        try:
            result = await session.call_tool(
                name=tool_name,
                arguments=arguments or {},
                read_timeout_seconds=timeout_seconds,
            )
        except Exception as exc:
            raise MCPToolExecutionError(
                f"MCP tool '{server_name}.{tool_name}' invocation failed: {_format_exception(exc)}"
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
        """Summarize connection status, discovered tools, and diagnostics per server."""
        status: dict[str, dict[str, Any]] = {}
        now = time.monotonic()
        for name, spec in self._specs.items():
            module_name = spec.args[1] if len(spec.args) >= 2 and spec.args[0] == "-m" else None
            command_name = Path(spec.command).name
            runtime = self._runtimes.get(name)
            if runtime is None:
                status[name] = {
                    "name": name,
                    "connected": False,
                    "tools": [],
                    "error": "Not started",
                    "stderr_tail": None,
                    "command": command_name,
                    "module": module_name,
                    "uptime_seconds": None,
                }
            else:
                uptime = (
                    round(now - runtime.connected_at, 2)
                    if runtime.connected and runtime.connected_at is not None
                    else None
                )
                status[name] = {
                    "name": name,
                    "connected": runtime.connected,
                    "tools": [t.name for t in runtime.tools] if runtime.connected else [],
                    "error": runtime.error,
                    "stderr_tail": runtime.stderr_tail,
                    "command": command_name,
                    "module": module_name,
                    "uptime_seconds": uptime,
                }
        return status
