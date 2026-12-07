import React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { normalizeMarkdown } from "../utils/markdown";

const MARKDOWN_COMPONENTS = {
  a: ({ node, children, href, ...props }) => (
    <a href={href} target="_blank" rel="noopener noreferrer" {...props}>
      {children}
    </a>
  ),
  table: ({ node, children, ...props }) => (
    <div className="md-table-wrap">
      <table className="md-table" {...props}>
        {children}
      </table>
    </div>
  ),
};

export function MarkdownRenderer({ content }) {
  const normalized = normalizeMarkdown(content);
  if (!normalized) return null;

  return (
    <div className="markdown-body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={MARKDOWN_COMPONENTS}
      >
        {normalized}
      </ReactMarkdown>
    </div>
  );
}
