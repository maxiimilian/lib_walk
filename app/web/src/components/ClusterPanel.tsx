// The cluster list (also the legend of the cluster colors), how the papers are clustered, and saving.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadOptions, useChat } from "../assistant/chat";
import { groupLabel, llmName, nameable, nameClustersWithLlm, namerOf, notLookedUp, openedGroups, unnamed } from "../lib/clusterNames";
import { clusterTerms, levelName, levelsOf, spread, thresholdRange } from "../lib/model";
import {
  openCluster, save, setColorBy, setHoverCluster, setLevels, setMode, setSetting, showPaperSet, splitCluster, togglePanel, useModel, useStore,
} from "../store";
import { T, fmt, plural, rich } from "../text";
import { Help } from "./Help";
import { Panel } from "./Panel";
import { ThresholdCurve } from "./ThresholdCurve";

function Slider({ label, help, value, min, max, step = 1, shown, onChange }: {
  label: string; help: ReactNode; value: number; min: number; max: number; step?: number; shown?: string; onChange: (v: number) => void;
}) {
  return (
    <label className="slider">
      <span className="slider-head"><span>{label}</span><Help>{help}</Help><span className="val">{shown ?? value}</span></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={e => onChange(+e.target.value)} />
    </label>
  );
}

function Levels() {
  const s = useStore(useShallow(s => ({ D: s.D!, L: s.L, levels: s.levels, facet: s.facet })));
  const active = levelsOf(s.D, s.L, s);
  const free = [...Object.keys(s.L), ...s.D.facet_order.filter(f => s.D.facets[f] && f !== s.facet)].filter(k => !active.includes(k));
  return (
    <div className="levels">
      <div className="row-head">
        <span>{T.clusters.levels}</span>
        <Help>{rich(T.clusters.levels_help)}</Help>
      </div>
      <ol>
        {active.map(k => (
          <li key={k}>
            <span>{levelName(s.D, s.L, k)}</span>
            <button className="icon small" aria-label={fmt(T.clusters.remove_level, { name: levelName(s.D, s.L, k) })} onClick={() => setLevels(active.filter(x => x !== k))}>×</button>
          </li>
        ))}
        <li className="own">{fmt(T.clusters.then_own, { facet: s.D.facet_names[s.facet].toLowerCase() })}</li>
      </ol>
      {free.length > 0 && (
        <select value="" onChange={e => e.target.value && setLevels([...active, e.target.value])} aria-label={T.clusters.add_level}>
          <option value="">{T.clusters.add_level_option}</option>
          {free.map(k => <option key={k} value={k}>{levelName(s.D, s.L, k)}</option>)}
        </select>
      )}
    </div>
  );
}

/** Next to Save: the assistant's LLM names the groups that have no name yet. */
function NameGroups() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ naming: s.naming, names: s.llmNames, none: s.llmUnnamed })));
  const llm = useChat(st => namerOf(st)?.name ?? "");  // a string: a new object per call would re-render forever
  useEffect(() => { loadOptions(); }, []);
  if (!m) return null;
  const n = unnamed(m).length;
  if (!n && !m.clusters.some(nameable)) return null;
  return (
    <button className={n || s.naming.busy ? "primary name-groups" : "name-groups"} disabled={!llm || !n || s.naming.busy} onClick={() => nameClustersWithLlm()}
      title={llm ? T.names.by + llm : T.names.no_llm}>
      {s.naming.busy ? <><span className="spinner" aria-hidden="true" />{T.names.naming}</> : n ? fmt(T.names.name_n, { n, groups: plural(n, T.word.group) }) : notLookedUp(m) ? T.names.looking_up : T.names.all_named}
    </button>
  );
}

