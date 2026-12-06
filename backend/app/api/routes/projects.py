"""REST API routes for research projects."""

from fastapi import APIRouter, Request, status

from backend.app.models.schemas import ResearchProjectCreate, ResearchProjectResponse
from backend.app.services.repository import ProjectRepository

router = APIRouter(prefix="/projects", tags=["Research Projects"])


def _get_repo(request: Request) -> ProjectRepository:
    return ProjectRepository(request.app.state.settings.sqlite_db_path)


@router.post(
    "",
    response_model=ResearchProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new research project",
)
async def create_project(
    payload: ResearchProjectCreate,
    request: Request,
) -> ResearchProjectResponse:
    return _get_repo(request).create(payload)


@router.get(
    "",
    response_model=list[ResearchProjectResponse],
    summary="List all research projects",
)
async def list_projects(request: Request) -> list[ResearchProjectResponse]:
    return _get_repo(request).list_all()


@router.get(
    "/{project_id}",
    response_model=ResearchProjectResponse,
    summary="Get a research project by ID",
)
async def get_project(project_id: int, request: Request) -> ResearchProjectResponse:
    return _get_repo(request).get_by_id(project_id)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a research project by ID",
)
async def delete_project(project_id: int, request: Request) -> None:
    _get_repo(request).delete(project_id)
