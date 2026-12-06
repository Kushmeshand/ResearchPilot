# ResearchPilot – MCP-Powered AI Research Assistant

ResearchPilot is a full-stack, AI-powered research assistant built around the **Model Context Protocol (MCP)**, **Google Gemini**, **FastAPI**, **ChromaDB**, **SQLite**, and **React + Vite**.

It connects a modern SaaS research workspace to three independent MCP servers over `stdio` (`research_search`, `document_processing`, `citation`) alongside a grounded RAG pipeline over uploaded research PDFs.

---

## Architecture

```text
+-----------------------------------------------------------------------+
|                    Frontend (React + Vite on Vercel)                  |
|  Dashboard | Discovery | Library | AI Chat | Compare | Analysis | Cite|
+-----------------------------------+-----------------------------------+
                                    | HTTPS REST (VITE_API_BASE_URL)
                                    v
+-----------------------------------------------------------------------+
|                ResearchPilot Backend / MCP Host (FastAPI)             |
|   REST API (/api/*) | Gemini-to-MCP Adapter | RAG & Ingestion Engine  |
|   SQLite (Metadata, Projects, Chats) | ChromaDB (Persistent Vectors)  |
+-----------------------------------+-----------------------------------+
                                    | MCPClientManager (stdio)
        +---------------------------+---------------------------+
        v                           v                           v
+---------------+         +-------------------+         +---------------+
|   Research    |         |     Document      |         |   Citation    |
| Search Server |         | Processing Server |         |    Server     |
|  (OpenAlex)   |         |     (PyMuPDF)     |         | IEEE/APA/MLA  |
+---------------+         +-------------------+         +---------------+
```

### Independent MCP Servers (`mcp_servers/`)

1. **Research Search Server (`mcp_servers/research_search/`)** — OpenAlex discovery (`search_papers` with topic/author/year filters, `get_paper_details`, `get_open_access_pdf`).
2. **Document Processing Server (`mcp_servers/document_processing/`)** — PyMuPDF extraction sandboxed to `UPLOAD_DIR` (`read_pdf`, `extract_sections`, `search_document`).
3. **Citation Server (`mcp_servers/citation/`)** — Strict metadata-only validation and formatting without inventing missing values (`generate_ieee_citation`, `generate_apa_citation`, `generate_mla_citation`, `validate_paper_metadata`).

---

## Frontend Pages (`frontend/`)

1. **Dashboard** — Workspace metrics, project management, recent uploads, recent chats, MCP server health, and quick actions.
2. **Research Discovery** — Search OpenAlex by topic, author, and year, inspect abstracts/DOIs/open-access PDFs, and save papers to the library.
3. **Paper Library** — Drag-and-drop multi-PDF upload with progress, MCP extraction & indexing triggers, OCR-required/error status reporting, project assignment, and deletion (removing SQLite record, PDF file, and ChromaDB vectors).
4. **AI Research Chat** — Persistent multi-turn conversations, single/multi-paper RAG filters, inline RAG source citations (paper title + page number), expandable MCP tool execution logs, and insufficient-evidence notices.
5. **Paper Comparison** — Side-by-side structured comparison across methodology, sensors, algorithms, datasets, results, and limitations grounded in retrieved evidence.
6. **Research Analysis** — Individual paper summaries, theme-wise grouping, common limitations, research gaps, future directions, and literature review draft generation with source references.
7. **Citation Manager** — Metadata validation and IEEE, APA, and MLA citation generation via the Citation MCP server with one-click copy.

---

## Backend API Endpoints (`/api`)

- `GET /api/health` — Backend, SQLite, and MCP Host server connection status
- `GET /api/dashboard` — Aggregated workspace metrics and recent activity
- `POST/GET/DELETE /api/projects` — Research project CRUD
- `POST /api/papers/upload` — Multi-PDF upload with extension, `%PDF-` header, and size validation
- `POST /api/papers/{paper_id}/process` — MCP extraction, chunking, Gemini embeddings, and ChromaDB indexing
- `GET /api/papers/{paper_id}/status` — Processing status and vector count
- `POST/GET/PATCH/DELETE /api/papers` — Paper metadata CRUD & project assignment (deletion removes ChromaDB vectors and PDF file)
- `POST /api/research/search`, `GET /api/research/details`, `GET /api/research/open-access` — OpenAlex discovery via MCP
- `POST /api/chat`, `GET /api/chat/conversations`, `GET /api/chat/conversations/{id}` — RAG + Gemini-to-MCP chat and history
- `POST /api/analysis/compare`, `POST /api/analysis/research` — Grounded paper comparison & research synthesis
- `POST /api/citations/generate` — IEEE, APA, and MLA citations via Citation MCP server
- Swagger UI: `/docs` | ReDoc: `/redoc` | OpenAPI JSON: `/openapi.json`

---

## Local Development Setup

### 1. Backend Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` (Vite proxies `/api` to `http://127.0.0.1:8000`).

### 3. Running Tests

```powershell
# Backend & MCP tests
pytest -v

# Frontend production build
cd frontend
npm run build
```

---

## Deployment (Render + Vercel)

### Backend on Render (`render.yaml`)

- **Root Directory**: Repository root
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path**: `/api/health`
- **Required Env Vars**:
  - `GEMINI_API_KEY` (secret, set in Render Dashboard)
  - `GEMINI_MODEL` (e.g., `gemini-3.5-flash-lite`)
  - `GEMINI_EMBEDDING_MODEL` (`gemini-embedding-001`)
  - `FRONTEND_ORIGINS` (your deployed Vercel URL, e.g. `https://research-pilot.vercel.app`)
- **Storage Note**: Render's free tier (`plan: free` in `render.yaml`) uses an **ephemeral filesystem** — uploaded PDFs, SQLite, and ChromaDB data reset on redeploy or spin-down. For persistent storage on Render, upgrade to a paid web service plan with a Persistent Disk mounted (e.g. `/var/data`) and point `DATABASE_URL`, `UPLOAD_DIR`, and `VECTOR_STORE_DIR` to that mount.

### Frontend on Vercel (`frontend/vercel.json`)

- **Root Directory**: `frontend`
- **Framework Preset**: Vite
- **Build Command**: `npm run build`
- **Output Directory**: `dist`
- **Environment Variable**:
  - `VITE_API_BASE_URL` = your deployed Render backend URL (e.g. `https://researchpilot-api.onrender.com`)
