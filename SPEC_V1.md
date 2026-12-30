# DeepRead — Version 1 Specification (Core Multi-PDF RAG App)

## Goal
Build and deploy a fast, frictionless **Multi-PDF RAG web app** with **no login wall**, **no MongoDB**, and **no OCR binary dependencies**.

## Architecture Overview
```text
deepread/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, CORS, route registration
│   │   ├── config.py            # Env var loading & settings
│   │   ├── schemas.py           # Pydantic request/response models
│   │   ├── routes/
│   │   │   ├── health.py        # GET /health
│   │   │   ├── documents.py     # Upload, list, delete PDFs
│   │   │   └── chat.py          # SSE streaming chat & clear history
│   │   └── services/
│   │       ├── llm_service.py       # OpenAI-compatible client (chat + streaming)
│   │       ├── pdf_service.py       # PyMuPDF page-by-page extraction + chunking
│   │       ├── vector_service.py    # ChromaDB storage, metadata filtering, delete
│   │       ├── retrieval_service.py # Hybrid search (vector + BM25) & deduplication
│   │       └── memory_service.py    # In-memory session chat history & query rewrite
│   ├── chroma_db/               # Local ChromaDB persistence (gitignored)
│   ├── requirements.txt
│   └── Dockerfile
└── frontend/
    ├── index.html               # <title>DeepRead</title>
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── main.jsx
        ├── App.jsx              # Main layout: sidebar + chat workspace
        ├── api/client.js        # API helpers + SSE stream parser
        ├── components/
        │   ├── Sidebar.jsx      # Multi-PDF upload, doc checkboxes, delete
        │   ├── ChatWindow.jsx   # Message list, empty state, streaming indicator
        │   ├── MessageBubble.jsx# Assistant/user message + expandable citations
        │   └── CitationCard.jsx # Filename, page number, chunk snippet
        └── styles/global.css    # Clean, responsive UI styles

Core Version 1 Features
Anonymous Session & Multi-PDF Scoping

Frontend generates a UUID session_id, persists it in localStorage, and sends it on all API requests.

Users can upload multiple text-based PDFs in the same session.

Extract text page-by-page using PyMuPDF (fitz). Report `skipped_pages` for mixed PDFs (some text pages, some image-only pages). Return HTTP `200` on partial or full success (with `errors[]` for failed files) and HTTP `400` only if every uploaded file fails (e.g., all scanned/image-only with zero extractable text).

Chunk text with chunk_size=500, chunk_overlap=80 (respecting page boundaries so every chunk maps accurately to a single 1-indexed page).

Store chunks in ChromaDB with metadata: session_id, doc_id, filename, page, chunk_index.

Support querying either all PDFs in the session or a selected subset of doc_ids.

Hybrid Retrieval

Retrieve candidate chunks from ChromaDB using vector similarity (all-MiniLM-L6-v2) strictly filtered by session_id (and selected doc_ids when provided).

Run BM25 keyword scoring (rank-bm25) over the same scoped chunks.

Merge/rank results (e.g., Reciprocal Rank Fusion or normalized weighted score), deduplicate, and return the top k chunks (default k=5).

Grounded Answers with Source Citations

System prompt instructs the LLM to answer using only the provided context snippets and to explicitly state when the answer is not found in the uploaded documents.

Return structured citations: { index, doc_id, filename, page, snippet } (only chunks actually cited inline as `[1]`, `[2]`, etc.; `[]` on `out_of_scope`).

Render expandable citation cards below each assistant message in React.

Streaming Responses (SSE)

POST /chat/stream returns text/event-stream.

Emit structured SSE events in order:

event: token — JSON string chunk {"content": "..."}

event: citations — JSON array of only the actually cited chunks (`{ index, doc_id, filename, page, snippet }`, or `[]` on `out_of_scope`)

event: done — JSON object {"intent": "...", "rewritten_query": "..."}

event: error — JSON object {"message": "..."} on failure

Session Chat History & Follow-Up Rewriting

Store conversation turns in memory keyed by session_id (cap at last 10–12 turns per session).

When prior turns exist, run a lightweight LLM rewrite call to convert follow-up questions (e.g., "Explain the second point") into a standalone search query before retrieval.

Lightweight Intent Router

Classify each user request into one of three intents:

rag_qa — Standard question answered from retrieved chunks

summarize — Summary over the selected/uploaded document(s)

out_of_scope — No relevant chunks found (or unrelated question) → return a polite, clear fallback without hallucinating

Deployment Ready

Lean backend/Dockerfile with no Tesseract dependency.

CORS configured from ALLOWED_ORIGINS env var.

Frontend reads VITE_API_BASE_URL.

Minimal Version 1 API Contract
GET /health → { "status": "ok", "version": "1.0.0" }

POST /documents/upload → Multipart form (session_id, files[]) → Returns { "uploaded": [{ "doc_id", "filename", "page_count", "chunk_count", "skipped_pages" }], "errors": [{ "filename", "reason" }] } (HTTP 200 on partial/full success; HTTP 400 only if all files fail)

GET /documents?session_id=... → Returns { "documents": [{ "doc_id", "filename", "page_count", "chunk_count" }] }

DELETE /documents/{doc_id}?session_id=... → Deletes all chunks for that doc_id inside session_id → { "deleted": true, "doc_id": "..." }

POST /chat/stream → Body { "session_id": "...", "question": "...", "doc_ids": ["..."] } → SSE stream (citations, token, done, error)

DELETE /chat/history?session_id=... → Clears chat history for that session → { "cleared": true }