"""Deterministic unit & integration tests for the Gemini-to-MCP adapter and /api/chat."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from typing import Any, Iterator

from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
from google.genai import types
import pymupdf
import pytest

from backend.app.core.config import Settings
from backend.app.core.exceptions import ConfigurationError, LLMQuotaError
from backend.app.main import create_app
from backend.app.services.gemini_mcp_adapter import (
    GeminiMCPAdapter,
    mcp_tools_to_gemini_declarations,
)
from backend.mcp_client import DiscoveredTool, MCPClientManager, build_default_server_specs


@contextmanager
def _mock_openalex_http_server() -> Iterator[str]:
    sample_work = {
        "id": "https://openalex.org/W2741809807",
        "display_name": "Attention Is All You Need",
        "publication_year": 2017,
        "doi": "https://doi.org/10.48550/arXiv.1706.03762",
        "cited_by_count": 120000,
        "authorships": [
            {"author": {"display_name": "Ashish Vaswani"}},
            {"author": {"display_name": "Noam Shazeer"}},
        ],
        "primary_location": {
            "landing_page_url": "https://arxiv.org/abs/1706.03762",
            "pdf_url": "https://arxiv.org/pdf/1706.03762",
            "source": {"display_name": "NeurIPS"},
        },
        "open_access": {"is_oa": True, "oa_status": "green", "oa_url": "https://arxiv.org/pdf/1706.03762"},
        "best_oa_location": {"pdf_url": "https://arxiv.org/pdf/1706.03762"},
        "abstract_inverted_index": {"Transformers": [0], "replace": [1], "recurrence.": [2]},
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/works?"):
                body = json.dumps({"meta": {"count": 1}, "results": [sample_work]}).encode()
                self.send_response(200)
            else:
                body = json.dumps(sample_work).encode()
                self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()


class _FakeGeminiGenerator:
    """Scripted async Gemini generator recording each round's inputs and tools."""

    def __init__(self, scripted_responses: list[Any]) -> None:
        self._responses = list(scripted_responses)
        self.calls: list[dict[str, Any]] = []

    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> Any:
        self.calls.append(
            {
                "model": model,
                "contents": list(contents),
                "config": config,
            }
        )
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item


def _make_fc_response(calls: list[tuple[str, dict[str, Any], str]]) -> Any:
    fc_objects = [
        types.FunctionCall(name=name, args=args, id=call_id)
        for name, args, call_id in calls
    ]
    parts = [types.Part(function_call=fc) for fc in fc_objects]
    candidate = SimpleNamespace(content=types.Content(role="model", parts=parts))
    return SimpleNamespace(
        function_calls=fc_objects,
        candidates=[candidate],
        text=None,
    )


def _make_text_response(text: str) -> Any:
    parts = [types.Part.from_text(text=text)]
    candidate = SimpleNamespace(content=types.Content(role="model", parts=parts))
    return SimpleNamespace(
        function_calls=[],
        candidates=[candidate],
        text=text,
    )


def test_mcp_tools_to_gemini_declarations_conversion() -> None:
    tools = [
        DiscoveredTool(
            server_name="citation",
            name="generate_ieee_citation",
            description="Format IEEE citation",
            input_schema={"type": "object", "properties": {"title": {"type": "string"}}},
        )
    ]
    decls, routing = mcp_tools_to_gemini_declarations(tools)
    assert len(decls) == 1
    assert decls[0].name == "citation__generate_ieee_citation"
    assert decls[0].description == "Format IEEE citation"
    assert routing["citation__generate_ieee_citation"] == ("citation", "generate_ieee_citation")


@pytest.mark.asyncio
async def test_adapter_simple_text_generation_mocked(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'simple.db'}",
        upload_dir=str(tmp_path / "uploads"),
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
    )
    fake_gen = _FakeGeminiGenerator([_make_text_response("MCP decouples tools from LLM hosts.")])
    adapter = GeminiMCPAdapter(settings=settings, mcp_client=None, generator=fake_gen)

    res = await adapter.run_chat(user_message="What is MCP?", use_mcp_tools=False)
    assert res.reply == "MCP decouples tools from LLM hosts."
    assert res.rounds_used == 1
    assert res.tool_executions == []
    assert res.discovered_tools_count == 0


