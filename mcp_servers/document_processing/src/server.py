"""Document Processing MCP Server powered by PyMuPDF and the official Python MCP SDK."""

import os
from pathlib import Path
from typing import Any

from mcp.server import MCPServer

from mcp_servers.document_processing.src.pdf_processor import (
    DEFAULT_UPLOAD_DIR,
    extract_pdf_sections,
    read_pdf_file,
    search_pdf_document,
)

mcp = MCPServer(
    name="document-processing",
    instructions=(
        "Read PDFs, extract sections, and search text inside the project's designated "
        "upload directory while preserving page numbers."
    ),
)


def _get_upload_dir() -> Path:
    configured = os.getenv("RESEARCHPILOT_UPLOAD_DIR") or os.getenv("UPLOAD_DIR")
    if configured and configured.strip():
        return Path(configured.strip())
    return DEFAULT_UPLOAD_DIR


@mcp.tool()
def read_pdf(filename: str, max_pages: int | None = None) -> dict[str, Any]:
    """Read a PDF file from the upload directory and return page-numbered text.

    Args:
        filename: Relative PDF filename within the designated upload directory.
        max_pages: Optional maximum number of pages to extract starting from page 1.
    """
    return read_pdf_file(filename=filename, upload_dir=_get_upload_dir(), max_pages=max_pages)


@mcp.tool()
def extract_sections(filename: str) -> dict[str, Any]:
    """Extract logical document sections with page ranges from a PDF in the upload directory.

    Args:
        filename: Relative PDF filename within the designated upload directory.
    """
    return extract_pdf_sections(filename=filename, upload_dir=_get_upload_dir())


@mcp.tool()
def search_document(
    filename: str,
    query: str,
    case_sensitive: bool = False,
    max_matches: int = 20,
) -> dict[str, Any]:
    """Search for a query string within a PDF in the upload directory.

    Args:
        filename: Relative PDF filename within the designated upload directory.
        query: Text to search for.
        case_sensitive: Whether matching should respect letter case.
        max_matches: Maximum number of matching snippets to return (1 to 100).
    """
    return search_pdf_document(
        filename=filename,
        query=query,
        upload_dir=_get_upload_dir(),
        case_sensitive=case_sensitive,
        max_matches=max_matches,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
