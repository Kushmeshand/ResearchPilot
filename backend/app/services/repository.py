"""SQLite repository operations for research projects and papers."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from backend.app.core.database import get_db_connection
from backend.app.core.exceptions import NotFoundError
from backend.app.models.schemas import (
    PaperCreate,
    PaperResponse,
    ResearchProjectCreate,
    ResearchProjectResponse,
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
        local_pdf_filename=row["local_pdf_filename"],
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
                    venue, doi, abstract, pdf_url, local_pdf_filename, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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

    def delete(self, paper_id: int) -> None:
        with get_db_connection(self.db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM papers WHERE id = ?",
                (paper_id,),
            )
            conn.commit()
            if cursor.rowcount == 0:
                raise NotFoundError(f"Paper {paper_id} not found.")