@pytest.mark.asyncio
async def test_adapter_multi_round_real_mcp_tool_calling_with_mocked_gemini(tmp_path: Path) -> None:
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Abstract\nAttention Is All You Need uses self-attention.")
    doc.save(upload_dir / "attention.pdf")
    doc.close()

    with _mock_openalex_http_server() as openalex_url:
        settings = Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'multi.db'}",
            upload_dir=str(upload_dir),
            openalex_base_url=openalex_url,
            mcp_python_executable=sys.executable,
            gemini_api_key="test-key",
            gemini_model="gemini-3.5-flash-lite",
            gemini_max_tool_rounds=5,
        )
        specs = build_default_server_specs(settings)

        # Round 1: search OpenAlex + read local PDF in parallel
        round1 = _make_fc_response(
            [
                ("research_search__search_papers", {"query": "Attention Is All You Need", "limit": 1}, "c1"),
                ("document_processing__read_pdf", {"filename": "attention.pdf"}, "c2"),
            ]
        )
        # Round 2: use metadata from round 1 to generate IEEE citation via citation MCP server
        round2 = _make_fc_response(
            [
                (
                    "citation__generate_ieee_citation",
                    {
                        "title": "Attention Is All You Need",
                        "authors": ["Ashish Vaswani", "Noam Shazeer"],
                        "publication_year": 2017,
                        "venue": "NeurIPS",
                        "doi": "10.48550/arXiv.1706.03762",
                    },
                    "c3",
                )
            ]
        )
        # Round 3: final natural-language response after receiving MCP tool outputs
        round3 = _make_text_response(
            'Found "Attention Is All You Need" (2017) and verified IEEE citation: '
            'A. Vaswani and N. Shazeer, "Attention Is All You Need," NeurIPS, 2017.'
        )

        fake_gen = _FakeGeminiGenerator([round1, round2, round3])

        async with MCPClientManager(specs, connect_timeout_seconds=15.0) as mcp_client:
            adapter = GeminiMCPAdapter(settings=settings, mcp_client=mcp_client, generator=fake_gen)
            result = await adapter.run_chat(
                user_message="Find Attention Is All You Need, read attention.pdf, and cite it in IEEE.",
                use_mcp_tools=True,
            )

        assert result.discovered_tools_count == 10
        assert result.rounds_used == 3
        assert len(result.tool_executions) == 3
        assert all(exec_rec.success for exec_rec in result.tool_executions)
        assert [e.tool_name for e in result.tool_executions] == [
            "search_papers",
            "read_pdf",
            "generate_ieee_citation",
        ]
        # Verify real MCP tool results were sent back to Gemini in subsequent rounds
        round2_contents = fake_gen.calls[1]["contents"]
        tool_resp_parts = round2_contents[-1].parts
        assert tool_resp_parts[0].function_response.response["success"] is True
        assert tool_resp_parts[0].function_response.response["results"][0]["title"] == "Attention Is All You Need"
        assert "self-attention" in tool_resp_parts[1].function_response.response["pages"][0]["text"]

        round3_contents = fake_gen.calls[2]["contents"]
        citation_resp = round3_contents[-1].parts[0].function_response.response
        assert "A. Vaswani and N. Shazeer" in citation_resp["citation"]


@pytest.mark.asyncio
async def test_missing_api_key_and_quota_error_handling(tmp_path: Path) -> None:
    missing_key_settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'nokey.db'}",
        upload_dir=str(tmp_path / "uploads"),
        gemini_api_key="",
    )
    adapter_no_key = GeminiMCPAdapter(settings=missing_key_settings, mcp_client=None)
    with pytest.raises(ConfigurationError):
        await adapter_no_key.run_chat(user_message="Hello")

    quota_exc = genai_errors.ClientError(
        429,
        {"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}},
    )
    quota_settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'quota.db'}",
        upload_dir=str(tmp_path / "uploads"),
        gemini_api_key="test-key",
    )
    adapter_quota = GeminiMCPAdapter(
        settings=quota_settings,
        mcp_client=None,
        generator=_FakeGeminiGenerator([quota_exc]),
    )
    with pytest.raises(LLMQuotaError):
        await adapter_quota.run_chat(user_message="Hello", use_mcp_tools=False)


def test_chat_endpoint_persists_history_and_handles_missing_key(tmp_path: Path) -> None:
    # Missing key via /api/chat returns 503 CONFIGURATION_ERROR
    no_key_settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'api_nokey.db'}",
        upload_dir=str(tmp_path / "uploads"),
        mcp_auto_connect=False,
        gemini_api_key=None,
    )
    app_no_key = create_app(settings=no_key_settings)
    with TestClient(app_no_key) as client:
        err_resp = client.post("/api/chat", json={"message": "Search papers"})
        assert err_resp.status_code == 503
        assert err_resp.json()["error"]["code"] == "CONFIGURATION_ERROR"

    # With fake generator + real MCP servers: verifies /api/chat + SQLite persistence
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'chat_hist.db'}",
        upload_dir=str(tmp_path / "uploads"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
    )
    app = create_app(settings=settings)
    app.state.gemini_generator = _FakeGeminiGenerator(
        [
            _make_fc_response(
                [
                    (
                        "citation__validate_paper_metadata",
                        {"title": "Test Paper", "authors": ["Ada Lovelace"], "publication_year": 2024},
                        "call_1",
                    )
                ]
            ),
            _make_text_response("Metadata is valid for Test Paper (2024)."),
            _make_text_response("Follow-up acknowledged."),
        ]
    )

    with TestClient(app) as client:
        turn1 = client.post(
            "/api/chat",
            json={"message": "Validate Test Paper by Ada Lovelace (2024)."},
        )
        assert turn1.status_code == 200
        body1 = turn1.json()
        conv_id = body1["conversation_id"]
        assert body1["discovered_tools_count"] == 10
        assert body1["rounds_used"] == 2
        assert body1["tool_executions"][0]["server_name"] == "citation"
        assert body1["tool_executions"][0]["tool_name"] == "validate_paper_metadata"
        assert body1["tool_executions"][0]["success"] is True

        # Follow-up turn in the same conversation
        turn2 = client.post(
            "/api/chat",
            json={"message": "Thanks!", "conversation_id": conv_id},
        )
        assert turn2.status_code == 200
        assert turn2.json()["conversation_id"] == conv_id

        # Verify SQLite conversation history persisted all 4 messages
        hist_resp = client.get(f"/api/chat/conversations/{conv_id}")
        assert hist_resp.status_code == 200
        hist = hist_resp.json()
        assert len(hist["messages"]) == 4
        assert [m["role"] for m in hist["messages"]] == ["user", "assistant", "user", "assistant"]
        assert hist["messages"][1]["tool_executions"][0]["tool_name"] == "validate_paper_metadata"
