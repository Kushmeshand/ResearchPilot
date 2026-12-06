"""PyMuPDF document processing helpers restricted to a designated upload directory."""

from pathlib import Path
import re
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_UPLOAD_DIR = PROJECT_ROOT / "storage" / "uploads"

_HEADING_PATTERN = re.compile(
    r"^(?:"
    r"(?:\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{1,90})"
    r"|(?:abstract|introduction|background|related\s+work|methodology|methods|"
    r"materials\s+and\s+methods|experimental\s+setup|experiments|evaluation|"
    r"results|discussion|conclusion|conclusions|future\s+work|acknowledgments|"
    r"acknowledgements|references)\b[:.]?"
    r")$",
    re.IGNORECASE,
)


class PDFProcessingError(Exception):
    """Raised when a PDF path is invalid, outside upload_dir, or unreadable."""


def resolve_safe_pdf_path(filename: str, upload_dir: Path) -> Path:
    """Resolve filename strictly inside upload_dir and verify it is an existing PDF."""
    cleaned = filename.strip()
    if not cleaned or "\x00" in cleaned:
        raise PDFProcessingError("Filename must be a non-empty valid PDF name.")

    candidate_input = Path(cleaned)
    if candidate_input.is_absolute():
        raise PDFProcessingError("Absolute paths are not allowed; provide a relative filename inside the upload directory.")

    base_dir = upload_dir.resolve()
    target_path = (base_dir / candidate_input).resolve()

    if not target_path.is_relative_to(base_dir) or target_path == base_dir:
        raise PDFProcessingError("Access denied: file path escapes the designated upload directory.")
    if target_path.suffix.lower() != ".pdf":
        raise PDFProcessingError("Only .pdf files are supported.")
    if not target_path.exists() or not target_path.is_file():
        raise PDFProcessingError(f"PDF file '{cleaned}' was not found in the upload directory.")

    return target_path


def _extract_pdf_pages(
    pdf_path: Path,
    max_pages: int | None = None,
) -> tuple[int, dict[str, Any], list[dict[str, Any]]]:
    try:
        import pymupdf

        with pymupdf.open(pdf_path) as doc:
            total_pages = len(doc)
            limit = total_pages if max_pages is None else max(0, min(max_pages, total_pages))
            pages = [
                {
                    "page_number": index + 1,
                    "text": doc[index].get_text("text").strip(),
                }
                for index in range(limit)
            ]
            raw_meta = doc.metadata or {}
            metadata = {
                key: value
                for key, value in raw_meta.items()
                if value is not None and str(value).strip() != ""
            }
            return total_pages, metadata, pages
    except Exception as exc:
        raise PDFProcessingError(f"Failed to read PDF '{pdf_path.name}': {exc}") from exc


def read_pdf_file(
    filename: str,
    upload_dir: Path,
    max_pages: int | None = None,
) -> dict[str, Any]:
    """Read a PDF inside upload_dir and return page-numbered extracted text."""
    try:
        pdf_path = resolve_safe_pdf_path(filename, upload_dir)
        if max_pages is not None and max_pages < 1:
            return {
                "success": False,
                "filename": filename,
                "error": "max_pages must be at least 1 when provided.",
                "pages": [],
            }
        total_pages, metadata, pages = _extract_pdf_pages(pdf_path, max_pages=max_pages)
        return {
            "success": True,
            "filename": pdf_path.name,
            "total_pages": total_pages,
            "pages_extracted": len(pages),
            "metadata": metadata,
            "pages": pages,
        }
    except PDFProcessingError as exc:
        return {
            "success": False,
            "filename": filename,
            "error": str(exc),
            "pages": [],
        }


def extract_pdf_sections(filename: str, upload_dir: Path) -> dict[str, Any]:
    """Extract logical sections from a PDF while preserving start and end page numbers."""
    try:
        pdf_path = resolve_safe_pdf_path(filename, upload_dir)
        total_pages, _, pages = _extract_pdf_pages(pdf_path)
    except PDFProcessingError as exc:
        return {
            "success": False,
            "filename": filename,
            "error": str(exc),
            "sections": [],
        }

    sections: list[dict[str, Any]] = []
    current_heading: str | None = None
    current_start_page: int | None = None
    current_end_page: int | None = None
    current_lines: list[str] = []

    def flush_section() -> None:
        if current_heading is None or current_start_page is None or current_end_page is None:
            return
        sections.append(
            {
                "heading": current_heading,
                "start_page": current_start_page,
                "end_page": current_end_page,
                "content": "\n".join(current_lines).strip(),
            }
        )

    for page in pages:
        page_num = page["page_number"]
        for raw_line in page["text"].splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if _HEADING_PATTERN.match(line) and len(line) <= 100:
                flush_section()
                current_heading = line.rstrip(":")
                current_start_page = page_num
                current_end_page = page_num
                current_lines = []
            else:
                if current_heading is None:
                    current_heading = "Document Body"
                    current_start_page = page_num
                current_end_page = page_num
                current_lines.append(line)

    flush_section()

    return {
        "success": True,
        "filename": pdf_path.name,
        "total_pages": total_pages,
        "section_count": len(sections),
        "sections": sections,
    }


def search_pdf_document(
    filename: str,
    query: str,
    upload_dir: Path,
    case_sensitive: bool = False,
    max_matches: int = 20,
) -> dict[str, Any]:
    """Search a PDF inside upload_dir and return page-numbered text snippets."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return {
            "success": False,
            "filename": filename,
            "query": query,
            "error": "Query must be a non-empty string.",
            "matches": [],
        }

    try:
        pdf_path = resolve_safe_pdf_path(filename, upload_dir)
        total_pages, _, pages = _extract_pdf_pages(pdf_path)
    except PDFProcessingError as exc:
        return {
            "success": False,
            "filename": filename,
            "query": cleaned_query,
            "error": str(exc),
            "matches": [],
        }

    limit = max(1, min(max_matches, 100))
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(re.escape(cleaned_query), flags)
    matches: list[dict[str, Any]] = []

    for page in pages:
        text = page["text"]
        if not text:
            continue
        for match in pattern.finditer(text):
            start = max(0, match.start() - 60)
            end = min(len(text), match.end() + 60)
            snippet = " ".join(text[start:end].split())
            matches.append(
                {
                    "page_number": page["page_number"],
                    "match_text": match.group(0),
                    "snippet": snippet,
                }
            )
            if len(matches) >= limit:
                break
        if len(matches) >= limit:
            break

    return {
        "success": True,
        "filename": pdf_path.name,
        "query": cleaned_query,
        "total_pages": total_pages,
        "match_count": len(matches),
        "matches": matches,
    }
