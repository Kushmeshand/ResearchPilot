"""Deterministic (mocked embeddings/LLM) tests for PDF ingestion, chunking, ChromaDB, and RAG."""

import math
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
from google.genai import types
import pymupdf
import pytest

from backend.app.core.config import Settings
from backend.app.core.exceptions import ConfigurationError, LLMQuotaError
from backend.app.main import create_app
from backend.app.services.chunking import chunk_pdf_pages
from backend.app.services.embeddings import GeminiEmbeddingService
from backend.app.services.vector_store import ChromaVectorStore


def _make_pdf_bytes(
    *,
    pages_text: list[str],
    title: str | None = None,
    author: str | None = None,
) -> bytes:
    doc = pymupdf.open()
    if title or author:
        doc.set_metadata({"title": title or "", "author": author or ""})
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _deterministic_vector(text: str) -> list[float]:
    """Produce a small deterministic unit vector reflecting topic keywords for Chroma tests."""
    lower = text.lower()
    vec = [
        1.0 if ("quantum" in lower or "qubit" in lower) else 0.05,
        1.0 if ("protein" in lower or "folding" in lower) else 0.05,
        1.0 if ("citation" in lower or "openalex" in lower) else 0.05,
        0.2,
    ]
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec]


class _FakeEmbeddingClient:
    def __init__(self, *, fail_sequence: list[Exception] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._fail_sequence = list(fail_sequence or [])

    async def embed_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.EmbedContentConfig | None = None,
    ) -> Any:
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        if self._fail_sequence:
            err = self._fail_sequence.pop(0)
            raise err
        items = [SimpleNamespace(values=_deterministic_vector(str(text))) for text in contents]
        return SimpleNamespace(embeddings=items)


class _FakeGeminiRAGGenerator:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> Any:
        self.calls.append({"model": model, "contents": list(contents), "config": config})
        prompt_text = contents[-1].parts[0].text
        # Echo source-grounded summary confirming retrieved context was passed
        if "Quantum Error Correction" in prompt_text and "Page: 2" in prompt_text:
            reply = "Surface codes reduce logical error rates (Quantum Error Correction, p. 2)."
        elif "No indexed document excerpts" in prompt_text:
            reply = "The selected papers do not contain indexed evidence for this question."
        else:
            reply = "Grounded response based on retrieved excerpts."
        part = types.Part.from_text(text=reply)
        return SimpleNamespace(
            function_calls=[],
            candidates=[SimpleNamespace(content=types.Content(role="model", parts=[part]))],
            text=reply,
        )


def test_chunking_preserves_page_numbers_and_metadata() -> None:
    pages = [
        {"page_number": 1, "text": "Paragraph one sentence A. Paragraph one sentence B. " * 15},
        {"page_number": 2, "text": "Second page findings on surface codes."},
    ]
    chunks = chunk_pdf_pages(
        paper_id=42,
        paper_title="Sample Study",
        project_id=7,
        pages=pages,
        chunk_size=250,
        chunk_overlap=50,
    )
    assert len(chunks) >= 3
    assert chunks[-1].page_number == 2
    assert all(c.paper_id == 42 and c.paper_title == "Sample Study" and c.project_id == 7 for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


@pytest.mark.asyncio
async def test_mocked_embeddings_batching_retries_and_errors(tmp_path: Path) -> None:
    # Missing API key raises ConfigurationError
    no_key_service = GeminiEmbeddingService(
        settings=Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'e1.db'}",
            gemini_api_key="",
        )
    )
    with pytest.raises(ConfigurationError):
        await no_key_service.embed_query("hello")

    # Batching splits 5 texts across 2-item batches and retries transient 429 once
    rate_limit = genai_errors.ClientError(
        429,
        {"error": {"code": 429, "message": "Rate limit", "status": "RESOURCE_EXHAUSTED"}},
    )
    fake_client = _FakeEmbeddingClient(fail_sequence=[rate_limit])
    service = GeminiEmbeddingService(
        settings=Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'e2.db'}",
            gemini_api_key="test-key",
            gemini_embedding_model="gemini-embedding-001",
        ),
        client=fake_client,
        batch_size=2,
        max_retries=1,
        retry_base_delay=0.0,
    )
    vectors = await service.embed_documents(["a", "b", "c"])
    assert len(vectors) == 3
    assert len(fake_client.calls) == 3  # 1 failed + 1 retry for batch 1, + 1 for batch 2

    # Persistent quota error raises LLMQuotaError
    always_429 = _FakeEmbeddingClient(fail_sequence=[rate_limit, rate_limit])
    quota_service = GeminiEmbeddingService(
        settings=Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'e3.db'}",
            gemini_api_key="test-key",
        ),
        client=always_429,
        max_retries=1,
        retry_base_delay=0.0,
    )
    with pytest.raises(LLMQuotaError):
        await quota_service.embed_query("quota check")


