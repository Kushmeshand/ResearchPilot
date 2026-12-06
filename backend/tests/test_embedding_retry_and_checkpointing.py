"""Tests for embedding error classification, retry-after backoff, partial failure checkpointing, and retry indexing."""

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
from backend.app.services.embeddings import (
    GeminiEmbeddingService,
    classify_embedding_api_error,
    extract_retry_after_seconds,
)


def _unit_vec(seed: int) -> list[float]:
    v = [1.0, float((seed % 5) + 1) * 0.2, 0.3]
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v]


def _make_multipage_pdf(pages_count: int = 4) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": "Resilient RAG Indexing", "author": "Ada Lovelace"})
    for idx in range(pages_count):
        page = doc.new_page()
        page.insert_text(
            (72, 72),
            f"Section {idx + 1}\nPage {idx + 1} explains resilient chunk checkpointing and ChromaDB indexing.",
        )
    data = doc.tobytes()
    doc.close()
    return data


def test_error_classification_and_retry_after_parsing() -> None:
    temp_rate = genai_errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Rate limit exceeded. Please retry in 0.05s.",
                "status": "RESOURCE_EXHAUSTED",
                "details": [{"retryDelay": "2s"}],
            }
        },
    )
    cat, retryable, delay = classify_embedding_api_error(temp_rate)
    assert cat == "temporary_rate_limit"
    assert retryable is True
    assert delay == 2.0
    assert extract_retry_after_seconds(temp_rate) == 2.0

    daily_quota = genai_errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "You exceeded your current quota, please check your plan and billing details. Quota exceeded for metric EmbedContentRequestsPerDay.",
                "status": "RESOURCE_EXHAUSTED",
            }
        },
    )
    cat2, retryable2, _ = classify_embedding_api_error(daily_quota)
    assert cat2 == "daily_quota_exhausted"
    assert retryable2 is False

    bad_key = genai_errors.ClientError(
        400,
        {
            "error": {
                "code": 400,
                "message": "API key not valid. Please pass a valid API key.",
                "status": "INVALID_ARGUMENT",
            }
        },
    )
    cat3, retryable3, _ = classify_embedding_api_error(bad_key)
    assert cat3 == "invalid_api_key"
    assert retryable3 is False


@pytest.mark.asyncio
async def test_daily_quota_and_invalid_key_stop_retries_immediately(tmp_path: Path) -> None:
    class _CountingFailClient:
        def __init__(self, exc: Exception) -> None:
            self.exc = exc
            self.call_count = 0

        async def embed_content(self, **_: Any) -> Any:
            self.call_count += 1
            raise self.exc

    daily_exc = genai_errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "You exceeded your current quota. PerDay limit: 0.",
                "status": "RESOURCE_EXHAUSTED",
            }
        },
    )
    daily_client = _CountingFailClient(daily_exc)
    service = GeminiEmbeddingService(
        settings=Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'dq.db'}",
            gemini_api_key="test-key",
        ),
        client=daily_client,
        max_retries=3,
        retry_base_delay=0.0,
    )
    with pytest.raises(LLMQuotaError) as exc_info:
        await service.embed_documents(["chunk 1"])
    assert daily_client.call_count == 1  # Stopped immediately without pointless retries
    assert exc_info.value.details["error_category"] == "daily_quota_exhausted"
    assert exc_info.value.details["retryable"] is False

    invalid_key_exc = genai_errors.ClientError(
        400,
        {"error": {"code": 400, "message": "API_KEY_INVALID", "status": "INVALID_ARGUMENT"}},
    )
    key_client = _CountingFailClient(invalid_key_exc)
    key_service = GeminiEmbeddingService(
        settings=Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'ik.db'}",
            gemini_api_key="bad-key",
        ),
        client=key_client,
        max_retries=3,
        retry_base_delay=0.0,
    )
    with pytest.raises(ConfigurationError) as key_err:
        await key_service.embed_documents(["chunk 1"])
    assert key_client.call_count == 1
    assert key_err.value.status_code == 401
    assert key_err.value.details["error_category"] == "invalid_api_key"


@pytest.mark.asyncio
async def test_temporary_rate_limit_respects_retry_after_and_succeeds(tmp_path: Path) -> None:
    class _TransientThenOkClient:
        def __init__(self) -> None:
            self.calls = 0

        async def embed_content(self, *, contents: Any, **_: Any) -> Any:
            self.calls += 1
            if self.calls == 1:
                raise genai_errors.ClientError(
                    429,
                    {
                        "error": {
                            "code": 429,
                            "message": "Rate limit exceeded. Please retry in 0.02s.",
                            "status": "RESOURCE_EXHAUSTED",
                        }
                    },
                )
            return SimpleNamespace(
                embeddings=[SimpleNamespace(values=_unit_vec(i)) for i, _ in enumerate(contents)]
            )

    client = _TransientThenOkClient()
    service = GeminiEmbeddingService(
        settings=Settings(
            database_url=f"sqlite:///{tmp_path / 'db' / 'tr.db'}",
            gemini_api_key="test-key",
        ),
        client=client,
        batch_size=2,
        batch_delay_seconds=0.0,
        max_retries=2,
        retry_base_delay=0.01,
        max_retry_wait_seconds=0.5,
    )
    vectors = await service.embed_documents(["a", "b", "c"])
    assert len(vectors) == 3
    assert client.calls == 3  # batch 1 failed once + retried once, batch 2 succeeded once


