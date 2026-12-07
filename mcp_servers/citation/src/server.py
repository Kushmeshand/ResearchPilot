"""Citation MCP Server using the official Python MCP SDK."""

from typing import Any

from mcp.server import MCPServer

from mcp_servers.citation.src.citation_service import (
    generate_apa_citation as build_apa_citation,
    generate_ieee_citation as build_ieee_citation,
    generate_mla_citation as build_mla_citation,
    validate_paper_metadata as check_paper_metadata,
)

mcp = MCPServer(
    name="citation",
    instructions=(
        "Validate paper metadata and format IEEE, APA, or MLA citations strictly from "
        "provided metadata without inventing missing fields."
    ),
)


@mcp.tool()
def generate_ieee_citation(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Generate an IEEE citation strictly from provided metadata."""
    return build_ieee_citation(
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )


@mcp.tool()
def generate_apa_citation(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Generate an APA 7th-edition citation strictly from provided metadata."""
    return build_apa_citation(
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )


@mcp.tool()
def generate_mla_citation(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Generate an MLA 9th-edition citation strictly from provided metadata."""
    return build_mla_citation(
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )


@mcp.tool()
def validate_paper_metadata(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Validate paper metadata completeness and formatting rules."""
    return check_paper_metadata(
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
