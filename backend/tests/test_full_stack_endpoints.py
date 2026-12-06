"""Tests for dashboard, research discovery, citation manager, comparison, and research analysis APIs."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from typing import Any, Iterator

from fastapi.testclient import TestClient
from google.genai import types
import pymupdf

from backend.app.core.config import Settings
from backend.app.main import create_app


@contextmanager
def _mock_openalex_server() -> Iterator[str]:
    sample_work = {
        "id": "https://openalex.org/W2741809807",
        "display_name": "Attention Is All You Need",
        "publication_year": 2017,
        "doi": "https://doi.org/10.48550/arXiv.1706.03762",
        "cited_by_count": 120000,
        "authorships": [{"author": {"display_name": "Ashish Vaswani"}}],
        "primary_location": {
            "landing_page_url": "https://arxiv.org/abs/1706.03762",
            "pdf_url": "https://arxiv.org/pdf/1706.03762",
            "source": {"display_name": "NeurIPS"},
        },
        "open_access": {"is_oa": True, "oa_status": "green", "oa_url": "https://arxiv.org/pdf/1706.03762"},
        "best_oa_location": {"pdf_url": "https://arxiv.org/pdf/1706.03762"},
        "abstract_inverted_index": {"Self-attention": [0], "models": [1], "sequences.": [2]},
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            body = json.dumps({"meta": {"count": 1}, "results": [sample_work]}).encode()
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


class _DeterministicEmbedClient:
    async def embed_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.EmbedContentConfig | None = None,
    ) -> Any:
        vectors = []
        for text in contents:
            lower = str(text).lower()
            v = [
                1.0 if "lidar" in lower else 0.1,
                1.0 if "transformer" in lower else 0.1,
                0.2,
            ]
            norm = math.sqrt(sum(x * x for x in v))
            vectors.append(SimpleNamespace(values=[x / norm for x in v]))
        return SimpleNamespace(embeddings=vectors)


class _DeterministicAnalysisGenerator:
    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> Any:
        prompt = str(contents)
        if "6 exact dimension keys" in prompt:
            payload = {
                "summary": "Paper 1 focuses on LiDAR SLAM while Paper 2 evaluates Transformer retrieval.",
                "rows": [
                    {
                        "dimension": "methodology",
                        "entries": [
                            {"paper_id": 1, "paper_title": "LiDAR SLAM", "value": "Point-cloud odometry", "citations": ["LiDAR SLAM, p. 1"]},
                            {"paper_id": 2, "paper_title": "Transformer RAG", "value": "Dense vector retrieval", "citations": ["Transformer RAG, p. 1"]},
                        ],
                    },
                    {
                        "dimension": "sensors",
                        "entries": [
                            {"paper_id": 1, "paper_title": "LiDAR SLAM", "value": "3D LiDAR scanner", "citations": ["LiDAR SLAM, p. 1"]},
                            {"paper_id": 2, "paper_title": "Transformer RAG", "value": "Not specified in retrieved evidence", "citations": []},
                        ],
                    },
                ],
            }
        else:
            payload = {
                "individual_summaries": [
                    {
                        "paper_id": 1,
                        "paper_title": "LiDAR SLAM",
                        "summary": "Evaluates 3D LiDAR SLAM drift.",
                        "key_contributions": ["Low-drift odometry (LiDAR SLAM, p. 1)"],
                        "citations": ["LiDAR SLAM, p. 1"],
                    }
                ],
                "themes": [
                    {
                        "theme": "Perception & Retrieval",
                        "description": "Combines geometric sensing with neural indexing.",
                        "paper_titles": ["LiDAR SLAM", "Transformer RAG"],
                        "citations": ["LiDAR SLAM, p. 1", "Transformer RAG, p. 1"],
                    }
                ],
                "common_limitations": [
                    {
                        "title": "Compute overhead",
                        "description": "Both approaches face latency constraints at scale.",
                        "supporting_papers": ["LiDAR SLAM", "Transformer RAG"],
                        "citations": ["LiDAR SLAM, p. 1"],
                    }
                ],
                "research_gaps": [
                    {
                        "title": "Unified multi-modal benchmarks",
                        "description": "Lack of shared benchmarks combining sensor streams and text.",
                        "supporting_papers": ["LiDAR SLAM", "Transformer RAG"],
                        "citations": ["Transformer RAG, p. 1"],
                    }
                ],
                "future_directions": [
                    {
                        "title": "Lightweight edge indexing",
                        "description": "Evaluate quantized embeddings on embedded hardware.",
                        "supporting_papers": ["Transformer RAG"],
                        "citations": ["Transformer RAG, p. 1"],
                    }
                ],
                "literature_review_draft": "Recent works explore LiDAR SLAM (LiDAR SLAM, p. 1) and Transformer RAG (Transformer RAG, p. 1).",
            }
        text = json.dumps(payload)
        part = types.Part.from_text(text=text)
        return SimpleNamespace(
            parsed=None,
            function_calls=[],
            candidates=[SimpleNamespace(content=types.Content(role="model", parts=[part]))],
            text=text,
        )


def _pdf_bytes(title: str, body: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title, "author": "Jane Doe"})
    page = doc.new_page()
    page.insert_text((72, 72), f"Abstract\n{body}")
    data = doc.tobytes()
    doc.close()
    return data


def test_discovery_citation_comparison_analysis_and_dashboard(tmp_path: Path) -> None:
    with _mock_openalex_server() as openalex_url:
        settings = Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'full.db'}",
            upload_dir=str(tmp_path / "uploads"),
            vector_store_dir=str(tmp_path / "vectors"),
            openalex_base_url=openalex_url,
            mcp_python_executable=sys.executable,
            mcp_auto_connect=True,
            gemini_api_key="test-key",
            gemini_model="gemini-3.5-flash-lite",
        )
        app = create_app(settings=settings)
        app.state.embedding_client = _DeterministicEmbedClient()
        app.state.gemini_generator = _DeterministicAnalysisGenerator()

        with TestClient(app) as client:
            # 1. Research Discovery via OpenAlex MCP server
            search_resp = client.post(
                "/api/research/search",
                json={"query": "Attention", "author": "Ashish Vaswani", "year": 2017, "limit": 5},
            )
            assert search_resp.status_code == 200
            s_data = search_resp.json()
            assert s_data["success"] is True
            assert s_data["results"][0]["title"] == "Attention Is All You Need"

            # 2. Citation Manager via Citation MCP server (IEEE, APA, MLA + missing-field transparency)
            cit_resp = client.post(
                "/api/citations/generate",
                json={
                    "title": "Attention Is All You Need",
                    "authors": ["Ashish Vaswani"],
                    "publication_year": 2017,
                    "styles": ["ieee", "apa", "mla"],
                },
            )
            assert cit_resp.status_code == 200
            cit_data = cit_resp.json()
            assert set(cit_data["citations"].keys()) == {"ieee", "apa", "mla"}
            assert "doi" in cit_data["validation"]["missing_recommended_fields"]
            assert "Attention Is All You Need" in cit_data["citations"]["mla"]["citation"]

            # 3. Upload & Process 2 PDFs, assign project via PATCH
            proj_id = client.post("/api/projects", json={"title": "Robotics & AI"}).json()["id"]
            up_resp = client.post(
                "/api/papers/upload",
                files=[
                    ("files", ("lidar.pdf", _pdf_bytes("LiDAR SLAM", "3D LiDAR scanner odometry method."), "application/pdf")),
                    ("files", ("rag.pdf", _pdf_bytes("Transformer RAG", "Transformer dense vector retrieval."), "application/pdf")),
                ],
            )
            assert up_resp.status_code == 201
            p1, p2 = up_resp.json()["uploaded"][0]["id"], up_resp.json()["uploaded"][1]["id"]

            patch_resp = client.patch(f"/api/papers/{p1}", json={"project_id": proj_id})
            assert patch_resp.status_code == 200
            assert patch_resp.json()["project_id"] == proj_id

            assert client.post(f"/api/papers/{p1}/process").status_code == 200
            assert client.post(f"/api/papers/{p2}/process").status_code == 200

            # 4. Paper Comparison
            cmp_resp = client.post("/api/analysis/compare", json={"paper_ids": [p1, p2]})
            assert cmp_resp.status_code == 200
            cmp_data = cmp_resp.json()
            assert len(cmp_data["rows"]) == 6
            assert [r["dimension"] for r in cmp_data["rows"]] == [
                "methodology",
                "sensors",
                "algorithms",
                "datasets",
                "results",
                "limitations",
            ]
            assert len(cmp_data["sources"]) >= 2

            # 5. Research Analysis
            ana_resp = client.post(
                "/api/analysis/research",
                json={"paper_ids": [p1, p2], "focus_topic": "latency", "include_literature_review": True},
            )
            assert ana_resp.status_code == 200
            ana_data = ana_resp.json()
            assert len(ana_data["themes"]) >= 1
            assert len(ana_data["research_gaps"]) >= 1
            assert "LiDAR SLAM" in ana_data["literature_review_draft"]

            # 6. Dashboard summary
            dash_resp = client.get("/api/dashboard")
            assert dash_resp.status_code == 200
            dash = dash_resp.json()
            assert dash["total_papers"] == 2
            assert dash["total_projects"] == 1
            assert dash["status_breakdown"]["completed"] == 2
