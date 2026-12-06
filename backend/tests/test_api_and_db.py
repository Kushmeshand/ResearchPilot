"""Tests for SQLite initialization, FastAPI health endpoint, and CRUD endpoints."""

from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.database import check_db_health, init_db
from backend.app.main import create_app


def _build_test_settings(tmp_path: Path, *, mcp_auto_connect: bool = False) -> Settings:
    db_path = tmp_path / "db" / "test_researchpilot.db"
    upload_dir = tmp_path / "uploads"
    return Settings(
        database_url=f"sqlite:///{db_path}",
        upload_dir=str(upload_dir),
        mcp_auto_connect=mcp_auto_connect,
    )


def test_sqlite_initialization_creates_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "researchpilot.db"
    init_db(db_path)

    assert db_path.exists()
    assert check_db_health(db_path) is True

    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {"research_projects", "papers"}.issubset(tables)


def test_health_endpoint_and_swagger_docs(tmp_path: Path) -> None:
    settings = _build_test_settings(tmp_path, mcp_auto_connect=False)
    app = create_app(settings=settings)

    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["database"] == "connected"
        assert data["app_name"] == settings.app_name
        assert set(data["mcp_host"].keys()) == {
            "research_search",
            "document_processing",
            "citation",
        }

        docs_response = client.get("/docs")
        assert docs_response.status_code == 200

        openapi_response = client.get("/openapi.json")
        assert openapi_response.status_code == 200
        assert "/api/health" in openapi_response.json()["paths"]


def test_projects_and_papers_crud_and_validation(tmp_path: Path) -> None:
    settings = _build_test_settings(tmp_path, mcp_auto_connect=False)
    app = create_app(settings=settings)

    with TestClient(app) as client:
        # Validation error returns structured 422 payload
        bad_proj = client.post("/api/projects", json={"title": "   "})
        assert bad_proj.status_code == 422
        assert bad_proj.json()["error"]["code"] == "VALIDATION_ERROR"

        # Create project
        proj_resp = client.post(
            "/api/projects",
            json={
                "title": "MCP Architecture Survey",
                "description": "Evaluate tool protocols for research assistants.",
                "research_question": "How do MCP servers decouple retrieval and citation?",
            },
        )
        assert proj_resp.status_code == 201
        project = proj_resp.json()
        project_id = project["id"]
        assert project["title"] == "MCP Architecture Survey"
        assert project["status"] == "active"

        # Create linked paper
        paper_resp = client.post(
            "/api/papers",
            json={
                "project_id": project_id,
                "openalex_id": "W2741809807",
                "title": "Attention Is All You Need",
                "authors": ["Ashish Vaswani", "Noam Shazeer"],
                "publication_year": 2017,
                "venue": "NeurIPS",
                "doi": "10.5555/3295222.3295349",
            },
        )
        assert paper_resp.status_code == 201
        paper = paper_resp.json()
        assert paper["project_id"] == project_id
        assert paper["authors"] == ["Ashish Vaswani", "Noam Shazeer"]

        # List papers filtered by project_id
        list_resp = client.get(f"/api/papers?project_id={project_id}")
        assert list_resp.status_code == 200
        assert len(list_resp.json()) == 1

        # Missing resource returns structured 404
        missing_resp = client.get("/api/papers/99999")
        assert missing_resp.status_code == 404
        assert missing_resp.json()["error"]["code"] == "NOT_FOUND"
