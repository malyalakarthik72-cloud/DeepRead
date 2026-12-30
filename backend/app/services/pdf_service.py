from dataclasses import dataclass, field
import hashlib
import uuid

import pymupdf

from app.config import settings

DEFAULT_CHUNK_SIZE = 500
DEFAULT_CHUNK_OVERLAP = 80


class PDFProcessingError(ValueError):
    """Raised when a PDF cannot be parsed or contains no extractable text."""


@dataclass(frozen=True)
class ExtractedChunk:
    text: str
    page: int  # 1-indexed
    chunk_index: int  # 0-indexed within document


@dataclass(frozen=True)
class ParsedPDF:
    doc_id: str
    filename: str
    file_hash: str
    page_count: int
    skipped_pages: list[int] = field(default_factory=list)
    chunks: list[ExtractedChunk] = field(default_factory=list)


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split text into overlapping character chunks without breaking words unnecessarily."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size")

    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    length = len(cleaned)
    snap_window = min(80, chunk_size // 4)

    while start < length:
        end = min(start + chunk_size, length)
        if end < length:
            ws = cleaned.rfind(" ", max(start + 1, end - snap_window), end)
            if ws != -1:
                end = ws

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= length:
            break

        next_start = max(end - chunk_overlap, start + 1)
        if next_start > 0 and cleaned[next_start - 1] != " ":
            ws_forward = cleaned.find(" ", next_start, min(end, next_start + 25))
            if ws_forward != -1:
                next_start = ws_forward + 1
        start = max(next_start, start + 1)

    return chunks


def extract_and_chunk_pdf(
    file_bytes: bytes,
    filename: str,
    *,
    max_pages: int | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> ParsedPDF:
    """Extract text page-by-page from a PDF and chunk within page boundaries."""
    limit_pages = settings.max_pages_per_pdf if max_pages is None else max_pages

    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise PDFProcessingError(f"Could not read PDF file: {exc}") from exc

    try:
        if doc.needs_pass:
            raise PDFProcessingError("Password-protected PDFs are not supported.")

        page_count = doc.page_count
        if page_count == 0:
            raise PDFProcessingError("PDF contains no pages.")
        if page_count > limit_pages:
            raise PDFProcessingError(
                f"PDF exceeds the limit of {limit_pages} pages (found {page_count})."
            )

        skipped_pages: list[int] = []
        chunks: list[ExtractedChunk] = []
        chunk_idx = 0

        for i in range(page_count):
            page_num = i + 1
            page_text = doc.load_page(i).get_text("text") or ""
            page_chunks = chunk_text(
                page_text,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
            )
            if not page_chunks:
                skipped_pages.append(page_num)
                continue

            for piece in page_chunks:
                chunks.append(
                    ExtractedChunk(
                        text=piece,
                        page=page_num,
                        chunk_index=chunk_idx,
                    )
                )
                chunk_idx += 1
    finally:
        doc.close()

    if not chunks:
        raise PDFProcessingError(
            "No extractable text found in PDF. Scanned or image-only PDFs are not supported in Version 1."
        )

    return ParsedPDF(
        doc_id=str(uuid.uuid4()),
        filename=filename,
        file_hash=compute_sha256(file_bytes),
        page_count=page_count,
        skipped_pages=skipped_pages,
        chunks=chunks,
    )