/** In the Adjust panel: which LLM names groups, and naming all on screen anew after forgetting every cached name. */
function GroupNames() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, naming: s.naming })));
  const llm = useChat(st => namerOf(st)?.name ?? "");
  const [armed, setArmed] = useState(false);  // Redo all waits for a second click
  if (!m) return null;
  const all = m.clusters.filter(nameable).length + openedGroups().filter(Boolean).length;
  const facet = s.D!.facet_names[m.clusters.find(nameable)!.facet].toLowerCase();
  return (
    <div className="group-names">
      <div className="gn-head">
        <span>{T.names.title}</span>
        <Help>{rich(T.names.help, { facet })}</Help>
      </div>
      <p className="gn-llm">{llm ? <>{T.names.by}<b>{llm}</b></> : T.names.no_llm}</p>
      <div className="gn-buttons">
        <button className={armed ? "danger armed" : ""} disabled={!llm || s.naming.busy} onBlur={() => setArmed(false)}
          title={T.names.redo_title}
          onClick={() => { if (armed) { setArmed(false); nameClustersWithLlm(true); } else setArmed(true); }}>
          {armed ? fmt(T.names.redo_confirm, { n: all }) : T.names.redo}
        </button>
      </div>
    </div>
  );
}

/** Color the points by a label or another facet's clusters; its legend opens on the right. */
function ColorBy() {
  const s = useStore(useShallow(s => ({ D: s.D!, L: s.L, facet: s.facet, colorBy: s.colorBy })));
  return (
    <label className="color-by">
      <span className="slider-head"><span>{T.color.title}</span><Help>{rich(T.color.help)}</Help></span>
      <select value={s.colorBy} onChange={e => setColorBy(e.target.value)} aria-label={T.color.title}>
        <option value="">{T.color.by_cluster}</option>
        <optgroup label={T.color.labels}>
          {Object.entries(s.L).map(([k, l]) => <option key={k} value={k}>{l.name}</option>)}
        </optgroup>
        <optgroup label={T.color.facets}>
          {s.D.facet_order.filter(f => s.D.facets[f] && f !== s.facet).map(f => <option key={f} value={f}>{fmt(T.color.facet, { name: s.D.facet_names[f] })}</option>)}
        </optgroup>
      </select>
    </label>
  );
}

