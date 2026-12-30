# DeepRead — Build Checkpoints

Complete checkpoints strictly in order. Mark `[x]` only after running the verification step.

## Version 1 — Core Multi-PDF RAG App

- [x] **CP-0: Project Scaffold & Environment Setup**
  - Create clean `backend/` and `frontend/` directory structures from `SPEC_V1.md`.
  - Add `backend/requirements.txt` (without `sentence-transformers` or PyTorch), `backend/app/config.py`, and `backend/app/main.py` with CORS and `GET /health`.
  - Initialize Vite React app in `frontend/` with `<title>DeepRead</title>`.
  - **Verify:** Run `uvicorn app.main:app --reload --workers 1` and confirm `GET /health` returns `{"status": "ok", "version": "1.0.0"}`. Confirm `npm run dev` renders the React shell.

- [x] **CP-1: API-Backed LLM Service (`AsyncOpenAI`)**
  - Implement `backend/app/services/llm_service.py` using **`AsyncOpenAI`** (non-blocking) configured with `LLM_API_KEY`, `LLM_BASE_URL` (`https://api.groq.com/openai/v1`), and `LLM_MODEL` (`openai/gpt-oss-120b`).
  - Support both non-streaming completion (`complete()`) and async token streaming (`stream()`).
  - **Verify:** Run a quick async Python test script calling both `complete()` and `stream()` against the configured Groq API key.

- [x] **CP-2: Multi-PDF Ingestion, Limits & Scoped ChromaDB**
  - Implement `pdf_service.py` (PyMuPDF page-by-page extraction + chunking in **characters**: `chunk_size=500`, `chunk_overlap=80`) and `vector_service.py` (ChromaDB built-in ONNX `all-MiniLM-L6-v2` `DefaultEmbeddingFunction` — no PyTorch/`sentence-transformers`).
  - Create the ChromaDB collection with cosine distance (`metadata={"hnsw:space": "cosine"}`).
  - Offload PyMuPDF parsing, chunking, and embedding/ChromaDB calls with `asyncio.to_thread` so the event loop stays responsive.
  - Enforce `MAX_FILE_SIZE_MB`, `MAX_PAGES_PER_PDF`, and `MAX_FILES_PER_SESSION`.
  - Handle SHA-256 duplicate uploads per `session_id` without duplicating vectors.
  - Report `skipped_pages` on mixed PDFs (text + image-only pages).
  - Implement `POST /documents/upload` (HTTP `200` on partial/full success, HTTP `400` only if every file fails), `GET /documents`, and `DELETE /documents/{doc_id}`.
  - **Verify:** Upload 2 distinct PDFs under one `session_id`, re-upload one to verify duplicate handling, test a zero-text PDF (confirm `400` when solo and `200` with `errors[]` when paired with a valid PDF), and confirm deleting one leaves the other intact.

- [x] **CP-3: Hybrid Retrieval, Thresholding & Grounded Inline Citations**
  - Implement `retrieval_service.py` combining ChromaDB cosine vector search and `rank-bm25` keyword search scoped to `session_id` and optional `doc_ids`.
  - Threshold on cosine similarity (`1 - cosine_distance >= MIN_COSINE_SIMILARITY`) **before** RRF merging; return empty `citations: []` if below threshold.
  - Number retrieved chunks `[1]`, `[2]`, ..., `[k]` in the prompt context, instruct the LLM to cite sources inline, and parse/return **only** the cited chunks (`{ index, doc_id, filename, page, snippet }`).
  - **Verify:** With 2 PDFs uploaded, query an exact keyword present only in PDF #2 and confirm only the actually cited chunk(s) from PDF #2 and the right page number are returned. Test an unrelated query and confirm `citations: []`.

- [x] **CP-4: Streaming Chat, Summarize Path, Memory & Rate Limits**
  - Implement `memory_service.py` (in-memory per-session history + follow-up query rewriting when history exists).
  - Implement intent routing (`rag_qa`, `summarize`, `out_of_scope`).
  - Add a dedicated batched map-reduce **`summarize`** path that processes **all chunks** of the selected PDFs (not `k=5`).
  - Add `slowapi` per-IP rate limiting on `/documents/upload` and `/chat/stream`, plus `MAX_QUESTION_LENGTH` validation.
  - Implement `POST /chat/stream` (SSE events: `citations`, `token`, `done`, `error`) and `DELETE /chat/history`.
  - **Verify:** Test `POST /chat/stream` with `curl -N` for Q&A, summarization, follow-up, and out-of-scope fallback; confirm tokens stream incrementally, citations match inline `[1]`/`[2]` references, and oversized questions/rate limits are rejected cleanly.

- [x] **CP-5: DeepRead React Frontend**
  - Build `Sidebar.jsx` (multi-PDF upload, short privacy notice near the upload area: *"Don't upload private or sensitive documents."*, document list with `skipped_pages` notice, selection checkboxes, delete button, clear chat).
  - Build `ChatWindow.jsx`, `MessageBubble.jsx`, and `CitationCard.jsx` (SSE streaming display + inline `[1]`, `[2]` references linked to expandable citation cards showing only actually cited chunks).
  - Wire anonymous `session_id` in `localStorage` and API base URL via `VITE_API_BASE_URL`.
  - **Verify:** Run backend + frontend locally; upload 2 PDFs, ask a cross-document question, verify inline citations match expandable cards, ask a follow-up, filter to 1 PDF, and test summarization.

- [x] **CP-6: Deployment Readiness**
  - Verify `backend/Dockerfile` pre-downloads ChromaDB's ONNX `all-MiniLM-L6-v2` model during `docker build` (no Tesseract, no PyTorch).
  - Confirm `uvicorn` runs with `--workers 1`.
  - Verify CORS (`ALLOWED_ORIGINS`) and production build (`npm run build` in `frontend/`).
  - **Verify:** Docker image builds cleanly, container starts and passes `GET /health`, and `frontend/` builds with zero errors.

- [x] **CP-7: Version 1 End-to-End QA**
  - Test multi-PDF query, single-PDF filter, duplicate upload, mixed/zero-text PDF handling, follow-up rewrite, full-document summarization, out-of-scope fallback (`citations: []`), PDF deletion, input caps, and rate limiting.
  - Update `README.md` with any final run/deploy notes (including ephemeral storage on redeploy and privacy notice).

---

## Optional Bonus (After CP-7 Passes)

- [ ] **CP-8 (Optional CI/CD): Automated Build & Deploy Pipeline**
  - Add a GitHub Actions workflow to build the Docker image, deploy to your cloud host (e.g., AWS), and run a post-deploy check against `GET /health`.

---

## Version 2 Add-On (START ONLY AFTER CP-0 TO CP-7 ARE ALL `[x]`)

- [ ] **CP-V2-1: OCR Fallback** (PyMuPDF → Tesseract fallback gated by `ENABLE_OCR`)
- [ ] **CP-V2-2: Auth & Persistent DB** (JWT login/signup, MongoDB/Postgres, `user_id` vector scoping, Demo/Guest button)
- [ ] **CP-V2-3: UX & Reliability Polish** (Drag-and-drop progress, PDF preview jumping to cited page, latency logs, quick-action summary buttons)