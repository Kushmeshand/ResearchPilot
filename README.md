# ResearchPilot – MCP-Powered AI Research Assistant

ResearchPilot is a modular, AI-powered research assistant built around the **Model Context Protocol (MCP)**. It separates REST API orchestration and SQLite persistence from three independent MCP servers communicating over the official Python MCP SDK (`stdio` transport).

---

## Architecture

```text
+-------------------------------------------------------------------+
|                   ResearchPilot Backend (MCP Host)                |
|            FastAPI App | Pydantic Validation | SQLite             |
|                 REST API (/api/health, /projects, /papers)        |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|                 Backend MCP Client (backend/mcp_client)           |
|      MCPClientManager | StdioServerParameters | ClientSession     |
+-------+-------------------------+-------------------------+-------+
        | MCP (stdio)             | MCP (stdio)             | MCP (stdio)
        v                         v                         v
+---------------+       +-------------------+       +---------------+
|   Research    |       |     Document      |       |   Citation    |
| Search Server |       | Processing Server |       |    Server     |
|  (OpenAlex)   |       |     (PyMuPDF)     |       |  (IEEE / APA) |
+---------------+       +-------------------+       +---------------+
```

### Roles & Responsibilities

- **MCP Host (`backend/app/main.py`)**: FastAPI application managing configuration, SQLite initialization, REST routes, Swagger docs, and the `MCPClientManager` lifecycle.
- **MCP Client (`backend/mcp_client/`)**: Dedicated Python MCP client using `mcp.client.stdio.stdio_client` and `mcp.ClientSession` to start servers, discover tools via `list_tools()`, invoke tools via `call_tool()`, handle connection/tool errors, and shut down cleanly.
- **Independent MCP Servers (`mcp_servers/`)**:
  1. **Research Search Server (`mcp_servers/research_search/`)** — OpenAlex discovery via `httpx`:
     - `search_papers`
     - `get_paper_details`
     - `get_open_access_pdf`
  2. **Document Processing Server (`mcp_servers/document_processing/`)** — PyMuPDF PDF extraction restricted to `UPLOAD_DIR`:
     - `read_pdf`
     - `extract_sections`
     - `search_document`
  3. **Citation Server (`mcp_servers/citation/`)** — strict metadata-only citation formatting & validation (never invents missing metadata):
     - `generate_ieee_citation`
     - `generate_apa_citation`
     - `validate_paper_metadata`

### REST Endpoints

- `GET /api/health` — Backend, SQLite, and MCP Host server connection status
- `POST /api/chat` — AI research chat with RAG retrieval (`use_rag`, `paper_ids`, `project_id`, `top_k`) + dynamic MCP tool calling
- `GET /api/chat/conversations`, `GET /api/chat/conversations/{conversation_id}` — Persisted chat history
- `POST /api/projects`, `GET /api/projects`, `GET /api/projects/{project_id}`, `DELETE /api/projects/{project_id}`
- `POST /api/papers/upload` — Upload one or more `.pdf` files with validation and unique safe filenames
- `POST /api/papers/{paper_id}/process` — Extract text/sections via Document Processing MCP server, chunk, embed, and index in ChromaDB
- `GET /api/papers/{paper_id}/status` — Inspect paper processing status (`pending`, `processing`, `completed`, `ocr_required`, `failed`) and ChromaDB vector count
- `POST /api/papers`, `GET /api/papers`, `GET /api/papers/{paper_id}`, `DELETE /api/papers/{paper_id}` (deletion also removes ChromaDB vectors and local PDF)
- Swagger UI: `/docs` | ReDoc: `/redoc` | OpenAPI JSON: `/openapi.json`

---

## PDF Ingestion & RAG Pipeline