def test_partial_embedding_failure_preserves_progress_and_retries_without_duplicates(
    tmp_path: Path,
) -> None:
    class _PartialFailEmbeddingClient:
        def __init__(self) -> None:
            self.embedded_texts: list[str] = []
            self.fail_on_second_batch = True
            self.batch_calls = 0

        async def embed_content(self, *, contents: Any, **_: Any) -> Any:
            self.batch_calls += 1
            if self.fail_on_second_batch and self.batch_calls == 2:
                raise genai_errors.ClientError(
                    429,
                    {
                        "error": {
                            "code": 429,
                            "message": "You exceeded your current quota. Daily limit reached.",
                            "status": "RESOURCE_EXHAUSTED",
                        }
                    },
                )
            items = list(contents)
            self.embedded_texts.extend(str(t) for t in items)
            return SimpleNamespace(
                embeddings=[SimpleNamespace(values=_unit_vec(i)) for i, _ in enumerate(items)]
            )

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db' / 'checkpoint.db'}",
        upload_dir=str(tmp_path / "uploads"),
        vector_store_dir=str(tmp_path / "vectors"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
        gemini_api_key="test-key",
        gemini_embedding_model="gemini-embedding-001",
        embedding_batch_size=2,
        embedding_batch_delay_seconds=0.0,
        embedding_max_retries=2,
        embedding_retry_base_delay=0.0,
    )
    app = create_app(settings=settings)
    fake_embed = _PartialFailEmbeddingClient()
    app.state.embedding_client = fake_embed

    with TestClient(app) as client:
        upload = client.post(
            "/api/papers/upload",
            files=[("files", ("checkpoint.pdf", _make_multipage_pdf(4), "application/pdf"))],
        )
        assert upload.status_code == 201
        paper_id = upload.json()["uploaded"][0]["id"]

        # First run: batch 1 (2 chunks) succeeds and checkpoints; batch 2 fails with daily quota
        first_proc = client.post(f"/api/papers/{paper_id}/process")
        assert first_proc.status_code == 429
        err_body = first_proc.json()["error"]
        assert err_body["code"] == "LLM_QUOTA_EXCEEDED"
        assert err_body["details"]["error_category"] == "daily_quota_exhausted"
        assert err_body["details"]["embedded_chunks"] == 2
        assert err_body["details"]["total_chunks"] == 4

        status_mid = client.get(f"/api/papers/{paper_id}/status").json()
        assert status_mid["processing_status"] == "failed"
        assert status_mid["processing_error_code"] == "daily_quota_exhausted"
        assert status_mid["embedded_chunks"] == 2
        assert status_mid["total_chunks"] == 4
        assert status_mid["vector_count"] == 2
        assert len(fake_embed.embedded_texts) == 2

        # Retry indexing: only remaining 2 chunks should be embedded (no duplicate work or vectors)
        fake_embed.fail_on_second_batch = False
        retry_resp = client.post(f"/api/papers/{paper_id}/retry-indexing")
        assert retry_resp.status_code == 200
        retry_data = retry_resp.json()
        assert retry_data["paper"]["processing_status"] == "completed"
        assert retry_data["paper"]["embedded_chunks"] == 4
        assert retry_data["paper"]["total_chunks"] == 4
        assert retry_data["paper"]["embedding_model"] == "gemini-embedding-001"
        assert retry_data["vector_count"] == 4
        assert len(fake_embed.embedded_texts) == 4  # 2 earlier + 2 remaining = 4 total calls

        # Calling retry-indexing again makes 0 embedding calls and keeps vector_count == 4
        idempotent_resp = client.post(f"/api/papers/{paper_id}/retry-indexing")
        assert idempotent_resp.status_code == 200
        assert idempotent_resp.json()["vector_count"] == 4
        assert len(fake_embed.embedded_texts) == 4

        # Silently switching embedding models when vectors already exist is rejected
        app.state.settings.gemini_embedding_model = "gemini-embedding-2"
        mismatch_resp = client.post(f"/api/papers/{paper_id}/retry-indexing")
        assert mismatch_resp.status_code == 400
        assert "incompatible" in mismatch_resp.json()["error"]["message"].lower()
