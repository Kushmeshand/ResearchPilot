import React, { useEffect, useState } from "react";
import { api } from "../services/api";
import { MarkdownRenderer } from "../components/MarkdownRenderer";

export function ChatPage({
  papers,
  projects,
  initialConversationId,
  onClearInitialConversation,
  notify,
}) {
  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [selectedPaperIds, setSelectedPaperIds] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [useRag, setUseRag] = useState(true);
  const [useMcpTools, setUseMcpTools] = useState(true);
  const [sending, setSending] = useState(false);
  const [loadingConv, setLoadingConv] = useState(false);
  const [error, setError] = useState("");

  const loadConversations = async () => {
    try {
      const list = await api.listConversations();
      setConversations(list);
    } catch (err) {
      notify(err.message, "error");
    }
  };

  const openConversation = async (convId) => {
    setLoadingConv(true);
    setError("");
    try {
      const detail = await api.getConversation(convId);
      setActiveConvId(detail.id);
      setMessages(detail.messages || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingConv(false);
    }
  };

  useEffect(() => {
    loadConversations();
  }, []);

  useEffect(() => {
    if (initialConversationId) {
      openConversation(initialConversationId);
      onClearInitialConversation();
    }
  }, [initialConversationId]);

  const togglePaper = (paperId) => {
    setSelectedPaperIds((prev) =>
      prev.includes(paperId) ? prev.filter((id) => id !== paperId) : [...prev, paperId]
    );
  };

  const handleNewConversation = () => {
    setActiveConvId(null);
    setMessages([]);
    setError("");
  };

  const handleSend = async (e) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || sending) return;

    setSending(true);
    setError("");
    const optimisticUser = {
      id: `tmp-${Date.now()}`,
      role: "user",
      content: text,
      rag_sources: [],
      tool_executions: [],
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setInput("");

    try {
      const res = await api.sendChat({
        message: text,
        conversation_id: activeConvId,
        project_id: selectedProjectId ? Number(selectedProjectId) : null,
        paper_ids: selectedPaperIds.length ? selectedPaperIds : null,
        use_rag: useRag,
        use_mcp_tools: useMcpTools,
      });
      setActiveConvId(res.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          id: res.message_id,
          role: "assistant",
          content: res.reply,
          model: res.model,
          rag_sources: res.rag_sources || [],
          tool_executions: res.tool_executions || [],
        },
      ]);
      await loadConversations();
    } catch (err) {
      setError(err.message);
      setMessages((prev) => prev.filter((m) => m.id !== optimisticUser.id));
      setInput(text);
    } finally {
      setSending(false);
    }
  };

  const indexedPapers = papers.filter((p) => p.processing_status === "completed");

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <h1 className="page-title">AI Research Chat</h1>
          <p className="page-subtitle">
            Ask grounded questions across selected papers with ChromaDB RAG citations and live MCP tools.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={handleNewConversation}>
          + New Conversation
        </button>
      </div>

      <div className="chat-layout">
        {/* Conversation History Sidebar */}
        <div className="card stack-sm">
          <div style={{ fontWeight: 600 }}>Conversation History</div>
          {conversations.length === 0 ? (
            <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
              No saved conversations yet.
            </div>
          ) : (
            <div className="stack-sm" style={{ maxHeight: 460, overflowY: "auto" }}>
              {conversations.map((conv) => (
                <button
                  key={conv.id}
                  type="button"
                  className={`nav-item ${activeConvId === conv.id ? "active" : ""}`}
                  style={{ width: "100%", border: "1px solid var(--border-color)" }}
                  onClick={() => openConversation(conv.id)}
                >
                  <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {conv.title || `Conversation #${conv.id}`}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Chat Workspace */}
        <div className="card chat-panel stack-sm">
          {/* RAG Scope & Tool Controls */}
          <div className="stack-sm" style={{ borderBottom: "1px solid var(--border-color)", paddingBottom: 10 }}>
            <div className="row-wrap" style={{ justifyContent: "space-between" }}>
              <div className="row-wrap">
                <label className="row-wrap" style={{ gap: 6, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={useRag}
                    onChange={(e) => setUseRag(e.target.checked)}
                  />
                  <span>Use RAG Evidence</span>
                </label>
                <label className="row-wrap" style={{ gap: 6, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={useMcpTools}
                    onChange={(e) => setUseMcpTools(e.target.checked)}
                  />
                  <span>Enable MCP Tools</span>
                </label>
              </div>

              <select
                className="select"
                style={{ width: 200 }}
                value={selectedProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                aria-label="Filter RAG by project"
              >
                <option value="">All Projects</option>
                {projects.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {p.title}
                  </option>
                ))}
              </select>
            </div>

            {papers.length > 0 && (
              <div className="row-wrap">
                <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text-muted)" }}>
                  Paper Filter ({selectedPaperIds.length ? `${selectedPaperIds.length} selected` : "All indexed"}):
                </span>
                {indexedPapers.map((p) => {
                  const selected = selectedPaperIds.includes(p.id);
                  return (
                    <button
                      key={p.id}
                      type="button"
                      className={`pill-check ${selected ? "selected" : ""}`}
                      onClick={() => togglePaper(p.id)}
                    >
                      {selected ? "✓ " : ""}
                      {p.title.length > 34 ? `${p.title.slice(0, 34)}…` : p.title}
                    </button>
                  );
                })}
                {indexedPapers.length === 0 && (
                  <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    Process PDFs in Paper Library to enable RAG selection.
                  </span>
                )}
              </div>
            )}
          </div>

          {error && <div className="alert error">{error}</div>}

          {/* Messages */}
          <div className="chat-messages">
            {loadingConv ? (
              <div className="empty-state">Loading conversation history...</div>
            ) : messages.length === 0 ? (
              <div className="empty-state">
                Ask about your uploaded papers, request OpenAlex literature searches, or generate citations.
              </div>
            ) : (
              messages.map((msg) => {
                const insufficientNotice =
                  msg.role === "assistant" &&
                  /insufficient|not contain|no indexed/i.test(msg.content);
                return (
                  <div key={msg.id} className={`msg-bubble ${msg.role}`}>
                    {msg.role === "assistant" ? (
                      <MarkdownRenderer content={msg.content} />
                    ) : (
                      <div className="user-msg-text">{msg.content}</div>
                    )}

                    {insufficientNotice && (
                      <div className="alert warning" style={{ marginTop: 10, padding: "7px 10px" }}>
                        Insufficient grounded evidence detected for part or all of this question.
                      </div>
                    )}

                    {msg.rag_sources?.length > 0 && (
                      <section className="sources-section" aria-label="Retrieved RAG Sources">
                        <div className="sources-header">
                          Sources ({msg.rag_sources.length})
                        </div>
                        <div className="stack-sm">
                          {msg.rag_sources.map((src, i) => {
                            const matchedPaper = papers.find((p) => p.id === src.paper_id);
                            const sourceUrl = matchedPaper?.pdf_url || (matchedPaper?.doi ? `https://doi.org/${matchedPaper.doi}` : null);
                            return (
                              <div key={`${src.paper_id}-${src.chunk_index}-${i}`} className="source-item">
                                <div className="row-wrap" style={{ justifyContent: "space-between", gap: 8 }}>
                                  <div className="row-wrap" style={{ gap: 6 }}>
                                    {sourceUrl ? (
                                      <a
                                        href={sourceUrl}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="badge accent"
                                      >
                                        {src.paper_title} ↗
                                      </a>
                                    ) : (
                                      <span className="badge accent">{src.paper_title}</span>
                                    )}
                                    <span className="badge">p. {src.page_number}</span>
                                  </div>
                                  <span className="source-score">
                                    Relevance: {(src.similarity_score * 100).toFixed(1)}%
                                  </span>
                                </div>
                                <div className="source-excerpt">
                                  {src.excerpt.slice(0, 240)}
                                  {src.excerpt.length > 240 ? "…" : ""}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </section>
                    )}

                    {msg.tool_executions?.length > 0 && (
                      <details className="mcp-details">
                        <summary>
                          MCP Tool Executions ({msg.tool_executions.length})
                        </summary>
                        <div className="stack-sm" style={{ marginTop: 6 }}>
                          {msg.tool_executions.map((exec, idx) => (
                            <div key={idx} className="evidence-box mono" style={{ marginTop: 0 }}>
                              <div>
                                [{exec.round_index}] {exec.server_name}.{exec.tool_name} —{" "}
                                <strong>{exec.success ? "OK" : "ERROR"}</strong>
                              </div>
                              <div>Args: {JSON.stringify(exec.arguments)}</div>
                              {exec.error && <div style={{ color: "var(--danger)" }}>{exec.error}</div>}
                            </div>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                );
              })
            )}
          </div>

          <form className="row-wrap" onSubmit={handleSend}>
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="Ask a research question, request paper search, or ask about uploaded PDFs..."
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={sending}
            />
            <button type="submit" className="btn btn-primary" disabled={sending || !input.trim()}>
              {sending ? "Thinking..." : "Send"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
