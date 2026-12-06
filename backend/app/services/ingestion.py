"""PDF upload, MCP-based extraction, chunking, checkpointed embedding, and vector indexing."""

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any
import uuid

from fastapi import UploadFile

from backend.app.core.config import Settings
from backend.app.core.exceptions import AppError, BadRequestError
from backend.app.models.schemas import (
    PaperCreate,
    PaperProcessResponse,
    PaperResponse,
    PaperStatusResponse,
    PaperUploadResponse,
)
from backend.app.services.chunking import TextChunk, chunk_pdf_pages, has_extractable_text
from backend.app.services.embeddings import GeminiEmbeddingService
from backend.app.services.repository import PaperRepository, ProjectRepository
from backend.app.services.vector_store import ChromaVectorStore
from backend.mcp_client import MCPClientError, MCPClientManager


def _sanitize_stem(filename: str | None) -> str:
    stem = Path(filename or "document.pdf").stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")
    return cleaned[:80] if cleaned else "document"


def _parse_pdf_authors(raw_author: Any) -> list[str]:
    if not raw_author or not isinstance(raw_author, str):
        return []
    separator = ";" if ";" in raw_author else ","
    return [part.strip() for part in raw_author.split(separator) if part.strip()]


def _extract_title_from_pages(pages: list[dict[str, Any]]) -> str | None:
    if not pages:
        return None
    first_text = str(pages[0].get("text") or "")
    for line in first_text.splitlines():
        candidate = " ".join(line.split()).strip()
        if 4 <= len(candidate) <= 200 and candidate.lower() not in {"abstract", "introduction"}:
            return candidate
    return None


def _extract_abstract_from_sections(sections: list[dict[str, Any]]) -> str | None:
    for sec in sections:
        heading = str(sec.get("heading") or "").strip().lower()
        if heading == "abstract" or heading.startswith("abstract "):
            content = str(sec.get("content") or "").strip()
            if content:
                return content[:5000]
    return None