def test_chromadb_persistence_deduplication_filtering_and_deletion(tmp_path: Path) -> None:
    vec_dir = tmp_path / "vectors"
    store1 = ChromaVectorStore(persist_directory=vec_dir, collection_name="test_col")

    chunks_p1 = chunk_pdf_pages(
        paper_id=1,
        paper_title="Quantum Paper",
        project_id=10,
        pages=[{"page_number": 1, "text": "Quantum qubits use surface codes."}],
    )
    chunks_p2 = chunk_pdf_pages(
        paper_id=2,
        paper_title="Protein Paper",
        project_id=20,
        pages=[{"page_number": 1, "text": "Protein folding uses attention networks."}],
    )
    store1.upsert_paper_chunks(
        paper_id=1,
        chunks=chunks_p1,
        embeddings=[_deterministic_vector(c.text) for c in chunks_p1],
    )
    store1.upsert_paper_chunks(
        paper_id=2,
        chunks=chunks_p2,
        embeddings=[_deterministic_vector(c.text) for c in chunks_p2],
    )
    # Re-indexing paper 1 must not create duplicate chunks
    store1.upsert_paper_chunks(
        paper_id=1,
        chunks=chunks_p1,
        embeddings=[_deterministic_vector(c.text) for c in chunks_p1],
    )
    assert store1.count_paper_vectors(1) == 1

    # Re-open PersistentClient on same directory to verify persistence on disk
    store2 = ChromaVectorStore(persist_directory=vec_dir, collection_name="test_col")
    q_vec = _deterministic_vector("quantum qubit surface codes")
    filtered = store2.query_similar(query_embedding=q_vec, top_k=5, paper_ids=[2])
    assert len(filtered) == 1
    assert filtered[0].paper_id == 2

    deleted = store2.delete_paper_vectors(1)
    assert deleted == 1
    assert store2.count_paper_vectors(1) == 0