1. **Upload (`POST /api/papers/upload`)**: Validates `.pdf` extension, `%PDF-` header, and size limit (`MAX_UPLOAD_SIZE_MB`), writes files with UUID-prefixed names under `UPLOAD_DIR`, and creates `pending` records in SQLite.
2. **MCP Extraction & Chunking (`POST /api/papers/{paper_id}/process`)**: Reuses the `document_processing` MCP server (`read_pdf`, `extract_sections`) via `MCPClientManager`. Detects empty/scanned PDFs (`ocr_required`), extracts metadata/sections, and splits pages into overlapping chunks (`CHUNK_SIZE_CHARS`, `CHUNK_OVERLAP_CHARS`) preserving `paper_id`, `paper_title`, `page_number`, `chunk_index`, and `project_id`.
3. **Gemini Embeddings & ChromaDB Storage**: Generates batch embeddings with `GEMINI_EMBEDDING_MODEL` (`gemini-embedding-001` by default, configurable in `.env`) and upserts into persistent local ChromaDB (`VECTOR_STORE_DIR`), deleting prior vectors for `paper_id` first to prevent duplicate indexing.
4. **Grounded RAG Retrieval (`POST /api/chat`)**: Embeds the user question (`RETRIEVAL_QUERY`), queries ChromaDB filtered by `paper_ids` or `project_id`, injects retrieved excerpts with paper title and page number into Gemini's prompt, and returns grounded answers with `rag_sources`.

---

## Technology Stack

- **Backend**: Python 3.11+, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, HTTPX
- **AI / LLM & Embeddings**: Google GenAI SDK (`google-genai`) with dynamic MCP tool-calling adapter and configurable embeddings (`gemini-embedding-001`)
- **Vector Store**: Persistent local ChromaDB (`chromadb`)
- **MCP**: Official Python MCP SDK (`mcp` v2.x, `MCPServer` + `ClientSession` over `stdio`)
- **PDF Processing**: PyMuPDF (`pymupdf`)
- **Database**: SQLite (`sqlite3`)
- **Testing**: `pytest`, `pytest-asyncio`, FastAPI `TestClient`

---

## Local Setup & Startup Commands

### 1. Create and Activate Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Environment (Optional)

Copy `.env.example` to `.env` if you want custom settings (defaults work out of the box):

```powershell
Copy-Item .env.example .env
```

### 3. Run the FastAPI Backend (MCP Host)

```powershell
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Then open Swagger UI at `http://127.0.0.1:8000/docs` or check health at `http://127.0.0.1:8000/api/health`.

### 4. Run Any MCP Server Independently (stdio)

```powershell
python -m mcp_servers.research_search.src.server
python -m mcp_servers.document_processing.src.server
python -m mcp_servers.citation.src.server
```

### 5. Run the Test Suite

```powershell
pytest -v
```

---

## Project Structure

```text
ResearchPilot/
├── backend/
│   ├── app/
│   │   ├── api/routes/         # FastAPI REST endpoints (health, projects, papers)
│   │   ├── core/               # Settings, SQLite init/health, exception handlers
│   │   ├── models/             # Pydantic request/response schemas
│   │   ├── services/           # SQLite repositories
│   │   └── main.py             # FastAPI app entry point & MCP Host lifespan
│   ├── mcp_client/             # Official MCP SDK stdio client manager
│   ├── tests/                  # Backend & MCP stdio integration tests
│   └── requirements.txt
├── database/
│   ├── migrations/
│   └── seeds/
├── docs/
├── frontend/                   # React + Vite (initial scaffold)
├── mcp_servers/
│   ├── citation/               # Citation MCP server + unit tests
│   ├── document_processing/    # Document Processing MCP server + unit tests
│   └── research_search/        # Research Search MCP server + unit tests
├── storage/                    # Local gitignored DB & uploaded PDFs
├── .env.example
├── .gitignore
├── pytest.ini
├── README.md
└── requirements.txt
```

---

## Status

- **Stage 1**: Project initialization and GitHub setup — completed.
- **Stage 2**: FastAPI backend, SQLite persistence, three independent MCP servers, Python MCP Host/Client, and automated tests — completed.
- **Stage 3**: Google Gemini (`google-genai`) integration, dynamic Gemini-to-MCP tool-calling adapter, `POST /api/chat`, and SQLite conversation history — completed.
- **Stage 4**: Multi-PDF upload, MCP-based extraction, page-preserving chunking, Gemini embeddings, persistent ChromaDB vector storage, and grounded RAG pipeline — completed.
