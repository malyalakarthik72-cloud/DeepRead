import { useState, useRef } from "react";
import CitationCard from "./CitationCard.jsx";

// Closed non-symmetrical organic curve with 6 outward bumps & 6 inward dips
const AMOEBA_PATH =
  "M 86.73 50.00 C 89.12 52.07, 91.99 55.09, 92.42 57.48 C 92.85 59.87, 91.46 62.71, 89.33 64.31 C 87.20 65.92, 82.72 66.59, 79.63 67.11 C 76.54 67.62, 72.86 66.89, 70.76 67.42 C 68.66 67.95, 67.84 68.62, 67.02 70.28 C 66.19 71.94, 66.58 75.10, 65.80 77.37 C 65.02 79.64, 63.98 82.82, 62.34 83.91 C 60.70 85.00, 58.04 84.95, 55.98 83.93 C 53.93 82.91, 51.65 79.73, 50.00 77.80 C 48.35 75.88, 47.46 73.15, 46.05 72.37 C 44.65 71.60, 43.60 72.22, 41.58 73.13 C 39.56 74.04, 36.63 76.80, 33.92 77.85 C 31.20 78.91, 27.42 80.05, 25.29 79.45 C 23.15 78.85, 21.47 76.56, 21.11 74.24 C 20.76 71.91, 22.27 68.11, 23.14 65.51 C 24.02 62.90, 26.14 60.44, 26.37 58.60 C 26.59 56.77, 25.95 55.93, 24.50 54.50 C 23.05 53.06, 19.63 51.85, 17.67 50.00 C 15.70 48.15, 13.10 45.53, 12.71 43.42 C 12.32 41.32, 13.51 38.82, 15.33 37.38 C 17.16 35.94, 21.07 35.37, 23.66 34.79 C 26.25 34.22, 29.26 34.73, 30.86 33.94 C 32.46 33.15, 32.76 32.04, 33.25 30.04 C 33.74 28.03, 33.13 24.44, 33.79 21.93 C 34.46 19.42, 35.56 16.05, 37.25 14.97 C 38.93 13.88, 41.78 14.11, 43.90 15.43 C 46.03 16.75, 48.40 20.45, 50.00 22.87 C 51.60 25.29, 52.35 28.68, 53.53 29.97 C 54.71 31.26, 55.38 31.19, 57.06 30.60 C 58.74 30.02, 61.20 27.48, 63.60 26.44 C 66.01 25.40, 69.47 24.05, 71.51 24.36 C 73.55 24.67, 75.26 26.44, 75.86 28.30 C 76.46 30.16, 75.41 33.35, 75.09 35.52 C 74.77 37.68, 73.44 39.70, 73.95 41.28 C 74.45 42.87, 75.98 43.59, 78.11 45.04 C 80.25 46.50, 84.35 47.93, 86.73 50.00 Z";

const TRAIL_SEGMENTS = 14;
const TRAIL_SPAN = 52; // % of total perimeter visible as fading trail
const SEG_STEP = TRAIL_SPAN / TRAIL_SEGMENTS;
const SEG_LEN = SEG_STEP + 0.9; // overlap slightly for seamless linear fade

function ProcessingLoader({ statusText }) {
  return (
    <div className="processing-loader" role="status" aria-live="polite">
      <svg
        className="amoeba-loader"
        viewBox="0 0 100 100"
        width="30"
        height="30"
        fill="none"
        aria-hidden="true"
      >
        {Array.from({ length: TRAIL_SEGMENTS }, (_, i) => {
          const opacity = Number(((i + 1) / TRAIL_SEGMENTS).toFixed(2));
          const offset = -(i * SEG_STEP);
          return (
            <path
              key={i}
              d={AMOEBA_PATH}
              pathLength="100"
              className="amoeba-loader__seg"
              strokeWidth="6.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray={`${SEG_LEN} ${100 - SEG_LEN}`}
              style={{
                opacity,
                "--from-offset": offset,
                "--to-offset": offset - 100,
              }}
            />
          );
        })}
      </svg>
      <span className="processing-loader__text">
        {statusText || "Reading your PDFs..."}
      </span>
    </div>
  );
}

