from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    version: str


class UploadedDocument(BaseModel):
    doc_id: str
    filename: str
    page_count: int
    chunk_count: int
    skipped_pages: list[int] = Field(default_factory=list)
    duplicate: bool = False


class UploadErrorItem(BaseModel):
    filename: str
    reason: str


class UploadResponse(BaseModel):
    uploaded: list[UploadedDocument]
    errors: list[UploadErrorItem]


class DocumentInfo(BaseModel):
    doc_id: str
    filename: str
    page_count: int
    chunk_count: int
    skipped_pages: list[int] = Field(default_factory=list)


class DocumentListResponse(BaseModel):
    documents: list[DocumentInfo]


class DeleteDocumentResponse(BaseModel):
    deleted: bool
    doc_id: str


class CitationItem(BaseModel):
    index: int
    doc_id: str
    filename: str
    page: int
    snippet: str


class ChatRequest(BaseModel):
    session_id: str
    question: str
    doc_ids: list[str] | None = None


class ClearHistoryResponse(BaseModel):
    cleared: bool


