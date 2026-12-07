"""Verified bibliographic metadata lookup using Crossref and OpenAlex."""

from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from typing import Any
from urllib.parse import quote

import httpx

from backend.app.core.config import Settings
from backend.app.models.schemas import MetadataCandidateSummary
from mcp_servers.research_search.src.openalex_client import OpenAlexClient

_WORD_RE = re.compile(r"[a-z0-9]+")
_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


def _normalize_text(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(_WORD_RE.findall(text.lower()))


def _clean_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:", "DOI:"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
    return cleaned or None


def _extract_surname(author_name: str) -> str:
    cleaned = author_name.strip()
    if not cleaned:
        return ""
    if "," in cleaned:
        surname_part = cleaned.split(",", 1)[0].strip()
    else:
        parts = cleaned.split()
        surname_part = parts[-1] if parts else ""
    tokens = _WORD_RE.findall(surname_part.lower())
    return tokens[-1] if tokens else ""


def compute_title_similarity(expected_title: str | None, candidate_title: str | None) -> float:
    """Compute normalized title similarity combining SequenceMatcher and token overlap."""
    norm_a = _normalize_text(expected_title)
    norm_b = _normalize_text(candidate_title)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0

    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
    tokens_a = set(norm_a.split())
    tokens_b = set(norm_b.split())
    overlap = len(tokens_a & tokens_b) / max(1, min(len(tokens_a), len(tokens_b)))
    jaccard = len(tokens_a & tokens_b) / max(1, len(tokens_a | tokens_b))

    # Give slight credit if shorter normalized title is fully contained (e.g. subtitle omitted)
    if len(tokens_a) >= 4 and (norm_a in norm_b or norm_b in norm_a):
        return round(max(seq_ratio, 0.85 * overlap + 0.15 * jaccard), 4)
    return round(0.55 * seq_ratio + 0.45 * jaccard, 4)


def authors_match(expected_authors: list[str], candidate_authors: list[str]) -> bool | None:
    """Verify whether at least one surname overlaps when both author lists are non-empty."""
    expected_surnames = {s for a in expected_authors if (s := _extract_surname(a))}
    if not expected_surnames:
        return None
    candidate_surnames = {s for a in candidate_authors if (s := _extract_surname(a))}
    if not candidate_surnames:
        return False
    return len(expected_surnames & candidate_surnames) > 0


def _verify_candidate(
    *,
    expected_title: str | None,
    expected_authors: list[str],
    expected_doi: str | None,
    candidate: MetadataCandidateSummary,
) -> tuple[bool, float, bool | None, str | None]:
    """Validate retrieved candidate against provided title, authors, and DOI."""
    cleaned_expected_doi = _clean_doi(expected_doi)
    cleaned_cand_doi = _clean_doi(candidate.doi)
    title_sim = (
        compute_title_similarity(expected_title, candidate.title)
        if expected_title and candidate.title
        else (1.0 if cleaned_expected_doi and cleaned_cand_doi == cleaned_expected_doi else 0.0)
    )
    author_ok = authors_match(expected_authors, candidate.authors)

    if cleaned_expected_doi and cleaned_cand_doi:
        if cleaned_expected_doi.lower() != cleaned_cand_doi.lower():
            return False, title_sim, author_ok, (
                f"Retrieved DOI '{cleaned_cand_doi}' did not match requested DOI '{cleaned_expected_doi}'."
            )
        # If user also provided a non-empty title that strongly disagrees with the DOI record, warn/reject
        if expected_title and candidate.title and title_sim < 0.45:
            return False, title_sim, author_ok, (
                f"DOI matched record '{candidate.title}', which disagrees with title '{expected_title}'."
            )
        return True, title_sim, author_ok, None

    if not expected_title or not candidate.title:
        return False, title_sim, author_ok, "Candidate is missing a title for verification."

    if title_sim < 0.72:
        return False, title_sim, author_ok, (
            f"Candidate title '{candidate.title}' did not sufficiently match "
            f"'{expected_title}' (similarity={title_sim:.2f})."
        )

    if expected_authors and author_ok is False:
        return False, title_sim, author_ok, (
            f"Candidate authors ({', '.join(candidate.authors[:4]) or 'none'}) "
            f"did not match paper authors ({', '.join(expected_authors[:4])})."
        )

    return True, title_sim, author_ok, None


def _parse_crossref_year(item: dict[str, Any]) -> int | None:
    for key in ("published-print", "published-online", "issued", "created"):
        part = item.get(key)
        if isinstance(part, dict):
            date_parts = part.get("date-parts")
            if isinstance(date_parts, list) and date_parts and isinstance(date_parts[0], list) and date_parts[0]:
                try:
                    year = int(date_parts[0][0])
                    if 1450 <= year <= 2100:
                        return year
                except (TypeError, ValueError):
                    continue
    return None


def _parse_crossref_item(item: dict[str, Any]) -> MetadataCandidateSummary:
    titles = item.get("title")
    title = str(titles[0]).strip() if isinstance(titles, list) and titles else None

    authors: list[str] = []
    for raw_author in item.get("author") or []:
        if not isinstance(raw_author, dict):
            continue
        given = str(raw_author.get("given") or "").strip()
        family = str(raw_author.get("family") or "").strip()
        name = " ".join(part for part in (given, family) if part).strip()
        if not name and raw_author.get("name"):
            name = str(raw_author["name"]).strip()
        if name:
            authors.append(name)

    container = item.get("container-title")
    venue = str(container[0]).strip() if isinstance(container, list) and container else None
    doi = _clean_doi(str(item.get("DOI") or "") or None)
    url = str(item.get("URL") or "").strip() or (f"https://doi.org/{doi}" if doi else None)
    volume = str(item.get("volume") or "").strip() or None
    issue = str(item.get("issue") or "").strip() or None
    pages = str(item.get("page") or "").strip() or None

    return MetadataCandidateSummary(
        source="crossref",
        title=title or None,
        authors=authors,
        publication_year=_parse_crossref_year(item),
        venue=venue or None,
        doi=doi,
        url=url,
        volume=volume,
        issue=issue,
        pages=pages,
    )


def _candidate_from_openalex_dict(item: dict[str, Any]) -> MetadataCandidateSummary:
    doi = _clean_doi(item.get("doi"))
    url = item.get("open_access_pdf_url") or item.get("landing_page_url") or (
        f"https://doi.org/{doi}" if doi else None
    )
    return MetadataCandidateSummary(
        source="openalex",
        title=item.get("title"),
        authors=list(item.get("authors") or []),
        publication_year=item.get("publication_year"),
        venue=item.get("venue"),
        doi=doi,
        url=url,
        volume=item.get("volume"),
        issue=item.get("issue"),
        pages=item.get("pages"),
    )


@dataclass
class LookupAttemptResult:
    candidates: list[MetadataCandidateSummary]
    error: str | None = None


class MetadataLookupService:
    """Query Crossref and/or OpenAlex for missing paper metadata and validate matches."""

    def __init__(
        self,
        *,
        settings: Settings,
        crossref_transport: httpx.AsyncBaseTransport | None = None,
        openalex_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.crossref_transport = crossref_transport
        self.openalex_transport = openalex_transport

    async def _query_crossref(
        self,
        *,
        title: str | None,
        authors: list[str],
        doi: str | None,
    ) -> LookupAttemptResult:
        headers = {"User-Agent": "ResearchPilot/0.2 (Citation Metadata Lookup)"}
        cleaned_doi = _clean_doi(doi)
        try:
            async with httpx.AsyncClient(
                base_url="https://api.crossref.org",
                timeout=self.settings.request_timeout_seconds,
                headers=headers,
                transport=self.crossref_transport,
            ) as client:
                if cleaned_doi and _DOI_RE.match(cleaned_doi):
                    resp = await client.get(f"/works/{quote(cleaned_doi, safe='')}")
                    if resp.status_code == 404:
                        return LookupAttemptResult(candidates=[])
                    resp.raise_for_status()
                    message = resp.json().get("message")
                    if isinstance(message, dict):
                        return LookupAttemptResult(candidates=[_parse_crossref_item(message)])
                    return LookupAttemptResult(candidates=[])

                query_terms = [t for t in [title, authors[0] if authors else None] if t]
                if not query_terms:
                    return LookupAttemptResult(candidates=[])
                params: dict[str, Any] = {
                    "query.bibliographic": " ".join(query_terms),
                    "rows": 5,
                }
                if self.settings.openalex_email:
                    params["mailto"] = self.settings.openalex_email
                resp = await client.get("/works", params=params)
                resp.raise_for_status()
                items = resp.json().get("message", {}).get("items", [])
                return LookupAttemptResult(
                    candidates=[_parse_crossref_item(item) for item in items if isinstance(item, dict)]
                )
        except httpx.HTTPStatusError as exc:
            return LookupAttemptResult(
                candidates=[],
                error=f"Crossref returned HTTP {exc.response.status_code}.",
            )
        except httpx.TimeoutException:
            return LookupAttemptResult(candidates=[], error="Crossref request timed out.")
        except (httpx.HTTPError, ValueError) as exc:
            return LookupAttemptResult(candidates=[], error=f"Crossref lookup failed: {exc}")

    async def _query_openalex(
        self,
        *,
        title: str | None,
        authors: list[str],
        publication_year: int | None,
        doi: str | None,
    ) -> LookupAttemptResult:
        client = OpenAlexClient(
            base_url=self.settings.openalex_base_url,
            email=self.settings.openalex_email,
            timeout_seconds=self.settings.request_timeout_seconds,
            transport=self.openalex_transport,
        )
        cleaned_doi = _clean_doi(doi)
        if cleaned_doi and _DOI_RE.match(cleaned_doi):
            res = await client.get_paper_details(cleaned_doi)
            if not res.get("success"):
                err = str(res.get("error") or "OpenAlex lookup failed.")
                if "404" in err:
                    return LookupAttemptResult(candidates=[])
                return LookupAttemptResult(candidates=[], error=err)
            paper = res.get("paper")
            if isinstance(paper, dict):
                return LookupAttemptResult(candidates=[_candidate_from_openalex_dict(paper)])
            return LookupAttemptResult(candidates=[])

        if not title:
            return LookupAttemptResult(candidates=[])
        res = await client.search_papers(
            query=title,
            limit=5,
            author=authors[0] if authors else None,
            year=publication_year,
        )
        if not res.get("success"):
            return LookupAttemptResult(
                candidates=[],
                error=str(res.get("error") or "OpenAlex search failed."),
            )
        return LookupAttemptResult(
            candidates=[
                _candidate_from_openalex_dict(item)
                for item in (res.get("results") or [])
                if isinstance(item, dict)
            ]
        )

    async def lookup(
        self,
        *,
        title: str | None,
        authors: list[str] | None,
        publication_year: int | None,
        doi: str | None,
        source: str = "auto",
    ) -> dict[str, Any]:
        """Lookup and validate metadata from Crossref and/or OpenAlex without fabricating data."""
        clean_title = title.strip() if title and title.strip() else None
        clean_authors = [a.strip() for a in (authors or []) if a and a.strip()]
        cleaned_doi = _clean_doi(doi)

        if not clean_title and not cleaned_doi:
            return {
                "found": False,
                "verified": False,
                "status": "lookup_error",
                "message": "Provide at least a paper title or DOI to look up metadata.",
                "source_used": None,
                "title_similarity": None,
                "author_match": None,
                "metadata": None,
                "errors": ["Missing title and DOI."],
            }

        sources_to_try = (
            ["crossref", "openalex"]
            if source == "auto"
            else [source]
        )

        errors: list[str] = []
        rejected_reasons: list[str] = []
        best_rejected: tuple[float, bool | None, MetadataCandidateSummary] | None = None

        for src in sources_to_try:
            if src == "crossref":
                attempt = await self._query_crossref(
                    title=clean_title,
                    authors=clean_authors,
                    doi=cleaned_doi,
                )
            else:
                attempt = await self._query_openalex(
                    title=clean_title,
                    authors=clean_authors,
                    publication_year=publication_year,
                    doi=cleaned_doi,
                )

            if attempt.error:
                errors.append(attempt.error)
                continue

            for cand in attempt.candidates:
                ok, title_sim, author_ok, reason = _verify_candidate(
                    expected_title=clean_title,
                    expected_authors=clean_authors,
                    expected_doi=cleaned_doi,
                    candidate=cand,
                )
                if ok:
                    return {
                        "found": True,
                        "verified": True,
                        "status": "matched",
                        "message": f"Verified matching metadata from {src.title()}.",
                        "source_used": src,
                        "title_similarity": title_sim,
                        "author_match": author_ok,
                        "metadata": cand,
                        "errors": errors,
                    }
                if reason:
                    rejected_reasons.append(f"[{src}] {reason}")
                if best_rejected is None or title_sim > best_rejected[0]:
                    best_rejected = (title_sim, author_ok, cand)

        if rejected_reasons:
            return {
                "found": True,
                "verified": False,
                "status": "verification_failed",
                "message": rejected_reasons[0],
                "source_used": best_rejected[2].source if best_rejected else None,
                "title_similarity": best_rejected[0] if best_rejected else None,
                "author_match": best_rejected[1] if best_rejected else None,
                "metadata": None,
                "errors": errors + rejected_reasons,
            }

        if errors:
            return {
                "found": False,
                "verified": False,
                "status": "lookup_error",
                "message": " ".join(errors),
                "source_used": None,
                "title_similarity": None,
                "author_match": None,
                "metadata": None,
                "errors": errors,
            }

        return {
            "found": False,
            "verified": False,
            "status": "not_found",
            "message": "No matching record found in Crossref or OpenAlex for the provided title/DOI.",
            "source_used": None,
            "title_similarity": None,
            "author_match": None,
            "metadata": None,
            "errors": [],
        }
