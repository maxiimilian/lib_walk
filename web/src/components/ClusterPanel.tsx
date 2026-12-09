// The cluster list (also the legend of the cluster colors), how the papers are clustered, and saving.
import { useMemo, useState, type ReactNode } from "react";
import { useShallow } from "zustand/react/shallow";
import { clusterKey } from "../lib/clusterNames";
import { clusterTerms, levelName, levelsOf, spread, thresholdRange } from "../lib/model";
import { openCluster, save, setHoverCluster, setLevels, setMode, setSetting, togglePanel, toggleType, useModel, useStore } from "../store";
import { Help } from "./Help";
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
          this facet's own clusters split it further. Remove a level with ×, add one below.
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

/** Which item types (journal article, book, report, ...) take part; books start hidden. */
export function TypesBox() {
  const s = useStore(useShallow(s => ({ D: s.D!, hidden: s.hiddenTypes })));
  const [open, setOpen] = useState(false);
  const off = s.D.types.filter(t => s.hidden.includes(t.key)).map(t => t.name.toLowerCase());
  const summary = !off.length ? "All types" : off.length === s.D.types.length ? "None" : `All but ${off.join(", ")}`;
  return (
    <div className="panel-section types">
      <div className="row-head">
        <span>Paper types</span>
        <Help>
          Leaves papers of the unticked Zotero item types out of everything: the clusters, the map, search results,
          unexpected neighbours and the topic list. The clusters are then cut from the shown papers only. Books start hidden because they
          are long and span many topics. Remembered in this browser.
        </Help>
        <span className="grow" />
        <button className={`link${open ? " on" : ""}`} aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Done" : "Change"}</button>
      </div>
      {open ? (
        <ul className="type-list">
          {s.D.types.map(t => (
            <li key={t.key}>
              <label>
                <input type="checkbox" checked={!s.hidden.includes(t.key)} onChange={() => toggleType(t.key)} />
                <span className="grow">{t.name}</span>
                <span className="n">{t.count}</span>
              </label>
            </li>
          ))}
        </ul>
      ) : <div className="types-summary">{summary}</div>}
    </div>
  );
}

export function ClusterPanel() {
  const m = useModel();
  const s = useStore(useShallow(s => ({
    D: s.D, facet: s.facet, mode: s.mode, path: s.path, perLevel: s.perLevel, minSize: s.minSize, focus: s.focus,
    hoverCluster: s.hoverCluster, saveNote: s.saveNote, colorBy: s.colorBy, gravity: s.gravity, llmNames: s.llmNames, llm: s.llm,
  })));
  const [adjust, setAdjust] = useState(false);
  const terms = useMemo(() => m && s.D ? m.clusters.map(c => clusterTerms(m.F, s.D!.facets[c.facet] ?? m.F, c.members, 6)) : [], [m, s.D]);
  if (!m || !s.D) return null;
  const D = s.D, drill = s.mode === "drill";
  const shown = m.scope.length, clustered = m.clusters.reduce((a, c) => a + c.members.length, 0);
  const [lo, hi] = thresholdRange(m.F);

  return (
    <aside className="panel panel-left" aria-label="Clusters">
      <header className="panel-head">
        <h2>Clusters <span className="count">{m.clusters.length}</span></h2>
        <Help>
          The groups on the map, with the terms that set each apart. Hover a group to highlight it, click it to
          {drill ? " open it and split it further" : " zoom in"}. You can also click a group's name on the map.
        </Help>
        <span className="grow" />
        <button className="icon" aria-label="Hide the cluster list" title="Hide" onClick={() => togglePanel("clusters", false)}>×</button>
      </header>

      <TypesBox />

      <div className="panel-section">
        <div className="seg-row">
          <div className="seg" role="radiogroup" aria-label="Clustering">
            <button role="radio" aria-checked={!drill} className={!drill ? "on" : ""} onClick={() => setMode("flat")}>Flat</button>
            <button role="radio" aria-checked={drill} className={drill ? "on" : ""} onClick={() => setMode("drill")}>Drill-down</button>
          </div>
          <Help>
            <b>Flat</b> cuts this facet's clustering at one distance: slide it for more or fewer, smaller or larger clusters.<br />
            <b>Drill-down</b> splits the papers level by level, e.g. topic, then subtopic, then intent, then this facet's own
            clusters. Click a group to open it; Esc or the path above the map goes back. A flat cut applies to the open group.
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
                  help="Where the clustering tree is cut: the share of layout runs that keep two papers apart. Lower gives more, smaller clusters." />
                <ThresholdCurve F={m.F} threshold={m.threshold} onPick={t => setSetting({ threshold: t })} />
              </>
            )}
            <Slider label="Smallest group" value={s.minSize} min={1} max={30} onChange={v => setSetting({ minSize: v })}
              help="Groups with fewer papers stay unclustered and are drawn grey." />
            <Slider label="Pull groups together" value={Math.round(s.gravity * 100)} min={0} max={95} shown={s.gravity.toFixed(2)}
              onChange={v => setSetting({ gravity: v / 100 })}
              help="Moves each group's papers part of the way toward its center, so the groups separate on the map. 0 shows the original layout, where distances mean similarity." />
          </div>
        )}
        <p className="summary">
          {clustered} of {shown} papers in {m.clusters.length} groups{shown - clustered ? `, ${shown - clustered} unclustered` : ""}.
        </p>
        {!drill && (
          <p className="summary names">
            {s.llm.status === "busy" ? `Naming the groups with ${s.llm.model}…`
              : s.llm.status === "on" ? `Names by ${s.llm.model} from the ${D.facet_names[s.facet].toLowerCase()} summaries; “Name groups” at the bottom right asks for new ones.`
              : s.llm.status === "off" ? "Start the local Qwen server (start_vllm_qwen.sh) to name new groups." : ""}
            <Help>
              In a flat cut, the local LLM can name each group from the summaries of this facet of its most typical papers:
              press “Name groups” at the bottom right of the map (a few seconds). Names are kept per group of papers and
              come back by themselves a second after the groups stop changing; a group that changed by only a few papers
              keeps its name.
            </Help>
          </p>
        )}
      </div>

      <ul className="clusters" onMouseLeave={() => setHoverCluster(-1)}>
        {m.clusters.map((c, j) => {
          const t = terms[j] ?? [], labelled = !!c.title, sp = m.cmp ? spread(m.cmp, c.members) : null;
          const llm = !drill ? s.llmNames[clusterKey(m, s.facet, c)] : undefined;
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
    </aside>
  );
}
