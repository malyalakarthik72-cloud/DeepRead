from dataclasses import dataclass
import re
from typing import Any

from rank_bm25 import BM25Okapi

from app.config import settings
from app.services.vector_service import VectorService, vector_service as default_vector_service

DEFAULT_TOP_K = 8
RRF_K = 60
VECTOR_RRF_WEIGHT = 1.0
BM25_RRF_WEIGHT = 0.5
MIN_CANDIDATE_POOL = 50
SNIPPET_MAX_CHARS = 260

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_BRACKET_GROUP_RE = re.compile(r"[\[\u3010\uff3b](\d+(?:\s*,\s*\d+)*)[\]\u3011\uff3d]")

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can",
        "could", "did", "do", "does", "for", "from", "had", "has", "have", "he",
        "her", "his", "how", "i", "if", "in", "into", "is", "it", "its", "many",
        "may", "me", "might", "more", "most", "much", "my", "no", "not", "of",
        "on", "or", "our", "out", "over", "she", "should", "so", "some", "such",
        "than", "that", "the", "their", "them", "then", "there", "these", "they",
        "this", "those", "through", "to", "too", "under", "up", "us", "very",
        "was", "we", "were", "what", "when", "where", "which", "while", "who",
        "whom", "why", "will", "with", "would", "you", "your",
        "about", "explain", "describe", "tell", "give", "list", "define", "mean",
        "meaning", "people", "someone", "something", "things", "ways", "used",
    }
)

GROUNDED_SYSTEM_PROMPT = (
    "You are DeepRead, a helpful and precise multi-PDF research assistant. "
    "Answer the user's question using ONLY the numbered source excerpts provided below. "
    "The user may phrase their question differently from the headings or exact wording in the PDF — "
    "connect concepts semantically across the excerpts when they genuinely answer the question, "
    "without adding outside facts. "
    "Cite sources inline using standard ASCII square brackets like [1] or [2] (not fullwidth brackets) "
    "immediately after the statements they support. "
    "Only cite numbers that actually appear in the provided excerpts, and do not cite sources you did not use. "
    "If the excerpts truly do not contain enough information to answer the question, state clearly that the answer "
    "was not found in the uploaded documents without guessing or inventing citations."
)


@dataclass(frozen=True)
class RetrievedChunk:
    id: str
    doc_id: str
    filename: str
    page: int
    chunk_index: int
    text: str
    similarity: float
    rrf_score: float


def _tokenize(text: str) -> list[str]:
    tokens = _TOKEN_RE.findall(text.lower())
    filtered = [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]
    return filtered or tokens


def _make_snippet(text: str, max_chars: int = SNIPPET_MAX_CHARS) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    cutoff = cleaned.rfind(" ", 0, max_chars)
    if cutoff <= max_chars // 2:
        cutoff = max_chars
    return cleaned[:cutoff].rstrip(" ,.;:") + "..."


