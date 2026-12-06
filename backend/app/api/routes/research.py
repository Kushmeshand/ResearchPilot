"""Research Discovery REST API routes backed by the OpenAlex Research Search MCP server."""

from fastapi import APIRouter, Query, Request

from backend.app.core.exceptions import AppError, BadRequestError
from backend.app.models.schemas import ResearchSearchRequest, ResearchSearchResponse
from backend.mcp_client import MCPClientError

router = APIRouter(prefix="/research", tags=["Research Discovery"])


def _require_mcp(request: Request):
    mcp_client = getattr(request.app.state, "mcp_client", None)
    if mcp_client is None:
        raise AppError(
            "MCP client is not initialized; Research Search server unavailable.",
            code="MCP_UNAVAILABLE",
            status_code=503,
        )
    return mcp_client


@router.post(
    "/search",
    response_model=ResearchSearchResponse,
    summary="Search academic papers via the Research Search MCP server (OpenAlex)",
)
async def search_research_papers(
    payload: ResearchSearchRequest,
    request: Request,
) -> ResearchSearchResponse:
    if not payload.query.strip() and not (payload.author and payload.author.strip()):
        raise BadRequestError("Provide a search topic/query or author name.")

    mcp_client = _require_mcp(request)
    try:
        raw = await mcp_client.call_tool(
            server_name="research_search",
            tool_name="search_papers",
            arguments={
                "query": payload.query,
                "limit": payload.limit,
                "page": payload.page,
                "author": payload.author,
                "year": payload.year,
            },
        )
    except MCPClientError as exc:
        raise AppError(
            f"Research search MCP error: {exc}",
            code="MCP_SEARCH_ERROR",
            status_code=502,
        ) from exc

    if not isinstance(raw, dict):
        raise AppError("Unexpected response from Research Search MCP server.", status_code=502)
    return ResearchSearchResponse(**raw)


@router.get(
    "/details",
    summary="Fetch paper details via the Research Search MCP server",
)
async def get_research_paper_details(
    request: Request,
    paper_id: str = Query(..., min_length=1),
) -> dict:
    mcp_client = _require_mcp(request)
    try:
        return await mcp_client.call_tool(
            server_name="research_search",
            tool_name="get_paper_details",
            arguments={"paper_id": paper_id},
        )
    except MCPClientError as exc:
        raise AppError(
            f"Research search MCP error: {exc}",
            code="MCP_SEARCH_ERROR",
            status_code=502,
        ) from exc


@router.get(
    "/open-access",
    summary="Check open-access PDF link via the Research Search MCP server",
)
async def get_research_open_access(
    request: Request,
    paper_id: str = Query(..., min_length=1),
) -> dict:
    mcp_client = _require_mcp(request)
    try:
        return await mcp_client.call_tool(
            server_name="research_search",
            tool_name="get_open_access_pdf",
            arguments={"paper_id": paper_id},
        )
    except MCPClientError as exc:
        raise AppError(
            f"Research search MCP error: {exc}",
            code="MCP_SEARCH_ERROR",
            status_code=502,
        ) from exc