def test_pdf_upload_mcp_processing_ocr_detection_rag_and_delete(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'rag_test.db'}",
        upload_dir=str(tmp_path / "uploads"),
        vector_store_dir=str(tmp_path / "vectors"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
        gemini_embedding_model="gemini-embedding-001",
        max_upload_size_mb=1,
    )
    app = create_app(settings=settings)
    app.state.embedding_client = _FakeEmbeddingClient()
    fake_rag_gen = _FakeGeminiRAGGenerator()
    app.state.gemini_generator = fake_rag_gen

    pdf_quantum = _make_pdf_bytes(
        title="Quantum Error Correction",
        author="Alice Researcher; Bob Scientist",
        pages_text=[
            "Abstract\nThis paper introduces fault-tolerant quantum memories.\n1. Introduction\nQubits decohere quickly.",
            "2. Results\nSurface codes achieve exponential error suppression at threshold.",
        ],
    )
    pdf_protein = _make_pdf_bytes(
        title="Protein Folding Dynamics",
        author="Carol Biologist",
        pages_text=["Abstract\nTransformer models predict 3D protein folding accuracy."],
    )
    pdf_scanned = _make_pdf_bytes(pages_text=[""])  # Image-only / empty text page

    with TestClient(app) as client:
        # Reject invalid extension & fake PDF header
        bad_ext = client.post(
            "/api/papers/upload",
            files=[("files", ("notes.txt", b"hello", "text/plain"))],
        )
        assert bad_ext.status_code == 400

        bad_magic = client.post(
            "/api/papers/upload",
            files=[("files", ("fake.pdf", b"NOT_A_PDF", "application/pdf"))],
        )
        assert bad_magic.status_code == 400

        oversized = client.post(
            "/api/papers/upload",
            files=[("files", ("big.pdf", b"%PDF-" + b"x" * (1024 * 1024 + 50), "application/pdf"))],
        )
        assert oversized.status_code == 413

        # Create project & upload multiple valid PDFs + 1 scanned PDF
        proj_id = client.post("/api/projects", json={"title": "RAG Study"}).json()["id"]
        upload_resp = client.post(
            "/api/papers/upload",
            data={"project_id": str(proj_id)},
            files=[
                ("files", ("quantum.pdf", pdf_quantum, "application/pdf")),
                ("files", ("protein.pdf", pdf_protein, "application/pdf")),
                ("files", ("scanned.pdf", pdf_scanned, "application/pdf")),
            ],
        )
        assert upload_resp.status_code == 201
        uploaded = upload_resp.json()["uploaded"]
        assert len(uploaded) == 3
        p_quantum, p_protein, p_scanned = uploaded[0]["id"], uploaded[1]["id"], uploaded[2]["id"]
        assert uploaded[0]["processing_status"] == "pending"
        assert uploaded[0]["local_pdf_filename"].endswith("_quantum.pdf")

        # Process quantum & protein PDFs via Document Processing MCP server -> ChromaDB
        proc_q = client.post(f"/api/papers/{p_quantum}/process")
        assert proc_q.status_code == 200
        q_data = proc_q.json()
        assert q_data["paper"]["processing_status"] == "completed"
        assert q_data["paper"]["title"] == "Quantum Error Correction"
        assert q_data["paper"]["authors"] == ["Alice Researcher", "Bob Scientist"]
        assert "fault-tolerant quantum memories" in (q_data["paper"]["abstract"] or "")
        assert q_data["paper"]["total_pages"] == 2
        assert q_data["vector_count"] >= 2

        # Re-processing same paper must not duplicate vectors
        reproc_q = client.post(f"/api/papers/{p_quantum}/process")
        assert reproc_q.status_code == 200
        assert reproc_q.json()["vector_count"] == q_data["vector_count"]

        proc_p = client.post(f"/api/papers/{p_protein}/process")
        assert proc_p.status_code == 200

        # Scanned PDF reports ocr_required cleanly
        proc_s = client.post(f"/api/papers/{p_scanned}/process")
        assert proc_s.status_code == 200
        assert proc_s.json()["paper"]["processing_status"] == "ocr_required"
        assert "ocr" in proc_s.json()["paper"]["processing_error"].lower()
        assert proc_s.json()["vector_count"] == 0

        # Check status endpoint
        status_q = client.get(f"/api/papers/{p_quantum}/status")
        assert status_q.status_code == 200
        assert status_q.json()["vector_count"] == q_data["vector_count"]

        # RAG chat restricted to quantum paper retrieves Quantum Error Correction p. 2
        chat_resp = client.post(
            "/api/chat",
            json={
                "message": "How do surface codes help quantum error correction?",
                "use_rag": True,
                "use_mcp_tools": False,
                "paper_ids": [p_quantum],
            },
        )
        assert chat_resp.status_code == 200
        chat_data = chat_resp.json()
        assert len(chat_data["rag_sources"]) >= 1
        assert all(src["paper_id"] == p_quantum for src in chat_data["rag_sources"])
        assert "p. 2" in chat_data["reply"]
        assert "Quantum Error Correction" in fake_rag_gen.calls[-1]["contents"][-1].parts[0].text

        # Multi-paper filter returns chunks from selected papers only
        multi_chat = client.post(
            "/api/chat",
            json={
                "message": "Summarize protein folding and quantum qubits.",
                "use_rag": True,
                "use_mcp_tools": False,
                "paper_ids": [p_quantum, p_protein],
                "top_k": 5,
            },
        )
        assert multi_chat.status_code == 200
        returned_pids = {src["paper_id"] for src in multi_chat.json()["rag_sources"]}
        assert returned_pids.issubset({p_quantum, p_protein})

        # Delete paper removes SQLite record, PDF file, and ChromaDB vectors
        pdf_filename = uploaded[0]["local_pdf_filename"]
        del_resp = client.delete(f"/api/papers/{p_quantum}")
        assert del_resp.status_code == 204
        assert not (Path(settings.upload_dir) / pdf_filename).exists()
        assert app.state.vector_store.count_paper_vectors(p_quantum) == 0
        assert client.get(f"/api/papers/{p_quantum}").status_code == 404
