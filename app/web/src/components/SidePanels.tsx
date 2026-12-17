// Panels on the right of the map: the selected papers, search results, the legend of the point colors, unexpected
// neighbours.
import { useShallow } from "zustand/react/shallow";
import { setAssistantOpen } from "../assistant/chat";
import { HIDDEN } from "../lib/model";
import { groupLabel } from "../lib/clusterNames";
import { NOISE } from "../lib/labels";
import {
  clearPicked, clearSearch, clickPaper, isShown, loadNeighbours, openPaper, setColorBy, setLegendCat, setSetting, runSearch, showPicked,
  togglePanel, togglePicked, useModel, useStore,
} from "../store";
import { T, fmt, rich } from "../text";
import { AddTo } from "./AddTo";
import { Help } from "./Help";
import { Panel } from "./Panel";

export function ResultsPanel() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, results: s.results, note: s.searchNote, query: s.query, open: s.panels.results,
    selected: s.selected, topK: s.topK, expand: s.expand, picked: s.picked })));
  if (!m || !s.D || !s.open || (!s.results && !s.note)) return null;
  const similar = s.query.kind === "similar" ? s.D.papers[s.query.paper] : null;
  const ranked = s.query.kind === "meaning" || s.query.kind === "similar";
  return (
    <Panel id="results" label={T.results.label} title={similar ? T.results.title_similar : s.query.kind === "list" ? (s.query.own ? T.results.title_own : T.results.title_list) : T.results.title}
      count={s.results?.length} onClose={clearSearch} closeLabel={T.results.clear}>
      {similar && <p className="sub">{T.results.similar_to}<i>{similar.title}</i></p>}
      {s.note && <p className="sub">{s.note}</p>}
      {ranked && (
        <div className="inline-opts">
          <label>{T.results.show}<select value={s.topK} onChange={e => { setSetting({ topK: +e.target.value }); runSearch(); }}>
            {[10, 20, 50, 100].map(k => <option key={k}>{k}</option>)}</select></label>
          {s.query.kind === "meaning" && (
            <label><input type="checkbox" checked={s.expand} onChange={e => { setSetting({ expand: e.target.checked }); runSearch(); }} /> {T.results.expand}</label>
          )}
          <Help>{rich(T.results.help)}</Help>
        </div>
      )}
      <ol className="results">
        {s.results?.map(r => {
          const i = m.F.row.get(r.id)!, k = m.labels[i], p = s.D!.papers[r.id];
          return (
            <li key={r.id} className={`${s.selected === r.id ? "on" : ""}${s.picked.includes(r.id) ? " picked" : ""}`}
              onClick={e => clickPaper(e, r.id, () => openPaper(r.id, { zoom: true }))}>
              <span className="dot" style={{ background: k >= 0 ? m.clusters[k].color : NOISE, opacity: k === HIDDEN ? 0.35 : 1 }}
                title={k >= 0 ? fmt(T.results.group, { group: groupLabel(m, m.clusters[k]) }) : k === HIDDEN ? T.results.outside : T.results.unclustered} />
              <div className="res-body">
                <div className="res-title">{p.title}</div>
                <div className="res-by">{p.byline}</div>
                {r.why.length > 0 && <div className="res-why">{r.why.join(" · ")}</div>}
              </div>
              {r.score !== null && <span className="score" title={T.results.score}>{r.score.toFixed(2)}</span>}
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}

/** The papers selected with Cmd/Ctrl+click or a box: to add to a list; they also go with every message to the assistant. */
export function PickedPanel() {
  const s = useStore(useShallow(s => ({ D: s.D, picked: s.picked, selected: s.selected })));
  if (!s.D || !s.picked.length) return null;
  return (
    <Panel id="picked" label={T.picked.label} className="picked-panel" title={T.picked.title} count={s.picked.length}
      onClose={clearPicked} closeLabel={T.picked.clear}
      help={rich(T.picked.help)}
      actions={<>
        <button className="link" onClick={showPicked} title={T.picked.show_title}>{T.picked.show}</button>
        <button className="link" onClick={() => setAssistantOpen(true, true)}>{T.picked.ask}</button>
      </>}>
      <ol className="results">
        {s.picked.map(id => {
          const p = s.D!.papers[id];
          return (
            <li key={id} className={s.selected === id ? "on" : ""} onClick={e => clickPaper(e, id, () => openPaper(id, { zoom: true }))}>
              <span className="dot pick" />
              <div className="res-body">
                <div className="res-title">{p.title}</div>
                <div className="res-by">{p.byline}{p.year ? ` · ${p.year}` : ""}</div>
              </div>
              <button className="icon small" aria-label={fmt(T.picked.drop, { title: p.title })} title={T.picked.drop_title}
                onClick={e => { e.stopPropagation(); togglePicked(id); }}>×</button>
            </li>
          );
        })}
      </ol>
      <footer className="panel-foot"><AddTo papers={s.picked} /></footer>
    </Panel>
  );
}

/** The selection on the Topics page: a bar that stays at the bottom of the list. */
export function PickedBar() {
  const picked = useStore(s => s.picked);
  if (!picked.length) return null;
  return (
    <div className="picked-bar" role="group" aria-label={T.picked.label}>
      <span><span className="dot pick" />{fmt(T.picked.count, { n: picked.length })}</span>
      <AddTo papers={picked} />
      <button className="link" onClick={() => setAssistantOpen(true, true)}>{T.picked.ask}</button>
      <button className="link" onClick={clearPicked} title={T.picked.clear}>{T.picked.clear_short}</button>
    </div>
  );
}

export function LegendPanel() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, colorBy: s.colorBy, cat: s.legendCat, facet: s.facet,
    neighbours: s.panels.neighbours, folded: s.folded.legend })));
  if (!m || !s.D || !m.cmp) return null;
  const label = s.L[s.colorBy], name = label ? label.name : fmt(T.legend.facet_clusters, { facet: s.D.facet_names[s.colorBy] });
  if (s.neighbours && !s.folded) return <NeighboursPanel />;
  const counts = new Map<number, number>();
  m.cmp.forEach((c, i) => { if (m.labels[i] >= -1) counts.set(c, (counts.get(c) ?? 0) + 1); });
  const cats = [...m.cmpCats.map((_, j) => j), -1].filter(j => counts.get(j));
  return (
    <Panel id="legend" label={T.legend.label} className="legend-panel" title={fmt(T.legend.title, { name: name.toLowerCase() })}
      onClose={() => setColorBy("")} closeLabel={T.legend.stop}
      help={rich(T.legend.help, {
        first: label ? label.help : fmt(T.legend.facet_help, { facet: s.D.facet_names[s.colorBy].toLowerCase() }),
        facet: s.D.facet_names[s.facet].toLowerCase(), name: name.toLowerCase(),
      })}>
      <ul className="legend">
        {cats.map(j => {
          const c = j >= 0 ? m.cmpCats[j] : null;
          return (
            <li key={j}>
              <button className={s.cat === j ? "on" : s.cat !== null ? "off" : ""} onClick={() => setLegendCat(j)} title={c?.definition}>
                <span className="dot" style={{ background: c?.color ?? NOISE }} />
                <span className="lg-name">{c ? (label ? c.short : c.name) : label ? T.legend.no_label : T.legend.unclustered}{!label && c?.definition && <span className="lg-def"> · {c.definition}</span>}</span>
                <span className="n">{counts.get(j)}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {!label && (
        <footer className="panel-foot">
          <button onClick={loadNeighbours}>{T.legend.neighbours}</button>
          <Help>{rich(T.legend.neighbours_help, { facet: s.D.facet_names[s.facet].toLowerCase(), other: s.D.facet_names[s.colorBy].toLowerCase() })}</Help>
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
    <Panel id="legend" label={T.legend.neighbours} className="legend-panel" title={T.legend.neighbours}
      before={<button className="link back" onClick={() => togglePanel("neighbours", false)}>{T.legend.back}</button>}
      onClose={() => setColorBy("")} closeLabel={T.legend.stop}>
      <p className="sub">{fmt(T.legend.neighbours_sub, { facet: a.toLowerCase(), other: b.toLowerCase() })}</p>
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
