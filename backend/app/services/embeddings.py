"""Gemini embeddings service using the official Google GenAI SDK."""

import asyncio
import logging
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

logger = logging.getLogger(__name__)


class AsyncEmbeddingGenerator(Protocol):
    """Protocol for async Gemini embedding calls (real SDK and test doubles)."""

    async def embed_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.EmbedContentConfig | None = None,
    ) -> Any:
        ...


class GoogleGenAIEmbeddingClient:
    """Thin wrapper over google.genai.Client.aio.models.embed_content."""

    def __init__(self, api_key: str, timeout_seconds: float = 30.0) -> None:
        timeout_ms = max(1000, int(timeout_seconds * 1000))
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    async def embed_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.EmbedContentConfig | None = None,
    ) -> Any:
        return await self._client.aio.models.embed_content(
            model=model,
            contents=contents,
            config=config,
        )


def _is_rate_limit_error(exc: genai_errors.APIError) -> bool:
    code = getattr(exc, "code", None)
    msg = str(exc).upper()
    return code == 429 or "RESOURCE_EXHAUSTED" in msg or "QUOTA" in msg


def _is_transient_error(exc: genai_errors.APIError) -> bool:
    code = getattr(exc, "code", None)
    return _is_rate_limit_error(exc) or (isinstance(code, int) and code >= 500)


class GeminiEmbeddingService:
    """Generates document and query embeddings with batching, retries, and error handling."""

    def __init__(
        self,
        *,
        settings: Settings,
        client: AsyncEmbeddingGenerator | None = None,
        batch_size: int = 50,
        max_retries: int = 2,
        retry_base_delay: float = 1.0,
    ) -> None:
        self.settings = settings
        self._client = client
        self.batch_size = max(1, batch_size)
        self.max_retries = max(0, max_retries)
        self.retry_base_delay = max(0.0, retry_base_delay)

    def _get_client(self) -> AsyncEmbeddingGenerator:
        if self._client is not None:
            return self._client
        api_key = (self.settings.gemini_api_key or "").strip()
        if not api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in your .env file to generate embeddings."
            )
        self._client = GoogleGenAIEmbeddingClient(
            api_key=api_key,
            timeout_seconds=self.settings.gemini_timeout_seconds,
        )
        return self._client

    async def _embed_batch_with_retry(
        self,
        contents: list[str],
        config: types.EmbedContentConfig,
    ) -> list[list[float]]:
        client = self._get_client()
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = await asyncio.wait_for(
                    client.embed_content(
                        model=self.settings.gemini_embedding_model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=self.settings.gemini_timeout_seconds,
                )
                embeddings = getattr(response, "embeddings", None) or []
                vectors = [list(item.values) for item in embeddings if getattr(item, "values", None)]
                if len(vectors) != len(contents):
                    raise LLMServiceError(
                        f"Embedding count mismatch: expected {len(contents)}, received {len(vectors)}."
                    )
                return vectors
            except asyncio.TimeoutError as exc:
                last_error = LLMTimeoutError(
                    f"Gemini embedding request timed out after {self.settings.gemini_timeout_seconds}s."
                )
                if attempt >= self.max_retries:
                    raise last_error from exc
            except genai_errors.APIError as exc:
                if _is_transient_error(exc) and attempt < self.max_retries:
                    delay = self.retry_base_delay * (2**attempt)
                    logger.warning(
                        "Transient Gemini embedding error (attempt %d/%d): %s. Retrying in %.1fs.",
                        attempt + 1,
                        self.max_retries + 1,
                        exc,
                        delay,
                    )
                    if delay > 0:
                        await asyncio.sleep(delay)
                    last_error = exc
                    continue
                if _is_rate_limit_error(exc):
                    raise LLMQuotaError(
                        "Gemini embedding API quota or rate limit exceeded.",
                        details={"provider_code": getattr(exc, "code", None)},
                    ) from exc
                raise LLMServiceError(
                    f"Gemini embedding API error: {exc}",
                    details={"provider_code": getattr(exc, "code", None)},
                ) from exc
            except LLMServiceError:
                raise
            except Exception as exc:
                raise LLMServiceError(f"Unexpected embedding error: {exc}") from exc

        if isinstance(last_error, LLMTimeoutError):
            raise last_error
        raise LLMServiceError(f"Gemini embedding failed after retries: {last_error}")

    async def embed_documents(
        self,
        texts: list[str],
        *,
        title: str | None = None,
    ) -> list[list[float]]:
        """Generate retrieval-document embeddings in batches."""
        if not texts:
            return []

        config = types.EmbedContentConfig(
            task_type="RETRIEVAL_DOCUMENT",
            title=title[:200] if title else None,
        )
        all_vectors: list[list[float]] = []
        for idx in range(0, len(texts), self.batch_size):
            batch = texts[idx : idx + self.batch_size]
            all_vectors.extend(await self._embed_batch_with_retry(batch, config))
        return all_vectors

    async def embed_query(self, query: str) -> list[float]:
        """Generate a retrieval-query embedding for semantic search."""
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Query for embedding must not be empty.")
        config = types.EmbedContentConfig(task_type="RETRIEVAL_QUERY")
        vectors = await self._embed_batch_with_retry([cleaned], config)
        return vectors[0]
