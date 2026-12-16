import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";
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
import { inField } from "./lib/ui";
import { back, togglePanel, useModel, useStore } from "./store";
import { T, fmt } from "./text";

/** Names of the groups without a name of their own (flat clusters, drill-down splits by a clustering tree) from the
 * server's cache, once the groups have stayed the same for NAME_DELAY (e.g. the threshold stopped moving). The LLM names
 * the rest on request, below the cluster list. */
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
  return clusters ? null : <button className="map-btn left" onClick={() => togglePanel("clusters", true)}>{fmt(T.clusters.open, { n: m?.clusters.length ?? "" })}</button>;
}

export function App() {
  const s = useStore(useShallow(s => ({ ready: !!s.D, error: s.error, clusters: s.panels.clusters, page: s.page, leftFolded: !!s.folded.clusters })));

  useEffect(() => {
    // The pop-up, an open menu, and an explanation take Esc for themselves; in a text field it belongs to the field.
    const key = (e: KeyboardEvent) => { if (e.key === "Escape" && !inField(e)) back(); };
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
