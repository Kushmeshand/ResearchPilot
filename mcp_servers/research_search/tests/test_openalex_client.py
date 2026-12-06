"""Unit tests for OpenAlex client normalization and error handling."""

import httpx
import pytest

from mcp_servers.research_search.src.openalex_client import (
    OpenAlexClient,
    normalize_work_identifier,
    reconstruct_abstract,
)


def test_reconstruct_abstract_and_identifier_normalization() -> None:
    inverted = {"Research": [0], "assistants": [1], "use": [2], "MCP.": [3]}
    assert reconstruct_abstract(inverted) == "Research assistants use MCP."
    assert reconstruct_abstract(None) is None

    assert normalize_work_identifier("https://openalex.org/W123") == "W123"
    assert normalize_work_identifier("10.1000/xyz") == "https://doi.org/10.1000/xyz"


@pytest.mark.asyncio
async def test_openalex_client_handles_http_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "Service Unavailable"})

    client = OpenAlexClient(transport=httpx.MockTransport(handler))
    res = await client.search_papers("transformers")
    assert res["success"] is False
    assert "503" in res["error"]
    assert res["results"] == []


@pytest.mark.asyncio
async def test_openalex_client_applies_author_and_year_filters() -> None:
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        return httpx.Response(200, json={"meta": {"count": 0}, "results": []})

    client = OpenAlexClient(transport=httpx.MockTransport(handler))
    res = await client.search_papers("transformers", author="Ashish Vaswani", year=2017)
    assert res["success"] is True
    assert "publication_year%3A2017" in captured_urls[0] or "publication_year:2017" in captured_urls[0]
    assert "raw_author_name.search" in captured_urls[0]
