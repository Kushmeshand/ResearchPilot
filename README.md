# ResearchPilot – MCP-Powered AI Research Assistant

ResearchPilot is a modular, AI-powered research assistant built around the **Model Context Protocol (MCP)**. It helps researchers discover relevant literature, process and extract knowledge from research documents, and generate properly formatted, verifiable citations through independent MCP servers orchestrated by a FastAPI backend and React frontend.

---

## Purpose

Modern research workflows require jumping between literature search engines, PDF readers, note-taking tools, and reference managers. **ResearchPilot** unifies these steps into a single assistant architecture where specialized capabilities are cleanly decoupled as standalone MCP servers:

- **Literature Discovery** via a dedicated Research Search MCP Server
- **Document Ingestion & Analysis** via a Document Processing MCP Server
- **Citation Verification & Formatting** via a Citation MCP Server

---

## Planned Architecture

```text
+-------------------------------------------------------------------+
|                     Frontend (React + Vite)                       |
|        Chat Workspace | Document Library | Citation Panel         |
+---------------------------------+---------------------------------+
                                  | HTTP / SSE / WebSocket
                                  v
+-------------------------------------------------------------------+
|                   Backend (Python + FastAPI)                      |
|            REST API | Orchestration | MCP Client Host             |
+-------+-------------------------+-------------------------+-------+
        | MCP                     | MCP                     | MCP
        v                         v                         v
+---------------+       +-------------------+       +---------------+
|   Research    |       |     Document      |       |   Citation    |
| Search Server |       | Processing Server |       |    Server     |
+---------------+       +-------------------+       +---------------+
        |                         |                         |
        +-------------------------+-------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|                       Database & Storage                          |
|      Metadata Database (SQLite/PostgreSQL) | PDFs & Vectors       |
+-------------------------------------------------------------------+
```

### Core Components

1. **Frontend (`frontend/`)**: Interactive web interface built with React and Vite for research queries, PDF uploads, source inspection, and citation management.
2. **Backend API (`backend/app/`)**: FastAPI application handling user requests, session state, and workflow orchestration.
3. **Backend MCP Client (`backend/mcp_client/`)**: Manages connections, tool discovery, and structured tool invocation across all registered MCP servers.
4. **Independent MCP Servers (`mcp_servers/`)**:
   - `research_search/`: Queries academic and web sources for papers, abstracts, and metadata.
   - `document_processing/`: Parses uploaded PDFs/documents, chunks text, and extracts structured content.
   - `citation/`: Normalizes bibliographic metadata and formats citations (BibTeX, APA, IEEE, MLA, etc.).
5. **Database & Storage (`database/`, `storage/`)**: Schema/migrations and local gitignored storage for databases, uploaded documents, and vector indexes.
6. **Documentation (`docs/`)**: Architecture notes, MCP contracts, and development guides.

---

## Technology Stack

- **Frontend**: React, Vite
- **Backend**: Python, FastAPI, Uvicorn, Pydantic
- **Protocol & Agents**: Model Context Protocol (`mcp` Python SDK)
- **Database & Storage**: SQLite (initial) / PostgreSQL, local file & vector storage
- **Tooling & Testing**: Git, GitHub, pytest

---

## Project Structure

```text
ResearchPilot/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   └── services/
│   ├── mcp_client/
│   ├── tests/
│   └── requirements.txt
├── database/
│   ├── migrations/
│   └── seeds/
├── docs/
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── services/
│   └── package.json
├── mcp_servers/
│   ├── citation/
│   │   ├── src/
│   │   └── tests/
│   ├── document_processing/
│   │   ├── src/
│   │   └── tests/
│   └── research_search/
│       ├── src/
│       └── tests/
├── storage/
│   ├── db/
│   ├── uploads/
│   └── vectors/
├── .env.example
├── .gitignore
├── README.md
└── requirements.txt
```

---

## Status

**Stage 1 — Project Initialization:** Repository structure, configuration templates, and initial documentation are in place. Application features will be implemented incrementally in upcoming stages.
