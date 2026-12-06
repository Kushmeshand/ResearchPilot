"""FastAPI entry point and MCP Host lifecycle for ResearchPilot."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.router import api_router
from backend.app.core.config import Settings, get_settings
from backend.app.core.database import init_db
from backend.app.core.exceptions import register_exception_handlers
from backend.app.services.vector_store import ChromaVectorStore
from backend.mcp_client import MCPClientManager, build_default_server_specs

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the ResearchPilot FastAPI application."""
    app_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(
            level=getattr(logging, app_settings.log_level.upper(), logging.INFO),
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        init_db(app_settings.sqlite_db_path)
        app_settings.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
        app_instance.state.vector_store = ChromaVectorStore(
            persist_directory=app_settings.resolved_vector_store_dir,
            collection_name=app_settings.chroma_collection_name,
        )

        mcp_client = MCPClientManager(
            build_default_server_specs(app_settings),
            connect_timeout_seconds=app_settings.mcp_connect_timeout_seconds,
        )
        app_instance.state.mcp_client = mcp_client

        if app_settings.mcp_auto_connect:
            connection_map = await mcp_client.startup(raise_on_failure=False)
            logger.info("MCP Host startup connections: %s", connection_map)
            for srv_name, srv_info in mcp_client.health_status().items():
                if not srv_info["connected"]:
                    logger.error(
                        "MCP server '%s' failed to connect: %s",
                        srv_name,
                        srv_info.get("error"),
                    )

        try:
            yield
        finally:
            await mcp_client.shutdown()
            logger.info("MCP Host shut down cleanly.")

    app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        description=(
            "ResearchPilot backend acting as the MCP Host with SQLite persistence, "
            "REST API endpoints, and stdio MCP client sessions for Research Search, "
            "Document Processing, and Citation servers."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.state.settings = app_settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
