import React, { useEffect, useState } from "react";
import { api } from "../services/api";
import { Modal } from "../components/Modal";

export function DashboardPage({ onNavigate, onOpenChatConversation, notify, onDataChanged }) {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [projectModalOpen, setProjectModalOpen] = useState(false);
  const [newProjectTitle, setNewProjectTitle] = useState("");
  const [newProjectQuestion, setNewProjectQuestion] = useState("");
  const [creating, setCreating] = useState(false);

  const loadSummary = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.getDashboard();
      setSummary(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSummary();
  }, []);

  const handleCreateProject = async (e) => {
    e.preventDefault();
    if (!newProjectTitle.trim()) return;
    setCreating(true);
    try {
      await api.createProject({
        title: newProjectTitle.trim(),
        research_question: newProjectQuestion.trim() || null,
      });
      setNewProjectTitle("");
      setNewProjectQuestion("");
      setProjectModalOpen(false);
      notify("Research project created.", "success");
      await loadSummary();
      onDataChanged();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setCreating(false);
    }
  };

  const handleDeleteProject = async (projectId) => {
    try {
      await api.deleteProject(projectId);
      notify("Project deleted.", "success");
      await loadSummary();
      onDataChanged();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  const completedCount = summary?.status_breakdown?.completed || 0;
  const mcpList = Object.values(summary?.mcp_host || {});

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <h1 className="page-title">Research Dashboard</h1>
          <p className="page-subtitle">
            Monitor indexed papers, active research projects, MCP servers, and recent conversations.
          </p>
        </div>
        <div className="row-wrap">
          <button type="button" className="btn" onClick={() => setProjectModalOpen(true)}>
            + New Project
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onNavigate("library")}
          >
            Upload PDFs
          </button>
        </div>
      </div>

      {error && <div className="alert error">{error}</div>}

      {loading ? (
        <div className="card">Loading workspace metrics...</div>
      ) : summary ? (
        <>
          <div className="grid-4">
            <div className="card">
              <div className="stat-label">Total Papers</div>
              <div className="stat-value">{summary.total_papers}</div>
              <div className="stat-label" style={{ marginTop: 4 }}>
                {completedCount} indexed for RAG
              </div>
            </div>
            <div className="card">
              <div className="stat-label">Research Projects</div>
              <div className="stat-value">{summary.total_projects}</div>
              <div className="stat-label" style={{ marginTop: 4 }}>
                Organized workspaces
              </div>
            </div>
            <div className="card">
              <div className="stat-label">Conversations</div>
              <div className="stat-value">{summary.total_conversations}</div>
              <div className="stat-label" style={{ marginTop: 4 }}>
                Persisted in SQLite
              </div>
            </div>
            <div className="card">
              <div className="stat-label">MCP Servers Active</div>
              <div className="stat-value">
                {mcpList.filter((s) => s.connected).length}/{mcpList.length}
              </div>
              <div className="stat-label" style={{ marginTop: 4 }}>
                Stdio protocol sessions
              </div>
            </div>
          </div>

          <div className="card">
            <h2 className="card-title">Quick Actions</h2>
            <div className="row-wrap">
              <button type="button" className="btn" onClick={() => onNavigate("discovery")}>
                Search OpenAlex Literature
              </button>
              <button type="button" className="btn" onClick={() => onNavigate("library")}>
                Manage & Process PDFs
              </button>
              <button type="button" className="btn" onClick={() => onNavigate("chat")}>
                Ask AI Research Chat
              </button>
              <button type="button" className="btn" onClick={() => onNavigate("compare")}>
                Compare Papers
              </button>
              <button type="button" className="btn" onClick={() => onNavigate("analysis")}>
                Gap Analysis & Review
              </button>
              <button type="button" className="btn" onClick={() => onNavigate("citations")}>
                Generate Citations
              </button>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <h2 className="card-title">Recent Uploads & Saved Papers</h2>
              {summary.recent_papers.length === 0 ? (
                <div className="empty-state">
                  No papers yet. Upload a PDF or save papers from Research Discovery.
                </div>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Title</th>
                        <th>Pages</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.recent_papers.map((paper) => (
                        <tr key={paper.id}>
                          <td>
                            <div style={{ fontWeight: 600 }}>{paper.title}</div>
                            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                              {paper.authors?.slice(0, 2).join(", ") || "No authors"}
                              {paper.publication_year ? ` · ${paper.publication_year}` : ""}
                            </div>
                          </td>
                          <td>{paper.total_pages ?? "—"}</td>
                          <td>
                            <span className={`badge ${paper.processing_status}`}>
                              {paper.processing_status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="stack-md">
              <div className="card">
                <h2 className="card-title">Recent Conversations</h2>
                {summary.recent_conversations.length === 0 ? (
                  <div className="empty-state">
                    No conversations yet. Start asking questions in AI Research Chat.
                  </div>
                ) : (
                  <div className="stack-sm">
                    {summary.recent_conversations.map((conv) => (
                      <button
                        key={conv.id}
                        type="button"
                        className="btn"
                        style={{ justifyContent: "space-between", width: "100%" }}
                        onClick={() => onOpenChatConversation(conv.id)}
                      >
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
                          {conv.title || `Conversation #${conv.id}`}
                        </span>
                        <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Open →</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="card">
                <h2 className="card-title">Research Projects & MCP Activity</h2>
                {summary.projects.length === 0 ? (
                  <p style={{ color: "var(--text-muted)", margin: "0 0 12px" }}>
                    No projects created yet.
                  </p>
                ) : (
                  <div className="stack-sm" style={{ marginBottom: 14 }}>
                    {summary.projects.map((proj) => (
                      <div
                        key={proj.id}
                        className="row-wrap"
                        style={{
                          justifyContent: "space-between",
                          padding: "8px 10px",
                          borderRadius: 6,
                          background: "var(--bg-subtle)",
                        }}
                      >
                        <div>
                          <div style={{ fontWeight: 600 }}>{proj.title}</div>
                          {proj.research_question && (
                            <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                              {proj.research_question}
                            </div>
                          )}
                        </div>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          onClick={() => handleDeleteProject(proj.id)}
                        >
                          Delete
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <div className="stack-sm">
                  {mcpList.map((srv) => (
                    <div
                      key={srv.name}
                      className="row-wrap"
                      style={{ justifyContent: "space-between", fontSize: 12.5 }}
                    >
                      <span className="mono">{srv.name}</span>
                      <span className={`badge ${srv.connected ? "ok" : "error"}`}>
                        {srv.connected ? `${srv.tools.length} tools ready` : "disconnected"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </>
      ) : null}

      <Modal
        open={projectModalOpen}
        title="Create Research Project"
        onClose={() => setProjectModalOpen(false)}
      >
        <form className="stack-md" onSubmit={handleCreateProject}>
          <div>
            <label className="field-label" htmlFor="proj-title">
              Project Title
            </label>
            <input
              id="proj-title"
              className="input"
              required
              placeholder="e.g., Autonomous Drone Navigation"
              value={newProjectTitle}
              onChange={(e) => setNewProjectTitle(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label" htmlFor="proj-question">
              Research Question (optional)
            </label>
            <textarea
              id="proj-question"
              className="textarea"
              rows={3}
              placeholder="What core question is this project investigating?"
              value={newProjectQuestion}
              onChange={(e) => setNewProjectQuestion(e.target.value)}
            />
          </div>
          <div className="row-wrap" style={{ justifyContent: "flex-end" }}>
            <button
              type="button"
              className="btn"
              onClick={() => setProjectModalOpen(false)}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? "Creating..." : "Create Project"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
