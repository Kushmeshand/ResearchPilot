const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

function buildUrl(path) {
  return `${API_BASE}${path}`;
}

async function parseError(response) {
  try {
    const data = await response.json();
    if (data?.error?.message) {
      return data.error.message;
    }
    if (typeof data?.detail === "string") {
      return data.detail;
    }
  } catch {
    // Ignore non-JSON error body
  }
  return `Request failed with HTTP ${response.status}`;
}

async function request(path, options = {}) {
  const response = await fetch(buildUrl(path), {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}

export const api = {
  getHealth: () => request("/api/health"),
  getDashboard: () => request("/api/dashboard"),

  listProjects: () => request("/api/projects"),
  createProject: (payload) =>
    request("/api/projects", { method: "POST", body: JSON.stringify(payload) }),
  deleteProject: (projectId) =>
    request(`/api/projects/${projectId}`, { method: "DELETE" }),

  listPapers: (projectId = null) =>
    request(projectId ? `/api/papers?project_id=${projectId}` : "/api/papers"),
  createPaper: (payload) =>
    request("/api/papers", { method: "POST", body: JSON.stringify(payload) }),
  updatePaper: (paperId, payload) =>
    request(`/api/papers/${paperId}`, { method: "PATCH", body: JSON.stringify(payload) }),
  processPaper: (paperId) =>
    request(`/api/papers/${paperId}/process`, { method: "POST" }),
  retryIndexing: (paperId) =>
    request(`/api/papers/${paperId}/retry-indexing`, { method: "POST" }),
  getPaperStatus: (paperId) => request(`/api/papers/${paperId}/status`),
  deletePaper: (paperId) =>
    request(`/api/papers/${paperId}`, { method: "DELETE" }),

  uploadPapers: (files, projectId = null, onProgress = null) =>
    new Promise((resolve, reject) => {
      const formData = new FormData();
      for (const file of files) {
        formData.append("files", file);
      }
      if (projectId !== null && projectId !== "") {
        formData.append("project_id", String(projectId));
      }

      const xhr = new XMLHttpRequest();
      xhr.open("POST", buildUrl("/api/papers/upload"));
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && typeof onProgress === "function") {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      };
      xhr.onload = () => {
        try {
          const parsed = xhr.responseText ? JSON.parse(xhr.responseText) : null;
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(parsed);
          } else {
            reject(
              new Error(parsed?.error?.message || `Upload failed with HTTP ${xhr.status}`)
            );
          }
        } catch {
          reject(new Error(`Upload failed with HTTP ${xhr.status}`));
        }
      };
      xhr.onerror = () => reject(new Error("Network error during PDF upload."));
      xhr.send(formData);
    }),

  searchResearch: (payload) =>
    request("/api/research/search", { method: "POST", body: JSON.stringify(payload) }),

  sendChat: (payload) =>
    request("/api/chat", { method: "POST", body: JSON.stringify(payload) }),
  listConversations: () => request("/api/chat/conversations"),
  getConversation: (conversationId) =>
    request(`/api/chat/conversations/${conversationId}`),

  comparePapers: (paperIds) =>
    request("/api/analysis/compare", {
      method: "POST",
      body: JSON.stringify({ paper_ids: paperIds }),
    }),
  analyzeResearch: (payload) =>
    request("/api/analysis/research", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generateCitations: (payload) =>
    request("/api/citations/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  lookupCitationMetadata: (payload) =>
    request("/api/citations/lookup-metadata", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
