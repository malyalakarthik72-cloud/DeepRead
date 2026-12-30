import asyncio
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse

from app.config import settings
from app.limiter import limiter
from app.schemas import (
    DeleteDocumentResponse,
    DocumentInfo,
    DocumentListResponse,
    UploadedDocument,
    UploadErrorItem,
    UploadResponse,
)
from app.services.pdf_service import (
    PDFProcessingError,
    compute_sha256,
    extract_and_chunk_pdf,
)
from app.services.vector_service import vector_service

router = APIRouter(prefix="/documents", tags=["documents"])


def _safe_filename(raw_name: str | None) -> str:
    if not raw_name:
        return "untitled.pdf"
    return Path(raw_name).name or "untitled.pdf"


@router.post("/upload", response_model=UploadResponse)
@limiter.limit(settings.upload_rate_limit)
async def upload_documents(
    request: Request,
    session_id: str = Form(...),
    files: list[UploadFile] = File(...),
):
    sid = session_id.strip()
    if not sid:
        raise HTTPException(status_code=400, detail="session_id is required.")
    if not files:
        raise HTTPException(status_code=400, detail="At least one PDF file is required.")

    max_bytes = settings.max_file_size_mb * 1024 * 1024
    current_count = await asyncio.to_thread(vector_service.count_session_documents, sid)

    uploaded: list[UploadedDocument] = []
    errors: list[UploadErrorItem] = []

    for upload in files:
        filename = _safe_filename(upload.filename)
        try:
            if not filename.lower().endswith(".pdf"):
                errors.append(
                    UploadErrorItem(
                        filename=filename,
                        reason="Only PDF files (.pdf) are supported.",
                    )
                )
                continue

            file_bytes = await upload.read(max_bytes + 1)
            if not file_bytes:
                errors.append(
                    UploadErrorItem(filename=filename, reason="File is empty.")
                )
                continue
            if len(file_bytes) > max_bytes:
                errors.append(
                    UploadErrorItem(
                        filename=filename,
                        reason=f"File exceeds the maximum size of {settings.max_file_size_mb} MB.",
                    )
                )
                continue

            file_hash = compute_sha256(file_bytes)
            existing = await asyncio.to_thread(
                vector_service.has_file_hash, sid, file_hash
            )
            if existing is not None:
                uploaded.append(
                    UploadedDocument(
                        doc_id=existing["doc_id"],
                        filename=existing["filename"],
                        page_count=existing["page_count"],
                        chunk_count=existing["chunk_count"],
                        skipped_pages=existing["skipped_pages"],
                        duplicate=True,
                    )
                )
                continue

            if current_count >= settings.max_files_per_session:
                errors.append(
                    UploadErrorItem(
                        filename=filename,
                        reason=(
                            f"Session file limit reached ({settings.max_files_per_session} PDFs max)."
                        ),
                    )
                )
                continue

            try:
                parsed = await asyncio.to_thread(
                    extract_and_chunk_pdf,
                    file_bytes,
                    filename,
                )
            except PDFProcessingError as exc:
                errors.append(UploadErrorItem(filename=filename, reason=str(exc)))
                continue

            chunk_count = await asyncio.to_thread(
                vector_service.add_document, sid, parsed
            )
            current_count += 1
            uploaded.append(
                UploadedDocument(
                    doc_id=parsed.doc_id,
                    filename=parsed.filename,
                    page_count=parsed.page_count,
                    chunk_count=chunk_count,
                    skipped_pages=parsed.skipped_pages,
                    duplicate=False,
                )
            )
        finally:
            await upload.close()

    payload = UploadResponse(uploaded=uploaded, errors=errors)
    if not uploaded:
        return JSONResponse(status_code=400, content=payload.model_dump())
    return payload


@router.get("", response_model=DocumentListResponse)
async def list_documents(session_id: str = Query(..., min_length=1)) -> DocumentListResponse:
    sid = session_id.strip()
    if not sid:
        raise HTTPException(status_code=400, detail="session_id is required.")
    docs = await asyncio.to_thread(vector_service.list_documents, sid)
    return DocumentListResponse(documents=[DocumentInfo(**doc) for doc in docs])


@router.delete("/{doc_id}", response_model=DeleteDocumentResponse)
async def delete_document(
    doc_id: str,
    session_id: str = Query(..., min_length=1),
) -> DeleteDocumentResponse:
    sid = session_id.strip()
    if not sid:
        raise HTTPException(status_code=400, detail="session_id is required.")
    deleted = await asyncio.to_thread(vector_service.delete_document, sid, doc_id)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail=f"Document '{doc_id}' not found in this session.",
        )
    return DeleteDocumentResponse(deleted=True, doc_id=doc_id)
