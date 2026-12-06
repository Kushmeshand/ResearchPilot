"""Grounded paper comparison and research analysis services using ChromaDB and Gemini."""

import asyncio
import json
from typing import Any

from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

from backend.app.core.config import Settings
from backend.app.core.exceptions import (
    BadRequestError,
    ConfigurationError,
    LLMQuotaError,
    LLMServiceError,
    LLMTimeoutError,
)
from backend.app.models.schemas import (
    ComparisonCell,
    ComparisonDimensionRow,
    ComparisonPaperRef,
    ComparisonResponse,
    FindingItem,
    PaperResponse,
    PaperSummaryItem,
    ResearchAnalysisResponse,
    RetrievedChunkSchema,
    ThemeClusterItem,
)
from backend.app.services.embeddings import GeminiEmbeddingService
from backend.app.services.gemini_mcp_adapter import (
    AsyncContentGenerator,
    GoogleGenAIAdapterClient,
    _extract_text_from_response,
)
from backend.app.services.repository import PaperRepository
from backend.app.services.vector_store import ChromaVectorStore

_DIMENSIONS: list[tuple[str, str]] = [
    ("methodology", "Methodology"),
    ("sensors", "Sensors / Data Sources"),
    ("algorithms", "Algorithms / Models"),
    ("datasets", "Datasets"),
    ("results", "Key Results"),
    ("limitations", "Limitations"),
]


class _LLMComparisonEntry(BaseModel):
    paper_id: int
    paper_title: str
    value: str
    citations: list[str] = Field(default_factory=list)


class _LLMComparisonRow(BaseModel):
    dimension: str
    entries: list[_LLMComparisonEntry]


class _LLMComparisonPayload(BaseModel):
    summary: str
    rows: list[_LLMComparisonRow]


class _LLMResearchAnalysisPayload(BaseModel):
    individual_summaries: list[PaperSummaryItem] = Field(default_factory=list)
    themes: list[ThemeClusterItem] = Field(default_factory=list)
    common_limitations: list[FindingItem] = Field(default_factory=list)
    research_gaps: list[FindingItem] = Field(default_factory=list)
    future_directions: list[FindingItem] = Field(default_factory=list)
    literature_review_draft: str = ""


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


