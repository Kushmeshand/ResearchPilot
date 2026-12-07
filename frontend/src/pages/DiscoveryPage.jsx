import React, { useState } from "react";
import { api } from "../services/api";

export function DiscoveryPage({ projects, notify, onSavedPaper }) {
  const [query, setQuery] = useState("");
  const [author, setAuthor] = useState("");
  const [year, setYear] = useState("");
  const [limit, setLimit] = useState(10);
  const [selectedProjectId, setSelectedProjectId] = useState("");

  const [results, setResults] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasSearched, setHasSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [savedIds, setSavedIds] = useState({});
  const [savingId, setSavingId] = useState("");

  const handleSearch = async (e) => {
    e.preventDefault();
    if (!query.trim() && !author.trim()) {
      setError("Enter a research topic or author name to search OpenAlex.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const data = await api.searchResearch({
        query: query.trim(),
        author: author.trim() || null,
        year: year ? Number(year) : null,
        limit: Number(limit),
      });
      if (!data.success) {
        setError(data.error || "OpenAlex search failed.");
        setResults([]);
      } else {
        setResults(data.results || []);
        setTotalCount(data.total_count || 0);
      }
      setHasSearched(true);
    } catch (err) {
      setError(err.message);
      setResults([]);
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async (paper) => {
    const key = paper.openalex_id || paper.title;
    setSavingId(key);
    try {
      await api.createPaper({
        project_id: selectedProjectId ? Number(selectedProjectId) : null,
        openalex_id: paper.openalex_id || null,
        title: paper.title || "Untitled Paper",
        authors: paper.authors || [],
        publication_year: paper.publication_year || null,
        venue: paper.venue || null,
        doi: paper.doi || null,
        abstract: paper.abstract || null,
        pdf_url: paper.open_access_pdf_url || paper.landing_page_url || null,
        volume: paper.volume || null,
        issue: paper.issue || null,
        pages: paper.pages || null,
      });
      setSavedIds((prev) => ({ ...prev, [key]: true }));
      notify("Paper saved to library.", "success");
      onSavedPaper();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setSavingId("");
    }
  };

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <h1 className="page-title">Research Discovery</h1>
          <p className="page-subtitle">
            Search OpenAlex academic literature via the Research Search MCP server and save papers.
          </p>
        </div>
      </div>

      <form className="card stack-md" onSubmit={handleSearch}>
        <div className="grid-4">
          <div style={{ gridColumn: "span 2" }}>
            <label className="field-label" htmlFor="disc-query">
              Topic or Keywords
            </label>
            <input
              id="disc-query"
              className="input"
              placeholder="e.g., retrieval augmented generation, transformers, SLAM"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="disc-author">
              Author (optional)
            </label>
            <input
              id="disc-author"
              className="input"
              placeholder="e.g., Ashish Vaswani"
              value={author}
              onChange={(e) => setAuthor(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="disc-year">
              Publication Year
            </label>
            <input
              id="disc-year"
              className="input"
              type="number"
              min="1900"
              max="2030"
              placeholder="e.g., 2024"
              value={year}
              onChange={(e) => setYear(e.target.value)}
            />
          </div>
        </div>

        <div className="row-wrap" style={{ justifyContent: "space-between" }}>
          <div className="row-wrap">
            <label className="field-label" style={{ margin: 0 }} htmlFor="disc-limit">
              Results:
            </label>
            <select
              id="disc-limit"
              className="select"
              style={{ width: 90 }}
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
            >
              <option value={5}>5</option>
              <option value={10}>10</option>
              <option value={15}>15</option>
              <option value={25}>25</option>
            </select>

            <label className="field-label" style={{ margin: "0 0 0 8px" }} htmlFor="disc-proj">
              Save into Project:
            </label>
            <select
              id="disc-proj"
              className="select"
              style={{ width: 220 }}
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
            >
              <option value="">No project (unassigned)</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          </div>

          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? "Searching OpenAlex..." : "Search Papers"}
          </button>
        </div>
      </form>

      {error && <div className="alert error">{error}</div>}

      {hasSearched && !loading && (
        <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
          Showing {results.length} of {totalCount.toLocaleString()} OpenAlex results
        </div>
      )}

      {!hasSearched && !loading ? (
        <div className="card empty-state">
          Search by topic, author, or year to discover peer-reviewed literature and open-access PDFs.
        </div>
      ) : results.length === 0 && !loading ? (
        <div className="card empty-state">No matching papers found. Try broadening your query.</div>
      ) : (
        <div className="stack-sm">
          {results.map((paper, idx) => {
            const key = paper.openalex_id || paper.title || String(idx);
            const isSaved = Boolean(savedIds[key]);
            return (
              <div key={key} className="card stack-sm">
                <div className="row-wrap" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                  <div style={{ flex: 1, minWidth: 240 }}>
                    <h3 style={{ margin: 0, fontSize: 16 }}>
                      {paper.title || "Untitled Paper"}
                    </h3>
                    <div style={{ fontSize: 13, color: "var(--text-secondary)", marginTop: 4 }}>
                      {paper.authors?.length
                        ? paper.authors.slice(0, 6).join(", ") +
                          (paper.authors.length > 6 ? " et al." : "")
                        : "Authors not listed"}
                    </div>
                  </div>
                  <div className="row-wrap">
                    {paper.publication_year && (
                      <span className="badge">{paper.publication_year}</span>
                    )}
                    {paper.is_open_access && <span className="badge ok">Open Access</span>}
                    <button
                      type="button"
                      className={`btn btn-sm ${isSaved ? "" : "btn-primary"}`}
                      disabled={isSaved || savingId === key}
                      onClick={() => handleSave(paper)}
                    >
                      {isSaved
                        ? "Saved to Library"
                        : savingId === key
                          ? "Saving..."
                          : "Save to Library"}
                    </button>
                  </div>
                </div>

                {paper.abstract && (
                  <p style={{ margin: 0, color: "var(--text-secondary)", fontSize: 13.5 }}>
                    {paper.abstract}
                  </p>
                )}

                <div className="row-wrap" style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                  {paper.venue && <span>Venue: {paper.venue}</span>}
                  {typeof paper.cited_by_count === "number" && (
                    <span>Citations: {paper.cited_by_count}</span>
                  )}
                  {paper.doi && (
                    <a
                      href={`https://doi.org/${paper.doi}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      DOI: {paper.doi}
                    </a>
                  )}
                  {paper.open_access_pdf_url && (
                    <a href={paper.open_access_pdf_url} target="_blank" rel="noreferrer">
                      Open-Access PDF ↗
                    </a>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
