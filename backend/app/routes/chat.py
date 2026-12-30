import asyncio
from collections.abc import AsyncIterator
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.config import settings
from app.limiter import limiter
from app.schemas import ChatRequest, ClearHistoryResponse
from app.services.llm_service import LLMServiceError, llm_service
from app.services.memory_service import memory_service, needs_rewrite, rewrite_query
from app.services.retrieval_service import (
    DEFAULT_TOP_K,
    build_citations,
    build_rag_messages,
    retrieval_service,
)
from app.services.vector_service import vector_service

router = APIRouter(prefix="/chat", tags=["chat"])

SUMMARY_BATCH_CHAR_LIMIT = 9000
MAX_REDUCE_INPUT_CHARS = 12000
SUMMARY_CONCURRENCY = 1
WEAK_RETRIEVAL_SIMILARITY = 0.30

INTENT_CLASSIFIER_PROMPT = (
    "You route user messages for DeepRead, a Multi-PDF RAG chatbot. "
    "The user has uploaded PDF document(s). Classify the message into EXACTLY ONE lowercase word:\n"
    "- 'assistant_help': greetings, thanks, small talk, or questions about what the assistant itself "
    "can do (e.g., 'hi', 'hello', 'how can you help me?', 'what can you do?', 'who are you?', 'thanks').\n"
    "- 'summarize': asking for a whole-document summary, overview, main idea, gist, explanation, "
    "breakdown, or general understanding of what the uploaded PDF(s) say "
    "(e.g., 'what is this PDF essentially saying?', 'break this down', 'help me understand these notes').\n"
    "- 'out_of_scope': unrelated general-knowledge questions (e.g., recipes, sports, weather, trivia) "
    "or specific factual questions unrelated to summarizing the uploaded file(s).\n"
    "Reply with ONLY one word: assistant_help, summarize, or out_of_scope."
)

_GREETING_RE = re.compile(
    r"^\s*("
    r"hi|hello|hey|yo|sup|good\s+(?:morning|afternoon|evening)|"
    r"thanks|thank\s+you|thx|bye|goodbye|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|how\s+can\s+you\s+help(?:\s+me)?|help"
    r")[!?. ]*$",
    re.IGNORECASE,
)

_SUMMARY_INTENT_RE = re.compile(
    r"\b("
    r"summarize|summarise|summary|overview|tl;?dr|recap|"
    r"key\s+takeaways|main\s+points|main\s+topics|executive\s+summary|"
    r"what\s+is\s+(?:this|the)\s+(?:document|pdf|file|unit|chapter|paper|notes)\s+about|"
    r"what\s+are\s+the\s+(?:main|key)\s+(?:topics|concepts|ideas|takeaways)|"
    r"give\s+me\s+(?:a\s+)?(?:brief|short|quick)\s+(?:summary|overview)"
    r")\b",
    re.IGNORECASE,
)
_SPECIFIC_REF_RE = re.compile(
    r"\b("
    r"first|second|third|fourth|fifth|last|above|previous|"
    r"(?:that|this|the)\s+(?:point|item|paragraph|section|answer|response|topic)|"
    r"page\s+\d+"
    r")\b",
    re.IGNORECASE,
)

_EXHAUSTIVE_DOC_RE = re.compile(
    r"\b("
    r"(?:list|extract|find|show|give|collect|pull)\s+(?:me\s+)?(?:every|all)(?:\s+single)?|"
    r"(?:every|all)(?:\s+single)?\s+(?:definition|definitions|term|terms|policy|policies|concept|concepts|"
    r"formula|formulas|theorem|theorems|rule|rules|example|examples|threat|threats|attack|attacks|"
    r"control|controls|key\s+terms|acronyms|abbreviations|headings|topics|sections|questions)|"
    r"in\s+the\s+(?:entire|whole|full)\s+(?:pdf|document|file|notes|unit|chapter|paper)"
    r")\b",
    re.IGNORECASE,
)

