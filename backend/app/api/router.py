"""Root API router aggregating ResearchPilot REST endpoints."""

from fastapi import APIRouter

from backend.app.api.routes.chat import router as chat_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.papers import router as papers_router
from backend.app.api.routes.projects import router as projects_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(projects_router)
api_router.include_router(papers_router)
api_router.include_router(chat_router)
