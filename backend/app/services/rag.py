"""Retrieval-Augmented Generation (RAG) context builder over ChromaDB."""

from dataclasses import dataclass

from backend.app.core.config import Settings
from backend.app.models.schemas import RetrievedChunkSchema
from backend.app.services.embeddings import GeminiEmbeddingService
from backend.app.services.repository import PaperRepository
from backend.app.services.vector_store import ChromaVectorStore


@dataclass
class RAGRetrievalResult:
    """Retrieved document chunks and formatted grounding prompt block."""

    chunks: list[RetrievedChunkSchema]
    context_block: str | None


def format_rag_context(
    chunks: list[RetrievedChunkSchema],
    *,
    filtered_by_selection: bool,
) -> str | None:
    """Format retrieved ChromaDB chunks with paper title and page number metadata."""
    if not chunks:
        if filtered_by_selection:
            return (
                "[Retrieved Document Evidence]\n"
                "No indexed document excerpts matched the selected paper/project filter. "
                "If the user is asking about the selected paper(s), explicitly state that no "
                "indexed evidence was found and do not invent content, quotes, or page numbers."
            )
        return None

    lines = [
        "[Retrieved Document Evidence]",
        (
            "Answer strictly using the retrieved excerpts below when addressing uploaded papers. "
            "Format the response using clean Markdown headings, numbered sections, bullet points, "
            "bold technical terms, and comparison tables when comparing methods or sensors. "
            "Cite every supporting claim with the exact paper title and page number "
            "(for example: `(Paper Title, p. 2)`), and preserve exact scientific terms and numbers. "
            "If these excerpts do not contain enough information, explicitly state that the retrieved "
            "evidence is insufficient. Never invent page numbers, quotes, statistics, or citations."
        ),
        "",
    ]
    for idx, chunk in enumerate(chunks, start=1):
        lines.append(
            f"Source {idx} | Paper: \"{chunk.paper_title}\" (paper_id={chunk.paper_id}) | "
            f"Page: {chunk.page_number} | Chunk: {chunk.chunk_index} | "
            f"Similarity: {chunk.similarity_score:.4f}"
        )
        lines.append(chunk.excerpt)
        lines.append("")

    return "\n".join(lines).strip()


class RAGService:
    """Coordinates query embedding, ChromaDB similarity search, and grounded context formatting."""

    def __init__(
        self,
        *,
        settings: Settings,
        vector_store: ChromaVectorStore,
        embedding_service: GeminiEmbeddingService,
    ) -> None:
        self.settings = settings
        self.vector_store = vector_store
        self.embedding_service = embedding_service
        self.paper_repo = PaperRepository(settings.sqlite_db_path)

    async def retrieve_for_query(
        self,
        *,
        query: str,
        paper_ids: list[int] | None = None,
        project_id: int | None = None,
        top_k: int | None = None,
    ) -> RAGRetrievalResult:
        """Retrieve relevant document chunks matching optional paper or project filters."""
        if paper_ids:
            self.paper_repo.ensure_papers_exist(paper_ids)

        matching_vectors = self.vector_store.count_matching_vectors(
            paper_ids=paper_ids,
            project_id=project_id,
        )
        filtered_by_selection = bool(paper_ids) or project_id is not None

        if matching_vectors == 0:
            return RAGRetrievalResult(
                chunks=[],
                context_block=format_rag_context(
                    [],
                    filtered_by_selection=filtered_by_selection,
                ),
            )

        query_embedding = await self.embedding_service.embed_query(query)
        chunks = self.vector_store.query_similar(
            query_embedding=query_embedding,
            top_k=top_k or self.settings.rag_top_k,
            paper_ids=paper_ids,
            project_id=project_id,
        )
        return RAGRetrievalResult(
            chunks=chunks,
            context_block=format_rag_context(
                chunks,
                filtered_by_selection=filtered_by_selection,
            ),
        )
