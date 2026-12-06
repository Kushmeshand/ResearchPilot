import React from "react";
import { Icons } from "./Icons";

export const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", Icon: Icons.Dashboard },
  { id: "discovery", label: "Research Discovery", Icon: Icons.Search },
  { id: "library", label: "Paper Library", Icon: Icons.Library },
  { id: "chat", label: "AI Research Chat", Icon: Icons.Chat },
  { id: "compare", label: "Paper Comparison", Icon: Icons.Compare },
  { id: "analysis", label: "Research Analysis", Icon: Icons.Analysis },
  { id: "citations", label: "Citation Manager", Icon: Icons.Citation },
];

export function Sidebar({ activePage, onNavigate, health, mobileOpen, onCloseMobile }) {
  const mcpServers = Object.values(health?.mcp_host || {});
  const connectedCount = mcpServers.filter((s) => s.connected).length;
  const totalCount = mcpServers.length;
  const dotClass = !health
    ? "err"
    : health.database === "connected" && connectedCount === totalCount
      ? "ok"
      : "warn";

  return (
    <aside className={`sidebar ${mobileOpen ? "open" : ""}`} aria-label="Main navigation">
      <div className="brand">
        <div className="brand-mark">RP</div>
        <div>
          <div className="brand-name">ResearchPilot</div>
          <div className="brand-sub">MCP + Gemini Assistant</div>
        </div>
      </div>

      <nav className="nav-list">
        {NAV_ITEMS.map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            className={`nav-item ${activePage === id ? "active" : ""}`}
            onClick={() => {
              onNavigate(id);
              onCloseMobile();
            }}
          >
            <Icon />
            <span>{label}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div className="status-row">
          <span className={`dot ${dotClass}`} />
          <span>{health ? `API ${health.status.toUpperCase()}` : "API Offline"}</span>
        </div>
        <div style={{ marginTop: 4 }}>
          MCP Servers: {connectedCount}/{totalCount || 3} connected
        </div>
      </div>
    </aside>
  );
}
