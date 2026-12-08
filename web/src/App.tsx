import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadData } from "./api";
import { AssistantPanel } from "./components/Assistant";
import { ClusterPanel } from "./components/ClusterPanel";
import { Crumbs } from "./components/Crumbs";
import { MapView } from "./components/MapView";
import { PaperDialog } from "./components/PaperDialog";
import { LegendPanel, ResultsPanel } from "./components/SidePanels";
import { TopBar } from "./components/TopBar";
import { TopicsView } from "./components/TopicsView";
import { startRouter } from "./router";
import { back, init, togglePanel, useModel, useStore } from "./store";

/** Brings the hidden cluster list back. */
function PanelButtons() {
  const m = useModel();
  const clusters = useStore(s => s.panels.clusters);
  return clusters ? null : <button className="map-btn left" onClick={() => togglePanel("clusters", true)}>Clusters {m?.clusters.length}</button>;
}

export function App() {
  const s = useStore(useShallow(s => ({ ready: !!s.D, error: s.error, clusters: s.panels.clusters, page: s.page })));

  useEffect(() => {
    loadData().then(D => { init(D); startRouter(); }).catch(e => useStore.setState({ error: String(e.message ?? e) }));
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      // The pop-up closes itself on Esc; in a text field Esc belongs to the field. The topic list has its own.
      if (e.key !== "Escape" || useStore.getState().dialog || useStore.getState().page !== "map" || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      back();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  if (!s.ready) return <div className="loading">{s.error ? `Could not load the library: ${s.error}` : "Loading the library…"}</div>;
  return (
    <div className="app">
      <TopBar />
      <div className="body">
        {s.page === "topics" ? <TopicsView /> : (
          <main className={`stage${s.clusters ? " has-left" : ""}`}>
            <MapView />
            <Crumbs />
            <PanelButtons />
            {s.clusters && <ClusterPanel />}
            <div className="right-col">
              <ResultsPanel />
              <LegendPanel />
            </div>
          </main>
        )}
        <AssistantPanel />
      </div>
      <PaperDialog />
    </div>
  );
}
