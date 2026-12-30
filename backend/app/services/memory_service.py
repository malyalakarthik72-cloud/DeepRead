import re
import threading

from app.services.llm_service import LLMService, LLMServiceError, llm_service as default_llm_service

MAX_TURNS = 12
REWRITE_HISTORY_MESSAGES = 6

_FOLLOWUP_HINT_RE = re.compile(
    r"\b("
    r"it|its|they|them|their|those|that|this|these|"
    r"he|him|his|she|her|there|"
    r"first|second|third|fourth|fifth|last|next|previous|above|same|other|another|"
    r"more\s+detail|elaborate|expand|clarify|rephrase|simplify|example|examples"
    r")\b",
    re.IGNORECASE,
)

REWRITE_SYSTEM_PROMPT = (
    "You rewrite follow-up questions into standalone search queries for document retrieval. "
    "Use the conversation history only to resolve pronouns, ordinals (like 'the second point'), "
    "or omitted subjects. If the question is already standalone, return it unchanged. "
    "Output ONLY the rewritten standalone query text with no quotes, prefix, or explanation."
)


class MemoryService:
    """Thread-safe in-memory per-session conversation history."""

    def __init__(self, max_turns: int = MAX_TURNS) -> None:
        self._max_messages = max_turns * 2
        self._lock = threading.Lock()
        self._sessions: dict[str, list[dict[str, str]]] = {}

    def get_history(self, session_id: str) -> list[dict[str, str]]:
        with self._lock:
            return [dict(msg) for msg in self._sessions.get(session_id, [])]

    def add_turn(self, session_id: str, user_message: str, assistant_message: str) -> None:
        user_clean = user_message.strip()
        assistant_clean = assistant_message.strip()
        if not user_clean and not assistant_clean:
            return
        with self._lock:
            history = self._sessions.setdefault(session_id, [])
            history.append({"role": "user", "content": user_clean})
            history.append({"role": "assistant", "content": assistant_clean})
            if len(history) > self._max_messages:
                self._sessions[session_id] = history[-self._max_messages :]

    def clear(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)


def needs_rewrite(question: str, history: list[dict[str, str]]) -> bool:
    """Skip expensive LLM rewriting when a question already looks standalone."""
    if not history:
        return False
    clean = question.strip()
    if len(clean.split()) <= 5:
        return True
    return bool(_FOLLOWUP_HINT_RE.search(clean))


async def rewrite_query(
    question: str,
    history: list[dict[str, str]],
    llm: LLMService | None = None,
) -> str:
    """Rewrite a follow-up question into a standalone search query when history exists."""
    clean_question = question.strip()
    if not history or not clean_question:
        return clean_question

    client = llm or default_llm_service
    recent = history[-REWRITE_HISTORY_MESSAGES:]
    history_text = "\n".join(
        f"{msg['role'].capitalize()}: {msg['content']}" for msg in recent
    )
    messages = [
        {"role": "system", "content": REWRITE_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Conversation history:\n{history_text}\n\n"
                f"Follow-up question: {clean_question}\n\n"
                "Standalone search query:"
            ),
        },
    ]

    try:
        rewritten = await client.complete(messages, temperature=0.0, max_tokens=512)
    except LLMServiceError:
        return clean_question

    cleaned = rewritten.strip().strip('"').strip("'")
    return cleaned or clean_question


memory_service = MemoryService()
