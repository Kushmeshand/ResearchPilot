const PLACEHOLDER_LITERALS = new Set([
  "n/a",
  "na",
  "none",
  "null",
  "undefined",
  "unknown",
  "tbd",
  "pending",
  "-",
  "--",
]);

export const CITATION_METADATA_FIELDS = [
  { key: "title", label: "Title", tier: "required" },
  { key: "authorsText", label: "Authors", tier: "recommended" },
  { key: "year", label: "Year", tier: "recommended" },
  { key: "venue", label: "Venue", tier: "recommended" },
  { key: "doi", label: "DOI", tier: "recommended" },
  { key: "url", label: "URL", tier: "optional" },
  { key: "volume", label: "Volume", tier: "optional" },
  { key: "issue", label: "Issue", tier: "optional" },
  { key: "pages", label: "Pages", tier: "optional" },
];

export function isPopulatedValue(value) {
  if (value === null || value === undefined) return false;
  if (Array.isArray(value)) {
    return value.some((item) => isPopulatedValue(item));
  }
  const trimmed = String(value).trim();
  if (!trimmed) return false;
  return !PLACEHOLDER_LITERALS.has(trimmed.toLowerCase());
}

export function normalizeFieldValue(value) {
  if (!isPopulatedValue(value)) return "";
  return String(value).trim();
}

export function extractPaperCitationMetadata(paper) {
  if (!paper) {
    return {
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
  }
  const cleanAuthors = Array.isArray(paper.authors)
    ? paper.authors.map((a) => String(a || "").trim()).filter((a) => isPopulatedValue(a))
    : [];

  return {
    title: normalizeFieldValue(paper.title),
    authorsText: cleanAuthors.join(", "),
    year:
      paper.publication_year !== null && paper.publication_year !== undefined
        ? normalizeFieldValue(String(paper.publication_year))
        : "",
    venue: normalizeFieldValue(paper.venue),
    doi: normalizeFieldValue(paper.doi),
    url: normalizeFieldValue(paper.pdf_url),
    volume: normalizeFieldValue(paper.volume),
    issue: normalizeFieldValue(paper.issue),
    pages: normalizeFieldValue(paper.pages),
  };
}

export function computeMetadataCompleteness(fields) {
  const populatedFields = [];
  const missingRequired = [];
  const missingRecommended = [];
  const missingOptional = [];
  const fieldStatus = {};

  for (const field of CITATION_METADATA_FIELDS) {
    const present = isPopulatedValue(fields?.[field.key]);
    fieldStatus[field.key] = present;
    if (present) {
      populatedFields.push(field.label);
    } else if (field.tier === "required") {
      missingRequired.push(field.label);
    } else if (field.tier === "recommended") {
      missingRecommended.push(field.label);
    } else {
      missingOptional.push(field.label);
    }
  }

  const totalFields = CITATION_METADATA_FIELDS.length;
  const populatedCount = populatedFields.length;
  const percentage = Math.round((populatedCount / totalFields) * 100);
  const missingFields = [...missingRequired, ...missingRecommended, ...missingOptional];

  const hasCore =
    fieldStatus.title && fieldStatus.authorsText && fieldStatus.year;
  const hasLocator = fieldStatus.doi || fieldStatus.url;

  let status = "minimal";
  let statusLabel = "Minimal metadata";
  let badgeClass = "error";

  if (hasCore && fieldStatus.venue && hasLocator && populatedCount >= 7) {
    status = "complete";
    statusLabel = "Complete metadata";
    badgeClass = "ok";
  } else if (hasCore) {
    status = "good";
    statusLabel = "Core complete (optional fields missing)";
    badgeClass = "ok";
  } else if (fieldStatus.title && populatedCount >= 2) {
    status = "partial";
    statusLabel = "Partial metadata";
    badgeClass = "pending";
  } else if (fieldStatus.title) {
    status = "minimal";
    statusLabel = "Partial metadata (title only)";
    badgeClass = "pending";
  }

  return {
    populatedCount,
    totalFields,
    percentage,
    status,
    statusLabel,
    badgeClass,
    fieldStatus,
    populatedFields,
    missingRequired,
    missingRecommended,
    missingOptional,
    missingFields,
  };
}

export function mergeVerifiedMetadata(currentFields, candidate, overwriteExisting = false) {
  if (!candidate) {
    return { nextFields: { ...currentFields }, updatedLabels: [] };
  }

  const next = { ...currentFields };
  const updatedLabels = [];

  const applyValue = (key, label, incoming) => {
    const cleanIncoming = normalizeFieldValue(incoming);
    if (!cleanIncoming) return;
    if (overwriteExisting || !isPopulatedValue(next[key])) {
      if (next[key] !== cleanIncoming) {
        next[key] = cleanIncoming;
        updatedLabels.push(label);
      }
    }
  };

  applyValue("title", "Title", candidate.title);
  if (Array.isArray(candidate.authors) && candidate.authors.length > 0) {
    applyValue("authorsText", "Authors", candidate.authors.join(", "));
  }
  applyValue(
    "year",
    "Year",
    candidate.publication_year !== null && candidate.publication_year !== undefined
      ? String(candidate.publication_year)
      : ""
  );
  applyValue("venue", "Venue", candidate.venue);
  applyValue("doi", "DOI", candidate.doi);
  applyValue("url", "URL", candidate.url);
  applyValue("volume", "Volume", candidate.volume);
  applyValue("issue", "Issue", candidate.issue);
  applyValue("pages", "Pages", candidate.pages);

  return { nextFields: next, updatedLabels };
}
