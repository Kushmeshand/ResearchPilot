import React, { useRef, useState } from "react";
import { api } from "../services/api";
import { Icons } from "../components/Icons";
import { Modal } from "../components/Modal";

export function LibraryPage({ papers, projects, loading, onRefresh, notify }) {
  const fileInputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [uploadProjectId, setUploadProjectId] = useState("");
  const [filterProjectId, setFilterProjectId] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [processingId, setProcessingId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);

  const [projectModalOpen, setProjectModalOpen] = useState(false);
  const [projectTitle, setProjectTitle] = useState("");

  const handleFilesSelected = async (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    setUploading(true);
    setUploadProgress(0);
    try {
      const res = await api.uploadPapers(
        files,
        uploadProjectId ? Number(uploadProjectId) : null,
        (pct) => setUploadProgress(pct)
      );
      notify(`Uploaded ${res.count} PDF(s). Click "Process & Index" to extract and embed.`, "success");
      await onRefresh();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setUploading(false);
      setUploadProgress(0);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleProcess = async (paperId, { isRetry = false } = {}) => {
    setProcessingId(paperId);
    try {
      const res = isRetry
        ? await api.retryIndexing(paperId)
        : await api.processPaper(paperId);
      const status = res.paper.processing_status;
      if (status === "ocr_required") {
        notify("PDF appears scanned/empty and requires OCR.", "error");
      } else {
        notify(`Indexed ${res.vector_count} chunks into ChromaDB.`, "success");
      }
      await onRefresh();
    } catch (err) {
      notify(err.message, "error");
      await onRefresh();
    } finally {
      setProcessingId(null);
    }
  };

  const handleAssignProject = async (paperId, nextProjId) => {
    try {
      await api.updatePaper(paperId, {
        project_id: nextProjId ? Number(nextProjId) : null,
      });
      notify("Paper project updated.", "success");
      await onRefresh();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  const handleDelete = async (paperId) => {
    setDeletingId(paperId);
    try {
      await api.deletePaper(paperId);
      notify("Paper and its vectors deleted.", "success");
      await onRefresh();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setDeletingId(null);
    }
  };

  const handleCreateProject = async (e) => {
    e.preventDefault();
    if (!projectTitle.trim()) return;
    try {
      await api.createProject({ title: projectTitle.trim() });
      setProjectTitle("");
      setProjectModalOpen(false);
      notify("Project created.", "success");
      await onRefresh();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  const filteredPapers = filterProjectId
    ? papers.filter((p) => String(p.project_id || "") === filterProjectId)
    : papers;

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <h1 className="page-title">Paper Library</h1>
          <p className="page-subtitle">
            Upload PDFs, run MCP extraction & ChromaDB indexing, and organize papers into projects.
          </p>
        </div>
        <div className="row-wrap">
          <button type="button" className="btn" onClick={() => setProjectModalOpen(true)}>
            + New Project
          </button>
          <button type="button" className="btn" onClick={onRefresh}>
            Refresh
          </button>
        </div>
      </div>

      {/* Multi-PDF Dropzone */}
      <div className="card stack-sm">
        <div className="row-wrap" style={{ justifyContent: "space-between" }}>
          <div style={{ fontWeight: 600 }}>Upload Research PDFs</div>
          <div className="row-wrap">
            <label className="field-label" style={{ margin: 0 }} htmlFor="lib-upload-proj">
              Assign to Project:
            </label>
            <select
              id="lib-upload-proj"
              className="select"
              style={{ width: 220 }}
              value={uploadProjectId}
              onChange={(e) => setUploadProjectId(e.target.value)}
            >
              <option value="">Unassigned</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div
          className={`dropzone ${dragging ? "dragging" : ""}`}
          role="button"
          tabIndex={0}
          onClick={() => fileInputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") fileInputRef.current?.click();
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFilesSelected(e.dataTransfer.files);
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            multiple
            hidden
            onChange={(e) => handleFilesSelected(e.target.files)}
          />
          <div className="row-wrap" style={{ justifyContent: "center", marginBottom: 6 }}>
            <Icons.Upload />
            <strong>Drag & drop multiple PDFs here, or click to browse</strong>
          </div>
          <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
            Only valid `.pdf` files are accepted. Each upload receives a unique safe filename.
          </div>
        </div>

        {uploading && (
          <div className="stack-sm">
            <div className="row-wrap" style={{ justifyContent: "space-between", fontSize: 12.5 }}>
              <span>Uploading PDF(s)...</span>
              <span>{uploadProgress}%</span>
            </div>
            <div className="progress-bar">
              <div className="progress-fill" style={{ width: `${uploadProgress}%` }} />
            </div>
          </div>
        )}
      </div>

      {/* Filter & Library Table */}
      <div className="card stack-sm">
        <div className="row-wrap" style={{ justifyContent: "space-between" }}>
          <h2 className="card-title" style={{ margin: 0 }}>
            Library Papers ({filteredPapers.length})
          </h2>
          <select
            className="select"
            style={{ width: 230 }}
            value={filterProjectId}
            onChange={(e) => setFilterProjectId(e.target.value)}
            aria-label="Filter papers by project"
          >
            <option value="">All Projects</option>
            {projects.map((p) => (
              <option key={p.id} value={String(p.id)}>
                {p.title}
              </option>
            ))}
          </select>
        </div>

        {loading ? (
          <div className="empty-state">Loading papers...</div>
        ) : filteredPapers.length === 0 ? (
          <div className="empty-state">
            No papers in this view. Upload PDFs above or save papers from Research Discovery.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Paper</th>
                  <th>Project</th>
                  <th>Pages / Chunks</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredPapers.map((paper) => (
                  <tr key={paper.id}>
                    <td style={{ minWidth: 250 }}>
                      <div style={{ fontWeight: 600 }}>{paper.title}</div>
                      <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>
                        {paper.authors?.length ? paper.authors.join(", ") : "No authors"}
                        {paper.publication_year ? ` · ${paper.publication_year}` : ""}
                        {paper.doi ? ` · DOI: ${paper.doi}` : ""}
                      </div>
                      {paper.processing_error && (
                        <div
                          className={`alert ${
                            paper.processing_error_code === "daily_quota_exhausted" ||
                            paper.processing_error_code === "invalid_api_key"
                              ? "error"
                              : "warning"
                          }`}
                          style={{ marginTop: 8, padding: "7px 10px" }}
                        >
                          <div>
                            <strong>
                              {paper.processing_error_code === "daily_quota_exhausted"
                                ? "Quota Exhausted: "
                                : paper.processing_error_code === "invalid_api_key"
                                  ? "Invalid API Key: "
                                  : paper.processing_error_code === "temporary_rate_limit"
                                    ? "Temporary Rate Limit: "
                                    : ""}
                            </strong>
                            {paper.processing_error}
                          </div>
                          {paper.processing_error_code === "daily_quota_exhausted" && (
                            <div style={{ fontSize: 12, marginTop: 4 }}>
                              Action: Check your Gemini API quota/billing in Google AI Studio or wait for daily reset, then click <strong>Retry Indexing</strong>.
                            </div>
                          )}
                          {paper.processing_error_code === "invalid_api_key" && (
                            <div style={{ fontSize: 12, marginTop: 4 }}>
                              Action: Update <code>GEMINI_API_KEY</code> in your backend environment and click <strong>Retry Indexing</strong>.
                            </div>
                          )}
                          {paper.processing_error_code === "temporary_rate_limit" && (
                            <div style={{ fontSize: 12, marginTop: 4 }}>
                              Action: Wait{" "}
                              {paper.retry_after_seconds
                                ? `~${Math.ceil(paper.retry_after_seconds)}s`
                                : "briefly"}{" "}
                              and click <strong>Retry Indexing</strong> to resume remaining chunks.
                            </div>
                          )}
                        </div>
                      )}
                    </td>
                    <td>
                      <select
                        className="select"
                        style={{ minWidth: 150 }}
                        value={paper.project_id ? String(paper.project_id) : ""}
                        onChange={(e) => handleAssignProject(paper.id, e.target.value)}
                        aria-label={`Assign project for ${paper.title}`}
                      >
                        <option value="">Unassigned</option>
                        {projects.map((p) => (
                          <option key={p.id} value={String(p.id)}>
                            {p.title}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <div>{paper.total_pages != null ? `${paper.total_pages} pages` : "—"}</div>
                      <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                        {paper.total_chunks > 0
                          ? `${paper.embedded_chunks}/${paper.total_chunks} chunks indexed`
                          : `${paper.chunk_count} chunks`}
                      </div>
                      {paper.total_chunks > 0 && paper.embedded_chunks < paper.total_chunks && (
                        <div className="progress-bar" style={{ marginTop: 4, height: 5 }}>
                          <div
                            className="progress-fill"
                            style={{
                              width: `${Math.round((paper.embedded_chunks / paper.total_chunks) * 100)}%`,
                            }}
                          />
                        </div>
                      )}
                    </td>
                    <td>
                      <span className={`badge ${paper.processing_status}`}>
                        {paper.processing_status}
                      </span>
                    </td>
                    <td>
                      <div className="row-wrap">
                        {paper.local_pdf_filename && paper.processing_status === "failed" && (
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={processingId === paper.id}
                            onClick={() => handleProcess(paper.id, { isRetry: true })}
                          >
                            {processingId === paper.id ? "Retrying..." : "Retry Indexing"}
                          </button>
                        )}
                        {paper.local_pdf_filename && paper.processing_status !== "failed" && (
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={processingId === paper.id}
                            onClick={() => handleProcess(paper.id)}
                          >
                            {processingId === paper.id
                              ? "Processing..."
                              : paper.processing_status === "completed"
                                ? "Re-Index"
                                : "Process & Index"}
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          disabled={deletingId === paper.id}
                          onClick={() => handleDelete(paper.id)}
                        >
                          {deletingId === paper.id ? "Deleting..." : "Delete"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal
        open={projectModalOpen}
        title="New Research Project"
        onClose={() => setProjectModalOpen(false)}
      >
        <form className="stack-md" onSubmit={handleCreateProject}>
          <div>
            <label className="field-label" htmlFor="lib-proj-title">
              Project Title
            </label>
            <input
              id="lib-proj-title"
              className="input"
              required
              value={projectTitle}
              onChange={(e) => setProjectTitle(e.target.value)}
              placeholder="e.g., Literature Review 2026"
            />
          </div>
          <div className="row-wrap" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn" onClick={() => setProjectModalOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary">
              Create
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
