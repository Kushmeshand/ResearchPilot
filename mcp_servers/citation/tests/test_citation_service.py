"""Unit tests for strict metadata-only citation generation and validation."""

from mcp_servers.citation.src.citation_service import (
    generate_apa_citation,
    generate_ieee_citation,
    generate_mla_citation,
    validate_paper_metadata,
)


def test_validate_paper_metadata_checks_required_and_formats() -> None:
    missing_title = validate_paper_metadata(authors=["Alice Smith"])
    assert missing_title["is_valid"] is False
    assert "title" in missing_title["missing_required_fields"]

    bad_doi = validate_paper_metadata(title="Valid Title", doi="not-a-doi")
    assert bad_doi["is_valid"] is False
    assert len(bad_doi["errors"]) == 1

    valid = validate_paper_metadata(
        title="Model Context Protocol",
        authors=["Jane Doe", "John Roe"],
        publication_year=2025,
        venue="ACM Computing Surveys",
        doi="https://doi.org/10.1145/1234567.1234568",
    )
    assert valid["is_valid"] is True
    assert valid["is_complete_for_citation"] is True
    assert valid["normalized_metadata"]["doi"] == "10.1145/1234567.1234568"


def test_citations_never_invent_missing_metadata() -> None:
    ieee_partial = generate_ieee_citation(title="Only Title Provided")
    assert ieee_partial["success"] is True
    assert ieee_partial["is_complete"] is False
    assert ieee_partial["citation"] == '"Only Title Provided."'
    assert "authors" in ieee_partial["missing_fields"]
    assert "doi" in ieee_partial["missing_fields"]

    apa_full = generate_apa_citation(
        title="Deep Research",
        authors=["Ada Lovelace", "Alan Turing"],
        publication_year=2024,
        venue="Journal of AI",
        volume="12",
        issue="3",
        pages="45-60",
        doi="10.1000/j.ai.2024.01",
    )
    assert apa_full["success"] is True
    assert apa_full["is_complete"] is True
    assert (
        apa_full["citation"]
        == "Lovelace, A., & Turing, A. (2024). Deep Research. Journal of AI, 12(3), 45-60. https://doi.org/10.1000/j.ai.2024.01"
    )

    mla_full = generate_mla_citation(
        title="Deep Research",
        authors=["Ada Lovelace", "Alan Turing"],
        publication_year=2024,
        venue="Journal of AI",
        volume="12",
        issue="3",
        pages="45-60",
        doi="10.1000/j.ai.2024.01",
    )
    assert mla_full["success"] is True
    assert mla_full["is_complete"] is True
    assert (
        mla_full["citation"]
        == 'Lovelace, Ada, and Alan Turing. "Deep Research." Journal of AI, vol. 12, no. 3, 2024, pp. 45-60, https://doi.org/10.1000/j.ai.2024.01.'
    )

    mla_partial = generate_mla_citation(title="Partial Title")
    assert mla_partial["success"] is True
    assert mla_partial["is_complete"] is False
    assert mla_partial["citation"] == '"Partial Title."'
    assert "authors" in mla_partial["missing_fields"]
