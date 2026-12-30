const RAW_API_BASE =
  import.meta.env.VITE_API_BASE_URL ??
  (import.meta.env.DEV ? "http://127.0.0.1:8000" : "");
const API_BASE_URL = RAW_API_BASE.replace(/\/+$/, "");

const SESSION_STORAGE_KEY = "deepread_session_id";

export function getSessionId() {
  try {
    const existing = window.localStorage.getItem(SESSION_STORAGE_KEY);
    if (existing && existing.trim()) {
      return existing;
    }
    const generated =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `dr-${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
    window.localStorage.setItem(SESSION_STORAGE_KEY, generated);
    return generated;
  } catch {
    return `dr-${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
  }
}

async function parseErrorDetail(response, fallback) {
  try {
    const data = await response.json();
    if (typeof data?.detail === "string" && data.detail) return data.detail;
    if (typeof data?.error === "string" && data.error) return data.error;
    if (Array.isArray(data?.errors) && data.errors.length > 0) {
      return data.errors.map((e) => `${e.filename}: ${e.reason}`).join(" • ");
    }
  } catch {
    // ignore non-JSON body
  }
  if (response.status === 429) {
    return "Too many requests. Please wait a moment and try again.";
  }
  return fallback;
}

export async function fetchDocuments(sessionId) {
  const url = `${API_BASE_URL}/documents?session_id=${encodeURIComponent(sessionId)}`;
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response, "Failed to load documents."));
  }
  const data = await response.json();
  return data.documents || [];
}

export async function uploadDocuments(sessionId, files) {
  const formData = new FormData();
  formData.append("session_id", sessionId);
  for (const file of files) {
    formData.append("files", file);
  }

  const response = await fetch(`${API_BASE_URL}/documents/upload`, {
    method: "POST",
    body: formData,
  });

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (response.status === 429) {
    throw new Error("Upload rate limit reached. Please wait a moment and try again.");
  }

  if (response.status === 400 && payload && Array.isArray(payload.errors)) {
    return {
      uploaded: payload.uploaded || [],
      errors: payload.errors,
      allFailed: true,
    };
  }

  if (!response.ok) {
    throw new Error(
      payload?.detail || "Upload failed. Please check the file and try again."
    );
  }

  return {
    uploaded: payload?.uploaded || [],
    errors: payload?.errors || [],
    allFailed: false,
  };
}

export async function deleteDocument(sessionId, docId) {
  const url = `${API_BASE_URL}/documents/${encodeURIComponent(docId)}?session_id=${encodeURIComponent(sessionId)}`;
  const response = await fetch(url, { method: "DELETE" });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response, "Failed to delete document."));
  }
  return response.json();
}

export async function clearChatHistory(sessionId) {
  const url = `${API_BASE_URL}/chat/history?session_id=${encodeURIComponent(sessionId)}`;
  const response = await fetch(url, { method: "DELETE" });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response, "Failed to clear chat history."));
  }
  return response.json();
}

export async function streamChat({
  sessionId,
  question,
  docIds,
  onStatus,
  onToken,
  onCitations,
  onDone,
  onError,
  signal,
}) {
  const response = await fetch(`${API_BASE_URL}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: sessionId,
      question,
      doc_ids: docIds && docIds.length > 0 ? docIds : null,
    }),
    signal,
  });

  if (!response.ok) {
    const message = await parseErrorDetail(
      response,
      "Unable to start chat response. Please try again."
    );
    onError?.(message);
    return;
  }

  if (!response.body) {
    onError?.("Streaming is not supported in this browser.");
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const dispatchFrame = (rawFrame) => {
    if (!rawFrame.trim()) return;
    let eventName = "message";
    const dataLines = [];

    for (const line of rawFrame.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }

    if (dataLines.length === 0) return;
    const rawData = dataLines.join("\n");
    let parsed;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      return;
    }

    if (eventName === "status" && typeof parsed?.message === "string") {
      onStatus?.(parsed.message);
    } else if (eventName === "token" && typeof parsed?.content === "string") {
      onToken?.(parsed.content);
    } else if (eventName === "citations" && Array.isArray(parsed)) {
      onCitations?.(parsed);
    } else if (eventName === "done") {
      onDone?.(parsed || {});
    } else if (eventName === "error") {
      onError?.(parsed?.message || "An unexpected error occurred.");
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      dispatchFrame(frame);
      boundary = buffer.indexOf("\n\n");
    }
  }

  buffer += decoder.decode().replace(/\r\n/g, "\n");
  if (buffer.trim()) {
    dispatchFrame(buffer);
  }
}
