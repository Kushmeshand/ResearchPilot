"""Unit tests for PyMuPDF document processing and upload directory isolation."""

from pathlib import Path
import pymupdf

from mcp_servers.document_processing.src.pdf_processor import (
    extract_pdf_sections,
    read_pdf_file,
    search_pdf_document,
)


def _write_test_pdf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Abstract\nAlpha beta gamma.\n1. Introduction\nPage one text.")
    p2 = doc.new_page()
    p2.insert_text((72, 72), "Results\nPage two contains benchmark findings.")
    doc.save(path)
    doc.close()


def test_read_extract_and_search_pdf(tmp_path: Path) -> None:
    upload_dir = tmp_path / "uploads"
    _write_test_pdf(upload_dir / "paper.pdf")

    read_res = read_pdf_file("paper.pdf", upload_dir)
    assert read_res["success"] is True
    assert read_res["total_pages"] == 2
    assert read_res["pages"][0]["page_number"] == 1
    assert read_res["pages"][1]["page_number"] == 2

    sec_res = extract_pdf_sections("paper.pdf", upload_dir)
    assert sec_res["success"] is True
    assert [s["heading"] for s in sec_res["sections"]] == [
        "Abstract",
        "1. Introduction",
        "Results",
    ]

    search_res = search_pdf_document("paper.pdf", "benchmark", upload_dir)
    assert search_res["success"] is True
    assert search_res["match_count"] == 1
    assert search_res["matches"][0]["page_number"] == 2


def test_rejects_outside_paths_and_non_pdfs(tmp_path: Path) -> None:
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    outside_pdf = tmp_path / "outside.pdf"
    _write_test_pdf(outside_pdf)

    traversal = read_pdf_file("../outside.pdf", upload_dir)
    assert traversal["success"] is False

    absolute = read_pdf_file(str(outside_pdf), upload_dir)
    assert absolute["success"] is False

    non_pdf = read_pdf_file("notes.txt", upload_dir)
    assert non_pdf["success"] is False
