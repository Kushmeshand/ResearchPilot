"""Paper Comparison and Research Analysis REST API routes."""

from fastapi import APIRouter, Request

from backend.app.models.schemas import (
    ComparisonRequest,
    ComparisonResponse,
    ResearchAnalysisRequest,
    ResearchAnalysisResponse,
)
from backend.app.services.analysis import ResearchAnalysisService
from backend.app.services.embeddings import GeminiEmbeddingService
from backend.app.services.vector_store import ChromaVectorStore

router = APIRouter(prefix="/analysis", tags=["Analysis & Comparison"])


def _get_analysis_service(request: Request) -> ResearchAnalysisService:
    settings = request.app.state.settings
    vector_store = getattr(request.app.state, "vector_store", None)
    if vector_store is None:
        vector_store = ChromaVectorStore(
            persist_directory=settings.resolved_vector_store_dir,
            collection_name=settings.chroma_collection_name,
        )
        request.app.state.vector_store = vector_store

    embedding_client = getattr(request.app.state, "embedding_client", None)
    embedding_service = GeminiEmbeddingService(settings=settings, client=embedding_client)
    generator = getattr(request.app.state, "gemini_generator", None)
    return ResearchAnalysisService(
        settings=settings,
        vector_store=vector_store,
        embedding_service=embedding_service,
        generator=generator,
    )


@router.post(
    "/compare",
    response_model=ComparisonResponse,
    summary="Compare multiple papers across methodology, sensors, algorithms, datasets, results, and limitations",
)
async def compare_papers(
    payload: ComparisonRequest,
    request: Request,
) -> ComparisonResponse:
    return await _get_analysis_service(request).compare_papers(payload.paper_ids)


@router.post(
    "/research",
    response_model=ResearchAnalysisResponse,
    summary="Generate grounded paper summaries, themes, limitations, research gaps, and literature review",
)
async def analyze_research(
    payload: ResearchAnalysisRequest,
    request: Request,
) -> ResearchAnalysisResponse:
    return await _get_analysis_service(request).analyze_research(
        paper_ids=payload.paper_ids,
        focus_topic=payload.focus_topic,
        include_literature_review=payload.include_literature_review,
    )
