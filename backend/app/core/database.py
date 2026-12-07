"""SQLite database connection management and schema initialization."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator

from backend.app.core.exceptions import DatabaseError

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT,
    research_question TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES research_projects(id) ON DELETE SET NULL,
    openalex_id TEXT,
    title TEXT NOT NULL,
    authors_json TEXT NOT NULL DEFAULT '[]',
    publication_year INTEGER,
    venue TEXT,
    doi TEXT,
    abstract TEXT,
    pdf_url TEXT,
    volume TEXT,
    issue TEXT,
    pages TEXT,
    local_pdf_filename TEXT,
    processing_status TEXT NOT NULL DEFAULT 'pending',
    processing_error TEXT,
    processing_error_code TEXT,
    retry_after_seconds REAL,
    total_pages INTEGER,
    total_chunks INTEGER NOT NULL DEFAULT 0,
    embedded_chunks INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    embedding_model TEXT,
    sections_json TEXT NOT NULL DEFAULT '[]',
    processed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    chunk_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    is_embedded INTEGER NOT NULL DEFAULT 0,
    UNIQUE(paper_id, chunk_id)
);

CREATE TABLE IF NOT EXISTS chat_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES research_projects(id) ON DELETE SET NULL,
    title TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES chat_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tool_calls_json TEXT NOT NULL DEFAULT '[]',
    rag_sources_json TEXT NOT NULL DEFAULT '[]',
    model TEXT,
    created_at TEXT NOT NULL
);
"""

_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "papers": [
        ("processing_status", "TEXT NOT NULL DEFAULT 'pending'"),
        ("processing_error", "TEXT"),
        ("processing_error_code", "TEXT"),
        ("retry_after_seconds", "REAL"),
        ("total_pages", "INTEGER"),
        ("total_chunks", "INTEGER NOT NULL DEFAULT 0"),
        ("embedded_chunks", "INTEGER NOT NULL DEFAULT 0"),
        ("chunk_count", "INTEGER NOT NULL DEFAULT 0"),
        ("embedding_model", "TEXT"),
        ("sections_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("processed_at", "TEXT"),
        ("volume", "TEXT"),
        ("issue", "TEXT"),
        ("pages", "TEXT"),
    ],
    "chat_messages": [
        ("rag_sources_json", "TEXT NOT NULL DEFAULT '[]'"),
    ],
}


def _apply_column_migrations(conn: sqlite3.Connection) -> None:
    """Safely add newly introduced columns when opening an existing SQLite DB."""
    for table, columns in _MIGRATIONS.items():
        existing = {
            row[1]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for col_name, col_def in columns:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def init_db(db_path: Path) -> None:
    """Create database directory if needed and ensure core tables exist."""
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.executescript(SCHEMA_SQL)
            _apply_column_migrations(conn)
            conn.commit()
    except sqlite3.Error as exc:
        raise DatabaseError(f"Failed to initialize SQLite database: {exc}") from exc


@contextmanager
def get_db_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a configured SQLite connection and close it cleanly."""
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
    except sqlite3.Error as exc:
        raise DatabaseError(f"SQLite database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


def check_db_health(db_path: Path) -> bool:
    """Verify SQLite connectivity with a lightweight query."""
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute("SELECT 1").fetchone()
            return row is not None and row[0] == 1
    except DatabaseError:
        return False
