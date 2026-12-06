"""Live Gemini API + real MCP integration tests (requires configured GEMINI_API_KEY)."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app


def _live_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'live_gemini.db'}",
        upload_dir=str(tmp_path / "uploads"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
    )


def _has_real_gemini_key() -> bool:
    settings = Settings()
    key = (settings.gemini_api_key or "").strip()
    return bool(key) and key != "your_gemini_api_key_here"


pytestmark = pytest.mark.skipif(
    not _has_real_gemini_key(),
    reason="GEMINI_API_KEY is not configured for live Gemini integration tests.",
)


def test_live_gemini_simple_text_and_real_mcp_tool_calling(tmp_path: Path) -> None:
    settings = _live_settings(tmp_path)
    app = create_app(settings=settings)

    with TestClient(app) as client:
        # 1. Live Gemini text generation without tool invocation required
        simple_resp = client.post(
            "/api/chat",
            json={
                "message": "Reply with one short sentence defining what an academic DOI is.",
                "use_mcp_tools": False,
            },
        )
        assert simple_resp.status_code == 200
        simple_data = simple_resp.json()
        assert len(simple_data["reply"]) > 5
        assert simple_data["model"] == settings.gemini_model

        # 2. Live Gemini-to-MCP tool calling (Citation server validate/IEEE tool over stdio)
        mcp_resp = client.post(
            "/api/chat",
            json={
                "message": (
                    "Use your citation MCP tool to generate an IEEE citation for: "
                    "title='Attention Is All You Need', authors=['Ashish Vaswani', 'Noam Shazeer'], "
                    "publication_year=2017, venue='NeurIPS', doi='10.48550/arXiv.1706.03762'. "
                    "Return the exact citation produced by the tool."
                ),
                "use_mcp_tools": True,
            },
        )
        assert mcp_resp.status_code == 200
        mcp_data = mcp_resp.json()
        assert mcp_data["discovered_tools_count"] == 10
        assert len(mcp_data["tool_executions"]) >= 1
        assert any(
            exec_rec["server_name"] == "citation"
            and exec_rec["tool_name"] == "generate_ieee_citation"
            and exec_rec["success"] is True
            for exec_rec in mcp_data["tool_executions"]
        )
        assert "Attention Is All You Need" in mcp_data["reply"]
        assert "2017" in mcp_data["reply"]
