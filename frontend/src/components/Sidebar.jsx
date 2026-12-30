import { useRef, useState } from "react";

export default function Sidebar({
  documents,
  selectedDocIds,
  isUploading,
  uploadNotice,
  isOpen,
  onClose,
  onUpload,
  onDismissNotice,
  onToggleDoc,
  onSelectAll,
  onDeselectAll,
  onDeleteDoc,
  onClearChat,
  hasMessages,
}) {
  const fileInputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);

  const handleFiles = (fileList) => {
    const files = Array.from(fileList || []).filter(Boolean);
    if (files.length === 0) return;
    onUpload(files);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleDragOver = (e) => {
    e.preventDefault();
    if (!isDragging) setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    handleFiles(e.dataTransfer.files);
  };

  const allSelected =
    documents.length > 0 && selectedDocIds.length === documents.length;

  return (
    <>
      {isOpen && (
        <div
          className="sidebar-backdrop"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        className={`sidebar ${isOpen ? "sidebar--open" : "sidebar--collapsed"}`}
        aria-hidden={!isOpen}
      >
        <div className="sidebar-header">
          <div className="brand">
            <div className="brand-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
              </svg>
            </div>
            <div>
              <h1 className="brand-title">DeepRead</h1>
              <p className="brand-subtitle">Multi-PDF RAG</p>
            </div>
          </div>
          <button
            type="button"
            className="sidebar-close-btn"
            onClick={onClose}
            aria-label="Close sidebar"
          >
            ✕
          </button>
        </div>

        <div className="upload-section">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            multiple
            className="hidden-input"
            onChange={(e) => handleFiles(e.target.files)}
            disabled={isUploading}
          />
          <button
            type="button"
            className={`upload-dropzone ${isDragging ? "upload-dropzone--active" : ""}`}
            onClick={() => fileInputRef.current?.click()}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            disabled={isUploading}
          >
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" y1="3" x2="12" y2="15" />
            </svg>
            <span className="upload-dropzone__title">
              {isUploading ? "Processing PDFs..." : "Upload PDFs"}
            </span>
            <span className="upload-dropzone__hint">
              Drop files or click • Text-based PDFs only
            </span>
          </button>

          <p className="privacy-notice">
            <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="8" x2="12" y2="12" />
              <line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
            Don&apos;t upload private or sensitive documents.
          </p>

          {uploadNotice && (
            <div className={`upload-notice upload-notice--${uploadNotice.type}`}>
              <div className="upload-notice__content">
                {uploadNotice.lines.map((line, i) => (
                  <p key={i}>{line}</p>
                ))}
              </div>
              <button
                type="button"
                className="upload-notice__close"
                onClick={onDismissNotice}
                aria-label="Dismiss notice"
              >
                ✕
              </button>
            </div>
          )}
        </div>

        <div className="docs-section">
          <div className="docs-header">
            <span className="docs-title">
              Documents ({documents.length})
            </span>
            {documents.length > 1 && (
              <button
                type="button"
                className="text-action-btn"
                onClick={allSelected ? onDeselectAll : onSelectAll}
              >
                {allSelected ? "Clear all" : "Select all"}
              </button>
            )}
          </div>

          {documents.length === 0 ? (
            <p className="docs-empty">
              No PDFs uploaded yet. Upload one or more documents to start chatting.
            </p>
          ) : (
            <ul className="doc-list">
              {documents.map((doc) => {
                const checked = selectedDocIds.includes(doc.doc_id);
                const skipped = doc.skipped_pages || [];
                return (
                  <li
                    key={doc.doc_id}
                    className={`doc-item ${checked ? "doc-item--selected" : ""}`}
                  >
                    <label className="doc-item__label">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => onToggleDoc(doc.doc_id)}
                      />
                      <div className="doc-item__info">
                        <span className="doc-item__name" title={doc.filename}>
                          {doc.filename}
                        </span>
                        <span className="doc-item__meta">
                          {doc.page_count} {doc.page_count === 1 ? "page" : "pages"} •{" "}
                          {doc.chunk_count} {doc.chunk_count === 1 ? "chunk" : "chunks"}
                        </span>
                        {skipped.length > 0 && (
                          <span className="doc-item__warning">
                            Skipped image-only p. {skipped.join(", ")}
                          </span>
                        )}
                      </div>
                    </label>
                    <button
                      type="button"
                      className="doc-delete-btn"
                      onClick={() => onDeleteDoc(doc.doc_id, doc.filename)}
                      aria-label={`Delete ${doc.filename}`}
                      title={`Delete ${doc.filename}`}
                    >
                      <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2">
                        <polyline points="3 6 5 6 21 6" />
                        <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
                        <path d="M10 11v6" />
                        <path d="M14 11v6" />
                        <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
                      </svg>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="sidebar-footer">
          <button
            type="button"
            className="clear-chat-btn"
            onClick={onClearChat}
            disabled={!hasMessages}
          >
            Clear chat history
          </button>
          <p className="ephemeral-note">
            Anonymous session • Data resets on server restart
          </p>
        </div>
      </aside>
    </>
  );
}
