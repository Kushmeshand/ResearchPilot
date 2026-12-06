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
    """Connection status for a single MCP server managed by the host."""

    name: str
    connected: bool
    tools: list[str] = Field(default_factory=list)
    error: str | None = None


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
    local_pdf_filename: str | None = None
    processing_status: str = "pending"
    processing_error: str | None = None
    total_pages: int | None = None
    chunk_count: int = 0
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
    total_pages: int | None = None
    chunk_count: int = 0
    vector_count: int = 0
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
