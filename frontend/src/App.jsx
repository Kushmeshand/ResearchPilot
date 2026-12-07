import React, { useCallback, useEffect, useState } from "react";
import { api } from "./services/api";
import { Sidebar } from "./components/Sidebar";
import { Icons } from "./components/Icons";
import { ToastStack } from "./components/Toast";
import { DashboardPage } from "./pages/DashboardPage";
import { DiscoveryPage } from "./pages/DiscoveryPage";
import { LibraryPage } from "./pages/LibraryPage";
import { ChatPage } from "./pages/ChatPage";
import { ComparisonPage } from "./pages/ComparisonPage";
import { AnalysisPage } from "./pages/AnalysisPage";
import { CitationPage } from "./pages/CitationPage";

export function App() {
  const [activePage, setActivePage] = useState("dashboard");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [health, setHealth] = useState(null);
  const [papers, setPapers] = useState([]);
  const [projects, setProjects] = useState([]);
  const [loadingWorkspace, setLoadingWorkspace] = useState(true);
  const [pendingConvId, setPendingConvId] = useState(null);
  const [toasts, setToasts] = useState([]);

  const notify = useCallback((message, type = "info") => {
    const id = `${Date.now()}-${Math.random()}`;
    setToasts((prev) => [...prev, { id, message, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const refreshWorkspace = useCallback(async () => {
    setLoadingWorkspace(true);
    try {
      const [healthData, papersData, projectsData] = await Promise.all([
        api.getHealth().catch(() => null),
        api.listPapers(),
        api.listProjects(),
      ]);
      setHealth(healthData);
      setPapers(papersData || []);
      setProjects(projectsData || []);
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setLoadingWorkspace(false);
    }
  }, [notify]);

  useEffect(() => {
    refreshWorkspace();
  }, [refreshWorkspace]);

  const handleOpenConversation = (convId) => {
    setPendingConvId(convId);
    setActivePage("chat");
  };

  return (
    <div className="app-shell">
      <Sidebar
        activePage={activePage}
        onNavigate={setActivePage}
        health={health}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="main-area">
        <header className="topbar">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setMobileNavOpen((prev) => !prev)}
            aria-label="Toggle navigation menu"
          >
            <Icons.Menu />
          </button>
          <strong>ResearchPilot</strong>
          <span className={`badge ${health?.status === "ok" ? "ok" : "error"}`}>
            {health ? health.status : "offline"}
          </span>
        </header>

        <main className="content-wrap">
          {activePage === "dashboard" && (
            <DashboardPage
              onNavigate={setActivePage}
              onOpenChatConversation={handleOpenConversation}
              notify={notify}
              onDataChanged={refreshWorkspace}
            />
          )}
          {activePage === "discovery" && (
            <DiscoveryPage
              projects={projects}
              notify={notify}
              onSavedPaper={refreshWorkspace}
            />
          )}
          {activePage === "library" && (
            <LibraryPage
              papers={papers}
              projects={projects}
              loading={loadingWorkspace}
              onRefresh={refreshWorkspace}
              notify={notify}
            />
          )}
          {activePage === "chat" && (
            <ChatPage
              papers={papers}
              projects={projects}
              initialConversationId={pendingConvId}
              onClearInitialConversation={() => setPendingConvId(null)}
              notify={notify}
            />
          )}
          {activePage === "compare" && (
            <ComparisonPage papers={papers} notify={notify} />
          )}
          {activePage === "analysis" && (
            <AnalysisPage papers={papers} notify={notify} />
          )}
          {activePage === "citations" && (
            <CitationPage
              papers={papers}
              notify={notify}
              onPaperUpdated={refreshWorkspace}
            />
          )}
        </main>
      </div>

      <ToastStack
        toasts={toasts}
        onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
      />
    </div>
  );
}

export default App;
