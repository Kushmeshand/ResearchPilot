"""Pydantic request and response schemas for ResearchPilot REST API."""

from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


class ErrorDetail(BaseModel):
    """Structured error body."""

    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseModel):
    """Top-level error response envelope."""

    error: ErrorDetail


class MCPServerStatusSchema(BaseModel):
    """Connection status and safe diagnostics for a single MCP server managed by the host."""

    name: str
    connected: bool
    tools: list[str] = Field(default_factory=list)
    error: str | None = None
    stderr_tail: str | None = None
    command: str | None = None
    module: str | None = None
    uptime_seconds: float | None = None


class HealthResponse(BaseModel):
    """Health-check payload returned by GET /api/health."""

    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    environment: str
    database: Literal["connected", "unavailable"]
    mcp_host: dict[str, MCPServerStatusSchema] = Field(default_factory=dict)


class ResearchProjectCreate(BaseModel):
    """Payload to create a research project."""

    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    research_question: str | None = Field(default=None, max_length=1000)
    status: Literal["active", "completed", "archived"] = Field(default="active")

    @field_validator("title")
    @classmethod
    def strip_non_empty_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title cannot be blank.")
        return cleaned


class ResearchProjectResponse(BaseModel):
    """Serialized research project record."""

    id: int
    title: str
    description: str | None = None
    research_question: str | None = None
    status: str
    created_at: str
    updated_at: str


class PaperCreate(BaseModel):
    """Payload to save a research paper record."""

    project_id: int | None = Field(default=None, ge=1)
    openalex_id: str | None = Field(default=None, max_length=255)
    title: str = Field(..., min_length=1, max_length=500)
    authors: list[str] = Field(default_factory=list)
    publication_year: int | None = Field(default=None, ge=1450, le=2100)
    venue: str | None = Field(default=None, max_length=255)
    doi: str | None = Field(default=None, max_length=255)
    abstract: str | None = Field(default=None, max_length=20000)
    pdf_url: str | None = Field(default=None, max_length=1000)
    volume: str | None = Field(default=None, max_length=50)
    issue: str | None = Field(default=None, max_length=50)
    pages: str | None = Field(default=None, max_length=50)
    local_pdf_filename: str | None = Field(default=None, max_length=255)

    @field_validator("title")
    @classmethod
    def strip_non_empty_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title cannot be blank.")
        return cleaned

    @field_validator("authors")
    @classmethod
    def clean_authors(cls, value: list[str]) -> list[str]:
        return [author.strip() for author in value if author and author.strip()]


class PaperSectionSchema(BaseModel):
    """Extracted logical section from a processed PDF."""

    heading: str
    start_page: int
    end_page: int
    content: str = ""


class PaperResponse(BaseModel):
    """Serialized paper record."""

    id: int
    project_id: int | None = None
    openalex_id: str | None = None
    title: str
    authors: list[str] = Field(default_factory=list)
    publication_year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    pdf_url: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    local_pdf_filename: str | None = None
    processing_status: str = "pending"
    processing_error: str | None = None
    processing_error_code: str | None = None
    retry_after_seconds: float | None = None
    total_pages: int | None = None
    total_chunks: int = 0
    embedded_chunks: int = 0
    chunk_count: int = 0
    embedding_model: str | None = None
    sections: list[PaperSectionSchema] = Field(default_factory=list)
    processed_at: str | None = None
    created_at: str
    updated_at: str


class PaperStatusResponse(BaseModel):
    """Processing and vector-index status for a paper."""

    paper_id: int
    title: str
    local_pdf_filename: str | None = None
    processing_status: str
    processing_error: str | None = None
    processing_error_code: str | None = None
    retry_after_seconds: float | None = None
    total_pages: int | None = None
    total_chunks: int = 0
    embedded_chunks: int = 0
    chunk_count: int = 0
    vector_count: int = 0
    embedding_model: str | None = None
    processed_at: str | None = None


class PaperUploadResponse(BaseModel):
    """Response for multi-PDF upload endpoint."""

    uploaded: list[PaperResponse] = Field(default_factory=list)
    count: int


class PaperProcessResponse(BaseModel):
    """Response returned after processing and indexing a paper."""

    paper: PaperResponse
    vector_count: int


class RetrievedChunkSchema(BaseModel):
    """Source citation metadata for a retrieved ChromaDB document chunk."""

    paper_id: int
    paper_title: str
    page_number: int
    chunk_index: int
    project_id: int | None = None
    similarity_score: float
    excerpt: str


class ToolExecutionRecord(BaseModel):
    """Metadata describing a single MCP tool execution triggered by Gemini."""

    server_name: str
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    success: bool
    error: str | None = None
    round_index: int = Field(ge=1)
    result_preview: Any = None


