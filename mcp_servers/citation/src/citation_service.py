"""Strict metadata-only citation formatting and validation helpers."""

from datetime import datetime, timezone
import re
from typing import Any

_DOI_PATTERN = re.compile(r"^10\.\d{4,9}/\S+$")
_URL_PATTERN = re.compile(r"^https?://\S+$", re.IGNORECASE)


def _clean_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _clean_authors(authors: list[str] | None) -> list[str]:
    if not authors:
        return []
    return [a.strip() for a in authors if isinstance(a, str) and a.strip()]


def _normalize_doi(doi: str | None) -> str | None:
    cleaned = _clean_str(doi)
    if not cleaned:
        return None
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:", "DOI:"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
    return cleaned or None


def _parse_year(year: int | str | None) -> tuple[int | None, str | None]:
    if year is None or (isinstance(year, str) and not year.strip()):
        return None, None
    try:
        parsed = int(year)
    except (TypeError, ValueError):
        return None, f"Invalid publication_year '{year}': must be an integer."
    max_year = datetime.now(timezone.utc).year + 1
    if parsed < 1450 or parsed > max_year:
        return None, f"publication_year {parsed} is out of valid range (1450-{max_year})."
    return parsed, None


def _split_author_name(full_name: str) -> tuple[list[str], str]:
    """Return (given_names, surname) without inventing parts."""
    cleaned = full_name.strip()
    if "," in cleaned:
        surname, given = [part.strip() for part in cleaned.split(",", 1)]
        given_parts = [p for p in given.split() if p]
        return given_parts, surname
    parts = [p for p in cleaned.split() if p]
    if len(parts) == 1:
        return [], parts[0]
    return parts[:-1], parts[-1]


def _format_author_ieee(full_name: str) -> str:
    given_parts, surname = _split_author_name(full_name)
    if not given_parts:
        return surname
    initials = " ".join(f"{part[0].upper()}." for part in given_parts)
    return f"{initials} {surname}"


def _format_author_apa(full_name: str) -> str:
    given_parts, surname = _split_author_name(full_name)
    if not given_parts:
        return surname
    initials = " ".join(f"{part[0].upper()}." for part in given_parts)
    return f"{surname}, {initials}"


