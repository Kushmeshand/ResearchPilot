"""REST API routes for saved research papers, PDF upload, processing, and status."""

from fastapi import APIRouter, File, Form, Query, Request, UploadFile, status

from backend.app.models.schemas import (
    PaperCreate,
    PaperProcessResponse,
    PaperResponse,
    PaperStatusResponse,
    PaperUpdate,
    PaperUploadResponse,
)
from backend.app.services.embeddings import GeminiEmbeddingService
from backend.app.services.ingestion import PaperIngestionService
from backend.app.services.repository import PaperRepository
from backend.app.services.vector_store import ChromaVectorStore

router = APIRouter(prefix="/papers", tags=["Papers"])


def _get_repo(request: Request) -> PaperRepository:
    return PaperRepository(request.app.state.settings.sqlite_db_path)


def _get_vector_store(request: Request) -> ChromaVectorStore:
    store = getattr(request.app.state, "vector_store", None)
    if store is None:
        settings = request.app.state.settings
        store = ChromaVectorStore(
            persist_directory=settings.resolved_vector_store_dir,
            collection_name=settings.chroma_collection_name,
        )
        request.app.state.vector_store = store
    return store


def _get_ingestion_service(request: Request) -> PaperIngestionService:
    settings = request.app.state.settings
    embedding_client = getattr(request.app.state, "embedding_client", None)
    embedding_service = GeminiEmbeddingService(settings=settings, client=embedding_client)
    return PaperIngestionService(
        settings=settings,
        mcp_client=getattr(request.app.state, "mcp_client", None),
        vector_store=_get_vector_store(request),
        embedding_service=embedding_service,
    )


# Register static /upload before dynamic /{paper_id} routes
@router.post(
    "/upload",
    response_model=PaperUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload one or more research PDFs",
)
async def upload_papers(
    request: Request,
    files: list[UploadFile] = File(...),
    project_id: int | None = Form(default=None),
) -> PaperUploadResponse:
    return await _get_ingestion_service(request).upload_pdfs(
        files=files,
        project_id=project_id,
    )


@router.post(
    "",
    response_model=PaperResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a research paper metadata record",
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


@router.patch(
    "/{paper_id}",
    response_model=PaperResponse,
    summary="Update paper metadata or assign it to a research project",
)
async def update_paper(
    paper_id: int,
    payload: PaperUpdate,
    request: Request,
) -> PaperResponse:
    return _get_repo(request).update(paper_id, payload)


@router.post(
    "/{paper_id}/process",
    response_model=PaperProcessResponse,
    summary="Extract text via MCP, chunk, embed, and index a paper in ChromaDB",
)
async def process_paper(
    paper_id: int,
    request: Request,
    force_reextract: bool = Query(default=False),
) -> PaperProcessResponse:
    return await _get_ingestion_service(request).process_paper(
        paper_id,
        force_reextract=force_reextract,
    )


@router.post(
    "/{paper_id}/retry-indexing",
    response_model=PaperProcessResponse,
    summary="Retry ChromaDB indexing for a failed paper while preserving completed chunks and embeddings",
)
async def retry_paper_indexing(paper_id: int, request: Request) -> PaperProcessResponse:
    return await _get_ingestion_service(request).retry_indexing(paper_id)


@router.get(
    "/{paper_id}/status",
    response_model=PaperStatusResponse,
    summary="Get processing status and vector index count for a paper",
)
async def get_paper_status(paper_id: int, request: Request) -> PaperStatusResponse:
    return _get_ingestion_service(request).get_paper_status(paper_id)


@router.delete(
    "/{paper_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a paper, its uploaded PDF, and its ChromaDB vectors",
)
async def delete_paper(paper_id: int, request: Request) -> None:
    _get_ingestion_service(request).delete_paper(paper_id)
