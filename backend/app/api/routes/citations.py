"""Citation Manager REST API routes delegating to the Citation MCP server."""

from fastapi import APIRouter, Request

from backend.app.core.exceptions import AppError
from backend.app.models.schemas import (
    CitationGenerateRequest,
    CitationGenerateResponse,
    FormattedCitationItem,
)
from backend.app.services.repository import PaperRepository
from backend.mcp_client import MCPClientError

router = APIRouter(prefix="/citations", tags=["Citations"])

_STYLE_TOOL_MAP = {
    "ieee": "generate_ieee_citation",
    "apa": "generate_apa_citation",
    "mla": "generate_mla_citation",
}


@router.post(
    "/generate",
    response_model=CitationGenerateResponse,
    summary="Validate metadata and generate IEEE, APA, and MLA citations via the Citation MCP server",
)
async def generate_citations(
    payload: CitationGenerateRequest,
    request: Request,
) -> CitationGenerateResponse:
    mcp_client = getattr(request.app.state, "mcp_client", None)
    if mcp_client is None:
        raise AppError(
            "MCP client is not initialized; Citation server unavailable.",
            code="MCP_UNAVAILABLE",
            status_code=503,
        )

    metadata: dict = {
        "title": payload.title,
        "authors": payload.authors,
        "publication_year": payload.publication_year,
        "venue": payload.venue,
        "doi": payload.doi,
        "url": payload.url,
        "volume": payload.volume,
        "issue": payload.issue,
        "pages": payload.pages,
    }

    if payload.paper_id is not None:
        paper = PaperRepository(request.app.state.settings.sqlite_db_path).get_by_id(
            payload.paper_id
        )
        metadata["title"] = metadata["title"] or paper.title
        metadata["authors"] = metadata["authors"] if metadata["authors"] is not None else paper.authors
        metadata["publication_year"] = (
            metadata["publication_year"]
            if metadata["publication_year"] is not None
            else paper.publication_year
        )
        metadata["venue"] = metadata["venue"] or paper.venue
        metadata["doi"] = metadata["doi"] or paper.doi
        metadata["url"] = metadata["url"] or paper.pdf_url

    try:
        validation = await mcp_client.call_tool(
            server_name="citation",
            tool_name="validate_paper_metadata",
            arguments={
                "title": metadata["title"],
                "authors": metadata["authors"],
                "publication_year": metadata["publication_year"],
                "venue": metadata["venue"],
                "doi": metadata["doi"],
                "url": metadata["url"],
            },
        )
        citations: dict[str, FormattedCitationItem] = {}
        for style in payload.styles:
            tool_name = _STYLE_TOOL_MAP[style]
            res = await mcp_client.call_tool(
                server_name="citation",
                tool_name=tool_name,
                arguments=metadata,
            )
            citations[style] = FormattedCitationItem(**res)
    except MCPClientError as exc:
        raise AppError(
            f"Citation MCP error: {exc}",
            code="MCP_CITATION_ERROR",
            status_code=502,
        ) from exc

    return CitationGenerateResponse(
        validation=validation,
        citations=citations,
    )
