# DeepRead

**DeepRead** is a clean, cloud-deployable **Multi-PDF Retrieval-Augmented Generation (RAG)** web app built with **FastAPI**, **React (Vite)**, **ChromaDB** (built-in ONNX `all-MiniLM-L6-v2` embeddings), and **Groq** (via the OpenAI-compatible API, default model: `openai/gpt-oss-120b`).

Upload multiple text-based PDFs in a single session with no login wall, filter which documents to search, and get real-time streamed answers grounded by **inline page-level citations**.

---

## Features (Version 1)
- **Anonymous Sessions & Multi-PDF Scoping:** Auto-generates a `session_id` in `localStorage`; upload multiple PDFs and query all of them or a selected subset.
- **Smart PDF Ingestion:** Page-by-page extraction with PyMuPDF (`pymupdf`), character chunking (`500` chars / `80` overlap), `skipped_pages` reporting on mixed PDFs, SHA-256 deduplication per session, and configurable size/page/session caps.
- **Hybrid Retrieval:** ChromaDB cosine vector search (`hnsw:space: cosine`, thresholded by `MIN_COSINE_SIMILARITY` before merging) combined with `rank-bm25` keyword scoring via Reciprocal Rank Fusion.
- **Grounded Inline Citations:** Streams answers with inline `[1]`, `[2]` references linked to expandable citation cards containing **only** the actually cited chunks (`index`, `doc_id`, `filename`, `page`, `snippet`).
- **Real-Time SSE Streaming:** `POST /chat/stream` emits `token`, `citations`, `done`, and `error` events over `text/event-stream`.
- **Follow-Up Memory & Intent Routing:** In-memory session history (up to 12 turns), standalone query rewriting for follow-ups, batched map-reduce full-document summarization, and honest `out_of_scope` fallbacks (`citations: []`).
- **Safety & Rate Limits:** Per-IP `slowapi` rate limits on upload and chat endpoints, plus configurable `MAX_FILE_SIZE_MB`, `MAX_PAGES_PER_PDF`, `MAX_FILES_PER_SESSION`, and `MAX_QUESTION_LENGTH`.

---

## Known Limitations & Disclosures (Version 1)
- **Text-based PDFs only:** Scanned or image-only PDFs are skipped/rejected (OCR fallback is planned for Version 2).
- **Privacy notice:** Do **not** upload confidential, private, or sensitive documents.
- **Ephemeral storage:** In-memory chat history and local ChromaDB vectors (`./chroma_db`) reset on container restart or redeploy unless a persistent volume is mounted.

---

## Tech Stack
- **Backend (`backend/`):** Python 3.11+, FastAPI, Uvicorn (`--workers 1`), `openai` (`AsyncOpenAI`), ChromaDB (ONNX `DefaultEmbeddingFunction` — no PyTorch or `sentence-transformers`), PyMuPDF, `rank-bm25`, `slowapi`, Pydantic, `python-dotenv`, `python-multipart`
- **Frontend (`frontend/`):** React 18, Vite 6, Fetch API (SSE streaming), CSS3
- **LLM Provider:** Groq (`https://api.groq.com/openai/v1`, default model: `openai/gpt-oss-120b`)

---

## Quick Start (Local)

### 1. Environment Variables
Copy [.env.example](.env.example) into `backend/.env` and set your Groq API key:
```bash
cp .env.example backend/.env
```
Create `frontend/.env` with:
```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

### 2. Backend
```bash
cd backend
python -m venv venv

# Windows PowerShell
.\venv\Scripts\Activate.ps1
# Mac / Linux
# source venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --workers 1
```
API runs at `http://127.0.0.1:8000` (health check: `GET /health`).

### 3. Frontend
```bash
cd frontend
npm install
npm run dev
```
UI runs at `http://localhost:5173` (or `http://127.0.0.1:5173`).

---

## Docker Deployment (Backend)

`backend/Dockerfile` uses `python:3.11-slim`, pre-downloads ChromaDB's ONNX `all-MiniLM-L6-v2` model at build time (no PyTorch or Tesseract), and runs Uvicorn with `--workers 1`.

```bash
cd backend
docker build -t deepread-backend:v1 .
docker run --rm -p 8000:8000 --env-file .env deepread-backend:v1
```

To persist uploaded document vectors across container restarts, mount `/app/chroma_db`:
```bash
docker run --rm -p 8000:8000 --env-file .env -v deepread_chroma:/app/chroma_db deepread-backend:v1
```

For the frontend, run `npm run build` inside `frontend/` and deploy the static `frontend/dist/` folder (setting `VITE_API_BASE_URL` to your deployed backend URL and adding your frontend origin to `ALLOWED_ORIGINS` on the backend).

---

## API Overview (Version 1)
| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Service status & version |
| `POST` | `/documents/upload` | Upload 1+ PDFs (`session_id`, `files[]`); HTTP `200` on partial/full success, `400` if all fail |
| `GET` | `/documents?session_id=...` | List uploaded PDFs in session |
| `DELETE` | `/documents/{doc_id}?session_id=...` | Delete a PDF and purge its vectors |
| `POST` | `/chat/stream` | SSE stream (`token` → `citations` → `done`, or `error`) |
| `DELETE` | `/chat/history?session_id=...` | Clear conversation history without deleting PDFs |

---

## Version 1 Architecture
```text
DeepRead/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, CORS, slowapi, lifespan
│   │   ├── config.py            # Environment settings
│   │   ├── limiter.py           # Shared slowapi Limiter
│   │   ├── schemas.py           # Pydantic models
│   │   ├── routes/              # health.py, documents.py, chat.py
│   │   └── services/            # llm, pdf, vector, retrieval, memory
│   ├── Dockerfile
│   ├── .dockerignore
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── api/client.js        # Session ID, REST helpers, SSE parser
│       ├── components/          # Sidebar, ChatWindow, MessageBubble, CitationCard
│       ├── styles/global.css
│       └── App.jsx
└── .env.example
```

*(Version 2 upgrades — OCR fallback, auth/persistent DB, and PDF preview — live in `SPEC_V2_ADDON.md`.)*
