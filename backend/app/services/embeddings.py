"""Gemini embeddings service using the official Google GenAI SDK."""

import asyncio
from collections.abc import AsyncIterator
import logging
import random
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

logger = logging.getLogger(__name__)

_RETRY_DELAY_MSG_RE = re.compile(
    r"(?:retry\s+(?:in|after)\s+)(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds|m|min|minutes)?",
    re.IGNORECASE,
)
_PROTO_DURATION_RE = re.compile(r"^(\d+(?:\.\d+)?)s$", re.IGNORECASE)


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

    def __init__(self, api_key: str, timeout_seconds: float = 60.0) -> None:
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


def extract_retry_after_seconds(exc: genai_errors.APIError) -> float | None:
    """Extract server-provided retry delay from HTTP headers, RetryInfo details, or message."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) if response is not None else None
    if headers:
        retry_after = headers.get("retry-after") or headers.get("Retry-After")
        if retry_after is not None:
            try:
                parsed = float(str(retry_after).strip())
                if parsed >= 0:
                    return parsed
            except ValueError:
                pass

    details = getattr(exc, "details", None)
    if isinstance(details, dict):
        error_obj = details.get("error") if isinstance(details.get("error"), dict) else details
        detail_list = error_obj.get("details") if isinstance(error_obj, dict) else None
        if isinstance(detail_list, list):
            for entry in detail_list:
                if not isinstance(entry, dict):
                    continue
                retry_delay = entry.get("retryDelay")
                if isinstance(retry_delay, str):
                    match = _PROTO_DURATION_RE.match(retry_delay.strip())
                    if match:
                        return float(match.group(1))
                elif isinstance(retry_delay, (int, float)) and retry_delay >= 0:
                    return float(retry_delay)

    message = getattr(exc, "message", None) or str(exc)
    msg_match = _RETRY_DELAY_MSG_RE.search(message)
    if msg_match:
        value = float(msg_match.group(1))
        unit = (msg_match.group(2) or "s").lower()
        if unit == "ms":
            return value / 1000.0
        if unit in {"m", "min", "minutes"}:
            return value * 60.0
        return value

    return None


def classify_embedding_api_error(exc: genai_errors.APIError) -> tuple[str, bool, float | None]:
    """Classify an APIError into (category, retryable, retry_after_seconds).

    Categories:
      - invalid_api_key
      - daily_quota_exhausted
      - temporary_rate_limit
      - embedding_failed
    """
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    message = str(getattr(exc, "message", None) or exc)
    upper_msg = message.upper()
    details_str = str(getattr(exc, "details", "") or "").upper()
    combined = f"{status} {upper_msg} {details_str}"
    retry_after = extract_retry_after_seconds(exc)

    # 1. Invalid / unauthorized API key (do not retry)
    invalid_key_markers = (
        "API_KEY_INVALID",
        "API KEY NOT VALID",
        "INVALID API KEY",
        "UNAUTHENTICATED",
        "API_KEY_HTTP_REFERRER_BLOCKED",
        "API_KEY_SERVICE_BLOCKED",
    )
    if code == 401 or any(marker in combined for marker in invalid_key_markers):
        return "invalid_api_key", False, None
    if code == 403 and "QUOTA" not in combined and "RATE" not in combined:
        return "invalid_api_key", False, None

    # 2. Quota vs temporary rate-limit (429 / RESOURCE_EXHAUSTED)
    is_rate_or_quota = (
        code == 429
        or "RESOURCE_EXHAUSTED" in combined
        or "RATE LIMIT" in combined
        or "RATE_LIMIT" in combined
        or "QUOTA" in combined
    )
    if is_rate_or_quota:
        daily_quota_markers = (
            "PER_DAY",
            "PER DAY",
            "REQUESTSPERDAY",
            "DAILY",
            "LIMIT: 0",
            "LIMIT:0",
            "BILLING",
            "PLAN AND BILLING",
            "QUOTA EXHAUSTED",
            "EXCEEDED YOUR CURRENT QUOTA",
            "FREE_TIER_REQUESTS",
        )
        per_minute_markers = (
            "PER_MINUTE",
            "PER MINUTE",
            "REQUESTSPERMINUTE",
            "TOKENSPERMINUTE",
            "RATE LIMIT",
            "RATE_LIMIT",
            "TOO MANY REQUESTS",
        )
        is_daily_exhausted = any(m in combined for m in daily_quota_markers) and not any(
            pm in combined for pm in per_minute_markers
        )
        if is_daily_exhausted:
            return "daily_quota_exhausted", False, retry_after
        return "temporary_rate_limit", True, retry_after

    # 3. Server 5xx errors are transient and retryable
    if isinstance(code, int) and code >= 500:
        return "embedding_failed", True, retry_after

    return "embedding_failed", False, None


class GeminiEmbeddingService:
    """Generates document and query embeddings with controlled batches, classification, and retries."""

    def __init__(
        self,
        *,
        settings: Settings,
        client: AsyncEmbeddingGenerator | None = None,
        batch_size: int | None = None,
        batch_delay_seconds: float | None = None,
        max_retries: int | None = None,
        retry_base_delay: float | None = None,
        max_retry_wait_seconds: float | None = None,
    ) -> None:
        self.settings = settings
        self._client = client
        self.batch_size = max(1, batch_size if batch_size is not None else settings.embedding_batch_size)
        self.batch_delay_seconds = max(
            0.0,
            batch_delay_seconds
            if batch_delay_seconds is not None
            else settings.embedding_batch_delay_seconds,
        )
        self.max_retries = max(0, max_retries if max_retries is not None else settings.embedding_max_retries)
        self.retry_base_delay = max(
            0.0,
            retry_base_delay if retry_base_delay is not None else settings.embedding_retry_base_delay,
        )
        self.max_retry_wait_seconds = max(
            0.0,
            max_retry_wait_seconds
            if max_retry_wait_seconds is not None
            else settings.embedding_max_retry_wait_seconds,
        )

    def _get_client(self) -> AsyncEmbeddingGenerator:
        if self._client is not None:
            return self._client
        api_key = (self.settings.gemini_api_key or "").strip()
        if not api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in your environment to generate embeddings.",
                details={"error_category": "invalid_api_key", "retryable": False},
            )
        self._client = GoogleGenAIEmbeddingClient(
            api_key=api_key,
            timeout_seconds=self.settings.gemini_timeout_seconds,
        )
        return self._client

    def _compute_retry_delay(self, attempt: int, retry_after: float | None) -> float:
        exp_delay = self.retry_base_delay * (2**attempt)
        jitter = random.uniform(0.0, min(0.5, exp_delay * 0.25)) if exp_delay > 0 else 0.0
        target = exp_delay + jitter
        if retry_after is not None and retry_after > 0:
            target = max(target, retry_after)
        return min(target, self.max_retry_wait_seconds)

    def _raise_classified_error(
        self,
        exc: genai_errors.APIError,
        category: str,
        retryable: bool,
        retry_after: float | None,
    ) -> None:
        details = {
            "provider_code": getattr(exc, "code", None),
            "error_category": category,
            "retryable": retryable,
            "retry_after_seconds": retry_after,
            "embedding_model": self.settings.gemini_embedding_model,
        }
        if category == "invalid_api_key":
            raise ConfigurationError(
                "Invalid or unauthorized GEMINI_API_KEY. Verify the API key in your backend environment settings.",
                details=details,
                code="INVALID_API_KEY",
                status_code=401,
            ) from exc
        if category == "daily_quota_exhausted":
            raise LLMQuotaError(
                "Daily or project Gemini embedding quota is exhausted (retries stopped). "
                "Existing chunks and completed embeddings have been preserved; check your Gemini API quota/billing or retry after quota reset.",
                details=details,
            ) from exc
        if category == "temporary_rate_limit":
            hint = f" Retry after ~{int(round(retry_after))}s." if retry_after else " Please wait briefly and click Retry Indexing."
            raise LLMQuotaError(
                f"Gemini embedding temporary rate limit exceeded after retries.{hint} "
                "Already-indexed chunks have been preserved.",
                details=details,
            ) from exc
        raise LLMServiceError(
            f"Gemini embedding API error: {exc}",
            details=details,
        ) from exc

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
                        f"Embedding count mismatch: expected {len(contents)}, received {len(vectors)}.",
                        details={"error_category": "embedding_failed", "retryable": True},
                    )
                return vectors
            except asyncio.TimeoutError as exc:
                last_error = LLMTimeoutError(
                    f"Gemini embedding request timed out after {self.settings.gemini_timeout_seconds}s.",
                    details={"error_category": "embedding_failed", "retryable": True},
                )
                if attempt >= self.max_retries:
                    raise last_error from exc
                delay = self._compute_retry_delay(attempt, None)
                if delay > 0:
                    await asyncio.sleep(delay)
            except genai_errors.APIError as exc:
                category, retryable, retry_after = classify_embedding_api_error(exc)
                if retryable and attempt < self.max_retries:
                    delay = self._compute_retry_delay(attempt, retry_after)
                    logger.warning(
                        "Retryable Gemini embedding error [%s] (attempt %d/%d): %s. Waiting %.2fs before retry.",
                        category,
                        attempt + 1,
                        self.max_retries + 1,
                        exc,
                        delay,
                    )
                    if delay > 0:
                        await asyncio.sleep(delay)
                    last_error = exc
                    continue
                self._raise_classified_error(exc, category, retryable, retry_after)
            except (ConfigurationError, LLMQuotaError, LLMTimeoutError, LLMServiceError):
                raise
            except Exception as exc:
                raise LLMServiceError(
                    f"Unexpected embedding error: {exc}",
                    details={"error_category": "embedding_failed", "retryable": False},
                ) from exc

        if isinstance(last_error, LLMTimeoutError):
            raise last_error
        raise LLMServiceError(
            f"Gemini embedding failed after retries: {last_error}",
            details={"error_category": "embedding_failed", "retryable": True},
        )

    async def iter_embed_batches(
        self,
        texts: list[str],
        *,
        title: str | None = None,
    ) -> AsyncIterator[tuple[int, int, list[list[float]]]]:
        """Yield (start_index, end_index, vectors) batch by batch for incremental checkpointing."""
        if not texts:
            return

        config = types.EmbedContentConfig(
            task_type="RETRIEVAL_DOCUMENT",
            title=title[:200] if title else None,
        )
        for start in range(0, len(texts), self.batch_size):
            end = min(start + self.batch_size, len(texts))
            if start > 0 and self.batch_delay_seconds > 0:
                await asyncio.sleep(self.batch_delay_seconds)
            vectors = await self._embed_batch_with_retry(texts[start:end], config)
            yield start, end, vectors

    async def embed_documents(
        self,
        texts: list[str],
        *,
        title: str | None = None,
    ) -> list[list[float]]:
        """Generate retrieval-document embeddings in controlled batches."""
        all_vectors: list[list[float]] = []
        async for _, _, vectors in self.iter_embed_batches(texts, title=title):
            all_vectors.extend(vectors)
        return all_vectors

    async def embed_query(self, query: str) -> list[float]:
        """Generate a retrieval-query embedding for semantic search."""
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Query for embedding must not be empty.")
        config = types.EmbedContentConfig(task_type="RETRIEVAL_QUERY")
        vectors = await self._embed_batch_with_retry([cleaned], config)
        return vectors[0]
