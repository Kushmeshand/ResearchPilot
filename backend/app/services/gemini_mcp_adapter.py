"""Gemini-to-MCP adapter bridging Google GenAI function calling with MCPClientManager."""

import asyncio
from dataclasses import dataclass
import logging
import re
from typing import Any, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from backend.app.core.config import Settings
from backend.app.core.exceptions import (
    ConfigurationError,
    LLMQuotaError,
    LLMServiceError,
    LLMTimeoutError,
)
from backend.app.models.schemas import ChatMessageResponse, ToolExecutionRecord
from backend.mcp_client import DiscoveredTool, MCPClientError, MCPClientManager

logger = logging.getLogger(__name__)

_SYSTEM_INSTRUCTION = (
    "You are ResearchPilot, an expert AI research assistant connected to real MCP tools for "
    "literature search (OpenAlex), local PDF processing (PyMuPDF), and strict citation "
    "formatting/validation (IEEE, APA, and MLA).\n\n"
    "### Grounding & Tool Rules\n"
    "- When answering research, document, or citation requests, rely on retrieved document excerpts "
    "or call the appropriate MCP tools rather than guessing facts, paper metadata, PDF contents, or citations.\n"
    "- Never invent methods, results, statistics, authors, titles, years, DOIs, or page numbers.\n"
    "- Every factual claim derived from retrieved papers must retain its exact source page reference, "
    "such as `(Paper Title, p. 3)`.\n"
    "- Preserve scientific terminology, units, and numerical values exactly as reported in the retrieved sources.\n"
    "- If retrieved evidence is insufficient to answer any part of the question, state that explicitly.\n\n"
    "### Formatting & Structure Rules\n"
    "- Output clean, unescaped GitHub-Flavored Markdown (never output escaped characters like `\\*\\*` or `\\*`).\n"
    "- Use clear descriptive headings (`##`, `###`) and organize multi-part answers into numbered sections.\n"
    "- Use concise bullet points for supporting details and highlight key technical terms in **bold**.\n"
    "- Use Markdown tables only when comparing multiple papers, methods, sensors, algorithms, or datasets.\n"
    "- Keep explanations concise, readable, and technically rigorous.\n\n"
    "### Research-Specific Templates (apply when relevant)\n"
    "- **Methodology questions**: Organize by numbered research method, explaining each approach and its supporting page citations.\n"
    "- **Sensor questions**: Include a clean Markdown comparison table (e.g., Sensor / Modality, Target Parameter, Key Performance / Characteristics, Source) when multiple sensors are discussed.\n"
    "- **Research gap questions**: Separate **Identified Research Gaps** from **Suggested Future Work** into distinct sections.\n"
    "- **Paper comparison**: Present a structured Markdown comparison table across relevant dimensions with inline page citations.\n"
    "- **Summary questions**: Organize into **Overview**, **Key Findings**, **Methods**, and **Limitations** sections where supported by retrieved evidence."
)

_CODE_OR_MATH_RE = re.compile(r"(```[\s\S]*?```|`[^`\n]+`|\$\$[\s\S]*?\$\$|\$[^$\n]+\$)")
_ESCAPED_MD_RE = re.compile(r"\\([*_#|`\[\]])")


def normalize_markdown_reply(text: str) -> str:
    """Unescape accidentally escaped Markdown markers outside code/math spans and tidy spacing."""
    if not text:
        return ""
    parts = _CODE_OR_MATH_RE.split(text)
    normalized_parts: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            normalized_parts.append(part)
        else:
            normalized_parts.append(_ESCAPED_MD_RE.sub(r"\1", part))
    cleaned = "".join(normalized_parts)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


class AsyncContentGenerator(Protocol):
    """Minimal protocol for async Gemini content generation (supports real SDK and test doubles)."""

    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> Any:
        ...


class GoogleGenAIAdapterClient:
    """Thin wrapper over google.genai.Client.aio.models for clean async generation."""

    def __init__(self, api_key: str, timeout_seconds: float = 30.0) -> None:
        timeout_ms = max(1000, int(timeout_seconds * 1000))
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> Any:
        return await self._client.aio.models.generate_content(
            model=model,
            contents=contents,
            config=config,
        )


@dataclass
class AdapterChatResult:
    """Result returned by GeminiMCPAdapter.run_chat()."""

    reply: str
    model: str
    tool_executions: list[ToolExecutionRecord]
    rounds_used: int
    discovered_tools_count: int


def make_gemini_tool_name(server_name: str, tool_name: str) -> str:
    """Create a deterministic, Gemini-compatible function name for an MCP tool."""
    return f"{server_name}__{tool_name}"


