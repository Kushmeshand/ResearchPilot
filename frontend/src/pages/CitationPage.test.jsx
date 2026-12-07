import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { CitationPage } from "./CitationPage";
import { api } from "../services/api";
import {
  computeMetadataCompleteness,
  extractPaperCitationMetadata,
  isPopulatedValue,
} from "../utils/citations";

vi.mock("../services/api", () => ({
  api: {
    generateCitations: vi.fn(),
    lookupCitationMetadata: vi.fn(),
    updatePaper: vi.fn(),
  },
}));

const FULL_PAPER = {
  id: 1,
  title: "Biosensors for Precision Livestock Farming",
  authors: ["Ananya Sharma", "Rohan Patel"],
  publication_year: 2024,
  venue: "Computers and Electronics in Agriculture",
  doi: "10.1016/j.compag.2024.108500",
  pdf_url: "https://example.org/livestock.pdf",
  volume: "219",
  issue: "2",
  pages: "15-32",
};

const PARTIAL_PAPER = {
  id: 2,
  title: "Uploaded Draft Without Biblio",
  authors: ["Jane Doe"],
  publication_year: null,
  venue: null,
  doi: null,
  pdf_url: null,
  volume: null,
  issue: null,
  pages: null,
};

describe("citation metadata helpers", () => {
  it("distinguishes actual values from empty strings and placeholder tokens", () => {
    expect(isPopulatedValue("2024")).toBe(true);
    expect(isPopulatedValue("")).toBe(false);
    expect(isPopulatedValue("   ")).toBe(false);
    expect(isPopulatedValue("N/A")).toBe(false);
    expect(isPopulatedValue("Unknown")).toBe(false);
    expect(isPopulatedValue("--")).toBe(false);
  });

  it("computes accurate completeness across all 9 fields", () => {
    const full = computeMetadataCompleteness(extractPaperCitationMetadata(FULL_PAPER));
    expect(full.populatedCount).toBe(9);
    expect(full.totalFields).toBe(9);
    expect(full.percentage).toBe(100);
    expect(full.statusLabel).toBe("Complete metadata");

    const partial = computeMetadataCompleteness(extractPaperCitationMetadata(PARTIAL_PAPER));
    expect(partial.populatedCount).toBe(2);
    expect(partial.statusLabel).toBe("Partial metadata");
    expect(partial.missingFields).toEqual([
      "Year",
      "Venue",
      "DOI",
      "URL",
      "Volume",
      "Issue",
      "Pages",
    ]);
  });
});

