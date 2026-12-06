"""Health-check endpoint for ResearchPilot API."""

from fastapi import APIRouter, Request

from backend.app.core.database import check_db_health
from backend.app.models.schemas import HealthResponse, MCPServerStatusSchema

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check backend, database, and MCP host health",
)
async def get_health(request: Request) -> HealthResponse:
    """Return service status, SQLite connectivity, and MCP server diagnostics."""
    settings = request.app.state.settings
    db_ok = check_db_health(settings.sqlite_db_path)

    mcp_host_status: dict[str, MCPServerStatusSchema] = {}
    mcp_client = getattr(request.app.state, "mcp_client", None)
    if mcp_client is not None:
        for name, info in mcp_client.health_status().items():
            mcp_host_status[name] = MCPServerStatusSchema(**info)

    mcp_ok = True
    if settings.mcp_auto_connect and mcp_host_status:
        mcp_ok = all(server.connected for server in mcp_host_status.values())

    return HealthResponse(
        status="ok" if (db_ok and mcp_ok) else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database="connected" if db_ok else "unavailable",
        mcp_host=mcp_host_status,
    )
