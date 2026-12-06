import React, { useState } from "react";
import { api } from "../services/api";
import { Icons } from "../components/Icons";

export function CitationPage({ papers, notify }) {
  const [selectedPaperId, setSelectedPaperId] = useState("");
  const [title, setTitle] = useState("");
  const [authorsText, setAuthorsText] = useState("");
  const [year, setYear] = useState("");
  const [venue, setVenue] = useState("");
  const [doi, setDoi] = useState("");
  const [url, setUrl] = useState("");
  const [volume, setVolume] = useState("");
  const [issue, setIssue] = useState("");
  const [pages, setPages] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [output, setOutput] = useState(null);

  const handleLoadFromPaper = (paperIdStr) => {
    setSelectedPaperId(paperIdStr);
    if (!paperIdStr) return;
    const found = papers.find((p) => String(p.id) === paperIdStr);
    if (!found) return;
    setTitle(found.title || "");
    setAuthorsText((found.authors || []).join(", "));
    setYear(found.publication_year ? String(found.publication_year) : "");
    setVenue(found.venue || "");
    setDoi(found.doi || "");
    setUrl(found.pdf_url || "");
  };

  const handleGenerate = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const authors = authorsText
        .split(/[;,]/)
        .map((a) => a.trim())
        .filter(Boolean);

      const res = await api.generateCitations({
        title: title.trim() || null,
        authors,
        publication_year: year.trim() || null,
        venue: venue.trim() || null,
        doi: doi.trim() || null,
        url: url.trim() || null,
        volume: volume.trim() || null,
        issue: issue.trim() || null,
        pages: pages.trim() || null,
        styles: ["ieee", "apa", "mla"],
      });
      setOutput(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = async (text, label) => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      notify(`${label} citation copied.`, "success");
    } catch {
      notify("Clipboard access denied by browser.", "error");
    }
  };

  const validation = output?.validation;

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <h1 className="page-title">Citation Manager</h1>
          <p className="page-subtitle">
            Generate IEEE, APA, and MLA citations via the Citation MCP server without inventing missing metadata.
          </p>
        </div>
      </div>

      <form className="card stack-md" onSubmit={handleGenerate}>
        <div className="row-wrap" style={{ justifyContent: "space-between" }}>
          <div style={{ fontWeight: 600 }}>Paper Metadata</div>
          <select
            className="select"
            style={{ width: 300 }}
            value={selectedPaperId}
            onChange={(e) => handleLoadFromPaper(e.target.value)}
            aria-label="Load metadata from saved paper"
          >
            <option value="">Load from saved paper...</option>
            {papers.map((p) => (
              <option key={p.id} value={String(p.id)}>
                {p.title}
              </option>
            ))}
          </select>
        </div>

        <div className="grid-2">
          <div>
            <label className="field-label" htmlFor="cit-title">
              Title *
            </label>
            <input
              id="cit-title"
              className="input"
              placeholder="Attention Is All You Need"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="cit-authors">
              Authors (comma or semicolon separated)
            </label>
            <input
              id="cit-authors"
              className="input"
              placeholder="Ashish Vaswani, Noam Shazeer"
              value={authorsText}
              onChange={(e) => setAuthorsText(e.target.value)}
            />
          </div>
        </div>

        <div className="grid-4">
          <div>
            <label className="field-label" htmlFor="cit-year">
              Year
            </label>
            <input
              id="cit-year"
              className="input"
              placeholder="2017"
              value={year}
              onChange={(e) => setYear(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="cit-venue">
              Venue / Journal
            </label>
            <input
              id="cit-venue"
              className="input"
              placeholder="NeurIPS"
              value={venue}
              onChange={(e) => setVenue(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="cit-doi">
              DOI
            </label>
            <input
              id="cit-doi"
              className="input"
              placeholder="10.48550/arXiv.1706.03762"
              value={doi}
              onChange={(e) => setDoi(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="cit-url">
              URL (if no DOI)
            </label>
            <input
              id="cit-url"
              className="input"
              placeholder="https://..."
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </div>
        </div>

        <div className="grid-4">
          <div>
            <label className="field-label" htmlFor="cit-vol">
              Volume
            </label>
            <input
              id="cit-vol"
              className="input"
              value={volume}
              onChange={(e) => setVolume(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="cit-issue">
              Issue
            </label>
            <input
              id="cit-issue"
              className="input"
              value={issue}
              onChange={(e) => setIssue(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="cit-pages">
              Pages
            </label>
            <input
              id="cit-pages"
              className="input"
              placeholder="1-11"
              value={pages}
              onChange={(e) => setPages(e.target.value)}
            />
          </div>
          <div style={{ display: "flex", alignItems: "flex-end" }}>
            <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={loading}>
              {loading ? "Generating via MCP..." : "Generate Citations"}
            </button>
          </div>
        </div>
      </form>

      {error && <div className="alert error">{error}</div>}

      {output && (
        <div className="stack-md">
          {validation && (
            <div className={`alert ${validation.is_valid && validation.is_complete_for_citation ? "success" : "warning"}`}>
              <strong>Metadata Check: </strong>
              {validation.errors?.length > 0 && (
                <div>Validation Errors: {validation.errors.join("; ")}</div>
              )}
              {validation.missing_required_fields?.length > 0 && (
                <div>Missing Required: {validation.missing_required_fields.join(", ")}</div>
              )}
              {validation.missing_recommended_fields?.length > 0 && (
                <div>
                  Missing Optional/Recommended (not invented):{" "}
                  {validation.missing_recommended_fields.join(", ")}
                </div>
              )}
              {validation.is_valid &&
                !validation.missing_recommended_fields?.length &&
                "All metadata fields are complete and valid."}
            </div>
          )}

          {["ieee", "apa", "mla"].map((styleKey) => {
            const item = output.citations?.[styleKey];
            if (!item) return null;
            return (
              <div key={styleKey} className="card stack-sm">
                <div className="row-wrap" style={{ justifyContent: "space-between" }}>
                  <div className="row-wrap">
                    <strong>{item.style}</strong>
                    <span className={`badge ${item.is_complete ? "ok" : "pending"}`}>
                      {item.is_complete ? "Complete" : "Partial metadata"}
                    </span>
                  </div>
                  {item.citation && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => handleCopy(item.citation, item.style)}
                    >
                      <Icons.Copy /> Copy
                    </button>
                  )}
                </div>

                {item.success && item.citation ? (
                  <div className="evidence-box" style={{ marginTop: 0, fontSize: 14 }}>
                    {item.citation}
                  </div>
                ) : (
                  <div className="alert error">
                    {(item.errors || ["Unable to generate citation."]).join("; ")}
                  </div>
                )}

                {item.missing_fields?.length > 0 && (
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    Omitted missing fields: {item.missing_fields.join(", ")}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
