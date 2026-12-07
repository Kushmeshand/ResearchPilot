"""Tests for Citation Manager automatic metadata population, verification, lookup, and MCP citations."""

import json
from pathlib import Path
import sqlite3
import sys

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.app.core.config import Settings
from backend.app.core.database import init_db
from backend.app.main import create_app
from mcp_servers.citation.src.citation_service import (
    generate_apa_citation,
    generate_ieee_citation,
    generate_mla_citation,
    validate_paper_metadata,
)
from mcp_servers.research_search.src.openalex_client import normalize_work


def _build_app(tmp_path: Path, *, mcp_auto_connect: bool = False):
    db_path = tmp_path / "citations_test.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        upload_dir=str(tmp_path / "uploads"),
        vector_store_dir=str(tmp_path / "vectors"),
        mcp_python_executable=sys.executable,
        mcp_auto_connect=mcp_auto_connect,
    )
    return create_app(settings=settings), db_path


def test_sqlite_migration_adds_bibliographic_columns(tmp_path: Path) -> None:
    legacy_db = tmp_path / "legacy.db"
    with sqlite3.connect(legacy_db) as conn:
        conn.executescript(
            """
            CREATE TABLE research_projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                research_question TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE papers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER,
                openalex_id TEXT,
                title TEXT NOT NULL,
                authors_json TEXT NOT NULL DEFAULT '[]',
                publication_year INTEGER,
                venue TEXT,
                doi TEXT,
                abstract TEXT,
                pdf_url TEXT,
                local_pdf_filename TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )

    init_db(legacy_db)
    with sqlite3.connect(legacy_db) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(papers)").fetchall()}
    assert {"volume", "issue", "pages"}.issubset(cols)


def test_openalex_normalize_work_extracts_biblio_without_inventing() -> None:
    full_work = {
        "id": "https://openalex.org/W12345",
        "display_name": "Precision Livestock Biosensors",
        "publication_year": 2023,
        "doi": "https://doi.org/10.1016/j.compag.2023.107890",
        "authorships": [{"author": {"display_name": "Ananya Sharma"}}],
        "primary_location": {
            "landing_page_url": "https://example.org/paper",
            "source": {"display_name": "Computers and Electronics in Agriculture"},
        },
        "biblio": {"volume": "208", "issue": "4", "first_page": "101", "last_page": "118"},
        "open_access": {"is_oa": False},
    }
    normalized = normalize_work(full_work)
    assert normalized["volume"] == "208"
    assert normalized["issue"] == "4"
    assert normalized["pages"] == "101-118"

    partial_work = {
        "id": "https://openalex.org/W999",
        "display_name": "Minimal Record",
        "biblio": {"first_page": "42"},
    }
    normalized_partial = normalize_work(partial_work)
    assert normalized_partial["volume"] is None
    assert normalized_partial["issue"] is None
    assert normalized_partial["pages"] == "42"
    assert normalized_partial["doi"] is None


def test_validate_metadata_reports_completeness_for_all_nine_fields() -> None:
    partial = validate_paper_metadata(
        title="Wearable Dairy Biosensors",
        authors=["Rohan Patel"],
    )
    assert partial["is_valid"] is True
    assert partial["is_complete_for_citation"] is False
    assert partial["completeness"]["populated_count"] == 2
    assert partial["completeness"]["total_fields"] == 9
    assert "publication_year" in partial["missing_recommended_fields"]
    assert "pages" in partial["missing_optional_fields"]

    full = validate_paper_metadata(
        title="Wearable Dairy Biosensors",
        authors=["Rohan Patel"],
        publication_year=2024,
        venue="Sensors Journal",
        doi="10.1109/JSEN.2024.1111",
        url="https://ieeexplore.ieee.org/document/1111",
        volume="24",
        issue="7",
        pages="1010-1022",
    )
    assert full["is_complete_for_citation"] is True
    assert full["completeness"]["populated_count"] == 9
    assert full["completeness"]["status"] == "complete"
    assert full["normalized_metadata"]["pages"] == "1010-1022"


def test_auto_population_missing_metadata_and_mcp_citations(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path, mcp_auto_connect=True)

    with TestClient(app) as client:
        # 1. Saved paper with complete 9-field metadata
        create_full = client.post(
            "/api/papers",
            json={
                "title": "Biosensors for Precision Livestock Farming",
                "authors": ["Ananya Sharma", "Rohan Patel"],
                "publication_year": 2024,
                "venue": "Computers and Electronics in Agriculture",
                "doi": "10.1016/j.compag.2024.108500",
                "pdf_url": "https://example.org/livestock.pdf",
                "volume": "219",
                "issue": "2",
                "pages": "15-32",
            },
        )
        assert create_full.status_code == 201, create_full.text
        full_id = create_full.json()["id"]

        cit_full = client.post(
            "/api/citations/generate",
            json={"paper_id": full_id, "styles": ["ieee", "apa", "mla"]},
        )
        assert cit_full.status_code == 200, cit_full.text
        full_body = cit_full.json()
        assert full_body["validation"]["completeness"]["populated_count"] == 9
        assert full_body["validation"]["is_complete_for_citation"] is True

        ieee = full_body["citations"]["ieee"]
        apa = full_body["citations"]["apa"]
        mla = full_body["citations"]["mla"]
        assert ieee["is_complete"] is True
        assert "vol. 219" in ieee["citation"]
        assert "no. 2" in ieee["citation"]
        assert "pp. 15-32" in ieee["citation"]
        assert "10.1016/j.compag.2024.108500" in ieee["citation"]
        assert "219(2), 15-32." in apa["citation"]
        assert "vol. 219, no. 2, 2024, pp. 15-32" in mla["citation"]

        # 2. Saved paper with ONLY title and authors -> partial metadata, nothing invented
        create_partial = client.post(
            "/api/papers",
            json={
                "title": "Unpublished Draft Manuscript",
                "authors": ["Jane Doe"],
            },
        )
        assert create_partial.status_code == 201
        partial_id = create_partial.json()["id"]

        cit_partial = client.post(
            "/api/citations/generate",
            json={"paper_id": partial_id, "styles": ["ieee", "apa", "mla"]},
        )
        assert cit_partial.status_code == 200
        partial_body = cit_partial.json()
        assert partial_body["validation"]["is_complete_for_citation"] is False
        assert partial_body["citations"]["ieee"]["is_complete"] is False
        assert "doi:" not in partial_body["citations"]["ieee"]["citation"].lower()
        assert "pp." not in partial_body["citations"]["ieee"]["citation"]


def test_crossref_and_openalex_verified_lookup_and_persistence(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path, mcp_auto_connect=False)

    def crossref_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "message": {
                    "items": [
                        {
                            "title": ["Attention Is All You Need"],
                            "author": [
                                {"given": "Ashish", "family": "Vaswani"},
                                {"given": "Noam", "family": "Shazeer"},
                            ],
                            "published-print": {"date-parts": [[2017, 6, 12]]},
                            "container-title": ["Advances in Neural Information Processing Systems"],
                            "DOI": "10.48550/arXiv.1706.03762",
                            "URL": "https://arxiv.org/abs/1706.03762",
                            "volume": "30",
                            "page": "5998-6008",
                        }
                    ]
                },
            },
        )

    app.state.crossref_transport = httpx.MockTransport(crossref_handler)
    app.state.openalex_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"meta": {"count": 0}, "results": []})
    )

    with TestClient(app) as client:
        created = client.post(
            "/api/papers",
            json={
                "title": "Attention Is All You Need",
                "authors": ["Ashish Vaswani"],
            },
        )
        assert created.status_code == 201
        paper_id = created.json()["id"]

        lookup = client.post(
            "/api/citations/lookup-metadata",
            json={"paper_id": paper_id, "source": "crossref", "apply_to_paper": True},
        )
        assert lookup.status_code == 200, lookup.text
        data = lookup.json()
        assert data["found"] is True
        assert data["verified"] is True
        assert data["status"] == "matched"
        assert data["source_used"] == "crossref"
        assert data["author_match"] is True
        assert data["metadata"]["publication_year"] == 2017
        assert data["metadata"]["venue"] == "Advances in Neural Information Processing Systems"
        assert data["metadata"]["doi"] == "10.48550/arXiv.1706.03762"
        assert data["metadata"]["volume"] == "30"
        assert data["metadata"]["pages"] == "5998-6008"
        # Crossref item had no issue: verify issue was NOT invented
        assert data["metadata"]["issue"] is None
        assert "publication_year" in data["filled_fields"]
        assert "issue" not in data["filled_fields"]

        # Verify persisted back to SQLite paper record
        saved = client.get(f"/api/papers/{paper_id}").json()
        assert saved["publication_year"] == 2017
        assert saved["venue"] == "Advances in Neural Information Processing Systems"
        assert saved["doi"] == "10.48550/arXiv.1706.03762"
        assert saved["volume"] == "30"
        assert saved["issue"] is None
        assert saved["pages"] == "5998-6008"


def test_lookup_rejects_mismatched_title_or_authors_and_handles_failures(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path, mcp_auto_connect=False)

    # 1. Crossref returns HTTP 500, OpenAlex returns a wrong-author candidate -> rejects verification
    app.state.crossref_transport = httpx.MockTransport(
        lambda _req: httpx.Response(500, json={"message": "Internal error"})
    )
    app.state.openalex_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "meta": {"count": 1},
                "results": [
                    {
                        "id": "https://openalex.org/W777",
                        "display_name": "Quantum Gravity in Flatland",
                        "publication_year": 2021,
                        "doi": "https://doi.org/10.1000/wrong",
                        "authorships": [{"author": {"display_name": "Someone Else"}}],
                    }
                ],
            },
        )
    )

    with TestClient(app) as client:
        paper = client.post(
            "/api/papers",
            json={
                "title": "Biosensors for Dairy Cattle Health",
                "authors": ["Ananya Sharma"],
            },
        ).json()

        rejected = client.post(
            "/api/citations/lookup-metadata",
            json={"paper_id": paper["id"], "source": "auto", "apply_to_paper": True},
        )
        assert rejected.status_code == 200
        rej_data = rejected.json()
        assert rej_data["verified"] is False
        assert rej_data["status"] == "verification_failed"
        assert rej_data["metadata"] is None
        assert rej_data["updated_paper"] is None

        # Same title, WRONG author should also be rejected
        app.state.openalex_transport = httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={
                    "meta": {"count": 1},
                    "results": [
                        {
                            "id": "https://openalex.org/W888",
                            "display_name": "Biosensors for Dairy Cattle Health",
                            "publication_year": 2022,
                            "doi": "https://doi.org/10.1000/author-mismatch",
                            "authorships": [{"author": {"display_name": "Completely Different"}}],
                        }
                    ],
                },
            )
        )
        wrong_author = client.post(
            "/api/citations/lookup-metadata",
            json={"paper_id": paper["id"], "source": "openalex", "apply_to_paper": True},
        )
        assert wrong_author.status_code == 200
        assert wrong_author.json()["verified"] is False
        assert wrong_author.json()["author_match"] is False
        assert wrong_author.json()["status"] == "verification_failed"

        # 2. Both upstream providers fail with HTTP 503 / timeout -> structured lookup_error, no crash
        def timeout_handler(_req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Timed out")

        app.state.crossref_transport = httpx.MockTransport(timeout_handler)
        app.state.openalex_transport = httpx.MockTransport(
            lambda _req: httpx.Response(503, json={"error": "Service unavailable"})
        )
        failed = client.post(
            "/api/citations/lookup-metadata",
            json={"paper_id": paper["id"], "source": "auto"},
        )
        assert failed.status_code == 200
        fail_data = failed.json()
        assert fail_data["found"] is False
        assert fail_data["verified"] is False
        assert fail_data["status"] == "lookup_error"
        assert len(fail_data["errors"]) >= 2

        # Confirm paper record remained clean and unpolluted
        persisted = client.get(f"/api/papers/{paper['id']}").json()
        assert persisted["doi"] is None
        assert persisted["publication_year"] is None
