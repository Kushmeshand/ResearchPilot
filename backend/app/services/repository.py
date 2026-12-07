"""SQLite repository operations for research projects and papers."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from backend.app.core.database import get_db_connection
from backend.app.core.exceptions import NotFoundError
from backend.app.services.chunking import TextChunk
from backend.app.models.schemas import (
    ChatMessageResponse,
    ConversationDetailResponse,
    ConversationSummaryResponse,
    PaperCreate,
    PaperResponse,
    PaperSectionSchema,
    PaperUpdate,
    ResearchProjectCreate,
    ResearchProjectResponse,
    RetrievedChunkSchema,
    ToolExecutionRecord,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_project(row: sqlite3.Row) -> ResearchProjectResponse:
    return ResearchProjectResponse(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        research_question=row["research_question"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_paper(row: sqlite3.Row) -> PaperResponse:
    authors = json.loads(row["authors_json"]) if row["authors_json"] else []
    raw_sections = json.loads(row["sections_json"]) if row["sections_json"] else []
    sections = [PaperSectionSchema(**sec) for sec in raw_sections]
    return PaperResponse(
        id=row["id"],
        project_id=row["project_id"],
        openalex_id=row["openalex_id"],
        title=row["title"],
        authors=authors,
        publication_year=row["publication_year"],
        venue=row["venue"],
        doi=row["doi"],
        abstract=row["abstract"],
        pdf_url=row["pdf_url"],
        volume=row["volume"],
        issue=row["issue"],
        pages=row["pages"],
        local_pdf_filename=row["local_pdf_filename"],
        processing_status=row["processing_status"] or "pending",
        processing_error=row["processing_error"],
        processing_error_code=row["processing_error_code"],
        retry_after_seconds=row["retry_after_seconds"],
        total_pages=row["total_pages"],
        total_chunks=row["total_chunks"] or 0,
        embedded_chunks=row["embedded_chunks"] or 0,
        chunk_count=row["chunk_count"] or 0,
        embedding_model=row["embedding_model"],
        sections=sections,
        processed_at=row["processed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class ProjectRepository:
    """Data access helpers for research_projects."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def create(self, payload: ResearchProjectCreate) -> ResearchProjectResponse:
        now = _utc_now_iso()
        with get_db_connection(self.db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO research_projects (title, description, research_question, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.title,
                    payload.description,
                    payload.research_question,
                    payload.status,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM research_projects WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            assert row is not None
            return _row_to_project(row)

    def list_all(self) -> list[ResearchProjectResponse]:
        with get_db_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM research_projects ORDER BY id DESC"
            ).fetchall()
            return [_row_to_project(row) for row in rows]

    def get_by_id(self, project_id: int) -> ResearchProjectResponse:
        with get_db_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM research_projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Research project {project_id} not found.")
            return _row_to_project(row)

    def delete(self, project_id: int) -> None:
        with get_db_connection(self.db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM research_projects WHERE id = ?",
                (project_id,),
            )
            conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"Research project {project_id} not found.")


