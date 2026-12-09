// The cluster list (also the legend of the cluster colors), how the papers are clustered, and saving.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadOptions, useChat } from "../assistant/chat";
import { groupLabel, llmName, nameable, nameClustersWithLlm, namerOf, notLookedUp, unnamed } from "../lib/clusterNames";
import { clusterTerms, levelName, levelsOf, spread, thresholdRange } from "../lib/model";
import {
  openCluster, save, setHoverCluster, setLevels, setMode, setSetting, showPaperSet, splitCluster, togglePanel, useModel, useStore,
} from "../store";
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
        <span>Split by, in order</span>
        <Help>
          Each level splits the open group: by a label (topic and subtopic from your topic tree, intent, new method,
          kind of knowledge) or into another facet's largest clusters among the group's papers. Below the last level,
          this facet's own clusters split it further; with no levels, they split it from the start. Remove a level
          with ×, add one below.
        </Help>
      </div>
      <ol>
        {active.map(k => (
          <li key={k}>
            <span>{levelName(s.D, s.L, k)}</span>
            <button className="icon small" aria-label={`Remove ${levelName(s.D, s.L, k)}`} onClick={() => setLevels(active.filter(x => x !== k))}>×</button>
          </li>
        ))}
        <li className="own">then {s.D.facet_names[s.facet].toLowerCase()} clusters</li>
      </ol>
      {free.length > 0 && (
        <select value="" onChange={e => e.target.value && setLevels([...active, e.target.value])} aria-label="Add a level">
          <option value="">+ Add a level…</option>
          {free.map(k => <option key={k} value={k}>{levelName(s.D, s.L, k)}</option>)}
        </select>
      )}
    </div>
  );
}

/** In the Adjust panel: the assistant's LLM names the groups that have none, or, after forgetting every cached name,
 * all groups on screen. */
