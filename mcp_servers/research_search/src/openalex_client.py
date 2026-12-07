"""OpenAlex API client and normalization helpers for the Research Search MCP server."""

from typing import Any
from urllib.parse import quote
import httpx


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    """Reconstruct plain-text abstract from OpenAlex abstract_inverted_index."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return None
    positioned_words: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int) and pos >= 0:
                positioned_words.append((pos, word))
    if not positioned_words:
        return None
    positioned_words.sort(key=lambda item: item[0])
    return " ".join(word for _, word in positioned_words)


def extract_open_access_pdf_url(work: dict[str, Any]) -> str | None:
    """Extract the best verified open-access PDF URL without inventing one."""
    best_oa = work.get("best_oa_location") or {}
    if isinstance(best_oa, dict) and best_oa.get("pdf_url"):
        return str(best_oa["pdf_url"])

    primary = work.get("primary_location") or {}
    if isinstance(primary, dict) and primary.get("pdf_url"):
        return str(primary["pdf_url"])

    for loc in work.get("locations") or []:
        if isinstance(loc, dict) and loc.get("pdf_url"):
            return str(loc["pdf_url"])

    open_access = work.get("open_access") or {}
    oa_url = open_access.get("oa_url") if isinstance(open_access, dict) else None
    if oa_url and str(oa_url).lower().endswith(".pdf"):
        return str(oa_url)
    return None


def normalize_work(work: dict[str, Any]) -> dict[str, Any]:
    """Normalize an OpenAlex work payload into a consistent dictionary."""
    raw_id = work.get("id")
    short_id = raw_id.rsplit("/", 1)[-1] if isinstance(raw_id, str) and "/" in raw_id else raw_id

    authors: list[str] = []
    for authorship in work.get("authorships") or []:
        if not isinstance(authorship, dict):
            continue
        author_obj = authorship.get("author") or {}
        name = author_obj.get("display_name") if isinstance(author_obj, dict) else None
        if name:
            authors.append(str(name))

    primary = work.get("primary_location") or {}
    source = primary.get("source") if isinstance(primary, dict) else None
    venue = source.get("display_name") if isinstance(source, dict) else None
    landing_page = primary.get("landing_page_url") if isinstance(primary, dict) else None

    open_access = work.get("open_access") or {}
    raw_doi = work.get("doi")
    clean_doi = (
        str(raw_doi).removeprefix("https://doi.org/").removeprefix("http://doi.org/")
        if raw_doi
        else None
    )

    biblio = work.get("biblio") if isinstance(work.get("biblio"), dict) else {}
    raw_vol = str(biblio.get("volume")).strip() if biblio.get("volume") else None
    raw_issue = str(biblio.get("issue")).strip() if biblio.get("issue") else None
    first_page = str(biblio.get("first_page")).strip() if biblio.get("first_page") else None
    last_page = str(biblio.get("last_page")).strip() if biblio.get("last_page") else None
    if first_page and last_page and first_page != last_page:
        pages = f"{first_page}-{last_page}"
    else:
        pages = first_page or last_page

    return {
        "openalex_id": short_id,
        "openalex_url": raw_id,
        "title": work.get("display_name") or work.get("title"),
        "authors": authors,
        "publication_year": work.get("publication_year"),
        "doi": clean_doi,
        "venue": venue,
        "volume": raw_vol or None,
        "issue": raw_issue or None,
        "pages": pages,
        "abstract": reconstruct_abstract(work.get("abstract_inverted_index")),
        "cited_by_count": work.get("cited_by_count"),
        "is_open_access": bool(open_access.get("is_oa")) if isinstance(open_access, dict) else False,
        "open_access_status": open_access.get("oa_status") if isinstance(open_access, dict) else None,
        "open_access_pdf_url": extract_open_access_pdf_url(work),
        "landing_page_url": landing_page or raw_id,
    }


def normalize_work_identifier(paper_id: str) -> str:
    """Normalize an OpenAlex work ID or DOI into an OpenAlex /works/{id} path segment."""
    cleaned = paper_id.strip()
    if cleaned.startswith("https://openalex.org/") or cleaned.startswith("http://openalex.org/"):
        return cleaned.rsplit("/", 1)[-1]
    if cleaned.startswith("https://doi.org/") or cleaned.startswith("http://doi.org/"):
        return quote(cleaned, safe=":/")
    if cleaned.lower().startswith("doi:"):
        doi_part = cleaned[4:].strip()
        return quote(f"https://doi.org/{doi_part}", safe=":/")
    if cleaned.startswith("10."):
        return quote(f"https://doi.org/{cleaned}", safe=":/")
    return quote(cleaned, safe="")


class OpenAlexClient:
    """Async HTTPX wrapper for OpenAlex paper discovery."""

    def __init__(
        self,
        base_url: str = "https://api.openalex.org",
        email: str | None = None,
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.email = email.strip() if email and email.strip() else None
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def _build_client(self) -> httpx.AsyncClient:
        headers = {"User-Agent": "ResearchPilot/0.2 (MCP Research Search Server)"}
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            headers=headers,
            transport=self.transport,
        )

    def _default_params(self) -> dict[str, Any]:
        return {"mailto": self.email} if self.email else {}

    async def search_papers(
        self,
        query: str,
        limit: int = 5,
        page: int = 1,
        author: str | None = None,
        year: int | None = None,
    ) -> dict[str, Any]:
        """Search OpenAlex works by keyword query with optional author and publication year filters."""
        cleaned_query = query.strip()
        cleaned_author = author.strip() if author and author.strip() else None
        if not cleaned_query and not cleaned_author:
            return {
                "success": False,
                "error": "Query or author must be provided as a non-empty string.",
                "query": query,
                "results": [],
            }

        clamped_limit = max(1, min(limit, 25))
        safe_page = max(1, page)
        params: dict[str, Any] = {
            **self._default_params(),
            "per-page": clamped_limit,
            "page": safe_page,
        }
        if cleaned_query:
            params["search"] = cleaned_query

        filters: list[str] = []
        if cleaned_author:
            safe_author = cleaned_author.replace(",", " ").replace(":", " ")
            filters.append(f"raw_author_name.search:{safe_author}")
        if year is not None:
            filters.append(f"publication_year:{int(year)}")
        if filters:
            params["filter"] = ",".join(filters)

        try:
            async with self._build_client() as client:
                response = await client.get("/works", params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            return {
                "success": False,
                "error": f"OpenAlex API returned HTTP {exc.response.status_code}.",
                "query": cleaned_query,
                "results": [],
            }
        except (httpx.RequestError, ValueError) as exc:
            return {
                "success": False,
                "error": f"OpenAlex request failed: {exc}",
                "query": cleaned_query,
                "results": [],
            }

        works = payload.get("results") or []
        meta = payload.get("meta") or {}
        return {
            "success": True,
            "query": cleaned_query,
            "page": safe_page,
            "limit": clamped_limit,
            "total_count": meta.get("count", len(works)),
            "results": [normalize_work(w) for w in works if isinstance(w, dict)],
        }

    async def _fetch_work(self, paper_id: str) -> tuple[dict[str, Any] | None, str | None]:
        cleaned = paper_id.strip()
        if not cleaned:
            return None, "paper_id must be a non-empty string."

        identifier = normalize_work_identifier(cleaned)
        try:
            async with self._build_client() as client:
                response = await client.get(f"/works/{identifier}", params=self._default_params())
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    return None, "Unexpected OpenAlex response format."
                return data, None
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None, f"Paper '{cleaned}' was not found in OpenAlex."
            return None, f"OpenAlex API returned HTTP {exc.response.status_code}."
        except (httpx.RequestError, ValueError) as exc:
            return None, f"OpenAlex request failed: {exc}"

    async def get_paper_details(self, paper_id: str) -> dict[str, Any]:
        """Fetch normalized metadata for a single OpenAlex work or DOI."""
        work, error = await self._fetch_work(paper_id)
        if error is not None or work is None:
            return {
                "success": False,
                "paper_id": paper_id,
                "error": error or "Unable to retrieve paper details.",
                "paper": None,
            }
        return {
            "success": True,
            "paper_id": paper_id,
            "paper": normalize_work(work),
        }

    async def get_open_access_pdf(self, paper_id: str) -> dict[str, Any]:
        """Retrieve verified open-access PDF information for an OpenAlex work or DOI."""
        work, error = await self._fetch_work(paper_id)
        if error is not None or work is None:
            return {
                "success": False,
                "paper_id": paper_id,
                "error": error or "Unable to retrieve open-access details.",
                "has_pdf": False,
                "pdf_url": None,
            }

        normalized = normalize_work(work)
        pdf_url = normalized["open_access_pdf_url"]
        return {
            "success": True,
            "paper_id": normalized["openalex_id"] or paper_id,
            "title": normalized["title"],
            "is_open_access": normalized["is_open_access"],
            "open_access_status": normalized["open_access_status"],
            "has_pdf": pdf_url is not None,
            "pdf_url": pdf_url,
            "landing_page_url": normalized["landing_page_url"],
        }