const TOKEN_RE =
  /([\[\u3010\uff3b]\d+(?:\s*,\s*\d+)*[\]\u3011\uff3d]|\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g;

const TABLE_SEP_RE = /^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$/;

function isCitationToken(part) {
  if (part.length < 3) return false;
  const open = part[0];
  const close = part[part.length - 1];
  return (
    (open === "[" && close === "]") ||
    (open === "\u3010" && close === "\u3011") ||
    (open === "\uff3b" && close === "\uff3d")
  );
}

function splitTableRow(line) {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((cell) => cell.trim());
}

function renderInlineContent(text, validIndices, onCitationClick) {
  const parts = text.split(TOKEN_RE);
  return parts.map((part, i) => {
    if (!part) return null;

    if (isCitationToken(part)) {
      const inner = part.slice(1, -1);
      if (/^\d+(?:\s*,\s*\d+)*$/.test(inner)) {
        const nums = inner.split(",").map((n) => Number(n.trim()));
        return (
          <span key={i} className="inline-cite-group">
            {nums.map((num, j) =>
              validIndices.has(num) ? (
                <button
                  key={`${i}-${j}`}
                  type="button"
                  className="inline-cite-btn"
                  onClick={() => onCitationClick(num)}
                  title={`View source [${num}]`}
                >
                  [{num}]
                </button>
              ) : (
                <span key={`${i}-${j}`} className="inline-cite-plain">
                  [{num}]
                </span>
              )
            )}
          </span>
        );
      }
    }

    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }

    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={i} className="inline-code">
          {part.slice(1, -1)}
        </code>
      );
    }

    if (
      part.length > 2 &&
      part.startsWith("*") &&
      part.endsWith("*") &&
      !part.startsWith("**")
    ) {
      return <em key={i}>{part.slice(1, -1)}</em>;
    }

    return part;
  });
}