function GroupNames() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, naming: s.naming, names: s.llmNames, none: s.llmUnnamed })));
  const llm = useChat(st => namerOf(st)?.name ?? "");  // a string: a new object per call would re-render forever
  const [armed, setArmed] = useState(false);  // Redo all waits for a second click
  useEffect(() => { loadOptions(); }, []);
  if (!m) return null;
  const n = unnamed(m).length, all = m.clusters.filter(nameable).length, waiting = notLookedUp(m);
  const facet = s.D!.facet_names[m.clusters.find(nameable)!.facet].toLowerCase();
  return (
    <div className="group-names">
      <div className="gn-head">
        <span>Group names</span>
        <Help>
          Groups without a name of their own (a distance cut, or top-down levels split by a clustering tree) are named by
          the LLM the assistant uses (⚙ in the assistant: the local one or an OpenRouter model), from the {facet}
          summaries of papers spread over each group. Names are kept per group of papers and come back by themselves a
          second after the groups stop changing; a group that changed by only a few papers keeps its name. “Name” asks
          only for groups without one. “Redo all” forgets every saved name, in every facet and view, and names the groups
          on screen anew, e.g. with a better model; other views get theirs when you name them there.
        </Help>
      </div>
      <p className="gn-llm">{llm ? <>by <b>{llm}</b></> : "The assistant's LLM does not answer: pick one with ⚙ in the assistant."}</p>
      <div className="gn-buttons">
        <button className="primary" disabled={!llm || !n || s.naming.busy} onClick={() => nameClustersWithLlm()}>
          {s.naming.busy ? <><span className="spinner" aria-hidden="true" />Naming…</> : n ? `Name ${n} ${n === 1 ? "group" : "groups"}` : waiting ? "Looking up names…" : "All groups named"}
        </button>
        <button className={armed ? "danger armed" : ""} disabled={!llm || s.naming.busy} onBlur={() => setArmed(false)}
          title="Forget every saved name and name all groups on screen anew"
          onClick={() => { if (armed) { setArmed(false); nameClustersWithLlm(true); } else setArmed(true); }}>
          {armed ? `Forget all names and redo ${all}?` : "Redo all"}
        </button>
      </div>
    </div>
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
    <Panel id="clusters" label="Clusters" className="panel-left" title="Clusters" count={m.clusters.length}
      onClose={() => togglePanel("clusters", false)} closeLabel="Hide the cluster list"
      help={<>
        The groups on the map, with the terms that set each apart. Hover a group to highlight it, click it to
        {drill ? " open it and split it further" : " zoom in, then Split to cut it into subgroups at a distance of its own or Paper list to list its papers"}.
        You can also click a group's name on the map. – folds the list to its title; × hides it (a button on the map
        brings it back).
      </>}>

      <div className="panel-section">
        <div className="seg-row">
          <div className="seg" role="radiogroup" aria-label="Clustering">
            <button role="radio" aria-checked={!drill} className={!drill ? "on" : ""} onClick={() => setMode("flat")}>Distance cut</button>
            <button role="radio" aria-checked={drill} className={drill ? "on" : ""} onClick={() => setMode("drill")}>Top-down split</button>
          </div>
          <Help>
            Both cut the same hierarchical clustering of this facet: an average-linkage tree over how often two papers
            share a cluster across 8 layout runs.<br />
            <b>Distance cut</b> cuts the tree at one distance: slide it for more or fewer, smaller or larger groups. Click a
            group, then Split, to cut it again into subgroups at a distance of its own.<br />
            <b>Top-down split</b> splits the papers into a set number of groups, level by level: by this facet's tree, or
            first by levels you add, e.g. topic, then subtopic. Click a group to open it.<br />
            In both, Esc or the path above the map goes back up. Switching closes the open groups.
          </Help>
          <span className="grow" />
          <button className={`link${adjust ? " on" : ""}`} aria-expanded={adjust} onClick={() => setAdjust(!adjust)}>Adjust</button>
        </div>
        {drill && <Levels />}
        {adjust && (
          <div className="adjust">
            {drill ? (
              <Slider label="Groups per level" value={s.perLevel} min={2} max={15} onChange={v => setSetting({ perLevel: v })}
                help="How many groups each split by clusters makes (labels always make one group per category)." />
            ) : (
              <>
                <Slider label="Distance" value={Math.round((1000 * (m.threshold - lo)) / (hi - lo))} min={0} max={1000}
                  shown={m.threshold.toFixed(2)} onChange={v => setSetting({ threshold: lo + ((hi - lo) * v) / 1000 })}
                  help={<>Where the clustering tree is cut: the share of layout runs that keep two papers apart. Lower gives more, smaller
                    clusters. The curve shows the number of groups per distance{depth ? " within the open group" : ""}; click it to pick one.</>} />
                {m.heights.length > 1 && <ThresholdCurve heights={m.heights} threshold={m.threshold} onPick={t => setSetting({ threshold: t })} />}
              </>
            )}
            <Slider label="Smallest group" value={s.minSize} min={1} max={30} onChange={v => setSetting({ minSize: v })}
              help="Groups with fewer papers stay unclustered and are drawn grey." />
            <Slider label="Pull groups together" value={Math.round(s.gravity * 100)} min={0} max={95} shown={s.gravity.toFixed(2)}
              onChange={v => setSetting({ gravity: v / 100 })}
              help="Moves each group's papers part of the way toward its center, so the groups separate on the map. 0 shows the original layout, where distances mean similarity." />
            {m.clusters.some(nameable) && <GroupNames />}
          </div>
        )}
        <p className="summary">
          {clustered} of {shown} papers in {m.clusters.length} groups{shown - clustered ? `, ${shown - clustered} unclustered` : ""}.
        </p>
        {(s.naming.busy || s.naming.note || unnamed(m).length > 0) && m.clusters.some(nameable) && (
          <p className="summary names">
            {s.naming.busy ? <><span className="spinner" aria-hidden="true" />Naming the groups…</>
              : s.naming.note || <>{unnamed(m).length} of the groups have no name yet: <button className="link" onClick={() => setAdjust(true)}>Adjust</button> names them.</>}
          </p>
        )}
      </div>

      <ul className="clusters" onMouseLeave={() => setHoverCluster(-1)}>
        {m.clusters.map((c, j) => {
          const t = terms[j] ?? [], labelled = !!c.title, sp = m.cmp ? spread(m.cmp, c.members) : null;
          const llm = llmName(m, c);
          const other = c.facet !== s.facet ? `${D.facet_names[c.facet]} terms: ` : "";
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
                  <div className="spread" title={`Spread over ${sp.counts.length} categories (effective ${sp.eff.toFixed(1)}): ` +
                    sp.counts.slice(0, 5).map(([l, n]) => `${m.cmpCats[l].name} ${n}`).join(", ")}>
                    {sp.counts.map(([l, n]) => <i key={l} style={{ flexGrow: n, background: m.cmpCats[l].color }} />)}
                  </div>
                )}
                {!drill && s.focus === c.k && (
                  <div className="cl-actions" onClick={e => e.stopPropagation()}>
                    {c.members.length >= 2 && (
                      <button className="small" title="Cut this group into subgroups at a distance of its own" onClick={() => splitCluster(c.k)}>Split</button>
                    )}
                    <button className="small" title="List this group's papers on the Topics page" onClick={() => showPaperSet(`${D.facet_names[c.facet]} group ${groupLabel(m, c)}`, c.members.map(i => m.F.ids[i]))}>Paper list</button>
                  </div>
                )}
              </div>
              <span className="n">{c.members.length}</span>
            </li>
          );
        })}
      </ul>

      <footer className="panel-foot">
        <button onClick={save}>Save clusters</button>
        <Help>Writes the papers on screen with their group names to data/6_clusters/ as JSON (one file per facet and open group).</Help>
        <span className="note">{s.saveNote}</span>
      </footer>
    </Panel>
  );
}
