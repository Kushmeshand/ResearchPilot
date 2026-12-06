"""Page-aware intelligent text chunking for extracted PDF documents."""

from dataclasses import dataclass
import re
from typing import Any


@dataclass(frozen=True)
class TextChunk:
    """A single document chunk retaining paper and page-level provenance."""

    chunk_id: str
    paper_id: int
    paper_title: str
    project_id: int | None
    page_number: int
    chunk_index: int
    text: str


def _normalize_page_text(raw_text: str) -> str:
    """Collapse noisy whitespace while preserving paragraph breaks."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw_text.splitlines()]
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
        else:
            current.append(line)
    if current:
        paragraphs.append(" ".join(current))
    return "\n\n".join(paragraphs).strip()


def _find_split_point(text: str, start: int, max_end: int) -> int:
    """Choose a clean boundary near max_end (paragraph, sentence, or word boundary)."""
    if max_end >= len(text):
        return len(text)

    window = text[start:max_end]
    min_acceptable = max(len(window) // 2, 1)

    for sep in ("\n\n", ". ", "? ", "! ", "\n", " "):
        idx = window.rfind(sep)
        if idx >= min_acceptable:
            return start + idx + len(sep)
    return max_end


def _split_single_page(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Split a single page's normalized text into overlapping chunks."""
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    pieces: list[str] = []
    start = 0
    total_len = len(text)

    while start < total_len:
        max_end = min(start + chunk_size, total_len)
        end = _find_split_point(text, start, max_end)
        segment = text[start:end].strip()
        if segment:
            pieces.append(segment)
        if end >= total_len:
            break
        # Ensure forward progress even when overlap is large relative to split size
        next_start = max(end - chunk_overlap, start + 1)
        # Snap overlap start forward to a whitespace boundary if inside a word
        if next_start > start and next_start < total_len and not text[next_start - 1].isspace():
            space_idx = text.find(" ", next_start, end)
            if space_idx != -1:
                next_start = space_idx + 1
        start = next_start

    return pieces


def has_extractable_text(pages: list[dict[str, Any]], min_total_chars: int = 25) -> bool:
    """Return True if extracted PDF pages contain meaningful text (not scanned/empty)."""
    total_chars = sum(len(_normalize_page_text(str(p.get("text") or ""))) for p in pages)
    return total_chars >= min_total_chars


def chunk_pdf_pages(
    *,
    paper_id: int,
    paper_title: str,
    project_id: int | None,
    pages: list[dict[str, Any]],
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> list[TextChunk]:
    """Chunk page-numbered PDF text without losing page-level source attribution."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and less than chunk_size.")

    chunks: list[TextChunk] = []
    chunk_index = 0

    for page in pages:
        page_number = int(page["page_number"])
        normalized = _normalize_page_text(str(page.get("text") or ""))
        if not normalized:
            continue

        for piece in _split_single_page(normalized, chunk_size, chunk_overlap):
            chunks.append(
                TextChunk(
                    chunk_id=f"paper_{paper_id}_p{page_number}_c{chunk_index}",
                    paper_id=paper_id,
                    paper_title=paper_title,
                    project_id=project_id,
                    page_number=page_number,
                    chunk_index=chunk_index,
                    text=piece,
                )
            )
            chunk_index += 1

    return chunks