class PaperRepository:
    """Data access helpers for papers."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def create(self, payload: PaperCreate) -> PaperResponse:
        now = _utc_now_iso()
        with get_db_connection(self.db_path) as conn:
            if payload.project_id is not None:
                project = conn.execute(
                    "SELECT id FROM research_projects WHERE id = ?",
                    (payload.project_id,),
                ).fetchone()
                if project is None:
                    raise NotFoundError(f"Research project {payload.project_id} not found.")

            cursor = conn.execute(
                """
                INSERT INTO papers (
                    project_id, openalex_id, title, authors_json, publication_year,
                    venue, doi, abstract, pdf_url, volume, issue, pages,
                    local_pdf_filename, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.project_id,
                    payload.openalex_id,
                    payload.title,
                    json.dumps(payload.authors),
                    payload.publication_year,
                    payload.venue,
                    payload.doi,
                    payload.abstract,
                    payload.pdf_url,
                    payload.volume,
                    payload.issue,
                    payload.pages,
                    payload.local_pdf_filename,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM papers WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            assert row is not None
            return _row_to_paper(row)

    def list_all(self, project_id: int | None = None) -> list[PaperResponse]:
        with get_db_connection(self.db_path) as conn:
            if project_id is not None:
                rows = conn.execute(
                    "SELECT * FROM papers WHERE project_id = ? ORDER BY id DESC",
                    (project_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM papers ORDER BY id DESC"
                ).fetchall()
            return [_row_to_paper(row) for row in rows]

    def get_by_id(self, paper_id: int) -> PaperResponse:
        with get_db_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM papers WHERE id = ?",
                (paper_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Paper {paper_id} not found.")
            return _row_to_paper(row)

    def set_processing_status(
        self,
        paper_id: int,
        *,
        status: str,
        error: str | None = None,
        error_code: str | None = None,
        retry_after_seconds: float | None = None,
        total_pages: int | None = None,
        total_chunks: int | None = None,
        embedded_chunks: int | None = None,
        chunk_count: int | None = None,
        embedding_model: str | None = None,
        processed_at: str | None = None,
    ) -> PaperResponse:
        now = _utc_now_iso()
        with get_db_connection(self.db_path) as conn:
            cursor = conn.execute(
                """
                UPDATE papers
                SET processing_status = ?,
                    processing_error = ?,
                    processing_error_code = ?,
                    retry_after_seconds = ?,
                    total_pages = COALESCE(?, total_pages),
                    total_chunks = COALESCE(?, total_chunks),
                    embedded_chunks = COALESCE(?, embedded_chunks),
                    chunk_count = COALESCE(?, chunk_count),
                    embedding_model = COALESCE(?, embedding_model),
                    processed_at = COALESCE(?, processed_at),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    error,
                    error_code,
                    retry_after_seconds,
                    total_pages,
                    total_chunks,
                    embedded_chunks,
                    chunk_count,
                    embedding_model,
                    processed_at,
                    now,
                    paper_id,
                ),
            )
            conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"Paper {paper_id} not found.")
            row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
            assert row is not None
            return _row_to_paper(row)

    def save_extracted_metadata(
        self,
        paper_id: int,
        *,
        title: str,
        authors: list[str],
        abstract: str | None,
        sections: list[dict[str, object]],
        total_pages: int,
        total_chunks: int,
    ) -> PaperResponse:
        now = _utc_now_iso()
        with get_db_connection(self.db_path) as conn:
            cursor = conn.execute(
                """
                UPDATE papers
                SET title = ?,
                    authors_json = ?,
                    abstract = COALESCE(?, abstract),
                    sections_json = ?,
                    total_pages = ?,
                    total_chunks = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    json.dumps(authors),
                    abstract,
                    json.dumps(sections),
                    total_pages,
                    total_chunks,
                    now,
                    paper_id,
                ),
            )
            conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"Paper {paper_id} not found.")
            row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
            assert row is not None
            return _row_to_paper(row)

    def update_processed_paper(
        self,
        paper_id: int,
        *,
        title: str,
        authors: list[str],
        abstract: str | None,
        sections: list[dict[str, object]],
        total_pages: int,
        chunk_count: int,
        total_chunks: int | None = None,
        embedded_chunks: int | None = None,
        embedding_model: str | None = None,
        status: str = "completed",
        error: str | None = None,
        error_code: str | None = None,
        retry_after_seconds: float | None = None,
    ) -> PaperResponse:
        now = _utc_now_iso()
        resolved_total = chunk_count if total_chunks is None else total_chunks
        resolved_embedded = chunk_count if embedded_chunks is None else embedded_chunks
        with get_db_connection(self.db_path) as conn:
            cursor = conn.execute(
                """
                UPDATE papers
                SET title = ?,
                    authors_json = ?,
                    abstract = COALESCE(?, abstract),
                    sections_json = ?,
                    total_pages = ?,
                    total_chunks = ?,
                    embedded_chunks = ?,
                    chunk_count = ?,
                    embedding_model = COALESCE(?, embedding_model),
                    processing_status = ?,
                    processing_error = ?,
                    processing_error_code = ?,
                    retry_after_seconds = ?,
                    processed_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    json.dumps(authors),
                    abstract,
                    json.dumps(sections),
                    total_pages,
                    resolved_total,
                    resolved_embedded,
                    chunk_count,
                    embedding_model,
                    status,
                    error,
                    error_code,
                    retry_after_seconds,
                    now,
                    now,
                    paper_id,
                ),
            )
            conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"Paper {paper_id} not found.")
            row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
            assert row is not None
            return _row_to_paper(row)

    def save_chunks(self, paper_id: int, chunks: list[TextChunk]) -> None:
        with get_db_connection(self.db_path) as conn:
            conn.execute("DELETE FROM paper_chunks WHERE paper_id = ?", (paper_id,))
            conn.executemany(
                """
                INSERT INTO paper_chunks (
                    paper_id, chunk_id, page_number, chunk_index, text, is_embedded
                )
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                [
                    (paper_id, c.chunk_id, c.page_number, c.chunk_index, c.text)
                    for c in chunks
                ],
            )
            conn.commit()

    def get_chunks(self, paper: PaperResponse) -> list[TextChunk]:
        with get_db_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT chunk_id, page_number, chunk_index, text
                FROM paper_chunks
                WHERE paper_id = ?
                ORDER BY chunk_index ASC
                """,
                (paper.id,),
            ).fetchall()
            return [
                TextChunk(
                    chunk_id=row["chunk_id"],
                    paper_id=paper.id,
                    paper_title=paper.title,
                    project_id=paper.project_id,
                    page_number=int(row["page_number"]),
                    chunk_index=int(row["chunk_index"]),
                    text=row["text"],
                )
                for row in rows
            ]

    def mark_chunks_embedded(
        self,
        paper_id: int,
        chunk_ids: list[str],
        *,
        embedding_model: str,
        total_chunks: int,
    ) -> PaperResponse:
        now = _utc_now_iso()
        with get_db_connection(self.db_path) as conn:
            if chunk_ids:
                placeholders = ",".join("?" for _ in chunk_ids)
                conn.execute(
                    f"""
                    UPDATE paper_chunks
                    SET is_embedded = 1
                    WHERE paper_id = ? AND chunk_id IN ({placeholders})
                    """,
                    (paper_id, *chunk_ids),
                )
            embedded_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM paper_chunks WHERE paper_id = ? AND is_embedded = 1",
                (paper_id,),
            ).fetchone()
            embedded_count = int(embedded_row["cnt"]) if embedded_row else 0
            conn.execute(
                """
                UPDATE papers
                SET total_chunks = ?,
                    embedded_chunks = ?,
                    chunk_count = ?,
                    embedding_model = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (total_chunks, embedded_count, embedded_count, embedding_model, now, paper_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
            assert row is not None
            return _row_to_paper(row)

    def ensure_papers_exist(self, paper_ids: list[int]) -> None:
        if not paper_ids:
            return
        placeholders = ",".join("?" for _ in paper_ids)
        with get_db_connection(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT id FROM papers WHERE id IN ({placeholders})",
                tuple(paper_ids),
            ).fetchall()
            found = {int(r["id"]) for r in rows}
            missing = [pid for pid in paper_ids if pid not in found]
            if missing:
                raise NotFoundError(f"Paper(s) not found: {missing}")

    def update(self, paper_id: int, payload: PaperUpdate) -> PaperResponse:
        existing = self.get_by_id(paper_id)
        data = payload.model_dump(exclude_unset=True)
        now = _utc_now_iso()

        next_project_id = data.get("project_id", existing.project_id)
        next_title = (data["title"].strip() if data.get("title") else existing.title)
        next_authors = (
            [a.strip() for a in data["authors"] if a and a.strip()]
            if "authors" in data and data["authors"] is not None
            else existing.authors
        )
        next_year = data.get("publication_year", existing.publication_year)
        next_venue = (
            data["venue"].strip() or None
            if "venue" in data and isinstance(data["venue"], str)
            else data.get("venue", existing.venue)
        )
        next_doi = (
            data["doi"].strip() or None
            if "doi" in data and isinstance(data["doi"], str)
            else data.get("doi", existing.doi)
        )
        next_abstract = (
            data["abstract"].strip() or None
            if "abstract" in data and isinstance(data["abstract"], str)
            else data.get("abstract", existing.abstract)
        )
        next_pdf_url = (
            data["pdf_url"].strip() or None
            if "pdf_url" in data and isinstance(data["pdf_url"], str)
            else data.get("pdf_url", existing.pdf_url)
        )
        next_volume = (
            data["volume"].strip() or None
            if "volume" in data and isinstance(data["volume"], str)
            else data.get("volume", existing.volume)
        )
        next_issue = (
            data["issue"].strip() or None
            if "issue" in data and isinstance(data["issue"], str)
            else data.get("issue", existing.issue)
        )
        next_pages = (
            data["pages"].strip() or None
            if "pages" in data and isinstance(data["pages"], str)
            else data.get("pages", existing.pages)
        )

        with get_db_connection(self.db_path) as conn:
            if next_project_id is not None:
                project = conn.execute(
                    "SELECT id FROM research_projects WHERE id = ?",
                    (next_project_id,),
                ).fetchone()
                if project is None:
                    raise NotFoundError(f"Research project {next_project_id} not found.")

            conn.execute(
                """
                UPDATE papers
                SET project_id = ?,
                    title = ?,
                    authors_json = ?,
                    publication_year = ?,
                    venue = ?,
                    doi = ?,
                    abstract = ?,
                    pdf_url = ?,
                    volume = ?,
                    issue = ?,
                    pages = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    next_project_id,
                    next_title,
                    json.dumps(next_authors),
                    next_year,
                    next_venue,
                    next_doi,
                    next_abstract,
                    next_pdf_url,
                    next_volume,
                    next_issue,
                    next_pages,
                    now,
                    paper_id,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
            assert row is not None
            return _row_to_paper(row)

    def delete(self, paper_id: int) -> None:
        with get_db_connection(self.db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM papers WHERE id = ?",
                (paper_id,),
            )
            conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"Paper {paper_id} not found.")


def _row_to_conversation_summary(row: sqlite3.Row) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=row["id"],
        project_id=row["project_id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_chat_message(row: sqlite3.Row) -> ChatMessageResponse:
    raw_tools = json.loads(row["tool_calls_json"]) if row["tool_calls_json"] else []
    tool_executions = [ToolExecutionRecord(**item) for item in raw_tools]
    raw_sources = json.loads(row["rag_sources_json"]) if row["rag_sources_json"] else []
    rag_sources = [RetrievedChunkSchema(**item) for item in raw_sources]
    return ChatMessageResponse(
        id=row["id"],
        conversation_id=row["conversation_id"],
        role=row["role"],
        content=row["content"],
        tool_executions=tool_executions,
        rag_sources=rag_sources,
        model=row["model"],
        created_at=row["created_at"],
    )


class ChatRepository:
    """Data access helpers for chat_conversations and chat_messages."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def create_conversation(
        self,
        *,
        project_id: int | None = None,
        title: str | None = None,
    ) -> ConversationSummaryResponse:
        now = _utc_now_iso()
        with get_db_connection(self.db_path) as conn:
            if project_id is not None:
                project = conn.execute(
                    "SELECT id FROM research_projects WHERE id = ?",
                    (project_id,),
                ).fetchone()
                if project is None:
                    raise NotFoundError(f"Research project {project_id} not found.")

            cursor = conn.execute(
                """
                INSERT INTO chat_conversations (project_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, title, now, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM chat_conversations WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            assert row is not None
            return _row_to_conversation_summary(row)

    def list_conversations(
        self,
        project_id: int | None = None,
    ) -> list[ConversationSummaryResponse]:
        with get_db_connection(self.db_path) as conn:
            if project_id is not None:
                rows = conn.execute(
                    "SELECT * FROM chat_conversations WHERE project_id = ? ORDER BY id DESC",
                    (project_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM chat_conversations ORDER BY id DESC"
                ).fetchall()
            return [_row_to_conversation_summary(row) for row in rows]

    def get_conversation(self, conversation_id: int) -> ConversationDetailResponse:
        with get_db_connection(self.db_path) as conn:
            conv_row = conn.execute(
                "SELECT * FROM chat_conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if conv_row is None:
                raise NotFoundError(f"Conversation {conversation_id} not found.")
            msg_rows = conn.execute(
                "SELECT * FROM chat_messages WHERE conversation_id = ? ORDER BY id ASC",
                (conversation_id,),
            ).fetchall()
            return ConversationDetailResponse(
                id=conv_row["id"],
                project_id=conv_row["project_id"],
                title=conv_row["title"],
                created_at=conv_row["created_at"],
                updated_at=conv_row["updated_at"],
                messages=[_row_to_chat_message(row) for row in msg_rows],
            )

    def add_message(
        self,
        *,
        conversation_id: int,
        role: str,
        content: str,
        tool_executions: list[ToolExecutionRecord] | None = None,
        rag_sources: list[RetrievedChunkSchema] | None = None,
        model: str | None = None,
    ) -> ChatMessageResponse:
        now = _utc_now_iso()
        serialized_tools = json.dumps(
            [record.model_dump() for record in (tool_executions or [])]
        )
        serialized_sources = json.dumps(
            [src.model_dump() for src in (rag_sources or [])]
        )
        with get_db_connection(self.db_path) as conn:
            conv = conn.execute(
                "SELECT id FROM chat_conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if conv is None:
                raise NotFoundError(f"Conversation {conversation_id} not found.")

            cursor = conn.execute(
                """
                INSERT INTO chat_messages (
                    conversation_id, role, content, tool_calls_json, rag_sources_json, model, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (conversation_id, role, content, serialized_tools, serialized_sources, model, now),
            )
            conn.execute(
                "UPDATE chat_conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM chat_messages WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            assert row is not None
            return _row_to_chat_message(row)
