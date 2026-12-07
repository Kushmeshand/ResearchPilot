"""Citation Manager REST API routes delegating to the Citation MCP server and lookup services."""

from fastapi import APIRouter, Request

from backend.app.core.exceptions import AppError
from backend.app.models.schemas import (
    CitationGenerateRequest,
    CitationGenerateResponse,
    FormattedCitationItem,
    MetadataLookupRequest,
    MetadataLookupResponse,
    PaperUpdate,
)
from backend.app.services.metadata_lookup import MetadataLookupService
from backend.app.services.repository import PaperRepository
from backend.mcp_client import MCPClientError

router = APIRouter(prefix="/citations", tags=["Citations"])

_STYLE_TOOL_MAP = {
    "ieee": "generate_ieee_citation",
    "apa": "generate_apa_citation",
    "mla": "generate_mla_citation",
}


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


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

    provided_fields = payload.model_fields_set
    metadata: dict = {
        "title": _clean_text(payload.title),
        "authors": payload.authors,
        "publication_year": payload.publication_year,
        "venue": _clean_text(payload.venue),
        "doi": _clean_text(payload.doi),
        "url": _clean_text(payload.url),
        "volume": _clean_text(payload.volume),
        "issue": _clean_text(payload.issue),
        "pages": _clean_text(payload.pages),
    }

    if payload.paper_id is not None:
        paper = PaperRepository(request.app.state.settings.sqlite_db_path).get_by_id(
            payload.paper_id
        )
        if "title" not in provided_fields and metadata["title"] is None:
            metadata["title"] = paper.title
        if "authors" not in provided_fields and metadata["authors"] is None:
            metadata["authors"] = paper.authors
        if "publication_year" not in provided_fields and metadata["publication_year"] is None:
            metadata["publication_year"] = paper.publication_year
        if "venue" not in provided_fields and metadata["venue"] is None:
            metadata["venue"] = paper.venue
        if "doi" not in provided_fields and metadata["doi"] is None:
            metadata["doi"] = paper.doi
        if "url" not in provided_fields and metadata["url"] is None:
            metadata["url"] = paper.pdf_url
        if "volume" not in provided_fields and metadata["volume"] is None:
            metadata["volume"] = paper.volume
        if "issue" not in provided_fields and metadata["issue"] is None:
            metadata["issue"] = paper.issue
        if "pages" not in provided_fields and metadata["pages"] is None:
            metadata["pages"] = paper.pages

    try:
        validation = await mcp_client.call_tool(
            server_name="citation",
            tool_name="validate_paper_metadata",
            arguments=metadata,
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


@router.post(
    "/lookup-metadata",
    response_model=MetadataLookupResponse,
    summary="Look up and validate missing bibliographic metadata via Crossref or OpenAlex",
)
async def lookup_citation_metadata(
    payload: MetadataLookupRequest,
    request: Request,
) -> MetadataLookupResponse:
    repo = PaperRepository(request.app.state.settings.sqlite_db_path)
    paper = repo.get_by_id(payload.paper_id) if payload.paper_id is not None else None

    query_title = _clean_text(payload.title) or (paper.title if paper else None)
    query_authors = (
        [a.strip() for a in payload.authors if a and a.strip()]
        if payload.authors is not None
        else (paper.authors if paper else [])
    )
    query_year = (
        payload.publication_year
        if payload.publication_year is not None
        else (paper.publication_year if paper else None)
    )
    query_doi = _clean_text(payload.doi) or (paper.doi if paper else None)

    service = MetadataLookupService(
        settings=request.app.state.settings,
        crossref_transport=getattr(request.app.state, "crossref_transport", None),
        openalex_transport=getattr(request.app.state, "openalex_transport", None),
    )
    result = await service.lookup(
        title=query_title,
        authors=query_authors,
        publication_year=query_year,
        doi=query_doi,
        source=payload.source,
    )

    filled_fields: list[str] = []
    updated_paper = None
    cand = result.get("metadata")

    if result.get("verified") and cand is not None:
        current = {
            "authors": query_authors,
            "publication_year": query_year,
            "venue": paper.venue if paper else None,
            "doi": query_doi,
            "url": paper.pdf_url if paper else None,
            "volume": paper.volume if paper else None,
            "issue": paper.issue if paper else None,
            "pages": paper.pages if paper else None,
        }
        cand_map = {
            "authors": cand.authors,
            "publication_year": cand.publication_year,
            "venue": cand.venue,
            "doi": cand.doi,
            "url": cand.url,
            "volume": cand.volume,
            "issue": cand.issue,
            "pages": cand.pages,
        }
        for field_name, cand_val in cand_map.items():
            existing_val = current[field_name]
            is_missing = (len(existing_val) == 0) if field_name == "authors" else (not existing_val)
            has_cand = (len(cand_val) > 0) if field_name == "authors" else bool(cand_val)
            if is_missing and has_cand:
                filled_fields.append(field_name)

        if payload.apply_to_paper and paper is not None and filled_fields:
            update_kwargs: dict = {}
            if "authors" in filled_fields:
                update_kwargs["authors"] = cand.authors
            if "publication_year" in filled_fields:
                update_kwargs["publication_year"] = cand.publication_year
            if "venue" in filled_fields:
                update_kwargs["venue"] = cand.venue
            if "doi" in filled_fields:
                update_kwargs["doi"] = cand.doi
            if "url" in filled_fields:
                update_kwargs["pdf_url"] = cand.url
            if "volume" in filled_fields:
                update_kwargs["volume"] = cand.volume
            if "issue" in filled_fields:
                update_kwargs["issue"] = cand.issue
            if "pages" in filled_fields:
                update_kwargs["pages"] = cand.pages
            if update_kwargs:
                updated_paper = repo.update(paper.id, PaperUpdate(**update_kwargs))

    return MetadataLookupResponse(
        found=bool(result["found"]),
        verified=bool(result["verified"]),
        status=result["status"],
        message=result["message"],
        source_used=result.get("source_used"),
        title_similarity=result.get("title_similarity"),
        author_match=result.get("author_match"),
        filled_fields=filled_fields,
        metadata=cand,
        updated_paper=updated_paper,
        errors=list(result.get("errors") or []),
    )