MAP_SUMMARY_PROMPT = (
    "Summarize the following document excerpts faithfully and concisely. "
    "Preserve key concepts, facts, figures, and document names. "
    "Do not add outside knowledge."
)

REDUCE_SUMMARY_PROMPT = (
    "You are DeepRead. Synthesize the provided document notes into a clear, well-structured summary "
    "using only the given content. Highlight key themes and important details per document when multiple "
    "files are present. Use concise bullet points and do not invent information."
)

MAP_EXTRACT_PROMPT = (
    "Extract EVERY item from the excerpts below that matches the user's request. "
    "Include the document name and page number next to each extracted item (e.g., `(filename.pdf, p. 4)`). "
    "Do NOT summarize away items or omit details, and do NOT invent anything outside the excerpts. "
    "If a batch contains no matching items, reply with exactly: NONE"
)

REDUCE_EXTRACT_PROMPT = (
    "You are DeepRead. Merge and deduplicate ALL extracted items below into one complete, clean, "
    "well-organized response matching the user's request (use a concise Markdown table with Term, "
    "Definition / Details, and Page columns when appropriate). Keep every unique item, preserve page "
    "references verbatim, and do NOT add outside knowledge."
)

OUT_OF_SCOPE_MESSAGE = (
    "I couldn't find relevant information for that question in the selected PDF(s). "
    "Try rephrasing your question, selecting different documents, or asking about topics covered in your uploads."
)

NO_DOCS_SUMMARY_MESSAGE = (
    "No uploaded PDFs match your current selection. "
    "Upload a PDF or select at least one document in the sidebar to generate a summary."
)