def mcp_tools_to_gemini_declarations(
    tools: list[DiscoveredTool],
) -> tuple[list[types.FunctionDeclaration], dict[str, tuple[str, str]]]:
    """Convert discovered MCP tools into Gemini FunctionDeclarations and a routing map."""
    declarations: list[types.FunctionDeclaration] = []
    routing_map: dict[str, tuple[str, str]] = {}

    for tool in tools:
        gemini_name = make_gemini_tool_name(tool.server_name, tool.name)
        routing_map[gemini_name] = (tool.server_name, tool.name)
        schema = dict(tool.input_schema) if tool.input_schema else {"type": "object", "properties": {}}
        declarations.append(
            types.FunctionDeclaration(
                name=gemini_name,
                description=tool.description or f"{tool.server_name}.{tool.name}",
                parameters_json_schema=schema,
            )
        )

    return declarations, routing_map


def _extract_text_from_response(response: Any) -> str:
    """Extract text parts safely without triggering mixed-part warnings."""
    candidates = getattr(response, "candidates", None) or []
    if candidates:
        content = getattr(candidates[0], "content", None)
        parts = getattr(content, "parts", None) or []
        text_chunks = [
            part.text
            for part in parts
            if getattr(part, "text", None) is not None and not getattr(part, "thought", False)
        ]
        if text_chunks:
            return "\n".join(text_chunks).strip()
    raw_text = getattr(response, "text", None)
    return raw_text.strip() if isinstance(raw_text, str) else ""


def _build_preview(result: Any) -> Any:
    """Create a compact preview of an MCP tool result for response metadata and persistence."""
    if isinstance(result, dict):
        preview = {}
        for key, value in list(result.items())[:8]:
            if isinstance(value, list):
                preview[key] = f"[{len(value)} items]" if len(value) > 3 else value
            elif isinstance(value, str) and len(value) > 300:
                preview[key] = value[:300] + "..."
            else:
                preview[key] = value
        return preview
    if isinstance(result, str) and len(result) > 300:
        return result[:300] + "..."
    return result


def _history_to_gemini_contents(
    history: list[ChatMessageResponse],
    new_user_message: str,
) -> list[types.Content]:
    """Convert stored SQLite chat messages plus the new message into Gemini Content items."""
    contents: list[types.Content] = []
    for msg in history:
        gemini_role = "model" if msg.role == "assistant" else "user"
        contents.append(
            types.Content(
                role=gemini_role,
                parts=[types.Part.from_text(text=msg.content)],
            )
        )
    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=new_user_message)],
        )
    )
    return contents