class RetrievalService:
    """Hybrid retrieval combining thresholded cosine vector search with stopword-filtered BM25 via weighted RRF."""

    def __init__(self, vector_store: VectorService | None = None) -> None:
        self._vector_store = vector_store or default_vector_service

    def retrieve(
        self,
        session_id: str,
        query: str,
        *,
        doc_ids: list[str] | None = None,
        top_k: int = DEFAULT_TOP_K,
        min_cosine_similarity: float | None = None,
    ) -> list[RetrievedChunk]:
        clean_query = query.strip()
        if not clean_query or top_k <= 0:
            return []

        threshold = (
            settings.min_cosine_similarity
            if min_cosine_similarity is None
            else min_cosine_similarity
        )

        # 1. Fetch scoped chunks for BM25 and exact pool sizing
        scoped_chunks = self._vector_store.get_chunks(session_id, doc_ids=doc_ids)
        if not scoped_chunks:
            return []

        pool_size = min(max(top_k * 5, MIN_CANDIDATE_POOL), len(scoped_chunks))
        vector_hits = self._vector_store.query_similar(
            session_id,
            clean_query,
            doc_ids=doc_ids,
            top_k=pool_size,
        )

        # 2. Threshold on cosine similarity BEFORE RRF merging
        thresholded_vector = [
            hit for hit in vector_hits if hit["similarity"] >= threshold
        ]
        if not thresholded_vector:
            return []

        eligible_by_id: dict[str, dict[str, Any]] = {
            hit["id"]: hit for hit in thresholded_vector
        }

        # 3. Run stopword-filtered BM25 keyword scoring over the scoped corpus
        query_tokens = _tokenize(clean_query)
        bm25_ranked_ids: list[str] = []
        if query_tokens:
            corpus_tokens = [_tokenize(c["text"]) for c in scoped_chunks]
            bm25 = BM25Okapi(corpus_tokens)
            scores = bm25.get_scores(query_tokens)
            scored_eligible = [
                (chunk["id"], float(score))
                for chunk, score in zip(scoped_chunks, scores)
                if score > 0 and chunk["id"] in eligible_by_id
            ]
            scored_eligible.sort(key=lambda item: item[1], reverse=True)
            bm25_ranked_ids = [cid for cid, _ in scored_eligible]

        # 4. Weighted Reciprocal Rank Fusion (semantic similarity leads; BM25 boosts exact terms)
        rrf_scores: dict[str, float] = {}
        for rank, hit in enumerate(thresholded_vector, start=1):
            cid = hit["id"]
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + VECTOR_RRF_WEIGHT / (RRF_K + rank)

        for rank, cid in enumerate(bm25_ranked_ids, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + BM25_RRF_WEIGHT / (RRF_K + rank)

        ranked_ids = sorted(
            rrf_scores.keys(),
            key=lambda cid: (rrf_scores[cid], eligible_by_id[cid]["similarity"]),
            reverse=True,
        )

        # 5. Deduplicate and return top_k chunks
        results: list[RetrievedChunk] = []
        seen_content: set[tuple[str, int, str]] = set()
        for cid in ranked_ids:
            hit = eligible_by_id[cid]
            dedupe_key = (hit["doc_id"], hit["page"], hit["text"].strip())
            if dedupe_key in seen_content:
                continue
            seen_content.add(dedupe_key)
            results.append(
                RetrievedChunk(
                    id=cid,
                    doc_id=hit["doc_id"],
                    filename=hit["filename"],
                    page=hit["page"],
                    chunk_index=hit["chunk_index"],
                    text=hit["text"],
                    similarity=hit["similarity"],
                    rrf_score=rrf_scores[cid],
                )
            )
            if len(results) >= top_k:
                break

        return results


def format_numbered_context(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for idx, chunk in enumerate(chunks, start=1):
        blocks.append(
            f"[{idx}] (Source: {chunk.filename}, Page {chunk.page})\n{chunk.text}"
        )
    return "\n\n".join(blocks)


def build_rag_messages(
    question: str,
    chunks: list[RetrievedChunk],
    history: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {"role": "system", "content": GROUNDED_SYSTEM_PROMPT}
    ]
    if history:
        messages.extend(history[-6:])

    context_block = format_numbered_context(chunks)
    user_prompt = (
        f"Source excerpts:\n\n{context_block}\n\n"
        f"Question: {question.strip()}\n\n"
        "Answer using only the excerpts above and cite sources inline like [1], [2]."
    )
    messages.append({"role": "user", "content": user_prompt})
    return messages


def extract_cited_indices(answer_text: str, max_index: int) -> list[int]:
    """Extract unique 1-based inline citation indices in first-appearance order."""
    if not answer_text or max_index <= 0:
        return []
    seen: set[int] = set()
    ordered: list[int] = []
    for match in _BRACKET_GROUP_RE.finditer(answer_text):
        for part in match.group(1).split(","):
            idx = int(part.strip())
            if 1 <= idx <= max_index and idx not in seen:
                seen.add(idx)
                ordered.append(idx)
    return ordered


def build_citations(
    answer_text: str,
    chunks: list[RetrievedChunk],
    *,
    snippet_max_chars: int = SNIPPET_MAX_CHARS,
) -> list[dict[str, Any]]:
    """Return citation objects ONLY for chunks actually cited inline in answer_text."""
    cited_indices = extract_cited_indices(answer_text, len(chunks))
    citations: list[dict[str, Any]] = []
    for idx in cited_indices:
        chunk = chunks[idx - 1]
        citations.append(
            {
                "index": idx,
                "doc_id": chunk.doc_id,
                "filename": chunk.filename,
                "page": chunk.page,
                "snippet": _make_snippet(chunk.text, max_chars=snippet_max_chars),
            }
        )
    return citations


retrieval_service = RetrievalService()