class ChatRequest(BaseModel):
    """Payload for POST /api/chat."""

    message: str = Field(..., min_length=1, max_length=10000)
    conversation_id: int | None = Field(default=None, ge=1)
    project_id: int | None = Field(default=None, ge=1)
    use_mcp_tools: bool = Field(default=True)
    use_rag: bool = Field(default=True)
    paper_ids: list[int] | None = Field(default=None)
    top_k: int | None = Field(default=None, ge=1, le=20)

    @field_validator("message")
    @classmethod
    def strip_non_empty_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be blank.")
        return cleaned

    @field_validator("paper_ids")
    @classmethod
    def deduplicate_paper_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        deduped: list[int] = []
        for pid in value:
            if pid < 1:
                raise ValueError("paper_ids entries must be positive integers.")
            if pid not in deduped:
                deduped.append(pid)
        return deduped


class ChatResponse(BaseModel):
    """Response returned by POST /api/chat."""

    conversation_id: int
    message_id: int
    reply: str
    model: str
    tool_executions: list[ToolExecutionRecord] = Field(default_factory=list)
    rag_sources: list[RetrievedChunkSchema] = Field(default_factory=list)
    rounds_used: int
    discovered_tools_count: int


class ChatMessageResponse(BaseModel):
    """Persisted conversation message record."""

    id: int
    conversation_id: int
    role: Literal["user", "assistant"]
    content: str
    tool_executions: list[ToolExecutionRecord] = Field(default_factory=list)
    rag_sources: list[RetrievedChunkSchema] = Field(default_factory=list)
    model: str | None = None
    created_at: str


class ConversationSummaryResponse(BaseModel):
    """Summary of a persisted chat conversation."""

    id: int
    project_id: int | None = None
    title: str | None = None
    created_at: str
    updated_at: str


class ConversationDetailResponse(ConversationSummaryResponse):
    """Conversation metadata along with ordered message history."""

    messages: list[ChatMessageResponse] = Field(default_factory=list)


class PaperUpdate(BaseModel):
    """Partial update payload to assign a project or update paper metadata."""

    project_id: int | None = Field(default=None)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    authors: list[str] | None = Field(default=None)
    publication_year: int | None = Field(default=None, ge=1450, le=2100)
    venue: str | None = Field(default=None, max_length=255)
    doi: str | None = Field(default=None, max_length=255)
    abstract: str | None = Field(default=None, max_length=20000)
    pdf_url: str | None = Field(default=None, max_length=1000)
    volume: str | None = Field(default=None, max_length=50)
    issue: str | None = Field(default=None, max_length=50)
    pages: str | None = Field(default=None, max_length=50)


class ResearchSearchRequest(BaseModel):
    """Payload for POST /api/research/search."""

    query: str = Field(default="", max_length=500)
    author: str | None = Field(default=None, max_length=200)
    year: int | None = Field(default=None, ge=1450, le=2100)
    limit: int = Field(default=10, ge=1, le=25)
    page: int = Field(default=1, ge=1, le=100)


class ResearchPaperResult(BaseModel):
    """Normalized OpenAlex search result."""

    openalex_id: str | None = None
    openalex_url: str | None = None
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    publication_year: int | None = None
    doi: str | None = None
    venue: str | None = None
    abstract: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    cited_by_count: int | None = None
    is_open_access: bool = False
    open_access_status: str | None = None
    open_access_pdf_url: str | None = None
    landing_page_url: str | None = None


class ResearchSearchResponse(BaseModel):
    """Response from POST /api/research/search."""

    success: bool
    query: str
    page: int = 1
    limit: int = 10
    total_count: int = 0
    results: list[ResearchPaperResult] = Field(default_factory=list)
    error: str | None = None


class CitationGenerateRequest(BaseModel):
    """Payload for POST /api/citations/generate (supports paper_id or explicit metadata)."""

    paper_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=500)
    authors: list[str] | None = Field(default=None)
    publication_year: int | str | None = Field(default=None)
    venue: str | None = Field(default=None, max_length=255)
    doi: str | None = Field(default=None, max_length=255)
    url: str | None = Field(default=None, max_length=1000)
    volume: str | None = Field(default=None, max_length=50)
    issue: str | None = Field(default=None, max_length=50)
    pages: str | None = Field(default=None, max_length=50)
    styles: list[Literal["ieee", "apa", "mla"]] = Field(
        default_factory=lambda: ["ieee", "apa", "mla"]
    )


class FormattedCitationItem(BaseModel):
    """Citation output for a single style returned by the Citation MCP server."""

    success: bool
    style: str
    citation: str | None = None
    used_fields: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    is_complete: bool = False
    errors: list[str] = Field(default_factory=list)


class CitationGenerateResponse(BaseModel):
    """Response from POST /api/citations/generate."""

    validation: dict[str, Any]
    citations: dict[str, FormattedCitationItem]