class GeminiMCPAdapter:
    """Orchestrates Gemini function calling against live MCPClientManager sessions."""

    def __init__(
        self,
        *,
        settings: Settings,
        mcp_client: MCPClientManager | None,
        generator: AsyncContentGenerator | None = None,
    ) -> None:
        self.settings = settings
        self.mcp_client = mcp_client
        self._generator = generator

    def _get_generator(self) -> AsyncContentGenerator:
        if self._generator is not None:
            return self._generator
        api_key = (self.settings.gemini_api_key or "").strip()
        if not api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in your .env file."
            )
        self._generator = GoogleGenAIAdapterClient(
            api_key=api_key,
            timeout_seconds=self.settings.gemini_timeout_seconds,
        )
        return self._generator

    async def _call_gemini(
        self,
        generator: AsyncContentGenerator,
        contents: list[types.Content],
        config: types.GenerateContentConfig,
    ) -> Any:
        for attempt in range(2):
            try:
                return await asyncio.wait_for(
                    generator.generate_content(
                        model=self.settings.gemini_model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=self.settings.gemini_timeout_seconds,
                )
            except asyncio.TimeoutError as exc:
                raise LLMTimeoutError(
                    f"Gemini request timed out after {self.settings.gemini_timeout_seconds}s."
                ) from exc
            except genai_errors.APIError as exc:
                message = str(exc)
                status_code = getattr(exc, "code", None)
                if status_code == 429 or "RESOURCE_EXHAUSTED" in message.upper() or "QUOTA" in message.upper():
                    raise LLMQuotaError(
                        "Gemini API quota or rate limit exceeded. Please retry later.",
                        details={"provider_code": status_code},
                    ) from exc
                if isinstance(status_code, int) and status_code >= 500 and attempt == 0:
                    logger.warning("Transient Gemini 5xx error (%s); retrying once.", status_code)
                    await asyncio.sleep(1.0)
                    continue
                raise LLMServiceError(
                    f"Gemini API error: {message}",
                    details={"provider_code": status_code},
                ) from exc
            except Exception as exc:
                raise LLMServiceError(f"Unexpected Gemini communication error: {exc}") from exc

    async def run_chat(
        self,
        *,
        user_message: str,
        history: list[ChatMessageResponse] | None = None,
        use_mcp_tools: bool = True,
        rag_context: str | None = None,
    ) -> AdapterChatResult:
        """Send a user prompt to Gemini, execute any requested MCP tools, and return the final answer."""
        generator = self._get_generator()

        discovered_tools: list[DiscoveredTool] = []
        routing_map: dict[str, tuple[str, str]] = {}
        gemini_tools: list[types.Tool] | None = None

        if use_mcp_tools and self.mcp_client is not None:
            discovered_tools = await self.mcp_client.discover_tools(refresh=True)
            if discovered_tools:
                declarations, routing_map = mcp_tools_to_gemini_declarations(discovered_tools)
                gemini_tools = [types.Tool(function_declarations=declarations)]

        config = types.GenerateContentConfig(
            system_instruction=_SYSTEM_INSTRUCTION,
            tools=gemini_tools,
        )
        effective_message = (
            f"{rag_context}\n\n[User Question]\n{user_message}" if rag_context else user_message
        )
        contents = _history_to_gemini_contents(history or [], effective_message)
        tool_executions: list[ToolExecutionRecord] = []

        for round_index in range(1, self.settings.gemini_max_tool_rounds + 1):
            response = await self._call_gemini(generator, contents, config)
            function_calls = list(getattr(response, "function_calls", None) or [])

            if not function_calls:
                reply_text = normalize_markdown_reply(_extract_text_from_response(response))
                if not reply_text:
                    raise LLMServiceError("Gemini returned an empty response with no text or tool calls.")
                return AdapterChatResult(
                    reply=reply_text,
                    model=self.settings.gemini_model,
                    tool_executions=tool_executions,
                    rounds_used=round_index,
                    discovered_tools_count=len(discovered_tools),
                )

            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None) is not None:
                contents.append(candidates[0].content)
            else:
                fc_parts = [
                    types.Part.from_function_call(
                        name=fc.name,
                        args=dict(fc.args or {}),
                    )
                    for fc in function_calls
                ]
                contents.append(types.Content(role="model", parts=fc_parts))

            function_response_parts: list[types.Part] = []
            for fc in function_calls:
                fn_name = fc.name
                fn_args = dict(getattr(fc, "args", None) or {})
                fn_id = getattr(fc, "id", None)

                target = routing_map.get(fn_name)
                if target is None or self.mcp_client is None:
                    error_msg = f"Requested tool '{fn_name}' is not available on any connected MCP server."
                    tool_executions.append(
                        ToolExecutionRecord(
                            server_name="unknown",
                            tool_name=fn_name,
                            arguments=fn_args,
                            success=False,
                            error=error_msg,
                            round_index=round_index,
                            result_preview=None,
                        )
                    )
                    response_payload: dict[str, Any] = {"error": error_msg}
                else:
                    server_name, mcp_tool_name = target
                    try:
                        raw_result = await self.mcp_client.call_tool(
                            server_name=server_name,
                            tool_name=mcp_tool_name,
                            arguments=fn_args,
                        )
                        tool_executions.append(
                            ToolExecutionRecord(
                                server_name=server_name,
                                tool_name=mcp_tool_name,
                                arguments=fn_args,
                                success=True,
                                error=None,
                                round_index=round_index,
                                result_preview=_build_preview(raw_result),
                            )
                        )
                        response_payload = (
                            raw_result if isinstance(raw_result, dict) else {"result": raw_result}
                        )
                    except MCPClientError as exc:
                        logger.warning(
                            "MCP tool execution failed for %s.%s: %s",
                            server_name,
                            mcp_tool_name,
                            exc,
                        )
                        tool_executions.append(
                            ToolExecutionRecord(
                                server_name=server_name,
                                tool_name=mcp_tool_name,
                                arguments=fn_args,
                                success=False,
                                error=str(exc),
                                round_index=round_index,
                                result_preview=None,
                            )
                        )
                        response_payload = {"error": str(exc)}

                function_response_parts.append(
                    types.Part.from_function_response(
                        name=fn_name,
                        response=response_payload,
                        id=fn_id,
                    )
                )

            contents.append(types.Content(role="user", parts=function_response_parts))

        raise LLMServiceError(
            f"Exceeded maximum tool-calling rounds ({self.settings.gemini_max_tool_rounds}) "
            "before receiving a final answer from Gemini."
        )