function renderFormattedText(content, validIndices, onCitationClick) {
  const lines = content.split("\n");
  const blocks = [];
  let listItems = [];

  const flushList = (keyBase) => {
    if (listItems.length > 0) {
      blocks.push(
        <ul key={`ul-${keyBase}`} className="msg-list">
          {listItems.map((item, idx) => (
            <li key={idx}>
              {renderInlineContent(item, validIndices, onCitationClick)}
            </li>
          ))}
        </ul>
      );
      listItems = [];
    }
  };

  let i = 0;
  while (i < lines.length) {
    const trimmed = lines[i].trim();

    if (!trimmed) {
      flushList(i);
      i += 1;
      continue;
    }

    // Horizontal rule
    if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      flushList(i);
      blocks.push(<hr key={`hr-${i}`} className="msg-divider" />);
      i += 1;
      continue;
    }

    // Markdown table: header row followed by separator row
    if (
      trimmed.includes("|") &&
      i + 1 < lines.length &&
      TABLE_SEP_RE.test(lines[i + 1].trim())
    ) {
      flushList(i);
      const headers = splitTableRow(trimmed);
      i += 2;
      const rows = [];
      while (i < lines.length) {
        const rowLine = lines[i].trim();
        if (!rowLine) {
          // Skip blank line only if next non-blank line continues the table
          if (i + 1 < lines.length && lines[i + 1].trim().startsWith("|")) {
            i += 1;
            continue;
          }
          break;
        }
        if (!rowLine.includes("|")) break;
        rows.push(splitTableRow(rowLine));
        i += 1;
      }

      blocks.push(
        <div key={`tbl-${i}`} className="msg-table-wrap">
          <table className="msg-table">
            <thead>
              <tr>
                {headers.map((cell, ci) => (
                  <th key={ci}>
                    {renderInlineContent(cell, validIndices, onCitationClick)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri}>
                  {headers.map((_, ci) => (
                    <td key={ci}>
                      {renderInlineContent(
                        row[ci] ?? "",
                        validIndices,
                        onCitationClick
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Markdown headings (#, ##, ###, ####)
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.*)$/);
    if (headingMatch) {
      flushList(i);
      const level = headingMatch[1].length;
      const cls = level <= 2 ? "msg-heading msg-heading--lg" : "msg-heading";
      blocks.push(
        <h4 key={`h-${i}`} className={cls}>
          {renderInlineContent(headingMatch[2], validIndices, onCitationClick)}
        </h4>
      );
      i += 1;
      continue;
    }

    // Bullet / numbered list
    const bulletMatch = trimmed.match(/^(?:[-*•]|\d+\.)\s+(.*)$/);
    if (bulletMatch) {
      listItems.push(bulletMatch[1]);
      i += 1;
      continue;
    }

    flushList(i);
    blocks.push(
      <p key={`p-${i}`} className="msg-paragraph">
        {renderInlineContent(trimmed, validIndices, onCitationClick)}
      </p>
    );
    i += 1;
  }

  flushList("end");
  return blocks;
}

export default function MessageBubble({ message, onEditPrompt, onAskAbout }) {
  const isUser = message.role === "user";
  const citations = message.citations || [];
  const validIndices = new Set(citations.map((c) => c.index));

  const [showSources, setShowSources] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(null);
  const [copied, setCopied] = useState(false);
  const sourcesRef = useRef(null);

  const handleCopy = async () => {
    if (!message.content) return;
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore clipboard restrictions
    }
  };

  const handleCitationClick = (idx) => {
    setShowSources(true);
    setHighlightedIndex(idx);
    requestAnimationFrame(() => {
      const target = sourcesRef.current?.querySelector(
        `[data-citation-index="${idx}"]`
      );
      target?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    window.setTimeout(() => {
      setHighlightedIndex((prev) => (prev === idx ? null : prev));
    }, 2200);
  };

  if (isUser) {
    return (
      <div className="message-row message-row--user">
        <div className="message-bubble message-bubble--user">
          <p className="msg-paragraph">{message.content}</p>
        </div>
      </div>
    );
  }

  const showRewritten =
    message.rewrittenQuery &&
    message.originalQuestion &&
    message.rewrittenQuery.toLowerCase().trim() !==
      message.originalQuestion.toLowerCase().trim();

  return (
    <div className="message-row message-row--assistant">
      <div className="message-content-col">
        {message.intent === "summarize" && (
          <div className="message-meta">
            <span className="intent-pill intent-pill--summary">
              Full-Document Summary
            </span>
          </div>
        )}
        {message.intent === "extract" && (
          <div className="message-meta">
            <span className="intent-pill intent-pill--summary">
              Full-Document Scan
            </span>
          </div>
        )}
        {message.intent === "out_of_scope" && (
          <div className="message-meta">
            <span className="intent-pill intent-pill--oos">
              Not Found in Selected PDFs
            </span>
          </div>
        )}

        <div
          className={`message-bubble message-bubble--assistant ${
            message.isError ? "message-bubble--error" : ""
          }`}
        >
          {message.content ? (
            <div className="answer-flow-in">
              {renderFormattedText(
                message.content,
                validIndices,
                handleCitationClick
              )}
              {message.isStreaming && (
                <span className="streaming-cursor" aria-hidden="true" />
              )}
            </div>
          ) : message.isStreaming ? (
            <ProcessingLoader statusText={message.statusText} />
          ) : null}
        </div>

        {showRewritten && (
          <p className="rewritten-note" title={message.rewrittenQuery}>
            Searched as: <em>&ldquo;{message.rewrittenQuery}&rdquo;</em>
          </p>
        )}

        {!message.isStreaming && !message.isError && message.content && (
          <div className="message-actions-row">
            <div className="message-actions">
              <button
                type="button"
                className="msg-action-btn"
                onClick={handleCopy}
                aria-label={copied ? "Copied" : "Copy response"}
                title={copied ? "Copied!" : "Copy response"}
              >
                {copied ? (
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <polyline points="20 6 9 17 4 12" />
                  </svg>
                ) : (
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                  </svg>
                )}
              </button>
              {message.originalQuestion && onEditPrompt && (
                <button
                  type="button"
                  className="msg-action-btn"
                  onClick={() => onEditPrompt(message.originalQuestion)}
                  aria-label="Edit question"
                  title="Edit question"
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 20h9" />
                    <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4 12.5-12.5z" />
                  </svg>
                </button>
              )}
              {onAskAbout && (
                <button
                  type="button"
                  className="msg-action-btn"
                  onClick={() => onAskAbout(message.content)}
                  aria-label="Ask about this response"
                  title="Ask about this response"
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" />
                  </svg>
                </button>
              )}
            </div>

            {citations.length > 0 && (
              <button
                type="button"
                className="citations-toggle"
                onClick={() => setShowSources((prev) => !prev)}
                aria-expanded={showSources}
              >
                <span>
                  {citations.length} {citations.length === 1 ? "Source" : "Sources"} cited
                </span>
                <span className="citations-toggle__chevron">
                  {showSources ? "▲" : "▼"}
                </span>
              </button>
            )}
          </div>
        )}

        {citations.length > 0 && showSources && (
          <div className="citations-section" ref={sourcesRef}>
            <div className="citations-list">
              {citations.map((citation) => (
                <CitationCard
                  key={`${citation.doc_id}-${citation.page}-${citation.index}`}
                  citation={citation}
                  isHighlighted={highlightedIndex === citation.index}
                />
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
