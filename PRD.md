# DeepRead — Product Requirements Document (PRD)

**Product Name:** DeepRead  
**Version:** 1.0 (Core MVP) + 2.0 (Planned Add-On)  
**Status:** Ready for Implementation  
**Owner:** Karthik Malyala

---

## 1. Overview & Problem Statement
Students, researchers, and engineers often work across multiple dense PDFs (papers, documentation, notes, resumes). Basic single-PDF chatbots fall short because they:
- Overwrite previous uploads instead of letting users query across multiple documents at once.
- Return unverified answers without pointing to the exact file and page number.
- Break on follow-up questions (*"Explain the second point"*) that lack standalone context.
- Hide demos behind login walls, creating friction for reviewers, recruiters, and judges.

**DeepRead** solves this with a fast, frictionless, no-login **Multi-PDF RAG** web app that supports document scoping, hybrid search, real-time token streaming, and grounded inline page-level source citations.

---

## 2. Goals & Non-Goals

### Version 1 Goals
- Let users upload multiple text-based PDFs in a single session without creating an account.
- Let users search across **all** uploaded PDFs or filter to a **selected subset**.
- Ground every answer in retrieved chunks and surface exact `filename`, `page`, and `snippet` citations only for the sources actually cited inline (`[1]`, `[2]`).
- Stream responses progressively (SSE) for a responsive chat experience.
- Handle follow-up questions accurately via session chat history and query rewriting.
- Protect the public API key with basic rate limiting, upload/question caps, and a UI warning against uploading sensitive/private documents.
- Stay lean and easy to deploy on cloud platforms (no local LLM server, no external DB, no OCR binary, no PyTorch).

### Version 1 Non-Goals (Deferred to Version 2)
- OCR for scanned or image-only PDFs.
- User accounts, JWT authentication, and persistent cross-device database storage.
- Side-by-side in-browser PDF rendering/highlighting.
- Usage analytics.

---

## 3. Target Users & Primary Use Cases
- **Students & Researchers:** Compare concepts across multiple lecture notes or research papers and verify answers by jumping to the cited page.
- **Job Seekers & Reviewers:** Upload technical documentation or project PDFs and ask targeted questions with zero onboarding friction.
- **Hackathon / Interview Evaluators:** Open a live URL, drop in 2–3 PDFs, and immediately verify grounded RAG retrieval, streaming, and citation quality.

---

## 4. Functional Requirements (Version 1)

| ID | Requirement | Description | Priority |
|---|---|---|---|
| **FR-1** | Anonymous Session Management | Frontend generates a UUID `session_id` stored in `localStorage` and attaches it to every API request. | Must |
| **FR-2** | Multi-PDF Upload & Validation | Accept one or more PDFs per upload within configurable size/page/session caps (`MAX_FILE_SIZE_MB`, `MAX_PAGES_PER_PDF`, `MAX_FILES_PER_SESSION`). Extract text page-by-page with PyMuPDF (`fitz`). Report `skipped_pages` on mixed PDFs (some text pages, some scanned/image-only pages). Deduplicate identical files via SHA-256 content hash per session. Return HTTP `200` on partial or full success (with `errors[]` for failed files) and HTTP `400` only if every uploaded file fails. | Must |
| **FR-3** | Scoped Storage & Deletion | Chunk PDFs with `chunk_size=500` **characters** and `chunk_overlap=80` **characters** (respecting page boundaries) with metadata (`session_id`, `doc_id`, `filename`, `page`, `chunk_index`, `file_hash`). Uploading new files must not overwrite existing files. Users can delete individual PDFs and purge their vectors. | Must |
| **FR-4** | Document Selection Filter | Sidebar lists uploaded PDFs with checkboxes so users can query all PDFs or only selected `doc_id`s. | Must |
| **FR-5** | Hybrid Retrieval | Use ChromaDB configured with cosine distance (`hnsw:space: cosine`) and built-in ONNX `all-MiniLM-L6-v2` embeddings. Threshold on cosine similarity (`>= MIN_COSINE_SIMILARITY`, default `0.30`) **before** RRF merging with BM25 keyword search (`rank-bm25`), scoped strictly to `session_id` and selected `doc_ids`. Return top deduplicated chunks. | Must |
| **FR-6** | Grounded Inline Citations | Number retrieved chunks `[1]`, `[2]`, ..., `[k]` in the prompt context and instruct the LLM to cite sources inline using `[1]`, `[2]`. Parse which indices were actually referenced and return **only those cited chunks** (`{ index, doc_id, filename, page, snippet }`). Return an empty `citations: []` array on `out_of_scope` fallbacks. | Must |
| **FR-7** | Streaming Chat (SSE) | `POST /chat/stream` streams `citations`, `token`, `done`, and `error` events over `text/event-stream`. | Must |
| **FR-8** | Follow-Up Query Rewriting | Store up to the last 10–12 turns per session in memory. When history exists, rewrite follow-up questions into standalone search queries before retrieval. | Must |
| **FR-9** | Intent Routing & Summarization | Route each prompt to `rag_qa`, `summarize`, or `out_of_scope`. `summarize` runs a dedicated batched map-reduce path across **all chunks** of the selected PDFs (not `k=5`). `out_of_scope` returns an honest fallback message with `citations: []` when cosine similarity falls below threshold or context is unrelated. | Should |
| **FR-10** | Clear Chat History | Allow users to reset their session conversation history without deleting uploaded PDFs. | Should |
| **FR-11** | Rate Limiting & Input Caps | Enforce per-IP `slowapi` rate limits on `/documents/upload` and `/chat/stream`, plus configurable caps: `MAX_FILE_SIZE_MB`, `MAX_PAGES_PER_PDF`, `MAX_FILES_PER_SESSION`, and `MAX_QUESTION_LENGTH`. | Must |