class PaperIngestionService:
    """Coordinates PDF upload validation, MCP extraction, chunking, embeddings, and ChromaDB."""

    def __init__(
        self,
        *,
        settings: Settings,
        mcp_client: MCPClientManager | None,
        vector_store: ChromaVectorStore,
        embedding_service: GeminiEmbeddingService,
    ) -> None:
        self.settings = settings
        self.mcp_client = mcp_client
        self.vector_store = vector_store
        self.embedding_service = embedding_service
        self.paper_repo = PaperRepository(settings.sqlite_db_path)
        self.project_repo = ProjectRepository(settings.sqlite_db_path)

    async def upload_pdfs(
        self,
        *,
        files: list[UploadFile],
        project_id: int | None = None,
    ) -> PaperUploadResponse:
        """Validate one or more uploaded PDFs, store safely, and create SQLite records."""
        if not files:
            raise BadRequestError("At least one PDF file must be provided.")
        if project_id is not None:
            self.project_repo.get_by_id(project_id)

        upload_dir = self.settings.resolved_upload_dir
        upload_dir.mkdir(parents=True, exist_ok=True)

        validated_items: list[tuple[str, str, bytes]] = []
        for upload in files:
            orig_name = (upload.filename or "").strip()
            if not orig_name.lower().endswith(".pdf"):
                raise BadRequestError(
                    f"Invalid file '{orig_name or 'unnamed'}': only .pdf files are supported."
                )
            content = await upload.read()
            if not content:
                raise BadRequestError(f"Uploaded file '{orig_name}' is empty.")
            if len(content) > self.settings.max_upload_bytes:
                raise AppError(
                    f"Uploaded file '{orig_name}' exceeds the {self.settings.max_upload_size_mb} MB limit.",
                    code="FILE_TOO_LARGE",
                    status_code=413,
                )
            if not content.lstrip()[:5].startswith(b"%PDF-"):
                raise BadRequestError(
                    f"File '{orig_name}' does not have a valid PDF header."
                )

            safe_stem = _sanitize_stem(orig_name)
            unique_filename = f"{uuid.uuid4().hex}_{safe_stem}.pdf"
            validated_items.append((safe_stem.replace("_", " "), unique_filename, content))

        created_papers: list[PaperResponse] = []
        for display_title, unique_filename, content in validated_items:
            target_path = (upload_dir / unique_filename).resolve()
            if not target_path.is_relative_to(upload_dir.resolve()):
                raise BadRequestError("Unsafe upload path resolved.")
            target_path.write_bytes(content)

            paper = self.paper_repo.create(
                PaperCreate(
                    project_id=project_id,
                    title=display_title,
                    local_pdf_filename=unique_filename,
                )
            )
            created_papers.append(paper)

        return PaperUploadResponse(uploaded=created_papers, count=len(created_papers))

    async def _extract_and_store_chunks(self, paper: PaperResponse) -> tuple[PaperResponse, list[TextChunk]] | PaperProcessResponse:
        """Extract text/sections via Document Processing MCP server and checkpoint chunks in SQLite."""
        if self.mcp_client is None:
            raise AppError(
                "MCP client is not initialized; cannot run Document Processing MCP server.",
                code="MCP_UNAVAILABLE",
                status_code=503,
            )

        read_result = await self.mcp_client.call_tool(
            server_name="document_processing",
            tool_name="read_pdf",
            arguments={"filename": paper.local_pdf_filename},
        )
        if not isinstance(read_result, dict) or not read_result.get("success"):
            err_msg = (
                read_result.get("error")
                if isinstance(read_result, dict)
                else "Document Processing MCP server failed to read PDF."
            )
            raise AppError(
                str(err_msg),
                code="PDF_EXTRACTION_ERROR",
                status_code=422,
            )

        pages = list(read_result.get("pages") or [])
        total_pages = int(read_result.get("total_pages") or len(pages))
        pdf_meta = dict(read_result.get("metadata") or {})

        if total_pages == 0 or not has_extractable_text(pages):
            self.vector_store.delete_paper_vectors(paper.id)
            ocr_msg = (
                "No extractable text found in PDF pages. This PDF appears to be empty "
                "or image-scanned and requires OCR before indexing."
            )
            updated = self.paper_repo.update_processed_paper(
                paper.id,
                title=paper.title,
                authors=paper.authors,
                abstract=paper.abstract,
                sections=[],
                total_pages=total_pages,
                chunk_count=0,
                total_chunks=0,
                embedded_chunks=0,
                status="ocr_required",
                error=ocr_msg,
                error_code="ocr_required",
            )
            return PaperProcessResponse(paper=updated, vector_count=0)

        sections_result = await self.mcp_client.call_tool(
            server_name="document_processing",
            tool_name="extract_sections",
            arguments={"filename": paper.local_pdf_filename},
        )
        sections = (
            list(sections_result.get("sections") or [])
            if isinstance(sections_result, dict) and sections_result.get("success")
            else []
        )

        extracted_title = (
            str(pdf_meta.get("title") or "").strip()
            or _extract_title_from_pages(pages)
            or paper.title
        )
        extracted_authors = paper.authors or _parse_pdf_authors(pdf_meta.get("author"))
        extracted_abstract = paper.abstract or _extract_abstract_from_sections(sections)

        chunks = chunk_pdf_pages(
            paper_id=paper.id,
            paper_title=extracted_title,
            project_id=paper.project_id,
            pages=pages,
            chunk_size=self.settings.chunk_size_chars,
            chunk_overlap=self.settings.chunk_overlap_chars,
        )

        self.vector_store.delete_paper_vectors(paper.id)
        self.paper_repo.save_chunks(paper.id, chunks)
        updated_paper = self.paper_repo.save_extracted_metadata(
            paper.id,
            title=extracted_title,
            authors=extracted_authors,
            abstract=extracted_abstract,
            sections=sections,
            total_pages=total_pages,
            total_chunks=len(chunks),
        )
        return updated_paper, chunks

    async def process_paper(
        self,
        paper_id: int,
        *,
        force_reextract: bool = False,
    ) -> PaperProcessResponse:
        """Extract PDF text via MCP (or reuse preserved chunks), embed incrementally, and index."""
        paper = self.paper_repo.get_by_id(paper_id)
        if not paper.local_pdf_filename:
            raise BadRequestError(
                f"Paper {paper_id} has no uploaded local PDF file to process."
            )

        configured_model = self.settings.gemini_embedding_model
        existing_vectors = self.vector_store.count_paper_vectors(paper_id)
        if (
            not force_reextract
            and existing_vectors > 0
            and paper.embedding_model
            and paper.embedding_model != configured_model
        ):
            raise BadRequestError(
                f"Paper {paper_id} already has {existing_vectors} ChromaDB vector(s) generated with "
                f"'{paper.embedding_model}', which is incompatible with configured model "
                f"'{configured_model}'. Keep the same embedding model or run a full re-extraction."
            )

        self.paper_repo.set_processing_status(
            paper_id,
            status="processing",
            error=None,
            error_code=None,
            retry_after_seconds=None,
        )

        try:
            preserved_chunks = [] if force_reextract else self.paper_repo.get_chunks(paper)
            if preserved_chunks:
                chunks = preserved_chunks
                current_paper = self.paper_repo.get_by_id(paper_id)
            else:
                extracted = await self._extract_and_store_chunks(paper)
                if isinstance(extracted, PaperProcessResponse):
                    return extracted
                current_paper, chunks = extracted

            already_indexed_ids = self.vector_store.get_paper_chunk_ids(paper_id)
            pending_chunks = [c for c in chunks if c.chunk_id not in already_indexed_ids]
            completed_count = len(chunks) - len(pending_chunks)

            # Sync SQLite progress for already-indexed chunks before running remaining batches
            if already_indexed_ids:
                self.paper_repo.mark_chunks_embedded(
                    paper_id,
                    [c.chunk_id for c in chunks if c.chunk_id in already_indexed_ids],
                    embedding_model=configured_model,
                    total_chunks=len(chunks),
                )
            else:
                self.paper_repo.set_processing_status(
                    paper_id,
                    status="processing",
                    total_chunks=len(chunks),
                    embedded_chunks=completed_count,
                    chunk_count=completed_count,
                )

            if pending_chunks:
                async for start, end, batch_vectors in self.embedding_service.iter_embed_batches(
                    [c.text for c in pending_chunks],
                    title=current_paper.title,
                ):
                    batch_chunks = pending_chunks[start:end]
                    self.vector_store.upsert_chunk_batch(
                        chunks=batch_chunks,
                        embeddings=batch_vectors,
                        embedding_model=configured_model,
                    )
                    self.paper_repo.mark_chunks_embedded(
                        paper_id,
                        [c.chunk_id for c in batch_chunks],
                        embedding_model=configured_model,
                        total_chunks=len(chunks),
                    )

            final_vector_count = self.vector_store.count_paper_vectors(paper_id)
            updated = self.paper_repo.set_processing_status(
                paper_id,
                status="completed",
                error=None,
                error_code=None,
                retry_after_seconds=None,
                total_chunks=len(chunks),
                embedded_chunks=len(chunks),
                chunk_count=final_vector_count,
                embedding_model=configured_model,
                processed_at=datetime.now(timezone.utc).isoformat(),
            )
            return PaperProcessResponse(paper=updated, vector_count=final_vector_count)

        except AppError as exc:
            details = exc.details if isinstance(exc.details, dict) else {}
            error_code = str(details.get("error_category") or exc.code.lower())
            retry_after = details.get("retry_after_seconds")
            preserved_vectors = self.vector_store.count_paper_vectors(paper_id)
            preserved_total = len(self.paper_repo.get_chunks(self.paper_repo.get_by_id(paper_id)))
            self.paper_repo.set_processing_status(
                paper_id,
                status="failed",
                error=exc.message,
                error_code=error_code,
                retry_after_seconds=float(retry_after) if retry_after is not None else None,
                total_chunks=preserved_total if preserved_total > 0 else None,
                embedded_chunks=preserved_vectors,
                chunk_count=preserved_vectors,
            )
            exc.details = {
                **details,
                "embedded_chunks": preserved_vectors,
                "total_chunks": preserved_total,
            }
            raise
        except MCPClientError as exc:
            preserved_vectors = self.vector_store.count_paper_vectors(paper_id)
            self.paper_repo.set_processing_status(
                paper_id,
                status="failed",
                error=str(exc),
                error_code="mcp_processing_error",
                embedded_chunks=preserved_vectors,
                chunk_count=preserved_vectors,
            )
            raise AppError(
                f"Document processing MCP error: {exc}",
                code="MCP_PROCESSING_ERROR",
                status_code=502,
            ) from exc
        except Exception as exc:
            preserved_vectors = self.vector_store.count_paper_vectors(paper_id)
            self.paper_repo.set_processing_status(
                paper_id,
                status="failed",
                error=str(exc),
                error_code="embedding_failed",
                embedded_chunks=preserved_vectors,
                chunk_count=preserved_vectors,
            )
            raise

    async def retry_indexing(self, paper_id: int) -> PaperProcessResponse:
        """Resume indexing for a failed/pending paper using preserved chunks and embeddings."""
        return await self.process_paper(paper_id, force_reextract=False)

    def get_paper_status(self, paper_id: int) -> PaperStatusResponse:
        """Return processing status, progress counts, and ChromaDB vector count for a paper."""
        paper = self.paper_repo.get_by_id(paper_id)
        vector_count = self.vector_store.count_paper_vectors(paper_id)
        return PaperStatusResponse(
            paper_id=paper.id,
            title=paper.title,
            local_pdf_filename=paper.local_pdf_filename,
            processing_status=paper.processing_status,
            processing_error=paper.processing_error,
            processing_error_code=paper.processing_error_code,
            retry_after_seconds=paper.retry_after_seconds,
            total_pages=paper.total_pages,
            total_chunks=paper.total_chunks,
            embedded_chunks=max(paper.embedded_chunks, vector_count),
            chunk_count=paper.chunk_count,
            vector_count=vector_count,
            embedding_model=paper.embedding_model,
            processed_at=paper.processed_at,
        )

    def delete_paper(self, paper_id: int) -> None:
        """Delete ChromaDB vectors, uploaded PDF file (if any), and SQLite record."""
        paper = self.paper_repo.get_by_id(paper_id)
        self.vector_store.delete_paper_vectors(paper_id)

        if paper.local_pdf_filename:
            upload_dir = self.settings.resolved_upload_dir.resolve()
            candidate = (upload_dir / paper.local_pdf_filename).resolve()
            if candidate.is_relative_to(upload_dir) and candidate.is_file():
                candidate.unlink()

        self.paper_repo.delete(paper_id)
