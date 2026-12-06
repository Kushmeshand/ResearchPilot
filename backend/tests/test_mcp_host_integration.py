"""End-to-end MCP Host and Client integration tests over real stdio transport."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import threading
from typing import Iterator

from fastapi.testclient import TestClient
import pymupdf
import pytest

from backend.app.core.config import PROJECT_ROOT, Settings
from backend.app.main import create_app
from backend.mcp_client import (
    MCPClientManager,
    MCPConnectionError,
    MCPServerSpec,
    build_default_server_specs,
)


@contextmanager
def _mock_openalex_http_server() -> Iterator[str]:
    """Run a lightweight local HTTP server mimicking OpenAlex responses for stdio MCP tests."""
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
            "source": {"display_name": "arXiv"},
        },
        "open_access": {
            "is_oa": True,
            "oa_status": "green",
            "oa_url": "https://arxiv.org/pdf/1706.03762",
        },
        "best_oa_location": {
            "pdf_url": "https://arxiv.org/pdf/1706.03762",
        },
        "abstract_inverted_index": {
            "We": [0],
            "propose": [1],
            "the": [2],
            "Transformer.": [3],
        },
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/works?"):
                body = json.dumps({"meta": {"count": 1}, "results": [sample_work]}).encode()
                self.send_response(200)
            elif self.path.startswith("/works/W2741809807"):
                body = json.dumps(sample_work).encode()
                self.send_response(200)
            else:
                body = json.dumps({"error": "Not found"}).encode()
                self.send_response(404)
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


def _create_sample_pdf(target_path: Path) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "Abstract\nThis study evaluates Model Context Protocol servers for research.\n"
        "1. Introduction\nModular MCP tools improve citation accuracy.",
    )
    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        "2. Methodology\nWe test PyMuPDF page preservation and OpenAlex search.\n"
        "Conclusion\nDecoupled MCP servers simplify verification.",
    )
    doc.save(target_path)
    doc.close()


@pytest.mark.asyncio
async def test_mcp_servers_startup_discovery_and_invocations(tmp_path: Path) -> None:
    upload_dir = tmp_path / "uploads"
    _create_sample_pdf(upload_dir / "sample_paper.pdf")

    with _mock_openalex_http_server() as openalex_url:
        settings = Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'mcp_test.db'}",
            upload_dir=str(upload_dir),
            openalex_base_url=openalex_url,
            mcp_python_executable=sys.executable,
            mcp_auto_connect=True,
        )
        specs = build_default_server_specs(settings)

        async with MCPClientManager(specs, connect_timeout_seconds=15.0) as mcp_client:
            health = mcp_client.health_status()
            assert health["research_search"]["connected"] is True
            assert health["document_processing"]["connected"] is True
            assert health["citation"]["connected"] is True

            # Verify MCP tool discovery via ClientSession.list_tools()
            discovered = await mcp_client.discover_tools()
            tools_by_server: dict[str, set[str]] = {}
            for tool in discovered:
                tools_by_server.setdefault(tool.server_name, set()).add(tool.name)

            assert tools_by_server["research_search"] == {
                "search_papers",
                "get_paper_details",
                "get_open_access_pdf",
            }
            assert tools_by_server["document_processing"] == {
                "read_pdf",
                "extract_sections",
                "search_document",
            }
            assert tools_by_server["citation"] == {
                "generate_ieee_citation",
                "generate_apa_citation",
                "generate_mla_citation",
                "validate_paper_metadata",
            }

            # 1. Invoke Research Search MCP tools over stdio
            search_res = await mcp_client.call_tool(
                "research_search",
                "search_papers",
                {"query": "Attention Is All You Need", "limit": 3},
            )
            assert search_res["success"] is True
            assert len(search_res["results"]) == 1
            assert search_res["results"][0]["title"] == "Attention Is All You Need"
            assert search_res["results"][0]["abstract"] == "We propose the Transformer."

            oa_res = await mcp_client.call_tool(
                "research_search",
                "get_open_access_pdf",
                {"paper_id": "W2741809807"},
            )
            assert oa_res["success"] is True
            assert oa_res["has_pdf"] is True
            assert oa_res["pdf_url"] == "https://arxiv.org/pdf/1706.03762"

            # 2. Invoke Document Processing MCP tools over stdio
            pdf_res = await mcp_client.call_tool(
                "document_processing",
                "read_pdf",
                {"filename": "sample_paper.pdf"},
            )
            assert pdf_res["success"] is True
            assert pdf_res["total_pages"] == 2
            assert pdf_res["pages"][0]["page_number"] == 1
            assert "Model Context Protocol" in pdf_res["pages"][0]["text"]
            assert pdf_res["pages"][1]["page_number"] == 2
            assert "PyMuPDF" in pdf_res["pages"][1]["text"]

            sections_res = await mcp_client.call_tool(
                "document_processing",
                "extract_sections",
                {"filename": "sample_paper.pdf"},
            )
            assert sections_res["success"] is True
            headings = [s["heading"] for s in sections_res["sections"]]
            assert "Abstract" in headings
            assert "2. Methodology" in headings

            search_doc_res = await mcp_client.call_tool(
                "document_processing",
                "search_document",
                {"filename": "sample_paper.pdf", "query": "PyMuPDF"},
            )
            assert search_doc_res["success"] is True
            assert search_doc_res["match_count"] == 1
            assert search_doc_res["matches"][0]["page_number"] == 2

            # Path traversal attempt must be rejected
            traversal_res = await mcp_client.call_tool(
                "document_processing",
                "read_pdf",
                {"filename": "../secret.pdf"},
            )
            assert traversal_res["success"] is False
            assert "escapes" in traversal_res["error"].lower()

            # 3. Invoke Citation MCP tools over stdio
            ieee_res = await mcp_client.call_tool(
                "citation",
                "generate_ieee_citation",
                {
                    "title": "Attention Is All You Need",
                    "authors": ["Ashish Vaswani", "Noam Shazeer"],
                    "publication_year": 2017,
                    "venue": "NeurIPS",
                    "doi": "10.48550/arXiv.1706.03762",
                },
            )
            assert ieee_res["success"] is True
            assert "A. Vaswani and N. Shazeer" in ieee_res["citation"]
            assert "2017" in ieee_res["citation"]
            assert "doi: 10.48550/arXiv.1706.03762" in ieee_res["citation"]

            apa_res = await mcp_client.call_tool(
                "citation",
                "generate_apa_citation",
                {
                    "title": "Incomplete Paper",
                    "authors": ["Jane Doe"],
                },
            )
            assert apa_res["success"] is True
            assert apa_res["is_complete"] is False
            assert "publication_year" in apa_res["missing_fields"]
            assert "202" not in apa_res["citation"]  # No invented year


@pytest.mark.asyncio
async def test_mcp_client_handles_connection_failure() -> None:
    bad_spec = MCPServerSpec(
        name="broken_server",
        command=sys.executable,
        args=["-m", "non_existent_mcp_module_xyz"],
        cwd=PROJECT_ROOT,
    )
    client = MCPClientManager([bad_spec], connect_timeout_seconds=5.0)
    try:
        with pytest.raises(MCPConnectionError):
            await client.connect_server("broken_server", raise_on_failure=True)

        status = client.health_status()
        assert status["broken_server"]["connected"] is False
        assert status["broken_server"]["error"] is not None
        assert status["broken_server"]["stderr_tail"] is not None
        assert "non_existent_mcp_module_xyz" in status["broken_server"]["stderr_tail"]
    finally:
        await client.shutdown()


@pytest.mark.asyncio
async def test_mcp_client_auto_reconnects_on_tool_call() -> None:
    specs = build_default_server_specs(Settings(mcp_python_executable=sys.executable))
    citation_spec = next(s for s in specs if s.name == "citation")
    client = MCPClientManager([citation_spec], connect_timeout_seconds=15.0)
    try:
        # Without prior startup(), call_tool() automatically connects and invokes
        res = await client.call_tool(
            "citation",
            "validate_paper_metadata",
            {"title": "Reconnect Test", "authors": ["Ada Lovelace"], "publication_year": 2025},
        )
        assert res["is_valid"] is True
        health = client.health_status()
        assert health["citation"]["connected"] is True
        assert health["citation"]["module"] == "mcp_servers.citation.src.server"
        assert health["citation"]["uptime_seconds"] is not None
    finally:
        await client.shutdown()


def test_fastapi_host_lifespan_connects_and_shuts_down_mcp(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'host_test.db'}",
        upload_dir=str(tmp_path / "uploads"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
        frontend_origins="https://research-pilot-jade.vercel.app/",
    )
    app = create_app(settings=settings)

    with TestClient(app) as client:
        resp = client.get(
            "/api/health",
            headers={"Origin": "https://research-pilot-jade.vercel.app"},
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "https://research-pilot-jade.vercel.app"
        payload = resp.json()
        assert payload["status"] == "ok"
        assert payload["mcp_host"]["research_search"]["connected"] is True
        assert payload["mcp_host"]["document_processing"]["connected"] is True
        assert payload["mcp_host"]["citation"]["connected"] is True


def test_health_reports_degraded_when_mcp_server_fails(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'degraded_test.db'}",
        upload_dir=str(tmp_path / "uploads"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
        mcp_citation_module="non_existent_citation_module_xyz",
    )
    app = create_app(settings=settings)

    with TestClient(app) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["status"] == "degraded"
        assert payload["mcp_host"]["citation"]["connected"] is False
        assert payload["mcp_host"]["citation"]["error"] is not None
        assert payload["mcp_host"]["research_search"]["connected"] is True
        assert payload["mcp_host"]["document_processing"]["connected"] is True