describe("CitationPage", () => {
  const notify = vi.fn();
  const onPaperUpdated = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("populates all 9 fields when selecting a paper and resets missing fields when switching", () => {
    render(
      <CitationPage
        papers={[FULL_PAPER, PARTIAL_PAPER]}
        notify={notify}
        onPaperUpdated={onPaperUpdated}
      />
    );

    const select = screen.getByLabelText(/Load metadata from saved paper/i);

    // Select full paper -> all 9 fields auto-populated
    fireEvent.change(select, { target: { value: "1" } });
    expect(screen.getByLabelText(/^Title/i)).toHaveValue(FULL_PAPER.title);
    expect(screen.getByLabelText(/^Authors/i)).toHaveValue("Ananya Sharma, Rohan Patel");
    expect(screen.getByLabelText(/^Year/i)).toHaveValue("2024");
    expect(screen.getByLabelText(/^Venue/i)).toHaveValue(FULL_PAPER.venue);
    expect(screen.getByLabelText(/^DOI/i)).toHaveValue(FULL_PAPER.doi);
    expect(screen.getByLabelText(/^URL/i)).toHaveValue(FULL_PAPER.pdf_url);
    expect(screen.getByLabelText(/^Volume/i)).toHaveValue("219");
    expect(screen.getByLabelText(/^Issue/i)).toHaveValue("2");
    expect(screen.getByLabelText(/^Pages/i)).toHaveValue("15-32");
    expect(screen.getByText("9 / 9 fields (100%)")).toBeInTheDocument();

    // Switch to partial paper -> stale fields clear to empty strings, not left over
    fireEvent.change(select, { target: { value: "2" } });
    expect(screen.getByLabelText(/^Title/i)).toHaveValue(PARTIAL_PAPER.title);
    expect(screen.getByLabelText(/^Authors/i)).toHaveValue("Jane Doe");
    expect(screen.getByLabelText(/^Year/i)).toHaveValue("");
    expect(screen.getByLabelText(/^Venue/i)).toHaveValue("");
    expect(screen.getByLabelText(/^DOI/i)).toHaveValue("");
    expect(screen.getByLabelText(/^Volume/i)).toHaveValue("");
    expect(screen.getByLabelText(/^Issue/i)).toHaveValue("");
    expect(screen.getByLabelText(/^Pages/i)).toHaveValue("");
    expect(screen.getByText("2 / 9 fields (22%)")).toBeInTheDocument();
  });

  it("looks up missing metadata, handles lookup errors, saves manual edits, and generates citations", async () => {
    api.lookupCitationMetadata
      .mockResolvedValueOnce({
        found: false,
        verified: false,
        status: "lookup_error",
        message: "Crossref request timed out.",
      })
      .mockResolvedValueOnce({
        found: true,
        verified: true,
        status: "matched",
        source_used: "crossref",
        title_similarity: 0.98,
        author_match: true,
        metadata: {
          source: "crossref",
          title: PARTIAL_PAPER.title,
          authors: ["Jane Doe"],
          publication_year: 2025,
          venue: "Sensors Letters",
          doi: "10.1000/sl.2025.09",
          url: "https://doi.org/10.1000/sl.2025.09",
          volume: "9",
          issue: null,
          pages: "44-51",
        },
      });

    api.updatePaper.mockResolvedValue({ ...PARTIAL_PAPER, publication_year: 2025 });
    api.generateCitations.mockResolvedValue({
      validation: {
        is_valid: true,
        is_complete_for_citation: true,
        missing_required_fields: [],
        missing_recommended_fields: [],
        errors: [],
      },
      citations: {
        ieee: {
          style: "IEEE",
          success: true,
          is_complete: true,
          citation: 'J. Doe, "Uploaded Draft Without Biblio," Sensors Letters, vol. 9, pp. 44-51, 2025, doi: 10.1000/sl.2025.09.',
          missing_fields: [],
        },
        apa: {
          style: "APA",
          success: true,
          is_complete: true,
          citation: "Doe, J. (2025). Uploaded Draft Without Biblio. Sensors Letters, 9, 44-51. https://doi.org/10.1000/sl.2025.09",
          missing_fields: [],
        },
        mla: {
          style: "MLA",
          success: true,
          is_complete: true,
          citation: 'Doe, Jane. "Uploaded Draft Without Biblio." Sensors Letters, vol. 9, 2025, pp. 44-51, https://doi.org/10.1000/sl.2025.09.',
          missing_fields: [],
        },
      },
    });

    render(
      <CitationPage
        papers={[PARTIAL_PAPER]}
        notify={notify}
        onPaperUpdated={onPaperUpdated}
      />
    );

    fireEvent.change(screen.getByLabelText(/Load metadata from saved paper/i), {
      target: { value: "2" },
    });

    // First lookup fails gracefully
    fireEvent.click(screen.getByRole("button", { name: /Lookup Missing Metadata/i }));
    await waitFor(() => {
      expect(screen.getByText("Crossref request timed out.")).toBeInTheDocument();
    });

    // Second lookup succeeds and fills retrieved fields without inventing issue
    fireEvent.click(screen.getByRole("button", { name: /Lookup Missing Metadata/i }));
    await waitFor(() => {
      expect(screen.getByLabelText(/^Year/i)).toHaveValue("2025");
    });
    expect(screen.getByLabelText(/^Venue/i)).toHaveValue("Sensors Letters");
    expect(screen.getByLabelText(/^DOI/i)).toHaveValue("10.1000/sl.2025.09");
    expect(screen.getByLabelText(/^Volume/i)).toHaveValue("9");
    expect(screen.getByLabelText(/^Issue/i)).toHaveValue("");
    expect(screen.getByLabelText(/^Pages/i)).toHaveValue("44-51");

    // Manual edit + save back to paper record
    fireEvent.change(screen.getByLabelText(/^Issue/i), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: /Save Metadata to Paper/i }));
    await waitFor(() => {
      expect(api.updatePaper).toHaveBeenCalledWith(
        2,
        expect.objectContaining({
          publication_year: 2025,
          venue: "Sensors Letters",
          doi: "10.1000/sl.2025.09",
          volume: "9",
          issue: "3",
          pages: "44-51",
        })
      );
    });

    // Generate IEEE/APA/MLA citations via Citation MCP server
    fireEvent.click(screen.getByRole("button", { name: /Generate Citations/i }));
    await waitFor(() => {
      expect(screen.getByText("IEEE")).toBeInTheDocument();
      expect(screen.getByText("APA")).toBeInTheDocument();
      expect(screen.getByText("MLA")).toBeInTheDocument();
    });
    expect(api.generateCitations).toHaveBeenCalledWith(
      expect.objectContaining({
        title: PARTIAL_PAPER.title,
        publication_year: "2025",
        venue: "Sensors Letters",
        volume: "9",
        issue: "3",
        pages: "44-51",
      })
    );
  });
});