def _sse_event(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def classify_intent(question: str) -> Literal["summarize", "extract", "rag_qa"]:
    """Fast regex path: route full-doc summaries and exhaustive extractions to map-reduce."""
    if _SPECIFIC_REF_RE.search(question):
        return "rag_qa"
    if _EXHAUSTIVE_DOC_RE.search(question):
        return "extract"
    if _SUMMARY_INTENT_RE.search(question):
        return "summarize"
    return "rag_qa"


def _build_help_message(filenames: list[str]) -> str:
    unique = sorted(set(filenames))
    if not unique:
        return (
            "I'm **DeepRead**, your multi-PDF research assistant! Upload one or more text-based PDFs "
            "in the sidebar, and I can:\n"
            "- Answer questions grounded strictly in your PDFs with clickable page citations\n"
            "- Summarize entire documents or compare ideas across multiple files\n"
            "- Handle follow-up questions using our conversation context"
        )
    if len(unique) == 1:
        doc_line = f"your uploaded PDF (**{unique[0]}**)"
    else:
        doc_line = f"your **{len(unique)} selected PDFs**"
    return (
        f"I'm **DeepRead**, and I'm ready to help you work through {doc_line}! You can ask me to:\n"
        "- **Answer specific questions** — e.g., explain a concept, definition, or example with page-level citations\n"
        "- **Summarize or break down** the whole document in plain language\n"
        "- **Ask follow-ups** — like *\"Explain that more simply\"* or *\"Tell me more about the second point\"*"
    )


def is_greeting_or_help(question: str) -> bool:
    return bool(_GREETING_RE.match(question.strip()))


async def classify_weak_query_intent(
    question: str,
    filenames: list[str],
) -> Literal["assistant_help", "summarize", "out_of_scope"]:
    """LLM fallback when vector retrieval is empty or weak — avoids regex whack-a-mole."""
    file_list = ", ".join(sorted(set(filenames))) if filenames else "uploaded PDFs"
    messages = [
        {"role": "system", "content": INTENT_CLASSIFIER_PROMPT},
        {
            "role": "user",
            "content": f"Uploaded file(s): {file_list}\nUser message: {question.strip()}",
        },
    ]
    try:
        raw = await llm_service.complete(messages, temperature=0.0, max_tokens=256)
    except LLMServiceError:
        return "out_of_scope"
    cleaned = raw.strip().lower()
    if "assistant_help" in cleaned:
        return "assistant_help"
    if "summarize" in cleaned:
        return "summarize"
    return "out_of_scope"


def _batch_chunks(chunks: list[dict[str, Any]], max_chars: int = SUMMARY_BATCH_CHAR_LIMIT) -> list[str]:
    batches: list[str] = []
    current_parts: list[str] = []
    current_len = 0

    for chunk in chunks:
        entry = f"[{chunk['filename']}, Page {chunk['page']}]\n{chunk['text']}"
        entry_len = len(entry) + 2
        if current_parts and current_len + entry_len > max_chars:
            batches.append("\n\n".join(current_parts))
            current_parts = [entry]
            current_len = entry_len
        else:
            current_parts.append(entry)
            current_len += entry_len

    if current_parts:
        batches.append("\n\n".join(current_parts))
    return batches


async def _map_reduce_summary_stream(
    question: str,
    chunks: list[dict[str, Any]],
    *,
    mode: Literal["summarize", "extract"] = "summarize",
) -> AsyncIterator[tuple[Literal["status", "token"], str]]:
    """Batched map-reduce pass across ALL scoped chunks with live status updates."""
    batches = _batch_chunks(chunks)
    total_chunks = len(chunks)
    map_prompt = MAP_EXTRACT_PROMPT if mode == "extract" else MAP_SUMMARY_PROMPT
    reduce_prompt = REDUCE_EXTRACT_PROMPT if mode == "extract" else REDUCE_SUMMARY_PROMPT
    map_max_tokens = 1024
    action_word = "Extracting" if mode == "extract" else "Summarizing"

    if len(batches) == 1:
        yield ("status", f"Reading all {total_chunks} chunks — drafting response...")
        messages = [
            {"role": "system", "content": reduce_prompt},
            {
                "role": "user",
                "content": f"Document content:\n\n{batches[0]}\n\nUser request: {question}",
            },
        ]
        async for token in llm_service.stream(
            messages, temperature=0.1 if mode == "extract" else 0.2
        ):
            yield ("token", token)
        return

    # Map phase: sequential (TPM-safe) with real per-batch progress updates
    partials: list[str] = []
    processed_chunks = 0
    approx_per_batch = max(1, total_chunks // len(batches))
    for idx, batch in enumerate(batches, start=1):
        end_chunk = total_chunks if idx == len(batches) else min(total_chunks, processed_chunks + approx_per_batch)
        yield (
            "status",
            f"{action_word} batch {idx}/{len(batches)} (~{end_chunk} of {total_chunks} chunks read)...",
        )
        user_content = (
            f"User request: {question}\n\nBatch {idx}/{len(batches)}:\n\n{batch}"
            if mode == "extract"
            else f"Batch {idx}/{len(batches)}:\n\n{batch}"
        )
        result = await llm_service.complete(
            [
                {"role": "system", "content": map_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=0.0 if mode == "extract" else 0.1,
            max_tokens=map_max_tokens,
        )
        processed_chunks = end_chunk
        if result and not (mode == "extract" and result.strip().upper() == "NONE"):
            partials.append(f"Part {idx}:\n{result}")

    if not partials and mode == "extract":
        yield ("token", "No items matching your request were found across the selected PDF(s).")
        return

    combined = "\n\n".join(partials)

    # Secondary reduce pass if combined notes are still very large
    reduce_round = 1
    while len(combined) > MAX_REDUCE_INPUT_CHARS and len(partials) > 1:
        yield ("status", f"Merging {len(partials)} batch notes (pass {reduce_round})...")
        groups: list[str] = []
        group: list[str] = []
        group_len = 0
        for part in partials:
            if group and group_len + len(part) > SUMMARY_BATCH_CHAR_LIMIT:
                groups.append("\n\n".join(group))
                group = [part]
                group_len = len(part)
            else:
                group.append(part)
                group_len += len(part)
        if group:
            groups.append("\n\n".join(group))

        next_partials: list[str] = []
        for g in groups:
            res = await llm_service.complete(
                [
                    {"role": "system", "content": map_prompt},
                    {
                        "role": "user",
                        "content": f"User request: {question}\n\n{g}" if mode == "extract" else g,
                    },
                ],
                temperature=0.0 if mode == "extract" else 0.1,
                max_tokens=map_max_tokens,
            )
            if res:
                next_partials.append(res)
        if len(next_partials) >= len(partials):
            break
        partials = next_partials
        combined = "\n\n".join(partials)
        reduce_round += 1

    yield ("status", f"Synthesizing all {total_chunks} chunks into final answer...")
    reduce_messages = [
        {"role": "system", "content": reduce_prompt},
        {
            "role": "user",
            "content": f"Notes to synthesize:\n\n{combined}\n\nUser request: {question}",
        },
    ]
    async for token in llm_service.stream(
        reduce_messages, temperature=0.1 if mode == "extract" else 0.2
    ):
        yield ("token", token)


@router.post("/stream")
@limiter.limit(settings.chat_rate_limit)
async def chat_stream(request: Request, payload: ChatRequest) -> StreamingResponse:
    sid = payload.session_id.strip()
    question = payload.question.strip()

    if not sid:
        raise HTTPException(status_code=400, detail="session_id is required.")
    if not question:
        raise HTTPException(status_code=400, detail="question is required.")
    if len(question) > settings.max_question_length:
        raise HTTPException(
            status_code=400,
            detail=f"Question exceeds the maximum length of {settings.max_question_length} characters.",
        )

    doc_ids = payload.doc_ids if payload.doc_ids else None

    async def event_generator() -> AsyncIterator[str]:
        history = memory_service.get_history(sid)
        rewritten_query = question
        intent: Literal["rag_qa", "summarize", "extract", "out_of_scope", "assistant_help"] = "rag_qa"
        full_answer_parts: list[str] = []
        citations: list[dict[str, Any]] = []

        try:
            # Instant friendly response for greetings / "How can you help me?"
            if is_greeting_or_help(question):
                scoped_docs = await asyncio.to_thread(vector_service.list_documents, sid)
                if doc_ids:
                    id_set = set(doc_ids)
                    scoped_docs = [d for d in scoped_docs if d["doc_id"] in id_set]
                help_text = _build_help_message([d["filename"] for d in scoped_docs])
                yield _sse_event("token", {"content": help_text})
                yield _sse_event("citations", [])
                yield _sse_event(
                    "done",
                    {"intent": "assistant_help", "rewritten_query": rewritten_query},
                )
                return

            detected_intent = classify_intent(question)

            if detected_intent in ("summarize", "extract"):
                intent = detected_intent
                all_chunks = await asyncio.to_thread(
                    vector_service.get_chunks, sid, doc_ids
                )
                if not all_chunks:
                    intent = "out_of_scope"
                    yield _sse_event("token", {"content": NO_DOCS_SUMMARY_MESSAGE})
                    yield _sse_event("citations", [])
                    yield _sse_event(
                        "done",
                        {"intent": intent, "rewritten_query": rewritten_query},
                    )
                    return

                yield _sse_event(
                    "status",
                    {"message": f"Loaded {len(all_chunks)} chunks — preparing full-document scan..."},
                )
                async for kind, text in _map_reduce_summary_stream(
                    question, all_chunks, mode=detected_intent
                ):
                    if kind == "status":
                        yield _sse_event("status", {"message": text})
                    else:
                        full_answer_parts.append(text)
                        yield _sse_event("token", {"content": text})

                full_answer = "".join(full_answer_parts).strip()
                if full_answer:
                    memory_service.add_turn(sid, question, full_answer)

                yield _sse_event("citations", [])
                yield _sse_event(
                    "done",
                    {"intent": intent, "rewritten_query": rewritten_query},
                )
                return

            # Only invoke the LLM query rewriter when the question looks like a follow-up
            if needs_rewrite(question, history):
                yield _sse_event("status", {"message": "Understanding follow-up context..."})
                rewritten_query = await rewrite_query(question, history)

            scoped_docs = await asyncio.to_thread(vector_service.list_documents, sid)
            if doc_ids:
                id_set = set(doc_ids)
                scoped_docs = [d for d in scoped_docs if d["doc_id"] in id_set]
            total_chunks = sum(d["chunk_count"] for d in scoped_docs)
            pdf_count = len(scoped_docs)
            if total_chunks > 0:
                pdf_label = "PDF" if pdf_count == 1 else "PDFs"
                yield _sse_event(
                    "status",
                    {"message": f"Searching {total_chunks} chunks across {pdf_count} {pdf_label}..."},
                )
            else:
                yield _sse_event("status", {"message": "Checking uploaded PDFs..."})

            chunks = await asyncio.to_thread(
                retrieval_service.retrieve,
                sid,
                rewritten_query,
                doc_ids=doc_ids,
                top_k=DEFAULT_TOP_K,
            )

            # If retrieval is empty or weak, ask the LLM whether this is a broad/meta question
            top_sim = max((c.similarity for c in chunks), default=0.0)
            is_weak_hit = (not chunks) or (len(chunks) <= 2 and top_sim < WEAK_RETRIEVAL_SIMILARITY)
            if is_weak_hit and not _SPECIFIC_REF_RE.search(question) and scoped_docs:
                yield _sse_event("status", {"message": "Analyzing question intent..."})
                fallback_intent = await classify_weak_query_intent(
                    question, [d["filename"] for d in scoped_docs]
                )
                if fallback_intent == "assistant_help":
                    help_text = _build_help_message([d["filename"] for d in scoped_docs])
                    yield _sse_event("token", {"content": help_text})
                    yield _sse_event("citations", [])
                    yield _sse_event(
                        "done",
                        {"intent": "assistant_help", "rewritten_query": rewritten_query},
                    )
                    return
                if fallback_intent == "summarize":
                    all_chunks = await asyncio.to_thread(
                        vector_service.get_chunks, sid, doc_ids
                    )
                    if all_chunks:
                        intent = "summarize"
                        async for kind, text in _map_reduce_summary_stream(
                            question, all_chunks, mode="summarize"
                        ):
                            if kind == "status":
                                yield _sse_event("status", {"message": text})
                            else:
                                full_answer_parts.append(text)
                                yield _sse_event("token", {"content": text})
                        full_answer = "".join(full_answer_parts).strip()
                        if full_answer:
                            memory_service.add_turn(sid, question, full_answer)
                        yield _sse_event("citations", [])
                        yield _sse_event(
                            "done",
                            {"intent": intent, "rewritten_query": rewritten_query},
                        )
                        return

            if not chunks:
                intent = "out_of_scope"
                yield _sse_event("token", {"content": OUT_OF_SCOPE_MESSAGE})
                yield _sse_event("citations", [])
                yield _sse_event(
                    "done",
                    {"intent": intent, "rewritten_query": rewritten_query},
                )
                return

            yield _sse_event(
                "status",
                {"message": f"Read {len(chunks)} of {total_chunks} relevant chunks — generating answer..."},
            )
            messages = build_rag_messages(question, chunks, history=history)
            async for token in llm_service.stream(messages, temperature=0.2):
                full_answer_parts.append(token)
                yield _sse_event("token", {"content": token})

            full_answer = "".join(full_answer_parts).strip()
            citations = build_citations(full_answer, chunks)
            if full_answer and citations:
                memory_service.add_turn(sid, question, full_answer)

            yield _sse_event("citations", citations)
            yield _sse_event(
                "done",
                {"intent": intent, "rewritten_query": rewritten_query},
            )
        except LLMServiceError as exc:
            yield _sse_event("error", {"message": str(exc)})
        except Exception as exc:
            yield _sse_event("error", {"message": f"Chat request failed: {exc}"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/history", response_model=ClearHistoryResponse)
async def clear_history(session_id: str = Query(..., min_length=1)) -> ClearHistoryResponse:
    sid = session_id.strip()
    if not sid:
        raise HTTPException(status_code=400, detail="session_id is required.")
    memory_service.clear(sid)
    return ClearHistoryResponse(cleared=True)
