"""Configuration models for MCP server connections managed by ResearchPilot."""

from dataclasses import dataclass, field
import os
from pathlib import Path
import sys

from backend.app.core.config import PROJECT_ROOT, Settings


@dataclass(frozen=True)
class MCPServerSpec:
    """Launch and stdio transport specification for an independent MCP server."""

    name: str
    command: str
    args: list[str]
    cwd: Path = PROJECT_ROOT
    env: dict[str, str] = field(default_factory=dict)


def build_default_server_specs(settings: Settings) -> list[MCPServerSpec]:
    """Build stdio launch specs for all three ResearchPilot MCP servers."""
    python_exe = settings.mcp_python_executable or sys.executable

    existing_pythonpath = os.environ.get("PYTHONPATH", "").strip()
    pythonpath_value = (
        f"{PROJECT_ROOT}{os.pathsep}{existing_pythonpath}"
        if existing_pythonpath
        else str(PROJECT_ROOT)
    )

    shared_env = {
        "PYTHONPATH": pythonpath_value,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "RESEARCHPILOT_UPLOAD_DIR": str(settings.resolved_upload_dir),
        "OPENALEX_BASE_URL": settings.openalex_base_url,
        "REQUEST_TIMEOUT_SECONDS": str(settings.request_timeout_seconds),
    }
    if settings.openalex_email:
        shared_env["OPENALEX_EMAIL"] = settings.openalex_email
    # Preserve essential OS env vars across Windows and Linux
    for key in (
        "PATH",
        "VIRTUAL_ENV",
        "SYSTEMROOT",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    ):
        if key in os.environ and key not in shared_env:
            shared_env[key] = os.environ[key]

    return [
        MCPServerSpec(
            name="research_search",
            command=python_exe,
            args=["-m", settings.mcp_research_search_module],
            cwd=PROJECT_ROOT,
            env=dict(shared_env),
        ),
        MCPServerSpec(
            name="document_processing",
            command=python_exe,
            args=["-m", settings.mcp_document_processing_module],
            cwd=PROJECT_ROOT,
            env=dict(shared_env),
        ),
        MCPServerSpec(
            name="citation",
            command=python_exe,
            args=["-m", settings.mcp_citation_module],
            cwd=PROJECT_ROOT,
            env=dict(shared_env),
        ),
    ]
