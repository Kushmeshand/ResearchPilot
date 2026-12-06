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
    created_at: str
    updated_at: str