export function ClusterPanel() {
  const m = useModel();
  const s = useStore(useShallow(s => ({
    D: s.D, facet: s.facet, mode: s.mode, path: s.path, perLevel: s.perLevel, minSize: s.minSize, focus: s.focus,
    hoverCluster: s.hoverCluster, saveNote: s.saveNote, colorBy: s.colorBy, gravity: s.gravity, llmNames: s.llmNames,
    llmUnnamed: s.llmUnnamed, naming: s.naming,
  })));
  const [adjust, setAdjust] = useState(false);
  const depth = s.path.length;
  // Opening a group of a distance cut starts a cut of its own: show its distance curve.
  useEffect(() => { if (s.mode === "flat" && depth) setAdjust(true); }, [s.mode, depth]);
  const terms = useMemo(() => m && s.D ? m.clusters.map(c => clusterTerms(m.F, s.D!.facets[c.facet] ?? m.F, c.members, 6)) : [], [m, s.D]);
  if (!m || !s.D) return null;
  const D = s.D, drill = s.mode === "drill";
  const shown = m.scope.length, clustered = m.clusters.reduce((a, c) => a + c.members.length, 0);
  const [lo, hi] = thresholdRange(m.heights);

  return (
    <Panel id="clusters" label={T.clusters.title} className="panel-left" title={T.clusters.title} count={m.clusters.length}
      onClose={() => togglePanel("clusters", false)} closeLabel={T.clusters.hide}
      help={rich(drill ? T.clusters.help_drill : T.clusters.help_flat)}>

      <div className="panel-section">
        <div className="seg-row">
          <div className="seg" role="radiogroup" aria-label={T.clusters.clustering}>
            <button role="radio" aria-checked={!drill} className={!drill ? "on" : ""} onClick={() => setMode("flat")}>{T.clusters.flat}</button>
            <button role="radio" aria-checked={drill} className={drill ? "on" : ""} onClick={() => setMode("drill")}>{T.clusters.drill}</button>
          </div>
          <Help>{rich(T.clusters.mode_help)}</Help>
          <span className="grow" />
          <button className={`link${adjust ? " on" : ""}`} aria-expanded={adjust} onClick={() => setAdjust(!adjust)}>{T.clusters.adjust}</button>
        </div>
        {drill && <Levels />}
        {adjust && (
          <div className="adjust">
            {drill ? (
              <Slider label={T.clusters.per_level} value={s.perLevel} min={2} max={15} onChange={v => setSetting({ perLevel: v })}
                help={rich(T.clusters.per_level_help)} />
            ) : (
              <>
                <Slider label={T.clusters.distance} value={Math.round((1000 * (m.threshold - lo)) / (hi - lo))} min={0} max={1000}
                  shown={m.threshold.toFixed(2)} onChange={v => setSetting({ threshold: lo + ((hi - lo) * v) / 1000 })}
                  help={rich(T.clusters.distance_help, { within: depth ? T.clusters.distance_within : "" })} />
                {m.heights.length > 1 && <ThresholdCurve heights={m.heights} threshold={m.threshold} onPick={t => setSetting({ threshold: t })} />}
              </>
            )}
            <Slider label={T.clusters.min_size} value={s.minSize} min={1} max={30} onChange={v => setSetting({ minSize: v })}
              help={rich(T.clusters.min_size_help)} />
            <Slider label={T.clusters.gravity} value={Math.round(s.gravity * 100)} min={0} max={95} shown={s.gravity.toFixed(2)}
              onChange={v => setSetting({ gravity: v / 100 })}
              help={rich(T.clusters.gravity_help)} />
            <ColorBy />
            {m.clusters.some(nameable) && <GroupNames />}
          </div>
        )}
        <p className="summary">
          {fmt(T.clusters.summary, { clustered, shown, groups: m.clusters.length })}{shown - clustered ? fmt(T.clusters.unclustered, { n: shown - clustered }) : ""}.
        </p>
      </div>

      <ul className="clusters" onMouseLeave={() => setHoverCluster(-1)}>
        {m.clusters.map((c, j) => {
          const t = terms[j] ?? [], labelled = !!c.title, sp = m.cmp ? spread(m.cmp, c.members) : null;
          const llm = llmName(m, c);
          const other = c.facet !== s.facet ? fmt(T.clusters.other_terms, { facet: D.facet_names[c.facet] }) : "";
          return (
            <li key={c.k} className={`${s.focus === c.k ? "on" : ""}${s.hoverCluster === c.k ? " hot" : ""}`}
              onMouseEnter={() => setHoverCluster(c.k)} onClick={() => openCluster(c.k)}>
              <span className="dot" style={{ background: c.color }} />
              <div className="cl-body">
                <div className="cl-name" title={c.definition}>
                  {labelled ? c.short : <><span className="cl-num">{c.short}</span>{llm ?? t.slice(0, 3).map(([w]) => w).join(", ")}</>}
                </div>
                <div className="cl-terms">{other}{(labelled ? t.slice(0, 4) : llm ? t : t.slice(3)).map(([w]) => w).join(", ")}</div>
                {sp && sp.total > 0 && (
                  <div className="spread" title={fmt(T.clusters.spread, { n: sp.counts.length, eff: sp.eff.toFixed(1) }) +
                    sp.counts.slice(0, 5).map(([l, n]) => `${m.cmpCats[l].name} ${n}`).join(", ")}>
                    {sp.counts.map(([l, n]) => <i key={l} style={{ flexGrow: n, background: m.cmpCats[l].color }} />)}
                  </div>
                )}
                {!drill && s.focus === c.k && (
                  <div className="cl-actions" onClick={e => e.stopPropagation()}>
                    {c.members.length >= 2 && (
                      <button className="small" title={T.clusters.split_title} onClick={() => splitCluster(c.k)}>{T.clusters.split}</button>
                    )}
                    <button className="small" title={T.clusters.paper_list_title} onClick={() => showPaperSet(fmt(T.clusters.paper_set, { facet: D.facet_names[c.facet], group: groupLabel(m, c) }), c.members.map(i => m.F.ids[i]))}>{T.clusters.paper_list}</button>
                  </div>
                )}
              </div>
              <span className="n">{c.members.length}</span>
            </li>
          );
        })}
      </ul>

      <footer className="panel-foot">
        <button onClick={save}>{T.clusters.save}</button>
        <Help>{rich(T.clusters.save_help)}</Help>
        <span className="grow" />
        <NameGroups />
        {(s.naming.note || s.saveNote) && <span className="note">{[s.naming.note, s.saveNote].filter(Boolean).join(" ")}</span>}
      </footer>
    </Panel>
  );
}
