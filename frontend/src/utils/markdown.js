const CODE_OR_MATH_SPAN_RE =
  /(```[\s\S]*?```|`[^`\n]+`|\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$[^$\n]+\$)/g;

const ESCAPED_MARKDOWN_RE = /\\([*_#|`[\]])/g;

/**
 * Normalize backend Markdown output before parsing:
 * - Unescapes literal escaped markdown like \*\*bold\*\* or \*italic\* outside code/math.
 * - Converts \(...\) and \[...\] LaTeX delimiters to $...$ and $$...$$ for remark-math.
 * - Normalizes excessive blank lines.
 */
export function normalizeMarkdown(rawText) {
  if (!rawText || typeof rawText !== "string") {
    return "";
  }

  const segments = rawText.split(CODE_OR_MATH_SPAN_RE);
  const normalized = segments
    .map((segment, idx) => {
      if (idx % 2 === 1) {
        if (segment.startsWith("\\(") && segment.endsWith("\\)")) {
          return `$${segment.slice(2, -2).trim()}$`;
        }
        if (segment.startsWith("\\[") && segment.endsWith("\\]")) {
          return `\n$$\n${segment.slice(2, -2).trim()}\n$$\n`;
        }
        return segment;
      }
      return segment.replace(ESCAPED_MARKDOWN_RE, "$1");
    })
    .join("");

  return normalized.replace(/\n{3,}/g, "\n\n").trim();
}
