"""Research Search MCP Server powered by OpenAlex and the official Python MCP SDK."""

import os
from typing import Any

from mcp.server import MCPServer

from mcp_servers.research_search.src.openalex_client import OpenAlexClient

mcp = MCPServer(
    name="research-search",
    instructions=(
        "Discover academic papers, inspect paper metadata, and look up open-access "
        "PDF links via the OpenAlex API."
    ),
)


def _get_client() -> OpenAlexClient:
    base_url = os.getenv("OPENALEX_BASE_URL", "https://api.openalex.org")
    email = os.getenv("OPENALEX_EMAIL")
    timeout = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "15.0"))
    return OpenAlexClient(base_url=base_url, email=email, timeout_seconds=timeout)


@mcp.tool()
async def search_papers(
    query: str,
    limit: int = 5,
    page: int = 1,
    author: str | None = None,
    year: int | None = None,
) -> dict[str, Any]:
    """Search OpenAlex for research papers matching a query, optional author, and optional year.

    Args:
        query: Search keywords or title phrase.
        limit: Number of results per page (1 to 25).
        page: 1-based result page index.
        author: Optional author name filter.
        year: Optional publication year filter.
    """
    return await _get_client().search_papers(
        query=query,
        limit=limit,
        page=page,
        author=author,
        year=year,
    )


@mcp.tool()
async def get_paper_details(paper_id: str) -> dict[str, Any]:
    """Retrieve normalized paper metadata from OpenAlex by OpenAlex ID or DOI.

    Args:
        paper_id: OpenAlex ID (e.g. W2741809807), OpenAlex URL, or DOI.
    """
    return await _get_client().get_paper_details(paper_id=paper_id)


@mcp.tool()
async def get_open_access_pdf(paper_id: str) -> dict[str, Any]:
    """Check OpenAlex for a verified open-access PDF URL for a given paper.

    Args:
        paper_id: OpenAlex ID (e.g. W2741809807), OpenAlex URL, or DOI.
    """
    return await _get_client().get_open_access_pdf(paper_id=paper_id)


if __name__ == "__main__":
    mcp.run(transport="stdio")
