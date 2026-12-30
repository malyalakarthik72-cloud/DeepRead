import { useEffect, useRef, useState } from "react";
import MessageBubble from "./MessageBubble.jsx";

const MAX_QUESTION_LENGTH = 1000;

export default function ChatWindow({
  messages,
  documents,
  selectedDocIds,
  isStreaming,
  theme,
  sidebarOpen,
  composerDraft,
  onToggleTheme,
  onToggleSidebar,
  onEditPrompt,
  onAskAbout,
  onSend,
  onStop,
}) {
  const [input, setInput] = useState("");
  const endRef = useRef(null);
  const textareaRef = useRef(null);

  useEffect(() => {
    if (!composerDraft) return;
    setInput(composerDraft.text);
    requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (el) {
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }
    });
  }, [composerDraft]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isStreaming]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  const hasDocs = documents.length > 0;
  const hasSelection = selectedDocIds.length > 0;
  const canAsk = hasDocs && hasSelection && !isStreaming;
  const overLimit = input.trim().length > MAX_QUESTION_LENGTH;

  const submitQuestion = (raw) => {
    const trimmed = raw.trim();
    if (!trimmed || !canAsk || trimmed.length > MAX_QUESTION_LENGTH) return;
    onSend(trimmed);
    setInput("");
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    submitQuestion(input);
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitQuestion(input);
    }
  };

  const scopeLabel = !hasDocs
    ? "No PDFs uploaded"
    : !hasSelection
      ? "No PDFs selected"
      : selectedDocIds.length === documents.length
        ? `Searching all ${documents.length} ${documents.length === 1 ? "PDF" : "PDFs"}`
        : `Searching ${selectedDocIds.length} of ${documents.length} PDFs`;

  return (
    <main className="chat-panel">
      <header className="chat-topbar">
        <button
          type="button"
          className="icon-btn sidebar-toggle-btn"
          onClick={onToggleSidebar}
          aria-label={sidebarOpen ? "Hide PDF sidebar" : "Show PDF sidebar"}
          aria-expanded={sidebarOpen}
          title={sidebarOpen ? "Hide PDF sidebar" : "Show PDF sidebar"}
        >
          <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="2" />
            <line x1="9" y1="3" x2="9" y2="21" />
          </svg>
        </button>
        <div className="scope-indicator">
          <span
            className={`scope-dot ${hasDocs && hasSelection ? "scope-dot--active" : ""}`}
          />
          <span>{scopeLabel}</span>
        </div>
        <button
          type="button"
          className="icon-btn theme-toggle-btn"
          onClick={onToggleTheme}
          aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
          title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
        >
          {theme === "dark" ? (
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
            </svg>
          )}
        </button>
      </header>

      <section className="chat-messages">
        {messages.length === 0 ? (
          <div className="empty-state">
            <div className="empty-state__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" strokeWidth="1.75">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <polyline points="14 2 14 8 20 8" />
                <line x1="16" y1="13" x2="8" y2="13" />
                <line x1="16" y1="17" x2="8" y2="17" />
              </svg>
            </div>
            <h2>Ask across your PDFs</h2>
            <p>
              {hasDocs
                ? "Answers stream in real time with grounded inline citations linked to the exact filename and page number."
                : "Upload one or more text-based PDFs in the sidebar to begin asking questions and generating summaries."}
            </p>
            {hasDocs && hasSelection && (
              <div className="suggestion-row">
                <button
                  type="button"
                  className="suggestion-chip"
                  onClick={() => submitQuestion("Summarize the uploaded documents.")}
                >
                  Summarize the uploaded documents
                </button>
                <button
                  type="button"
                  className="suggestion-chip"
                  onClick={() => submitQuestion("What are the key concepts across these PDFs?")}
                >
                  Key concepts across these PDFs
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="messages-container">
            {messages.map((msg) => (
              <MessageBubble
                key={msg.id}
                message={msg}
                onEditPrompt={onEditPrompt}
                onAskAbout={onAskAbout}
              />
            ))}
            <div ref={endRef} />
          </div>
        )}
      </section>

      <footer className="composer-bar">
        {hasDocs && !hasSelection && (
          <p className="composer-hint">
            Select at least one PDF in the sidebar to ask a question.
          </p>
        )}
        <div className={`composer-glow-wrap ${!hasDocs || !hasSelection ? "composer-glow-wrap--disabled" : ""}`}>
          <form className="composer-form" onSubmit={handleSubmit}>
            <textarea
              ref={textareaRef}
              rows={1}
              className="composer-input"
              placeholder={
                !hasDocs
                  ? "Upload a PDF to start chatting..."
                  : !hasSelection
                    ? "Select a PDF in the sidebar..."
                    : "Ask a question about your selected PDFs..."
              }
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={!hasDocs || !hasSelection}
            />
            {isStreaming ? (
              <button
                type="button"
                className="send-btn send-btn--stop"
                onClick={onStop}
              >
                Stop
              </button>
            ) : (
              <button
                type="submit"
                className="send-btn"
                disabled={!canAsk || !input.trim() || overLimit}
              >
                Send
              </button>
            )}
          </form>
        </div>
        <div className="composer-footer">
          <span>Enter to send • Shift+Enter for new line</span>
          {input.length > 750 && (
            <span className={overLimit ? "char-count char-count--error" : "char-count"}>
              {input.trim().length}/{MAX_QUESTION_LENGTH}
            </span>
          )}
        </div>
      </footer>
    </main>
  );
}
