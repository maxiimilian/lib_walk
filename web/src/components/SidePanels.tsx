// Panels on the right of the map: search results, the legend of the point colors, unexpected neighbours.
import { useShallow } from "zustand/react/shallow";
import { HIDDEN } from "../lib/model";
import { NOISE } from "../lib/labels";
import {
  clearSearch, isShown, loadNeighbours, openPaper, setColorBy, setLegendCat, setSetting, runSearch, togglePanel, useModel, useStore,
} from "../store";
import { Help } from "./Help";
import { Panel } from "./Panel";

export function ResultsPanel() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, results: s.results, note: s.searchNote, query: s.query, open: s.panels.results,
    selected: s.selected, topK: s.topK, expand: s.expand })));
  if (!m || !s.D || !s.open || (!s.results && !s.note)) return null;
  const similar = s.query.kind === "similar" ? s.D.papers[s.query.paper] : null;
  const ranked = s.query.kind === "meaning" || s.query.kind === "similar";
  return (
    <Panel id="results" label="Search results" title={similar ? "Similar papers" : s.query.kind === "list" ? "From the assistant" : "Search results"}
      count={s.results?.length} onClose={clearSearch} closeLabel="Clear the search">
      {similar && <p className="sub">to <i>{similar.title}</i></p>}
      {s.note && <p className="sub">{s.note}</p>}
      {ranked && (
        <div className="inline-opts">
          <label>Show <select value={s.topK} onChange={e => { setSetting({ topK: +e.target.value }); runSearch(); }}>
            {[10, 20, 50, 100].map(k => <option key={k}>{k}</option>)}</select></label>
          {s.query.kind === "meaning" && (
            <label><input type="checkbox" checked={s.expand} onChange={e => { setSetting({ expand: e.target.checked }); runSearch(); }} /> write out acronyms</label>
          )}
          <Help>
            Results are ranked by how close each paper's summary of this facet is in meaning (cosine similarity of bge-m3
            embeddings, 1 = identical). Writing out acronyms turns 'LES' into 'large-eddy simulation (LES)', the way the
            summaries name things, which matches them much better.
          </Help>
        </div>
      )}
      <ol className="results">
        {s.results?.map(r => {
          const i = m.F.row.get(r.id)!, k = m.labels[i], p = s.D!.papers[r.id];
          return (
            <li key={r.id} className={s.selected === r.id ? "on" : ""} onClick={() => openPaper(r.id, { zoom: true })}>
              <span className="dot" style={{ background: k >= 0 ? m.clusters[k].color : NOISE, opacity: k === HIDDEN ? 0.35 : 1 }}
                title={k >= 0 ? `Group ${m.clusters[k].short}` : k === HIDDEN ? "Outside the open group" : "Unclustered"} />
              <div className="res-body">
                <div className="res-title">{p.title}</div>
                <div className="res-by">{p.byline}</div>
              </div>
              {r.score !== null && <span className="score" title="Cosine similarity">{r.score.toFixed(2)}</span>}
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}

export function LegendPanel() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, colorBy: s.colorBy, cat: s.legendCat, facet: s.facet,
    neighbours: s.panels.neighbours, folded: s.folded.legend })));
  if (!m || !s.D || !m.cmp) return null;
  const label = s.L[s.colorBy], name = label ? label.name : `${s.D.facet_names[s.colorBy]} clusters`;
  if (s.neighbours && !s.folded) return <NeighboursPanel />;
  const counts = new Map<number, number>();
  m.cmp.forEach((c, i) => { if (m.labels[i] >= -1) counts.set(c, (counts.get(c) ?? 0) + 1); });
  const cats = [...m.cmpCats.map((_, j) => j), -1].filter(j => counts.get(j));
  return (
    <Panel id="legend" label="Color legend" className="legend-panel" title={`Colored by ${name.toLowerCase()}`}
      onClose={() => setColorBy("")} closeLabel="Stop coloring (back to cluster colors)"
      help={<>
        {label ? label.help : `Each point has the color of its cluster in ${s.D.facet_names[s.colorBy].toLowerCase()}, cut into as many clusters as this facet shows.`}{" "}
        The shading behind the points keeps this facet's clusters, so a shaded group with many point colors holds
        papers that are alike in {s.D.facet_names[s.facet].toLowerCase()} but differ in {name.toLowerCase()}. Click a
        category to highlight its papers. – folds the legend and keeps the colors; × ends the coloring.
      </>}>
      <ul className="legend">
        {cats.map(j => {
          const c = j >= 0 ? m.cmpCats[j] : null;
          return (
            <li key={j}>
              <button className={s.cat === j ? "on" : s.cat !== null ? "off" : ""} onClick={() => setLegendCat(j)} title={c?.definition}>
                <span className="dot" style={{ background: c?.color ?? NOISE }} />
                <span className="lg-name">{c ? (label ? c.short : c.name) : "no label"}{!label && c?.definition && <span className="lg-def"> · {c.definition}</span>}</span>
                <span className="n">{counts.get(j)}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {!label && (
        <footer className="panel-foot">
          <button onClick={loadNeighbours}>Unexpected neighbours</button>
          <Help>
            Pairs of papers that are among each other's 10 nearest in {s.D.facet_names[s.facet].toLowerCase()} but far apart
            in {s.D.facet_names[s.colorBy].toLowerCase()}: for example the same method used in unrelated fields.
          </Help>
        </footer>
      )}
    </Panel>
  );
}

/** Shown in place of the legend, which it returns to. */
function NeighboursPanel() {
  const s = useStore(useShallow(s => ({ D: s.D, facet: s.facet, colorBy: s.colorBy, bridges: s.bridges, note: s.bridgesNote,
    selected: s.selected, partner: s.partner, hiddenTypes: s.hiddenTypes })));
  if (!s.D) return null;
  const a = s.D.facet_names[s.facet], b = s.D.facet_names[s.colorBy];
  return (
    <Panel id="legend" label="Unexpected neighbours" className="legend-panel" title="Unexpected neighbours"
      before={<button className="link back" onClick={() => togglePanel("neighbours", false)}>‹ Legend</button>}
      onClose={() => setColorBy("")} closeLabel="Stop coloring (back to cluster colors)">
      <p className="sub">Close in {a.toLowerCase()}, far apart in {b.toLowerCase()}. Scores: cosine similarity in each.</p>
      {s.note && <p className="sub">{s.note}</p>}
      <ol className="results">
        {s.bridges?.filter(p => isShown(p.a) && isShown(p.b)).map(p => (
          <li key={p.a + p.b} className={s.selected === p.a && s.partner === p.b ? "on" : ""}
            onClick={() => openPaper(p.a, { zoom: true, partner: p.b })}>
            <div className="res-body">
              <div className="res-title">{s.D!.papers[p.a].title}</div>
              <div className="res-title pair">↔ {s.D!.papers[p.b].title}</div>
            </div>
            <span className="score" title={`${a} ${p.sim.toFixed(2)}, ${b} ${p.sim_other.toFixed(2)}`}>
              {p.sim.toFixed(2)}<br /><span className="faint">{p.sim_other.toFixed(2)}</span>
            </span>
          </li>
        ))}
      </ol>
    </Panel>
  );
}
