import React, { useMemo, useState } from "react";
import { api } from "../services/api";
import { Icons } from "../components/Icons";
import {
  computeMetadataCompleteness,
  extractPaperCitationMetadata,
  isPopulatedValue,
  mergeVerifiedMetadata,
  normalizeFieldValue,
} from "../utils/citations";

const EMPTY_FIELDS = {
  title: "",
  authorsText: "",
  year: "",
  venue: "",
  doi: "",
  url: "",
  volume: "",
  issue: "",
  pages: "",
};

function FieldLabel({ htmlFor, label, present, required = false }) {
  return (
    <div className="cit-label-row">
      <label className="field-label" htmlFor={htmlFor} style={{ margin: 0 }}>
        {label}
        {required ? " *" : ""}
      </label>
      <span className={`cit-field-tag ${present ? "set" : "missing"}`}>
        {present ? "Set" : "Empty"}
      </span>
    </div>
  );
}

export function CitationPage({ papers, notify, onPaperUpdated }) {
  const [selectedPaperId, setSelectedPaperId] = useState("");
  const [fields, setFields] = useState(EMPTY_FIELDS);
  const [lookupSource, setLookupSource] = useState("auto");

  const [loading, setLoading] = useState(false);
  const [lookingUp, setLookingUp] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [lookupFeedback, setLookupFeedback] = useState(null);
  const [output, setOutput] = useState(null);

  const selectedPaper = useMemo(
    () => papers.find((p) => String(p.id) === selectedPaperId) || null,
    [papers, selectedPaperId]
  );

  const completeness = useMemo(() => computeMetadataCompleteness(fields), [fields]);

  const isDirtyAgainstSaved = useMemo(() => {
    if (!selectedPaper) return false;
    const saved = extractPaperCitationMetadata(selectedPaper);
    return Object.keys(EMPTY_FIELDS).some(
      (key) => normalizeFieldValue(fields[key]) !== normalizeFieldValue(saved[key])
    );
  }, [selectedPaper, fields]);

  const updateField = (key, value) => {
    setFields((prev) => ({ ...prev, [key]: value }));
  };

  const handleLoadFromPaper = (paperIdStr) => {
    setSelectedPaperId(paperIdStr);
    setError("");
    setLookupFeedback(null);
    setOutput(null);

    if (!paperIdStr) {
      setFields(EMPTY_FIELDS);
      return;
    }

    const found = papers.find((p) => String(p.id) === paperIdStr);
    if (!found) {
      setFields(EMPTY_FIELDS);
      return;
    }
    setFields(extractPaperCitationMetadata(found));
  };

  const buildAuthorsList = (rawAuthorsText) =>
    String(rawAuthorsText || "")
      .split(/[;,]/)
      .map((a) => normalizeFieldValue(a))
      .filter(Boolean);

  const buildCitationPayload = () => {
    const cleanTitle = normalizeFieldValue(fields.title);
    const cleanYear = normalizeFieldValue(fields.year);
    return {
      title: cleanTitle || null,
      authors: buildAuthorsList(fields.authorsText),
      publication_year: cleanYear || null,
      venue: normalizeFieldValue(fields.venue) || null,
      doi: normalizeFieldValue(fields.doi) || null,
      url: normalizeFieldValue(fields.url) || null,
      volume: normalizeFieldValue(fields.volume) || null,
      issue: normalizeFieldValue(fields.issue) || null,
      pages: normalizeFieldValue(fields.pages) || null,
      styles: ["ieee", "apa", "mla"],
    };
  };

  const handleLookupMetadata = async () => {
    const cleanTitle = normalizeFieldValue(fields.title);
    const cleanDoi = normalizeFieldValue(fields.doi);
    if (!cleanTitle && !cleanDoi) {
      setLookupFeedback({
        type: "error",
        message: "Enter a paper title or DOI first so Crossref/OpenAlex can verify the match.",
      });
      return;
    }

    setLookingUp(true);
    setError("");
    setLookupFeedback(null);
    try {
      const cleanYear = normalizeFieldValue(fields.year);
      const parsedYear = cleanYear && /^\d{4}$/.test(cleanYear) ? Number(cleanYear) : null;
      const res = await api.lookupCitationMetadata({
        paper_id: selectedPaper ? selectedPaper.id : null,
        title: cleanTitle || null,
        authors: buildAuthorsList(fields.authorsText),
        publication_year: parsedYear,
        doi: cleanDoi || null,
        source: lookupSource,
        apply_to_paper: false,
      });

      if (res.verified && res.metadata) {
        const { nextFields, updatedLabels } = mergeVerifiedMetadata(fields, res.metadata, false);
        setFields(nextFields);
        const simPct =
          typeof res.title_similarity === "number"
            ? `${Math.round(res.title_similarity * 100)}% title match`
            : "Verified";
        const authorTag =
          res.author_match === true
            ? " · Authors verified"
            : res.author_match === null
            ? ""
            : "";

        if (updatedLabels.length > 0) {
          setLookupFeedback({
            type: "success",
            message: `Verified via ${res.source_used} (${simPct}${authorTag}). Filled: ${updatedLabels.join(", ")}. Review and click "Save Metadata to Paper" if you want to persist changes.`,
          });
          notify(`Metadata lookup filled ${updatedLabels.length} field(s).`, "success");
        } else {
          setLookupFeedback({
            type: "info",
            message: `Matched via ${res.source_used} (${simPct}${authorTag}), but all available fields are already populated or absent in upstream records.`,
          });
        }
      } else {
        setLookupFeedback({
          type: res.status === "verification_failed" ? "warning" : "error",
          message: res.message || "Metadata lookup could not verify a matching record.",
        });
      }
    } catch (err) {
      setLookupFeedback({
        type: "error",
        message: err.message || "Metadata lookup request failed.",
      });
    } finally {
      setLookingUp(false);
    }
  };

  const handleSaveToPaper = async () => {
    if (!selectedPaper) return;
    const cleanTitle = normalizeFieldValue(fields.title);
    if (!cleanTitle) {
      setError("Title is required before saving metadata to the paper record.");
      return;
    }
    const cleanYear = normalizeFieldValue(fields.year);
    let parsedYear = null;
    if (cleanYear) {
      if (!/^\d{4}$/.test(cleanYear) || Number(cleanYear) < 1450 || Number(cleanYear) > 2100) {
        setError("Publication year must be a valid 4-digit year between 1450 and 2100.");
        return;
      }
      parsedYear = Number(cleanYear);
    }

    setSaving(true);
    setError("");
    try {
      await api.updatePaper(selectedPaper.id, {
        title: cleanTitle,
        authors: buildAuthorsList(fields.authorsText),
        publication_year: parsedYear,
        venue: normalizeFieldValue(fields.venue) || null,
        doi: normalizeFieldValue(fields.doi) || null,
        pdf_url: normalizeFieldValue(fields.url) || null,
        volume: normalizeFieldValue(fields.volume) || null,
        issue: normalizeFieldValue(fields.issue) || null,
        pages: normalizeFieldValue(fields.pages) || null,
      });
      if (typeof onPaperUpdated === "function") {
        await onPaperUpdated();
      }
      notify("Paper metadata saved.", "success");
    } catch (err) {
      setError(err.message || "Failed to save paper metadata.");
    } finally {
      setSaving(false);
    }
  };

  const handleGenerate = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const res = await api.generateCitations(buildCitationPayload());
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
        <div className="row-wrap" style={{ justifyContent: "space-between", gap: 12 }}>
          <div style={{ fontWeight: 600 }}>Paper Metadata</div>
          <div className="row-wrap" style={{ gap: 8 }}>
            <select
              className="select"
              style={{ width: 320 }}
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
            {selectedPaper && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={handleSaveToPaper}
                disabled={saving || !isDirtyAgainstSaved}
              >
                {saving ? "Saving..." : "Save Metadata to Paper"}
              </button>
            )}
          </div>
        </div>

        {/* Metadata Completeness Indicator */}
        <div className="cit-completeness-card" role="status" aria-live="polite">
          <div className="row-wrap" style={{ justifyContent: "space-between", gap: 8 }}>
            <div className="row-wrap" style={{ gap: 8 }}>
              <strong>Metadata Completeness</strong>
              <span className={`badge ${completeness.badgeClass}`}>
                {completeness.statusLabel}
              </span>
            </div>
            <span style={{ fontSize: 13, color: "var(--text-secondary)", fontWeight: 600 }}>
              {completeness.populatedCount} / {completeness.totalFields} fields ({completeness.percentage}%)
            </span>
          </div>
          <div className="cit-progress-track">
            <div
              className={`cit-progress-fill ${completeness.badgeClass}`}
              style={{ width: `${completeness.percentage}%` }}
            />
          </div>
          {completeness.missingFields.length > 0 ? (
            <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
              <strong>Missing:</strong> {completeness.missingFields.join(", ")}
            </div>
          ) : (
            <div style={{ fontSize: 12.5, color: "var(--success-text, #166534)" }}>
              All 9 bibliographic metadata fields are populated.
            </div>
          )}
        </div>

        {/* Verified External Metadata Lookup Bar */}
        <div className="cit-lookup-bar">
          <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
            Missing publication details? Look up verified metadata from Crossref or OpenAlex without inventing values.
          </div>
          <div className="row-wrap" style={{ gap: 8 }}>
            <select
              className="select"
              style={{ width: 210 }}
              value={lookupSource}
              onChange={(e) => setLookupSource(e.target.value)}
              aria-label="Metadata lookup source"
            >
              <option value="auto">Auto (Crossref, then OpenAlex)</option>
              <option value="crossref">Crossref only</option>
              <option value="openalex">OpenAlex only</option>
            </select>
            <button
              type="button"
              className="btn btn-sm"
              onClick={handleLookupMetadata}
              disabled={lookingUp}
            >
              {lookingUp ? "Looking up metadata..." : "Lookup Missing Metadata"}
            </button>
          </div>
        </div>

        {lookupFeedback && (
          <div className={`alert ${lookupFeedback.type}`}>
            {lookupFeedback.message}
          </div>
        )}

        <div className="grid-2">
          <div>
            <FieldLabel
              htmlFor="cit-title"
              label="Title"
              required
              present={isPopulatedValue(fields.title)}
            />
            <input
              id="cit-title"
              className={`input ${isPopulatedValue(fields.title) ? "" : "is-missing"}`}
              placeholder="Missing — enter paper title"
              value={fields.title}
              onChange={(e) => updateField("title", e.target.value)}
            />
          </div>
          <div>
            <FieldLabel
              htmlFor="cit-authors"
              label="Authors (comma or semicolon separated)"
              present={isPopulatedValue(fields.authorsText)}
            />
            <input
              id="cit-authors"
              className={`input ${isPopulatedValue(fields.authorsText) ? "" : "is-missing"}`}
              placeholder="Missing — enter authors or use lookup"
              value={fields.authorsText}
              onChange={(e) => updateField("authorsText", e.target.value)}
            />
          </div>
        </div>

        <div className="grid-4">
          <div>
            <FieldLabel
              htmlFor="cit-year"
              label="Year"
              present={isPopulatedValue(fields.year)}
            />
            <input
              id="cit-year"
              className={`input ${isPopulatedValue(fields.year) ? "" : "is-missing"}`}
              placeholder="Not set"
              value={fields.year}
              onChange={(e) => updateField("year", e.target.value)}
            />
          </div>
          <div>
            <FieldLabel
              htmlFor="cit-venue"
              label="Venue / Journal"
              present={isPopulatedValue(fields.venue)}
            />
            <input
              id="cit-venue"
              className={`input ${isPopulatedValue(fields.venue) ? "" : "is-missing"}`}
              placeholder="Not set"
              value={fields.venue}
              onChange={(e) => updateField("venue", e.target.value)}
            />
          </div>
          <div>
            <FieldLabel
              htmlFor="cit-doi"
              label="DOI"
              present={isPopulatedValue(fields.doi)}
            />
            <input
              id="cit-doi"
              className={`input ${isPopulatedValue(fields.doi) ? "" : "is-missing"}`}
              placeholder="Not set"
              value={fields.doi}
              onChange={(e) => updateField("doi", e.target.value)}
            />
          </div>
          <div>
            <FieldLabel
              htmlFor="cit-url"
              label="URL"
              present={isPopulatedValue(fields.url)}
            />
            <input
              id="cit-url"
              className={`input ${isPopulatedValue(fields.url) ? "" : "is-missing"}`}
              placeholder="Not set"
              value={fields.url}
              onChange={(e) => updateField("url", e.target.value)}
            />
          </div>
        </div>

        <div className="grid-4">
          <div>
            <FieldLabel
              htmlFor="cit-vol"
              label="Volume"
              present={isPopulatedValue(fields.volume)}
            />
            <input
              id="cit-vol"
              className={`input ${isPopulatedValue(fields.volume) ? "" : "is-missing"}`}
              placeholder="Not set"
              value={fields.volume}
              onChange={(e) => updateField("volume", e.target.value)}
            />
          </div>
          <div>
            <FieldLabel
              htmlFor="cit-issue"
              label="Issue"
              present={isPopulatedValue(fields.issue)}
            />
            <input
              id="cit-issue"
              className={`input ${isPopulatedValue(fields.issue) ? "" : "is-missing"}`}
              placeholder="Not set"
              value={fields.issue}
              onChange={(e) => updateField("issue", e.target.value)}
            />
          </div>
          <div>
            <FieldLabel
              htmlFor="cit-pages"
              label="Pages"
              present={isPopulatedValue(fields.pages)}
            />
            <input
              id="cit-pages"
              className={`input ${isPopulatedValue(fields.pages) ? "" : "is-missing"}`}
              placeholder="Not set"
              value={fields.pages}
              onChange={(e) => updateField("pages", e.target.value)}
            />
          </div>
          <div style={{ display: "flex", alignItems: "flex-end" }}>
            <button
              type="submit"
              className="btn btn-primary"
              style={{ width: "100%" }}
              disabled={loading}
            >
              {loading ? "Generating via MCP..." : "Generate Citations"}
            </button>
          </div>
        </div>
      </form>

      {error && <div className="alert error">{error}</div>}

      {output && (
        <div className="stack-md">
          {validation && (
            <div
              className={`alert ${
                validation.is_valid && validation.is_complete_for_citation
                  ? "success"
                  : "warning"
              }`}
            >
              <strong>MCP Validation Check: </strong>
              {validation.errors?.length > 0 && (
                <div>Validation Errors: {validation.errors.join("; ")}</div>
              )}
              {validation.missing_required_fields?.length > 0 && (
                <div>Missing Required: {validation.missing_required_fields.join(", ")}</div>
              )}
              {validation.missing_recommended_fields?.length > 0 && (
                <div>
                  Missing Recommended (not invented):{" "}
                  {validation.missing_recommended_fields.join(", ")}
                </div>
              )}
              {validation.is_valid &&
                !validation.missing_recommended_fields?.length &&
                "All required and recommended metadata fields are valid."}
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
