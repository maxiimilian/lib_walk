import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadData } from "./api";
import { AssistantPanel } from "./components/Assistant";
import { ClusterPanel } from "./components/ClusterPanel";
import { Crumbs } from "./components/Crumbs";
import { MapHints } from "./components/MapHints";
import { MapView } from "./components/MapView";
import { PaperDialog } from "./components/PaperDialog";
import { LegendPanel, PickedPanel, ResultsPanel } from "./components/SidePanels";
import { TopBar } from "./components/TopBar";
import { TopicsView } from "./components/TopicsView";
import { StatusView } from "./components/StatusView";
import { lookUpClusterNames, NAME_DELAY } from "./lib/clusterNames";
import { startRouter } from "./router";
import { back, init, togglePanel, useModel, useStore } from "./store";
import { T, fmt } from "./text";

/** Names of the groups without a name of their own (flat clusters, drill-down splits by a clustering tree) from the
 * server's cache, once the groups have stayed the same for NAME_DELAY (e.g. the threshold stopped moving). The LLM names
 * the rest from the Adjust panel. */
function ClusterNameLookup() {
  const m = useModel();
  useEffect(() => {
    if (!m) return;
    const t = setTimeout(lookUpClusterNames, NAME_DELAY);
    return () => clearTimeout(t);
  }, [m]);
  return null;
}

/** Brings the hidden cluster list back. */
function PanelButtons() {
  const m = useModel();
  const clusters = useStore(s => s.panels.clusters);
  return clusters ? null : <button className="map-btn left" onClick={() => togglePanel("clusters", true)}>Clusters {m?.clusters.length}</button>;
}

export function App() {
  const s = useStore(useShallow(s => ({ ready: !!s.D, error: s.error, clusters: s.panels.clusters, page: s.page, leftFolded: !!s.folded.clusters })));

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

  if (!s.ready) return <div className="loading">{s.error ? fmt(T.app.load_failed, { error: s.error }) : T.app.loading}</div>;
  return (
    <div className="app">
      <TopBar />
      <div className="body">
        {s.page === "topics" ? <TopicsView /> : s.page === "status" ? <StatusView /> : (
          <main className={`stage${s.clusters ? " has-left" : ""}${s.clusters && s.leftFolded ? " left-folded" : ""}`}>
            <MapView />
            <ClusterNameLookup />
            <Crumbs />
            <PanelButtons />
            <MapHints />
            {s.clusters && <ClusterPanel />}
            <div className="right-col">
              <PickedPanel />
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
