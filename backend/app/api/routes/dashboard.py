"""Dashboard aggregation endpoint for ResearchPilot."""

from fastapi import APIRouter, Request

from backend.app.models.schemas import DashboardSummaryResponse, MCPServerStatusSchema
from backend.app.services.repository import (
    ChatRepository,
    PaperRepository,
    ProjectRepository,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get(
    "",
    response_model=DashboardSummaryResponse,
    summary="Get workspace summary metrics, recent papers, recent chats, and MCP status",
)
async def get_dashboard_summary(request: Request) -> DashboardSummaryResponse:
    db_path = request.app.state.settings.sqlite_db_path
    papers = PaperRepository(db_path).list_all()
    projects = ProjectRepository(db_path).list_all()
    conversations = ChatRepository(db_path).list_conversations()

    status_breakdown: dict[str, int] = {}
    for paper in papers:
        status_key = paper.processing_status or "pending"
        status_breakdown[status_key] = status_breakdown.get(status_key, 0) + 1

    mcp_host_status: dict[str, MCPServerStatusSchema] = {}
    mcp_client = getattr(request.app.state, "mcp_client", None)
    if mcp_client is not None:
        for name, info in mcp_client.health_status().items():
            mcp_host_status[name] = MCPServerStatusSchema(**info)

    return DashboardSummaryResponse(
        total_papers=len(papers),
        total_projects=len(projects),
        total_conversations=len(conversations),
        status_breakdown=status_breakdown,
        recent_papers=papers[:6],
        recent_conversations=conversations[:5],
        projects=projects,
        mcp_host=mcp_host_status,
    )
