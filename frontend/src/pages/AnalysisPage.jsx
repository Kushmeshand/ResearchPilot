import React, { useState } from "react";
import { api } from "../services/api";
import { Icons } from "../components/Icons";

export function AnalysisPage({ papers, notify }) {
  const [selectedIds, setSelectedIds] = useState([]);
  const [focusTopic, setFocusTopic] = useState("");
  const [includeLitReview, setIncludeLitReview] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [analysis, setAnalysis] = useState(null);

  const togglePaper = (paperId) => {
    setSelectedIds((prev) =>
      prev.includes(paperId) ? prev.filter((id) => id !== paperId) : [...prev, paperId]
    );
  };

  const handleAnalyze = async (e) => {
    e.preventDefault();
    if (!selectedIds.length) {
      setError("Select at least 1 paper for analysis.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const data = await api.analyzeResearch({
        paper_ids: selectedIds,
        focus_topic: focusTopic.trim() || null,
        include_literature_review: includeLitReview,
      });
      setAnalysis(data);
      notify("Research synthesis completed.", "success");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const copyReview = async () => {
    if (!analysis?.literature_review_draft) return;
    try {
      await navigator.clipboard.writeText(analysis.literature_review_draft);
      notify("Literature review copied to clipboard.", "success");
    } catch {
      notify("Clipboard access denied by browser.", "error");
    }
  };

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <h1 className="page-title">Research Analysis</h1>
          <p className="page-subtitle">
            Generate grounded summaries, theme clusters, limitations, research gaps, and literature reviews.
          </p>
        </div>
      </div>

      <form className="card stack-md" onSubmit={handleAnalyze}>
        <div>
          <div style={{ fontWeight: 600, marginBottom: 8 }}>Select Papers to Analyze</div>
          {papers.length === 0 ? (
            <div style={{ color: "var(--text-muted)" }}>
              No papers available. Upload PDFs or save papers from Research Discovery first.
            </div>
          ) : (
            <div className="row-wrap">
              {papers.map((p) => {
                const selected = selectedIds.includes(p.id);
                return (
                  <button
                    key={p.id}
                    type="button"
                    className={`pill-check ${selected ? "selected" : ""}`}
                    onClick={() => togglePaper(p.id)}
                  >
                    {selected ? "✓ " : ""}
                    {p.title}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="row-wrap" style={{ justifyContent: "space-between" }}>
          <div style={{ flex: 1, minWidth: 240 }}>
            <label className="field-label" htmlFor="analysis-focus">
              Focus Topic (optional)
            </label>
            <input
              id="analysis-focus"
              className="input"
              placeholder="e.g., scalability bottlenecks, evaluation benchmarks, generalization"
              value={focusTopic}
              onChange={(e) => setFocusTopic(e.target.value)}
            />
          </div>

          <label className="row-wrap" style={{ gap: 6, marginTop: 20, cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={includeLitReview}
              onChange={(e) => setIncludeLitReview(e.target.checked)}
            />
            <span>Generate Literature Review Draft</span>
          </label>

          <button
            type="submit"
            className="btn btn-primary"
            style={{ marginTop: 18 }}
            disabled={loading || selectedIds.length === 0}
          >
            {loading ? "Analyzing Evidence..." : "Run Research Analysis"}
          </button>
        </div>
      </form>

      {error && <div className="alert error">{error}</div>}

      {analysis && (
        <div className="stack-md">
          {/* Individual Summaries */}
          <div className="card stack-sm">
            <h2 className="card-title">Individual Paper Summaries</h2>
            {analysis.individual_summaries.map((item) => (
              <div key={item.paper_id} className="evidence-box" style={{ marginTop: 0 }}>
                <div style={{ fontWeight: 600 }}>{item.paper_title}</div>
                <p style={{ margin: "6px 0" }}>{item.summary}</p>
                {item.key_contributions?.length > 0 && (
                  <ul style={{ margin: "4px 0 6px 18px", padding: 0 }}>
                    {item.key_contributions.map((c, idx) => (
                      <li key={idx}>{c}</li>
                    ))}
                  </ul>
                )}
                <div className="row-wrap">
                  {item.citations?.map((cit, i) => (
                    <span key={i} className="badge accent">
                      {cit}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>

          {/* Theme-Wise Organization */}
          <div className="card stack-sm">
            <h2 className="card-title">Theme-Wise Paper Organization</h2>
            <div className="grid-2">
              {analysis.themes.map((theme, idx) => (
                <div key={idx} className="evidence-box" style={{ marginTop: 0 }}>
                  <div style={{ fontWeight: 600 }}>{theme.theme}</div>
                  <p style={{ margin: "6px 0" }}>{theme.description}</p>
                  <div className="row-wrap">
                    {theme.paper_titles?.map((t, i) => (
                      <span key={i} className="badge">
                        {t}
                      </span>
                    ))}
                    {theme.citations?.map((c, i) => (
                      <span key={`cit-${i}`} className="badge accent">
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Common Limitations & Research Gaps */}
          <div className="grid-2">
            <div className="card stack-sm">
              <h2 className="card-title">Common Limitations & Recurring Problems</h2>
              {analysis.common_limitations.map((item, idx) => (
                <div key={idx} className="evidence-box" style={{ marginTop: 0 }}>
                  <div style={{ fontWeight: 600 }}>{item.title}</div>
                  <p style={{ margin: "4px 0 6px" }}>{item.description}</p>
                  <div className="row-wrap">
                    {item.citations?.map((c, i) => (
                      <span key={i} className="badge accent">
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>

            <div className="card stack-sm">
              <h2 className="card-title">Research Gaps & Future Directions</h2>
              {analysis.research_gaps.map((gap, idx) => (
                <div key={`gap-${idx}`} className="evidence-box" style={{ marginTop: 0 }}>
                  <span className="badge">Research Gap</span>
                  <div style={{ fontWeight: 600, marginTop: 4 }}>{gap.title}</div>
                  <p style={{ margin: "4px 0 6px" }}>{gap.description}</p>
                  <div className="row-wrap">
                    {gap.citations?.map((c, i) => (
                      <span key={i} className="badge accent">
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
              {analysis.future_directions.map((dir, idx) => (
                <div key={`dir-${idx}`} className="evidence-box" style={{ marginTop: 0 }}>
                  <span className="badge ok">Future Direction</span>
                  <div style={{ fontWeight: 600, marginTop: 4 }}>{dir.title}</div>
                  <p style={{ margin: "4px 0 6px" }}>{dir.description}</p>
                  <div className="row-wrap">
                    {dir.citations?.map((c, i) => (
                      <span key={i} className="badge accent">
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Literature Review Draft */}
          {analysis.literature_review_draft && (
            <div className="card stack-sm">
              <div className="row-wrap" style={{ justifyContent: "space-between" }}>
                <h2 className="card-title" style={{ margin: 0 }}>
                  Literature Review Draft
                </h2>
                <button type="button" className="btn btn-sm" onClick={copyReview}>
                  <Icons.Copy /> Copy Draft
                </button>
              </div>
              <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.65 }}>
                {analysis.literature_review_draft}
              </div>
            </div>
          )}

          {/* Grounded Source References */}
          {analysis.sources?.length > 0 && (
            <div className="card stack-sm">
              <h2 className="card-title">Retrieved Source References ({analysis.sources.length})</h2>
              {analysis.sources.map((src, idx) => (
                <div key={idx} className="evidence-box" style={{ marginTop: 0 }}>
                  <span className="badge accent">
                    {src.paper_title} · p. {src.page_number}
                  </span>
                  <div style={{ marginTop: 4 }}>{src.excerpt}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
