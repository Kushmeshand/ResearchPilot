import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { normalizeMarkdown } from "../utils/markdown";

describe("normalizeMarkdown", () => {
  it("unescapes escaped bold, italic, heading, and table markdown", () => {
    const raw =
      "\\#\\# Methodology\n\\*\\*Electrochemical biosensors\\*\\* detect \\*cortisol\\*.\n\\| Sensor \\| LOD \\|";
    const normalized = normalizeMarkdown(raw);
    expect(normalized).toContain("## Methodology");
    expect(normalized).toContain("**Electrochemical biosensors** detect *cortisol*.");
    expect(normalized).toContain("| Sensor | LOD |");
  });

  it("preserves escaped symbols inside fenced code blocks and inline code", () => {
    const raw =
      "Outside \\*\\*bold\\*\\* and inline `\\*\\*keep\\*\\*`.\n\n```python\nx = \"\\*\\*kept\\*\\*\"\n```";
    const normalized = normalizeMarkdown(raw);
    expect(normalized).toContain("Outside **bold**");
    expect(normalized).toContain("`\\*\\*keep\\*\\*`");
    expect(normalized).toContain('x = "\\*\\*kept\\*\\*"');
  });

  it("converts escaped LaTeX delimiters \\(...\\) and \\[...\\] to $ and $$", () => {
    const raw = "Sensitivity is \\(S = 4.2\\,\\mu A\\) and:\n\\[LOD = \\frac{3\\sigma}{m}\\]";
    const normalized = normalizeMarkdown(raw);
    expect(normalized).toContain("$S = 4.2\\,\\mu A$");
    expect(normalized).toContain("$$\nLOD = \\frac{3\\sigma}{m}\n$$");
  });
});

describe("MarkdownRenderer", () => {
  it("renders headings, bold, italic, lists, blockquotes, and code blocks properly", () => {
    const md = [
      "## Summary",
      "",
      "1. **Primary Method**: Uses *impedance spectroscopy* for detection.",
      "2. **Validation**: Tested in dairy cattle.",
      "",
      "- Sub-point A",
      "- Sub-point B",
      "",
      "> Key note on calibration stability (Livestock Review, p. 3).",
      "",
      "```json",
      '{"sensor": "ISFET"}',
      "```",
    ].join("\n");

    const { container } = render(<MarkdownRenderer content={md} />);

    expect(screen.getByRole("heading", { level: 2, name: "Summary" })).toBeInTheDocument();
    expect(container.querySelector("strong")?.textContent).toBe("Primary Method");
    expect(container.querySelector("em")?.textContent).toBe("impedance spectroscopy");
    expect(container.querySelector("ol")).toBeInTheDocument();
    expect(container.querySelector("ul")).toBeInTheDocument();
    expect(container.querySelector("blockquote")).toHaveTextContent(
      "Key note on calibration stability (Livestock Review, p. 3)."
    );
    expect(container.querySelector("pre code")).toHaveTextContent('{"sensor": "ISFET"}');
  });

  it("renders GitHub-flavored Markdown tables inside a scroll wrapper", () => {
    const md = [
      "| Biosensor | Target | LOD | Source |",
      "| --- | --- | --- | --- |",
      "| Graphene FET | Cortisol | 0.1 ng/mL | (Review, p. 2) |",
      "| Optical SPR | Progesterone | 0.5 ng/mL | (Review, p. 4) |",
    ].join("\n");

    const { container } = render(<MarkdownRenderer content={md} />);
    const table = screen.getByRole("table");
    expect(table).toBeInTheDocument();
    expect(table.closest(".md-table-wrap")).toBeInTheDocument();
    expect(screen.getByText("Graphene FET")).toBeInTheDocument();
    expect(screen.getByText("0.5 ng/mL")).toBeInTheDocument();
  });

  it("unescapes literal backslash-escaped markdown before rendering", () => {
    const escaped = "\\#\\# Results\n\\*\\*Accuracy\\*\\*: 96.4% (Review, p. 5).";
    const { container } = render(<MarkdownRenderer content={escaped} />);
    expect(screen.getByRole("heading", { level: 2, name: "Results" })).toBeInTheDocument();
    expect(container.querySelector("strong")?.textContent).toBe("Accuracy");
    expect(container.textContent).not.toContain("\\*\\*");
  });

  it("renders LaTeX math with KaTeX", () => {
    const md = "Linear equation: $y = mx + b$";
    const { container } = render(<MarkdownRenderer content={md} />);
    expect(container.querySelector(".katex")).toBeInTheDocument();
  });

  it("does not execute or render raw HTML / XSS payloads", () => {
    const malicious =
      'Safe text <script>window.__xss=1</script> <img src="x" onerror="alert(1)" /> [Click](javascript:alert(1))';
    const { container } = render(<MarkdownRenderer content={malicious} />);
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(window.__xss).toBeUndefined();
    const link = container.querySelector("a");
    if (link) {
      expect(link.getAttribute("href") || "").not.toMatch(/^javascript:/i);
    }
  });
});