class MetadataLookupRequest(BaseModel):
    """Payload for POST /api/citations/lookup-metadata."""

    paper_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=500)
    authors: list[str] | None = Field(default=None)
    publication_year: int | None = Field(default=None, ge=1450, le=2100)
    doi: str | None = Field(default=None, max_length=255)
    source: Literal["auto", "crossref", "openalex"] = Field(default="auto")
    apply_to_paper: bool = Field(default=False)


class MetadataCandidateSummary(BaseModel):
    """Retrieved external metadata record validated against input title/authors."""

    source: Literal["crossref", "openalex"]
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    publication_year: int | None = None
    venue: str | None = None
    doi: str | None = None
    url: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None


class MetadataLookupResponse(BaseModel):
    """Structured result of Crossref/OpenAlex metadata verification and lookup."""

    found: bool
    verified: bool
    status: Literal["matched", "not_found", "verification_failed", "lookup_error"]
    message: str
    source_used: str | None = None
    title_similarity: float | None = None
    author_match: bool | None = None
    filled_fields: list[str] = Field(default_factory=list)
    metadata: MetadataCandidateSummary | None = None
    updated_paper: PaperResponse | None = None
    errors: list[str] = Field(default_factory=list)


class ComparisonRequest(BaseModel):
    """Payload for POST /api/analysis/compare."""

    paper_ids: list[int] = Field(..., min_length=2, max_length=10)

    @field_validator("paper_ids")
    @classmethod
    def validate_unique_paper_ids(cls, value: list[int]) -> list[int]:
        deduped: list[int] = []
        for pid in value:
            if pid < 1:
                raise ValueError("paper_ids entries must be positive integers.")
            if pid not in deduped:
                deduped.append(pid)
        if len(deduped) < 2:
            raise ValueError("Select at least 2 distinct papers to compare.")
        return deduped


class ComparisonPaperRef(BaseModel):
    """Minimal paper header for comparison columns."""

    paper_id: int
    title: str
    publication_year: int | None = None


class ComparisonCell(BaseModel):
    """Comparison value for one paper along one dimension."""

    paper_id: int
    paper_title: str
    value: str
    citations: list[str] = Field(default_factory=list)


class ComparisonDimensionRow(BaseModel):
    """Single row of the structured comparison matrix."""

    dimension: Literal[
        "methodology",
        "sensors",
        "algorithms",
        "datasets",
        "results",
        "limitations",
    ]
    label: str
    entries: list[ComparisonCell]


class ComparisonResponse(BaseModel):
    """Structured paper comparison returned by POST /api/analysis/compare."""

    papers: list[ComparisonPaperRef]
    rows: list[ComparisonDimensionRow]
    summary: str
    sources: list[RetrievedChunkSchema] = Field(default_factory=list)
    model: str


class ResearchAnalysisRequest(BaseModel):
    """Payload for POST /api/analysis/research."""

    paper_ids: list[int] = Field(..., min_length=1, max_length=15)
    focus_topic: str | None = Field(default=None, max_length=300)
    include_literature_review: bool = Field(default=True)

    @field_validator("paper_ids")
    @classmethod
    def validate_unique_analysis_ids(cls, value: list[int]) -> list[int]:
        deduped: list[int] = []
        for pid in value:
            if pid < 1:
                raise ValueError("paper_ids entries must be positive integers.")
            if pid not in deduped:
                deduped.append(pid)
        return deduped


class PaperSummaryItem(BaseModel):
    """Grounded summary for an individual paper."""

    paper_id: int
    paper_title: str
    summary: str
    key_contributions: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)


class ThemeClusterItem(BaseModel):
    """Theme-wise grouping of papers."""

    theme: str
    description: str
    paper_titles: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)


class FindingItem(BaseModel):
    """Grounded limitation, gap, or future research direction."""

    title: str
    description: str
    supporting_papers: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)


class ResearchAnalysisResponse(BaseModel):
    """Grounded synthesis across selected papers."""

    individual_summaries: list[PaperSummaryItem] = Field(default_factory=list)
    themes: list[ThemeClusterItem] = Field(default_factory=list)
    common_limitations: list[FindingItem] = Field(default_factory=list)
    research_gaps: list[FindingItem] = Field(default_factory=list)
    future_directions: list[FindingItem] = Field(default_factory=list)
    literature_review_draft: str = ""
    sources: list[RetrievedChunkSchema] = Field(default_factory=list)
    model: str


class DashboardSummaryResponse(BaseModel):
    """Aggregated workspace overview for the Dashboard page."""

    total_papers: int
    total_projects: int
    total_conversations: int
    status_breakdown: dict[str, int] = Field(default_factory=dict)
    recent_papers: list[PaperResponse] = Field(default_factory=list)
    recent_conversations: list[ConversationSummaryResponse] = Field(default_factory=list)
    projects: list[ResearchProjectResponse] = Field(default_factory=list)
    mcp_host: dict[str, MCPServerStatusSchema] = Field(default_factory=dict)
