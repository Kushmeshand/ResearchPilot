"""Live Gemini Embedding (gemini-embedding-001) + ChromaDB + Gemini RAG integration test."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pymupdf
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app


def _has_real_gemini_key() -> bool:
    settings = Settings()
    key = (settings.gemini_api_key or "").strip()
    return bool(key) and key != "your_gemini_api_key_here"


pytestmark = pytest.mark.skipif(
    not _has_real_gemini_key(),
    reason="GEMINI_API_KEY is not configured for live Gemini embedding and RAG tests.",
)


def _create_live_rag_pdf() -> bytes:
    doc = pymupdf.open()
    doc.set_metadata(
        {
            "title": "Atlas of Lunar Regolith Thermal Conductivity",
            "author": "Elena Vance",
        }
    )
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "Abstract\nThis field report measures thermal conductivity in polar lunar regolith samples.\n"
        "1. Introduction\nBaseline surface measurements were collected near Shackleton Crater.",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (72, 72),
        "2. Experimental Findings\n"
        "At a depth of 45 centimeters, the measured regolith\n"
        "thermal conductivity was 0.018 W/mK.\n"
        "The core sample identifier was LUNA-45B.",
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_live_pdf_ingestion_embeddings_chromadb_and_rag_answer(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'live_rag.db'}",
        upload_dir=str(tmp_path / "uploads"),
        vector_store_dir=str(tmp_path / "vectors"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
    )
    app = create_app(settings=settings)

    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/papers/upload",
            files=[("files", ("lunar_regolith.pdf", _create_live_rag_pdf(), "application/pdf"))],
        )
        assert upload_resp.status_code == 201
        paper_id = upload_resp.json()["uploaded"][0]["id"]

        proc_resp = client.post(f"/api/papers/{paper_id}/process")
        assert proc_resp.status_code == 200
        proc_data = proc_resp.json()
        assert proc_data["paper"]["processing_status"] == "completed"
        assert proc_data["vector_count"] >= 2

        rag_resp = client.post(
            "/api/chat",
            json={
                "message": (
                    "According to the uploaded paper, what was the measured thermal conductivity "
                    "and core sample identifier at 45 centimeters depth? Cite the paper title and page number."
                ),
                "use_rag": True,
                "use_mcp_tools": False,
                "paper_ids": [paper_id],
                "top_k": 3,
            },
        )
        assert rag_resp.status_code == 200
        rag_data = rag_resp.json()
        assert len(rag_data["rag_sources"]) >= 1
        assert any(src["page_number"] == 2 for src in rag_data["rag_sources"])
        assert "0.018" in rag_data["reply"]
        assert "LUNA-45B" in rag_data["reply"]
        assert "2" in rag_data["reply"]
