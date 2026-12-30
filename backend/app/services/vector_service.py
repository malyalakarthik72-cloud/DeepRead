import gc
from pathlib import Path
import threading
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import BASE_DIR, settings
from app.services.pdf_service import ParsedPDF

COLLECTION_NAME = "deepread_chunks"
# Small batches keep peak ONNX embedding RAM low on 512 MB free-tier containers
UPSERT_BATCH_SIZE = 4


def _resolve_persist_dir(raw_dir: str) -> str:
    path = Path(raw_dir)
    if not path.is_absolute():
        path = (BASE_DIR / path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def _build_where(session_id: str, doc_ids: list[str] | None = None) -> dict[str, Any]:
    if doc_ids:
        clean_ids = list(dict.fromkeys(d.strip() for d in doc_ids if d and d.strip()))
        if clean_ids:
            return {
                "$and": [
                    {"session_id": session_id},
                    {"doc_id": {"$in": clean_ids}},
                ]
            }
    return {"session_id": session_id}


def _parse_skipped_pages(raw: Any) -> list[int]:
    if not raw or not isinstance(raw, str):
        return []
    result: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            result.append(int(part))
    return result


class VectorService:
    """ChromaDB wrapper using built-in ONNX all-MiniLM-L6-v2 embeddings and cosine space."""

    def __init__(self, persist_dir: str | None = None, collection_name: str = COLLECTION_NAME) -> None:
        self._persist_dir = settings.chroma_persist_dir if persist_dir is None else persist_dir
        self._collection_name = collection_name
        self._lock = threading.Lock()
        self._client: Any = None
        self._collection: Any = None

    def _get_collection(self) -> Any:
        if self._collection is not None:
            return self._collection
        with self._lock:
            if self._collection is None:
                resolved = _resolve_persist_dir(self._persist_dir)
                self._client = chromadb.PersistentClient(path=resolved)
                embedding_fn = DefaultEmbeddingFunction()
                self._collection = self._client.get_or_create_collection(
                    name=self._collection_name,
                    embedding_function=embedding_fn,
                    metadata={"hnsw:space": "cosine"},
                )
        return self._collection

    def has_file_hash(self, session_id: str, file_hash: str) -> dict[str, Any] | None:
        """Return existing document summary if this file hash is already indexed in the session."""
        collection = self._get_collection()
        result = collection.get(
            where={"$and": [{"session_id": session_id}, {"file_hash": file_hash}]},
            include=["metadatas"],
        )
        metadatas = result.get("metadatas") or []
        if not metadatas:
            return None
        first = metadatas[0]
        return {
            "doc_id": str(first["doc_id"]),
            "filename": str(first["filename"]),
            "page_count": int(first.get("page_count", 0)),
            "chunk_count": len(metadatas),
            "skipped_pages": _parse_skipped_pages(first.get("skipped_pages_csv", "")),
        }

    def list_documents(self, session_id: str) -> list[dict[str, Any]]:
        """List all uploaded documents and chunk counts for a session."""
        collection = self._get_collection()
        result = collection.get(
            where={"session_id": session_id},
            include=["metadatas"],
        )
        metadatas = result.get("metadatas") or []
        docs: dict[str, dict[str, Any]] = {}
        for meta in metadatas:
            if not meta:
                continue
            doc_id = str(meta["doc_id"])
            if doc_id not in docs:
                docs[doc_id] = {
                    "doc_id": doc_id,
                    "filename": str(meta["filename"]),
                    "page_count": int(meta.get("page_count", 0)),
                    "chunk_count": 0,
                    "skipped_pages": _parse_skipped_pages(meta.get("skipped_pages_csv", "")),
                }
            docs[doc_id]["chunk_count"] += 1

        return sorted(docs.values(), key=lambda d: (d["filename"].lower(), d["doc_id"]))

    def count_session_documents(self, session_id: str) -> int:
        return len(self.list_documents(session_id))

    def add_document(self, session_id: str, parsed: ParsedPDF) -> int:
        """Store all chunks of a parsed PDF in ChromaDB scoped to session_id."""
        collection = self._get_collection()
        skipped_csv = ",".join(str(p) for p in parsed.skipped_pages)

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []

        for chunk in parsed.chunks:
            ids.append(f"{session_id}:{parsed.doc_id}:{chunk.chunk_index}")
            documents.append(chunk.text)
            metadatas.append(
                {
                    "session_id": session_id,
                    "doc_id": parsed.doc_id,
                    "filename": parsed.filename,
                    "page": chunk.page,
                    "chunk_index": chunk.chunk_index,
                    "file_hash": parsed.file_hash,
                    "page_count": parsed.page_count,
                    "skipped_pages_csv": skipped_csv,
                }
            )

        for start in range(0, len(ids), UPSERT_BATCH_SIZE):
            end = start + UPSERT_BATCH_SIZE
            collection.add(
                ids=ids[start:end],
                documents=documents[start:end],
                metadatas=metadatas[start:end],
            )
            if len(ids) > UPSERT_BATCH_SIZE * 2:
                gc.collect()

        return len(ids)

    def delete_document(self, session_id: str, doc_id: str) -> bool:
        """Delete all chunks for a document inside a session. Returns True if anything existed."""
        collection = self._get_collection()
        where_filter = {"$and": [{"session_id": session_id}, {"doc_id": doc_id}]}
        existing = collection.get(where=where_filter, include=[])
        if not (existing.get("ids") or []):
            return False
        collection.delete(where=where_filter)
        return True

    def get_chunks(
        self,
        session_id: str,
        doc_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return all stored chunks scoped to session_id (and optional doc_ids)."""
        collection = self._get_collection()
        where_filter = _build_where(session_id, doc_ids)
        result = collection.get(where=where_filter, include=["documents", "metadatas"])
        ids = result.get("ids") or []
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []

        chunks: list[dict[str, Any]] = []
        for cid, text, meta in zip(ids, documents, metadatas):
            if not meta or text is None:
                continue
            chunks.append(
                {
                    "id": str(cid),
                    "text": str(text),
                    "doc_id": str(meta["doc_id"]),
                    "filename": str(meta["filename"]),
                    "page": int(meta["page"]),
                    "chunk_index": int(meta["chunk_index"]),
                }
            )
        chunks.sort(key=lambda c: (c["filename"].lower(), c["doc_id"], c["page"], c["chunk_index"]))
        return chunks

    def query_similar(
        self,
        session_id: str,
        query: str,
        *,
        doc_ids: list[str] | None = None,
        top_k: int = 20,
    ) -> list[dict[str, Any]]:
        """Run cosine vector similarity search scoped to session_id (and optional doc_ids)."""
        if top_k <= 0 or not query.strip():
            return []
        collection = self._get_collection()
        where_filter = _build_where(session_id, doc_ids)
        existing = collection.get(where=where_filter, include=[])
        available = len(existing.get("ids") or [])
        if available == 0:
            return []

        n_results = min(top_k, available)
        result = collection.query(
            query_texts=[query],
            n_results=n_results,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        hits: list[dict[str, Any]] = []
        for cid, text, meta, distance in zip(ids, documents, metadatas, distances):
            if not meta or text is None:
                continue
            dist_val = float(distance)
            hits.append(
                {
                    "id": str(cid),
                    "text": str(text),
                    "doc_id": str(meta["doc_id"]),
                    "filename": str(meta["filename"]),
                    "page": int(meta["page"]),
                    "chunk_index": int(meta["chunk_index"]),
                    "distance": dist_val,
                    "similarity": 1.0 - dist_val,
                }
            )
        return hits


vector_service = VectorService()
