"""REST API routes for saved research papers."""

from fastapi import APIRouter, Query, Request, status

from backend.app.models.schemas import PaperCreate, PaperResponse
from backend.app.services.repository import PaperRepository

router = APIRouter(prefix="/papers", tags=["Papers"])


def _get_repo(request: Request) -> PaperRepository:
    return PaperRepository(request.app.state.settings.sqlite_db_path)


@router.post(
    "",
    response_model=PaperResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a research paper record",
)
async def create_paper(payload: PaperCreate, request: Request) -> PaperResponse:
    return _get_repo(request).create(payload)


@router.get(
    "",
    response_model=list[PaperResponse],
    summary="List saved research papers",
)
async def list_papers(
    request: Request,
    project_id: int | None = Query(default=None, ge=1),
) -> list[PaperResponse]:
    return _get_repo(request).list_all(project_id=project_id)


@router.get(
    "/{paper_id}",
    response_model=PaperResponse,
    summary="Get a saved research paper by ID",
)
async def get_paper(paper_id: int, request: Request) -> PaperResponse:
    return _get_repo(request).get_by_id(paper_id)


@router.delete(
    "/{paper_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved research paper by ID",
)
async def delete_paper(paper_id: int, request: Request) -> None:
    _get_repo(request).delete(paper_id)