def validate_paper_metadata(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Validate paper metadata completeness and format without fabricating missing values."""
    clean_title = _clean_str(title)
    clean_authors = _clean_authors(authors)
    clean_venue = _clean_str(venue)
    clean_doi = _normalize_doi(doi)
    clean_url = _clean_str(url)
    clean_volume = _clean_str(volume)
    clean_issue = _clean_str(issue)
    clean_pages = _clean_str(pages)
    parsed_year, year_error = _parse_year(publication_year)

    errors: list[str] = []
    if year_error:
        errors.append(year_error)
    if clean_doi and not _DOI_PATTERN.match(clean_doi):
        errors.append(f"Invalid DOI format '{clean_doi}'. Expected pattern '10.<prefix>/<suffix>'.")
    if clean_url and not _URL_PATTERN.match(clean_url):
        errors.append(f"Invalid URL '{clean_url}'. Must begin with http:// or https://.")

    missing_required: list[str] = []
    if not clean_title:
        missing_required.append("title")

    missing_recommended: list[str] = []
    if not clean_authors:
        missing_recommended.append("authors")
    if parsed_year is None and year_error is None:
        missing_recommended.append("publication_year")
    if not clean_venue:
        missing_recommended.append("venue")
    if not clean_doi:
        missing_recommended.append("doi")

    missing_optional: list[str] = []
    if not clean_url:
        missing_optional.append("url")
    if not clean_volume:
        missing_optional.append("volume")
    if not clean_issue:
        missing_optional.append("issue")
    if not clean_pages:
        missing_optional.append("pages")

    field_presence = {
        "title": bool(clean_title),
        "authors": len(clean_authors) > 0,
        "publication_year": parsed_year is not None,
        "venue": bool(clean_venue),
        "doi": bool(clean_doi),
        "url": bool(clean_url),
        "volume": bool(clean_volume),
        "issue": bool(clean_issue),
        "pages": bool(clean_pages),
    }
    populated_fields = [k for k, present in field_presence.items() if present]
    all_missing_fields = [k for k, present in field_presence.items() if not present]
    populated_count = len(populated_fields)
    total_fields = len(field_presence)
    completeness_pct = round((populated_count / total_fields) * 100)

    is_valid = len(missing_required) == 0 and len(errors) == 0
    is_complete = is_valid and len(clean_authors) > 0 and parsed_year is not None

    if is_complete and clean_venue and (clean_doi or clean_url):
        completeness_status = "complete"
    elif is_complete:
        completeness_status = "good"
    elif clean_title and (clean_authors or parsed_year is not None or clean_venue or clean_doi):
        completeness_status = "partial"
    else:
        completeness_status = "minimal"

    return {
        "is_valid": is_valid,
        "is_complete_for_citation": is_complete,
        "missing_required_fields": missing_required,
        "missing_recommended_fields": missing_recommended,
        "missing_optional_fields": missing_optional,
        "completeness": {
            "populated_count": populated_count,
            "total_fields": total_fields,
            "percentage": completeness_pct,
            "status": completeness_status,
            "populated_fields": populated_fields,
            "missing_fields": all_missing_fields,
        },
        "errors": errors,
        "normalized_metadata": {
            "title": clean_title,
            "authors": clean_authors,
            "publication_year": parsed_year,
            "venue": clean_venue,
            "doi": clean_doi,
            "url": clean_url,
            "volume": clean_volume,
            "issue": clean_issue,
            "pages": clean_pages,
        },
    }


def _join_ieee_authors(authors: list[str]) -> str:
    formatted = [_format_author_ieee(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]} and {formatted[1]}"
    return f"{', '.join(formatted[:-1])}, and {formatted[-1]}"


def _join_apa_authors(authors: list[str]) -> str:
    formatted = [_format_author_apa(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) <= 20:
        return f"{', '.join(formatted[:-1])}, & {formatted[-1]}"
    return f"{', '.join(formatted[:19])}, ... {formatted[-1]}"


def generate_ieee_citation(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Generate an IEEE-style citation strictly from provided metadata."""
    validation = validate_paper_metadata(
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )
    meta = validation["normalized_metadata"]
    missing = validation["missing_required_fields"] + validation["missing_recommended_fields"]

    if not validation["is_valid"]:
        return {
            "success": False,
            "style": "IEEE",
            "citation": None,
            "used_fields": [],
            "missing_fields": missing,
            "errors": validation["errors"] or ["Missing required title."],
            "is_complete": False,
        }

    used_fields: list[str] = ["title"]
    parts: list[str] = []

    if meta["authors"]:
        parts.append(_join_ieee_authors(meta["authors"]))
        used_fields.append("authors")

    parts.append(f'"{meta["title"]},"' if (meta["venue"] or meta["publication_year"] or meta["doi"]) else f'"{meta["title"]}."')

    if meta["venue"]:
        parts.append(meta["venue"])
        used_fields.append("venue")
    if _clean_str(volume):
        parts.append(f"vol. {_clean_str(volume)}")
        used_fields.append("volume")
    if _clean_str(issue):
        parts.append(f"no. {_clean_str(issue)}")
        used_fields.append("issue")
    if _clean_str(pages):
        parts.append(f"pp. {_clean_str(pages)}")
        used_fields.append("pages")
    if meta["publication_year"] is not None:
        parts.append(str(meta["publication_year"]))
        used_fields.append("publication_year")
    if meta["doi"]:
        parts.append(f"doi: {meta['doi']}")
        used_fields.append("doi")
    elif meta["url"]:
        parts.append(f"[Online]. Available: {meta['url']}")
        used_fields.append("url")

    # Join IEEE segments with commas after author/title blocks
    citation_body = parts[0]
    for idx, segment in enumerate(parts[1:], start=1):
        if idx == 1 and meta["authors"]:
            citation_body = f"{citation_body}, {segment}"
        elif citation_body.endswith(',"'):
            citation_body = f"{citation_body} {segment}"
        else:
            citation_body = f"{citation_body}, {segment}"
    if not citation_body.endswith(".") and not citation_body.endswith('."'):
        citation_body = f"{citation_body}."

    return {
        "success": True,
        "style": "IEEE",
        "citation": citation_body,
        "used_fields": used_fields,
        "missing_fields": missing,
        "is_complete": validation["is_complete_for_citation"],
    }


def generate_apa_citation(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Generate an APA 7th-style citation strictly from provided metadata."""
    validation = validate_paper_metadata(
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )
    meta = validation["normalized_metadata"]
    missing = validation["missing_required_fields"] + validation["missing_recommended_fields"]

    if not validation["is_valid"]:
        return {
            "success": False,
            "style": "APA",
            "citation": None,
            "used_fields": [],
            "missing_fields": missing,
            "errors": validation["errors"] or ["Missing required title."],
            "is_complete": False,
        }

    used_fields: list[str] = ["title"]
    segments: list[str] = []

    if meta["authors"]:
        author_block = _join_apa_authors(meta["authors"])
        used_fields.append("authors")
        if meta["publication_year"] is not None:
            segments.append(f"{author_block} ({meta['publication_year']}).")
            used_fields.append("publication_year")
        else:
            segments.append(f"{author_block}")
        segments.append(f"{meta['title']}.")
    else:
        if meta["publication_year"] is not None:
            segments.append(f"{meta['title']}. ({meta['publication_year']}).")
            used_fields.append("publication_year")
        else:
            segments.append(f"{meta['title']}.")

    source_parts: list[str] = []
    if meta["venue"]:
        source_parts.append(meta["venue"])
        used_fields.append("venue")

    clean_vol = _clean_str(volume)
    clean_issue = _clean_str(issue)
    if clean_vol and clean_issue:
        source_parts.append(f"{clean_vol}({clean_issue})")
        used_fields.extend(["volume", "issue"])
    elif clean_vol:
        source_parts.append(clean_vol)
        used_fields.append("volume")

    if _clean_str(pages):
        source_parts.append(_clean_str(pages) or "")
        used_fields.append("pages")

    if source_parts:
        segments.append(f"{', '.join(source_parts)}.")

    if meta["doi"]:
        segments.append(f"https://doi.org/{meta['doi']}")
        used_fields.append("doi")
    elif meta["url"]:
        segments.append(meta["url"])
        used_fields.append("url")

    return {
        "success": True,
        "style": "APA",
        "citation": " ".join(segments),
        "used_fields": used_fields,
        "missing_fields": missing,
        "is_complete": validation["is_complete_for_citation"],
    }


def _format_author_mla_first(full_name: str) -> str:
    given_parts, surname = _split_author_name(full_name)
    if not given_parts:
        return surname
    return f"{surname}, {' '.join(given_parts)}"


def _format_author_mla_subsequent(full_name: str) -> str:
    given_parts, surname = _split_author_name(full_name)
    if not given_parts:
        return surname
    return f"{' '.join(given_parts)} {surname}"


def _join_mla_authors(authors: list[str]) -> str:
    if len(authors) == 1:
        return _format_author_mla_first(authors[0])
    if len(authors) == 2:
        return f"{_format_author_mla_first(authors[0])}, and {_format_author_mla_subsequent(authors[1])}"
    return f"{_format_author_mla_first(authors[0])}, et al."


def generate_mla_citation(
    title: str | None = None,
    authors: list[str] | None = None,
    publication_year: int | str | None = None,
    venue: str | None = None,
    doi: str | None = None,
    url: str | None = None,
    volume: str | None = None,
    issue: str | None = None,
    pages: str | None = None,
) -> dict[str, Any]:
    """Generate an MLA 9th-style citation strictly from provided metadata."""
    validation = validate_paper_metadata(
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )
    meta = validation["normalized_metadata"]
    missing = validation["missing_required_fields"] + validation["missing_recommended_fields"]

    if not validation["is_valid"]:
        return {
            "success": False,
            "style": "MLA",
            "citation": None,
            "used_fields": [],
            "missing_fields": missing,
            "errors": validation["errors"] or ["Missing required title."],
            "is_complete": False,
        }

    used_fields: list[str] = ["title"]
    segments: list[str] = []

    if meta["authors"]:
        author_text = _join_mla_authors(meta["authors"])
        segments.append(author_text if author_text.endswith(".") else f"{author_text}.")
        used_fields.append("authors")

    segments.append(f'"{meta["title"]}."')

    pub_parts: list[str] = []
    if meta["venue"]:
        pub_parts.append(meta["venue"])
        used_fields.append("venue")
    if _clean_str(volume):
        pub_parts.append(f"vol. {_clean_str(volume)}")
        used_fields.append("volume")
    if _clean_str(issue):
        pub_parts.append(f"no. {_clean_str(issue)}")
        used_fields.append("issue")
    if meta["publication_year"] is not None:
        pub_parts.append(str(meta["publication_year"]))
        used_fields.append("publication_year")
    if _clean_str(pages):
        pub_parts.append(f"pp. {_clean_str(pages)}")
        used_fields.append("pages")

    if meta["doi"]:
        pub_parts.append(f"https://doi.org/{meta['doi']}")
        used_fields.append("doi")
    elif meta["url"]:
        pub_parts.append(meta["url"])
        used_fields.append("url")

    if pub_parts:
        segments.append(f"{', '.join(pub_parts)}.")

    return {
        "success": True,
        "style": "MLA",
        "citation": " ".join(segments),
        "used_fields": used_fields,
        "missing_fields": missing,
        "is_complete": validation["is_complete_for_citation"],
    }
