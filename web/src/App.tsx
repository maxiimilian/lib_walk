import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadData } from "./api";
import { ClusterPanel } from "./components/ClusterPanel";
import { Crumbs } from "./components/Crumbs";
import { MapView } from "./components/MapView";
import { PaperDialog } from "./components/PaperDialog";
import { LegendPanel, ResultsPanel } from "./components/SidePanels";
import { TopBar } from "./components/TopBar";
import { back, init, togglePanel, useModel, useStore } from "./store";

/** Buttons that bring hidden panels back. */
function PanelButtons() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ clusters: s.panels.clusters, legend: s.panels.legend, colorBy: s.colorBy })));
  return (
    <>
      {!s.clusters && <button className="map-btn left" onClick={() => togglePanel("clusters", true)}>Clusters {m?.clusters.length}</button>}
      {s.colorBy && !s.legend && <button className="map-btn right" onClick={() => togglePanel("legend", true)}>Legend</button>}
    </>
  );
}

export function App() {
  const s = useStore(useShallow(s => ({ ready: !!s.D, error: s.error, clusters: s.panels.clusters })));

  useEffect(() => {
    loadData().then(init).catch(e => useStore.setState({ error: String(e.message ?? e) }));
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      // The pop-up closes itself on Esc; in a text field Esc belongs to the field.
      if (e.key !== "Escape" || useStore.getState().dialog || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      back();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  if (!s.ready) return <div className="loading">{s.error ? `Could not load the library: ${s.error}` : "Loading the library…"}</div>;
  return (
    <div className="app">
      <TopBar />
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
      <PaperDialog />
    </div>
  );
}