---

## 5. Non-Functional Requirements
- **Deployability:** Backend runs in a lean Docker image (`python:3.11-slim`) using ChromaDB's built-in ONNX `all-MiniLM-L6-v2` (no PyTorch, `sentence-transformers`, Tesseract, or MongoDB). Pre-download the ONNX model at Docker build time. Run Uvicorn with a single worker (`--workers 1`). Frontend builds cleanly as a static Vite bundle.
- **Persistence Disclosure:** In-memory chat history and local ChromaDB storage reset on container restart or redeploy unless a persistent volume is mounted.
- **Concurrency & Responsiveness:** Use `AsyncOpenAI` for non-blocking LLM calls and streaming. Offload PyMuPDF parsing, chunking, and embedding/ChromaDB operations to a threadpool (`asyncio.to_thread`) so FastAPI's event loop stays responsive.
- **Security, Privacy & Configuration:** Zero hardcoded secrets. All API keys, model IDs, CORS origins, limits, and base URLs are loaded via environment variables. Display a clear UI notice near the upload area warning users not to upload confidential, private, or sensitive documents.
- **Reliability:** Graceful error handling for malformed PDFs, mixed/zero-text PDFs, duplicate uploads, empty/oversized queries, rate-limit hits, and upstream LLM API failures (emitted via SSE `event: error`).
- **Maintainability:** Clear separation of routes, schemas, and services in `backend/app/`.

---

## 6. User Flow (Version 1)
1. User opens **DeepRead** (no login screen) and sees a brief privacy notice near the upload area.
2. App initializes or restores `session_id` from `localStorage`.
3. User uploads 1 or more text-based PDFs via the sidebar (subject to size, page, and session caps).
4. Uploaded files appear in the sidebar with page counts, any `skipped_pages` notice, and selection checkboxes.
5. User asks a question in the chat window (optionally unchecking files to narrow scope).
6. App streams the answer token-by-token with inline `[1]`, `[2]` references and displays expandable citation cards only for the cited chunks.
7. User asks a follow-up question; backend rewrites it using chat history and retrieves fresh context.
8. User can clear chat history or delete any PDF at any time.

---

## 7. Version 1 Acceptance Criteria
- Uploading 2 different PDFs keeps both active and searchable in the same session.
- Uploading the same PDF twice detects the duplicate via SHA-256 hash without duplicating vectors.
- Uploading a mixed PDF (text + scanned pages) succeeds with HTTP `200` and reports `skipped_pages`; uploading a batch where every file fails returns HTTP `400`.
- Unchecking PDF #1 and querying restricts both retrieved chunks and citations to PDF #2.
- Asking a keyword-specific question matches the right page via hybrid search (cosine vector + BM25).
- Citation cards show **only** the chunks actually cited inline (`[1]`, `[2]`) in the answer.
- Asking for a summary processes all chunks of the selected PDFs via the batched map-reduce path.
- Asking a follow-up question (*"Summarize the second point"*) resolves context from prior turns.
- Asking an unrelated question falls below `MIN_COSINE_SIMILARITY` and returns an honest fallback with `citations: []`.
- Deleting a PDF removes it from `GET /documents` and prevents its chunks from appearing in future answers.
- Exceeding file size, page count, session file count, question length, or rate limits returns a clear error without crashing the server.
- Streaming tokens render progressively in the React UI.

---

## 8. Version 2 Roadmap (Post-V1 Add-On)
Implement only after all Version 1 checkpoints (`CP-0` to `CP-7`) pass:
- **OCR Fallback (`V2.1`):** PyMuPDF → Tesseract OCR fallback for low-text pages, gated behind `ENABLE_OCR=true`.
- **Auth & Persistence (`V2.2`):** JWT signup/login, persistent DB (MongoDB Atlas or PostgreSQL), `user_id`-scoped ChromaDB collections, and a one-click **Demo / Guest Login** button.
- **UX & Ops Polish (`V2.3`):** Drag-and-drop upload progress, side-by-side PDF viewer jumping to cited pages, latency logging, and quick-action summary buttons.