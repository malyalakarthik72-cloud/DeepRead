export default function CitationCard({ citation, isHighlighted }) {
  return (
    <div
      className={`citation-card ${isHighlighted ? "citation-card--active" : ""}`}
      data-citation-index={citation.index}
    >
      <div className="citation-card__header">
        <span className="citation-badge">[{citation.index}]</span>
        <span className="citation-filename" title={citation.filename}>
          {citation.filename}
        </span>
        <span className="citation-page">Page {citation.page}</span>
      </div>
      <p className="citation-snippet">{citation.snippet}</p>
    </div>
  );
}