class ResearchAnalysisService:
    """Generates structured paper comparisons and research syntheses grounded in retrieved evidence."""

    def __init__(
        self,
        *,
        settings: Settings,
        vector_store: ChromaVectorStore,
        embedding_service: GeminiEmbeddingService,
        generator: AsyncContentGenerator | None = None,
    ) -> None:
        self.settings = settings
        self.vector_store = vector_store
        self.embedding_service = embedding_service
        self._generator = generator
        self.paper_repo = PaperRepository(settings.sqlite_db_path)

    def _get_generator(self) -> AsyncContentGenerator:
        if self._generator is not None:
            return self._generator
        api_key = (self.settings.gemini_api_key or "").strip()
        if not api_key:
            raise ConfigurationError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in your .env file."
            )
        self._generator = GoogleGenAIAdapterClient(
            api_key=api_key,
            timeout_seconds=self.settings.gemini_timeout_seconds,
        )
        return self._generator

    async def _gather_evidence(
        self,
        *,
        paper_ids: list[int],
        probe_query: str,
        per_paper_k: int = 5,
    ) -> tuple[list[PaperResponse], list[RetrievedChunkSchema], str]:
        papers = [self.paper_repo.get_by_id(pid) for pid in paper_ids]
        indexed_ids = [
            p.id for p in papers if self.vector_store.count_paper_vectors(p.id) > 0
        ]

        query_embedding: list[float] | None = None
        if indexed_ids:
            query_embedding = await self.embedding_service.embed_query(probe_query)

        all_sources: list[RetrievedChunkSchema] = []
        evidence_blocks: list[str] = []
        has_any_text = False

        for paper in papers:
            paper_chunks: list[RetrievedChunkSchema] = []
            if query_embedding is not None and paper.id in indexed_ids:
                paper_chunks = self.vector_store.query_similar(
                    query_embedding=query_embedding,
                    top_k=per_paper_k,
                    paper_ids=[paper.id],
                )
                all_sources.extend(paper_chunks)

            lines = [
                f"=== PAPER id={paper.id} | title=\"{paper.title}\" | "
                f"year={paper.publication_year or 'Unknown'} | "
                f"authors={', '.join(paper.authors) if paper.authors else 'Unknown'} ==="
            ]
            if paper.abstract:
                has_any_text = True
                lines.append(f"Abstract: {paper.abstract}")
            if paper_chunks:
                has_any_text = True
                lines.append("Retrieved PDF Excerpts:")
                for chunk in paper_chunks:
                    lines.append(
                        f"- [Page {chunk.page_number}, Chunk {chunk.chunk_index}] {chunk.excerpt}"
                    )
            elif not paper.abstract:
                lines.append(
                    "No indexed PDF excerpts or abstract available for this paper. "
                    "Do not invent findings; state 'Insufficient indexed evidence'."
                )
            evidence_blocks.append("\n".join(lines))

        if not has_any_text:
            raise BadRequestError(
                "Selected papers have neither indexed PDF chunks nor saved abstracts. "
                "Process uploaded PDFs or save paper abstracts before running analysis."
            )

        return papers, all_sources, "\n\n".join(evidence_blocks)

    async def _generate_structured(
        self,
        *,
        prompt: str,
        schema_cls: type[BaseModel],
    ) -> dict[str, Any]:
        generator = self._get_generator()
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema_cls,
        )
        try:
            response = await asyncio.wait_for(
                generator.generate_content(
                    model=self.settings.gemini_model,
                    contents=prompt,
                    config=config,
                ),
                timeout=self.settings.gemini_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise LLMTimeoutError(
                f"Gemini analysis timed out after {self.settings.gemini_timeout_seconds}s."
            ) from exc
        except genai_errors.APIError as exc:
            msg = str(exc)
            code = getattr(exc, "code", None)
            if code == 429 or "RESOURCE_EXHAUSTED" in msg.upper() or "QUOTA" in msg.upper():
                raise LLMQuotaError("Gemini API quota or rate limit exceeded.") from exc
            raise LLMServiceError(f"Gemini analysis API error: {msg}") from exc

        parsed_obj = getattr(response, "parsed", None)
        if isinstance(parsed_obj, BaseModel):
            return parsed_obj.model_dump()
        if isinstance(parsed_obj, dict):
            return parsed_obj

        raw_text = _extract_text_from_response(response)
        if not raw_text:
            raise LLMServiceError("Gemini returned an empty structured analysis response.")
        try:
            data = json.loads(_strip_json_fences(raw_text))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            return data
        except ValueError as exc:
            raise LLMServiceError(f"Failed to parse structured analysis JSON: {exc}") from exc

    async def compare_papers(self, paper_ids: list[int]) -> ComparisonResponse:
        """Compare 2+ papers across methodology, sensors, algorithms, datasets, results, limitations."""
        self._get_generator()
        papers, sources, evidence = await self._gather_evidence(
            paper_ids=paper_ids,
            probe_query=(
                "methodology sensors equipment algorithms models datasets benchmarks "
                "experimental results accuracy limitations future work"
            ),
            per_paper_k=6,
        )

        prompt = (
            "You are ResearchPilot, a rigorous scientific analyst. Compare the papers below ONLY "
            "using the provided retrieved excerpts and abstracts. Never invent numbers, sensors, "
            "datasets, results, or page citations.\n"
            "For each of these 6 exact dimension keys: methodology, sensors, algorithms, datasets, "
            "results, limitations:\n"
            "- Provide an entry for every paper_id in the input.\n"
            "- If a paper's evidence does not mention that dimension (e.g. no sensors in a software paper), "
            "write 'Not specified in retrieved evidence'.\n"
            "- Include source citations like 'Paper Title, p. X' (or 'Paper Title, Abstract' if from abstract).\n\n"
            f"{evidence}"
        )

        raw = await self._generate_structured(prompt=prompt, schema_cls=_LLMComparisonPayload)
        raw_rows = {
            str(r.get("dimension", "")).strip().lower(): r.get("entries") or []
            for r in (raw.get("rows") or [])
            if isinstance(r, dict)
        }

        paper_map = {p.id: p for p in papers}
        formatted_rows: list[ComparisonDimensionRow] = []
        for dim_key, dim_label in _DIMENSIONS:
            entries_by_id = {
                int(entry["paper_id"]): entry
                for entry in raw_rows.get(dim_key, [])
                if isinstance(entry, dict) and entry.get("paper_id") is not None
            }
            cells: list[ComparisonCell] = []
            for paper in papers:
                entry = entries_by_id.get(paper.id)
                if entry:
                    cells.append(
                        ComparisonCell(
                            paper_id=paper.id,
                            paper_title=paper.title,
                            value=str(entry.get("value") or "Not specified in retrieved evidence"),
                            citations=[str(c) for c in (entry.get("citations") or [])],
                        )
                    )
                else:
                    cells.append(
                        ComparisonCell(
                            paper_id=paper.id,
                            paper_title=paper.title,
                            value="Not specified in retrieved evidence",
                            citations=[],
                        )
                    )
            formatted_rows.append(
                ComparisonDimensionRow(
                    dimension=dim_key,  # type: ignore[arg-type]
                    label=dim_label,
                    entries=cells,
                )
            )

        return ComparisonResponse(
            papers=[
                ComparisonPaperRef(
                    paper_id=p.id,
                    title=p.title,
                    publication_year=p.publication_year,
                )
                for p in papers
            ],
            rows=formatted_rows,
            summary=str(raw.get("summary") or "Comparison completed from retrieved evidence."),
            sources=sources,
            model=self.settings.gemini_model,
        )

    async def analyze_research(
        self,
        *,
        paper_ids: list[int],
        focus_topic: str | None = None,
        include_literature_review: bool = True,
    ) -> ResearchAnalysisResponse:
        """Produce grounded paper summaries, themes, limitations, research gaps, and literature review."""
        self._get_generator()
        probe = (
            focus_topic.strip()
            if focus_topic and focus_topic.strip()
            else "main contributions methodology findings limitations open problems future research"
        )
        _, sources, evidence = await self._gather_evidence(
            paper_ids=paper_ids,
            probe_query=probe,
            per_paper_k=6,
        )

        review_instruction = (
            "Write a cohesive literature_review_draft synthesizing these papers with inline "
            "citations formatted as (Paper Title, p. X) or (Paper Title, Abstract)."
            if include_literature_review
            else "Set literature_review_draft to an empty string."
        )
        focus_line = f"Focus topic: {focus_topic.strip()}\n" if focus_topic and focus_topic.strip() else ""

        prompt = (
            "You are ResearchPilot, a rigorous academic research assistant. Analyze the papers below "
            "strictly from the provided retrieved excerpts and abstracts. Never fabricate findings, "
            "citations, or page numbers.\n"
            f"{focus_line}"
            "Return JSON matching the schema with:\n"
            "1. individual_summaries (one per paper_id, with citations)\n"
            "2. themes (theme-wise paper organization)\n"
            "3. common_limitations (recurring research problems/limitations across papers)\n"
            "4. research_gaps (evidence-backed open gaps)\n"
            "5. future_directions (grounded next steps)\n"
            f"6. {review_instruction}\n\n"
            f"{evidence}"
        )

        raw = await self._generate_structured(
            prompt=prompt,
            schema_cls=_LLMResearchAnalysisPayload,
        )
        parsed = _LLMResearchAnalysisPayload.model_validate(raw)

        return ResearchAnalysisResponse(
            individual_summaries=parsed.individual_summaries,
            themes=parsed.themes,
            common_limitations=parsed.common_limitations,
            research_gaps=parsed.research_gaps,
            future_directions=parsed.future_directions,
            literature_review_draft=parsed.literature_review_draft if include_literature_review else "",
            sources=sources,
            model=self.settings.gemini_model,
        )
