---

### 3. `SPEC_V2_ADDON.md`

```markdown
# DeepRead — Version 2 Add-On Specification

> **Rule:** Do NOT start any task in this file until every Version 1 checkpoint (`CP-0` through `CP-7`) in `CHECKPOINTS.md` is completed, verified, and checked off `[x]`.

## V2.1 — OCR Fallback for Scanned PDFs
- Add `pytesseract`, `Pillow`, and system `tesseract-ocr` to `backend/Dockerfile`.
- Update `pdf_service.py`:
  1. Run PyMuPDF (`fitz`) text extraction first.
  2. If a page yields fewer than ~30 characters of text, render that page as an image and run Tesseract OCR.
  3. Store `extraction_method: "text" | "ocr"` in each chunk's ChromaDB metadata.
- Gate OCR behind `ENABLE_OCR=true` so lightweight deployments can still keep it off.

## V2.2 — Authentication & Persistent Database
- Add user signup/login using JWT (`python-jose`) and password hashing (`passlib[bcrypt]`).
- Add a persistent database (MongoDB Atlas or PostgreSQL) to store:
  - Users
  - Document metadata (`doc_id`, `user_id`, `filename`, `page_count`, `uploaded_at`)
  - Saved chat threads and message history
- Replace anonymous `session_id` vector scoping with strict `user_id` scoping in ChromaDB.
- Add a one-click **Demo / Guest Login** button on the frontend so reviewers and recruiters can test the live deployment without registering.

## V2.3 — UX & Reliability Polish
- Drag-and-drop multi-file upload with per-file progress/status indicators.
- Side-by-side PDF preview panel that jumps to the exact cited page when a citation card is clicked.
- Basic rate limiting (`slowapi`) and structured latency/error logging.
- Quick-action buttons per document (e.g., *Summarize this PDF*, *Key takeaways*).