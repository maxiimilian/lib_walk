import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadData } from "./api";
import { AssistantPanel } from "./components/Assistant";
import { ClusterPanel } from "./components/ClusterPanel";
import { Crumbs } from "./components/Crumbs";
import { MapView } from "./components/MapView";
import { PaperDialog } from "./components/PaperDialog";
import { LegendPanel, PickedPanel, ResultsPanel } from "./components/SidePanels";
import { TopBar } from "./components/TopBar";
import { TopicsView } from "./components/TopicsView";
import { StatusView } from "./components/StatusView";
import { TreeEditor } from "./components/TreeEditor";
import { lookUpClusterNames, NAME_DELAY, nameUnnamedClusters, unnamed } from "./lib/clusterNames";
import { startRouter } from "./router";
import { back, init, togglePanel, useModel, useStore } from "./store";

/** Names of the groups without a name of their own (flat clusters, drill-down splits by a clustering tree): from the
 * server's cache once they have stayed the same for NAME_DELAY (e.g. the threshold stopped moving), and a button at the
 * bottom right to have the local LLM name the rest. */
function ClusterNamer() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ mode: s.mode, names: s.llmNames, none: s.llmUnnamed, llm: s.llm })));
  useEffect(() => {
    if (!m) return;
    const t = setTimeout(lookUpClusterNames, NAME_DELAY);
    return () => clearTimeout(t);
  }, [m]);
  const n = unnamed(m).length, busy = s.llm.status === "busy";
  if ((!n && !busy) || s.llm.status === "off" || s.llm.status === "unknown") return null;
  return (
    <button className="map-btn name-btn" onClick={nameUnnamedClusters} disabled={busy}
      title={`Ask ${s.llm.model} for a short name of each group, from the facet summaries of its most typical papers`}>
      {busy ? <><span className="spinner" aria-hidden="true" />Naming the groups…</> : `Name ${n} ${n === 1 ? "group" : "groups"}`}
    </button>
  );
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

  if (!s.ready) return <div className="loading">{s.error ? `Could not load the library: ${s.error}` : "Loading the library…"}</div>;
  return (
    <div className="app">
      <TopBar />
      <div className="body">
        {s.page === "tree" ? <TreeEditor /> : s.page === "topics" ? <TopicsView /> : s.page === "status" ? <StatusView /> : (
          <main className={`stage${s.clusters ? " has-left" : ""}${s.clusters && s.leftFolded ? " left-folded" : ""}`}>
            <MapView />
            <ClusterNamer />
            <Crumbs />
            <PanelButtons />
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
