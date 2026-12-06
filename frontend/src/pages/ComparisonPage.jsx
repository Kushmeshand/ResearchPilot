import React, { useState } from "react";
import { api } from "../services/api";

export function ComparisonPage({ papers, notify }) {
  const [selectedIds, setSelectedIds] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  const togglePaper = (paperId) => {
    setSelectedIds((prev) =>
      prev.includes(paperId) ? prev.filter((id) => id !== paperId) : [...prev, paperId]
    );
  };

  const handleCompare = async () => {
    if (selectedIds.length < 2) {
      setError("Select at least 2 papers to compare.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const data = await api.comparePapers(selectedIds);
      setResult(data);
      notify("Paper comparison generated from retrieved evidence.", "success");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <h1 className="page-title">Paper Comparison</h1>
          <p className="page-subtitle">
            Compare methodology, sensors, algorithms, datasets, results, and limitations across papers.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          disabled={loading || selectedIds.length < 2}
          onClick={handleCompare}
        >
          {loading ? "Comparing Papers..." : `Compare Selected (${selectedIds.length})`}
        </button>
      </div>

      <div className="card stack-sm">
        <div style={{ fontWeight: 600 }}>Select Papers to Compare (minimum 2)</div>
        {papers.length < 2 ? (
          <div className="empty-state">
            Add and process at least 2 papers in Paper Library or Research Discovery to compare them.
          </div>
        ) : (
          <div className="row-wrap">
            {papers.map((paper) => {
              const selected = selectedIds.includes(paper.id);
              return (
                <button
                  key={paper.id}
                  type="button"
                  className={`pill-check ${selected ? "selected" : ""}`}
                  onClick={() => togglePaper(paper.id)}
                >
                  {selected ? "✓ " : ""}
                  {paper.title}
                  {paper.processing_status === "completed" ? " (indexed)" : ""}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {error && <div className="alert error">{error}</div>}

      {result && (
        <div className="stack-md">
          <div className="card">
            <h2 className="card-title">Comparison Summary</h2>
            <p style={{ margin: 0, color: "var(--text-secondary)" }}>{result.summary}</p>
          </div>

          <div className="card">
            <h2 className="card-title">Structured Comparison Matrix</h2>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th style={{ minWidth: 160 }}>Dimension</th>
                    {result.papers.map((p) => (
                      <th key={p.paper_id} style={{ minWidth: 230 }}>
                        {p.title}
                        {p.publication_year ? ` (${p.publication_year})` : ""}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.rows.map((row) => (
                    <tr key={row.dimension}>
                      <td style={{ fontWeight: 600 }}>{row.label}</td>
                      {row.entries.map((cell) => (
                        <td key={cell.paper_id}>
                          <div>{cell.value}</div>
                          {cell.citations?.length > 0 && (
                            <div className="row-wrap" style={{ marginTop: 6 }}>
                              {cell.citations.map((cit, idx) => (
                                <span key={idx} className="badge accent">
                                  {cit}
                                </span>
                              ))}
                            </div>
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {result.sources?.length > 0 && (
            <div className="card">
              <h2 className="card-title">Retrieved Evidence Sources ({result.sources.length})</h2>
              <div className="stack-sm">
                {result.sources.map((src, idx) => (
                  <div key={idx} className="evidence-box" style={{ marginTop: 0 }}>
                    <span className="badge accent">
                      {src.paper_title} · p. {src.page_number}
                    </span>
                    <div style={{ marginTop: 4 }}>{src.excerpt}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
