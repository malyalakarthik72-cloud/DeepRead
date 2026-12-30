import { useEffect, useMemo, useRef, useState } from "react";
import {
  clearChatHistory,
  deleteDocument,
  fetchDocuments,
  getSessionId,
  streamChat,
  uploadDocuments,
} from "./api/client.js";
import ChatWindow from "./components/ChatWindow.jsx";
import Sidebar from "./components/Sidebar.jsx";

const THEME_STORAGE_KEY = "deepread_theme";

function getInitialTheme() {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "light" || saved === "dark") return saved;
    if (
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches
    ) {
      return "dark";
    }
  } catch {
    // ignore storage errors
  }
  return "light";
}

function createMessageId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

export default function App() {
  const sessionId = useMemo(() => getSessionId(), []);
  const [theme, setTheme] = useState(getInitialTheme);
  const [documents, setDocuments] = useState([]);
  const [selectedDocIds, setSelectedDocIds] = useState([]);
  const [messages, setMessages] = useState([]);
  const [composerDraft, setComposerDraft] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [uploadNotice, setUploadNotice] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth > 820 : true
  );

  const abortRef = useRef(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  const handleToggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  };

  useEffect(() => {
    let active = true;
    fetchDocuments(sessionId)
      .then((docs) => {
        if (!active) return;
        setDocuments(docs);
        setSelectedDocIds(docs.map((d) => d.doc_id));
      })
      .catch(() => {
        // Backend may still be booting; keep empty initial state quietly.
      });
    return () => {
      active = false;
      abortRef.current?.abort();
    };
  }, [sessionId]);

  const handleUpload = async (files) => {
    setIsUploading(true);
    setUploadNotice(null);
    try {
      const result = await uploadDocuments(sessionId, files);
      const added = result.uploaded.filter((u) => !u.duplicate);
      const dupes = result.uploaded.filter((u) => u.duplicate);

      if (result.uploaded.length > 0) {
        const latestDocs = await fetchDocuments(sessionId);
        setDocuments(latestDocs);
        setSelectedDocIds((prev) => {
          const next = new Set(prev);
          for (const doc of result.uploaded) {
            next.add(doc.doc_id);
          }
          return Array.from(next);
        });
      }

      const lines = [];
      if (added.length > 0) {
        lines.push(
          `Uploaded ${added.length} ${added.length === 1 ? "PDF" : "PDFs"}.`
        );
      }
      if (dupes.length > 0) {
        lines.push(
          `Already in session: ${dupes.map((d) => d.filename).join(", ")}.`
        );
      }
      for (const doc of added) {
        if (doc.skipped_pages?.length > 0) {
          lines.push(
            `${doc.filename}: skipped image-only page(s) ${doc.skipped_pages.join(", ")}.`
          );
        }
      }
      for (const err of result.errors) {
        lines.push(`${err.filename}: ${err.reason}`);
      }

      if (lines.length > 0) {
        setUploadNotice({
          type: result.allFailed
            ? "error"
            : result.errors.length > 0
              ? "warning"
              : "success",
          lines,
        });
      }
    } catch (err) {
      setUploadNotice({
        type: "error",
        lines: [err.message || "Upload failed."],
      });
    } finally {
      setIsUploading(false);
    }
  };

  const handleToggleDoc = (docId) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const handleSelectAll = () => {
    setSelectedDocIds(documents.map((d) => d.doc_id));
  };

  const handleDeselectAll = () => {
    setSelectedDocIds([]);
  };

  const handleDeleteDoc = async (docId, filename) => {
    try {
      await deleteDocument(sessionId, docId);
      setDocuments((prev) => prev.filter((d) => d.doc_id !== docId));
      setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
      setUploadNotice({
        type: "info",
        lines: [`Deleted ${filename}.`],
      });
    } catch (err) {
      setUploadNotice({
        type: "error",
        lines: [err.message || `Failed to delete ${filename}.`],
      });
    }
  };

  const handleClearChat = async () => {
    abortRef.current?.abort();
    setIsStreaming(false);
    try {
      await clearChatHistory(sessionId);
    } catch {
      // Clear UI even if history was already empty/reset.
    }
    setMessages([]);
  };

  const handleEditPrompt = (originalQuestion) => {
    if (!originalQuestion) return;
    setComposerDraft({ id: createMessageId(), text: originalQuestion });
  };

  const handleAskAbout = (answerContent) => {
    const firstLine = (answerContent || "")
      .replace(/[#*_`>|[\]]/g, "")
      .split("\n")
      .map((l) => l.trim())
      .find(Boolean);
    const snippet = firstLine
      ? firstLine.length > 60
        ? `${firstLine.slice(0, 60).trim()}...`
        : firstLine
      : "your last response";
    setComposerDraft({
      id: createMessageId(),
      text: `Regarding "${snippet}", can you explain more about `,
    });
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleSend = async (question) => {
    const userMsg = {
      id: createMessageId(),
      role: "user",
      content: question,
    };
    const assistantId = createMessageId();
    const assistantMsg = {
      id: assistantId,
      role: "assistant",
      content: "",
      statusText: "Reading your PDFs...",
      citations: [],
      intent: null,
      rewrittenQuery: null,
      originalQuestion: question,
      isStreaming: true,
      isError: false,
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    const updateAssistant = (updater) => {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId ? updater(m) : m))
      );
    };

    try {
      await streamChat({
        sessionId,
        question,
        docIds: selectedDocIds,
        signal: controller.signal,
        onStatus: (message) => {
          updateAssistant((m) => ({ ...m, statusText: message }));
        },
        onToken: (chunk) => {
          updateAssistant((m) => ({
            ...m,
            content: m.content + chunk,
            statusText: null,
          }));
        },
        onCitations: (citations) => {
          updateAssistant((m) => ({ ...m, citations }));
        },
        onDone: (meta) => {
          updateAssistant((m) => ({
            ...m,
            intent: meta.intent || m.intent,
            rewrittenQuery: meta.rewritten_query || null,
            isStreaming: false,
          }));
        },
        onError: (message) => {
          updateAssistant((m) => ({
            ...m,
            content: m.content ? `${m.content}\n\n${message}` : message,
            isError: true,
            isStreaming: false,
          }));
        },
      });
    } catch (err) {
      if (err.name === "AbortError") {
        updateAssistant((m) => ({ ...m, isStreaming: false }));
      } else {
        updateAssistant((m) => ({
          ...m,
          content: m.content || err.message || "Connection lost. Please try again.",
          isError: true,
          isStreaming: false,
        }));
      }
    } finally {
      updateAssistant((m) => (m.isStreaming ? { ...m, isStreaming: false } : m));
      abortRef.current = null;
      setIsStreaming(false);
    }
  };

  return (
    <div className="workspace">
      <Sidebar
        documents={documents}
        selectedDocIds={selectedDocIds}
        isUploading={isUploading}
        uploadNotice={uploadNotice}
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onUpload={handleUpload}
        onDismissNotice={() => setUploadNotice(null)}
        onToggleDoc={handleToggleDoc}
        onSelectAll={handleSelectAll}
        onDeselectAll={handleDeselectAll}
        onDeleteDoc={handleDeleteDoc}
        onClearChat={handleClearChat}
        hasMessages={messages.length > 0}
      />
      <ChatWindow
        messages={messages}
        documents={documents}
        selectedDocIds={selectedDocIds}
        isStreaming={isStreaming}
        theme={theme}
        sidebarOpen={sidebarOpen}
        composerDraft={composerDraft}
        onToggleTheme={handleToggleTheme}
        onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
        onEditPrompt={handleEditPrompt}
        onAskAbout={handleAskAbout}
        onSend={handleSend}
        onStop={handleStop}
      />
    </div>
  );
}
