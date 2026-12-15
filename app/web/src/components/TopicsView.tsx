// The topic tree as a sidebar (topics and their subtopics, folding) and the open node's papers as a list: filtered by
// intent, model component, vocabulary terms and datasets, optionally grouped, with an overview of components by intent.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useShallow } from "zustand/react/shallow";
import type { Paper } from "../api";
import type { Hit } from "../lib/search";
import { intentOf } from "../lib/labels";
import { paperPath } from "../lib/slug";
import {
  countPapers, FILTER_KEYS, groupOf, GROUPS, hasFilters, membership, NO_COMPONENT, nodeAt, nodeTag, passes, selectionName, SEP, UNASSIGNED, valuesOf,
  type FilterKey, type Group,
} from "../lib/topics";
import {
  clearPaperSet, isShown, runTopicSearch, setTopicFilters, setTopicGroup, setTopicQuery, showMapPage, showTopics, toggleTopicFilter, togglePicked, useStore,
} from "../store";
import { Help } from "./Help";
import { Label, type LabelKind } from "./Label";

type Sort = "relevance" | "new" | "old" | "title";
const SORTS: Record<Sort, string> = { relevance: "Best match first", new: "Newest first", old: "Oldest first", title: "Title" };
const narrow = () => window.innerWidth < 760;

const byYear = (dir: number) => (a: Paper, b: Paper) => (a.year == null ? (b.year == null ? 0 : 1) : b.year == null ? -1 : dir * (a.year - b.year)) || a.title.localeCompare(b.title);
const COMPARE: Record<Exclude<Sort, "relevance">, (a: Paper, b: Paper) => number> = { new: byYear(-1), old: byYear(1), title: (a, b) => a.title.localeCompare(b.title) };
const TOP_TERMS = 14, TOP_DATASETS = 10;  // chips offered, besides the picked ones
const OVERVIEW_KEY = "topics-overview-open";  // whether the components × intent table is unfolded, per browser
type Entry = [string, Paper];

/** On a phone the tree is a drawer over the list; it stays open while you pick, and `listed` names what closing shows. */
function Sidebar({ counts, listed, onClose }: { counts: Map<string, number>; listed: number; onClose: () => void }) {
  const s = useStore(useShallow(s => ({ tree: s.D!.topic_tree ?? [], sel: s.topicSel })));
  // unfolded nodes by path; picking a node unfolds it and the nodes above it
  const [open, setOpen] = useState<Set<string>>(() => new Set(s.sel.map((_, i) => s.sel.slice(0, i + 1).join(SEP))));
  useEffect(() => {
    const paths = s.sel.slice(0, 2).map((_, i) => s.sel.slice(0, i + 1).join(SEP));
    if (s.sel[0] !== UNASSIGNED) setOpen(o => paths.every(x => o.has(x)) ? o : new Set([...o, ...paths]));
  }, [s.sel]);

  const toggle = (t: string) => setOpen(o => { const n = new Set(o); if (n.has(t)) n.delete(t); else n.add(t); return n; });
  const pick = (sel: string[]) => showTopics(sel);  // picking a topic also unfolds it (the effect above)
  const on = (sel: string[]) => sel.length === s.sel.length && sel.every((x, i) => x === s.sel[i]);
  const everything = s.tree.flatMap(d => [d.name, ...d.topics.map(t => d.name + SEP + t.name)]);
  const all = everything.length > 0 && everything.every(x => open.has(x));
  const Node = ({ sel, label, n, sub }: { sel: string[]; label: string; n: number; sub?: boolean }) => (
    <button className={`node${sub ? " sub" : ""}${on(sel) ? " on" : ""}${n ? "" : " empty"}`} aria-current={on(sel) ? "true" : undefined}
      onClick={() => pick(sel)}>
      <span className="node-name">{label}</span><span className="n">{n}</span>
    </button>
  );
  const Twisty = ({ path, name }: { path: string; name: string }) => (
    <button className={`twisty${open.has(path) ? " open" : ""}`} aria-expanded={open.has(path)}
      aria-label={`${open.has(path) ? "Fold" : "Unfold"} ${name}`} onClick={() => toggle(path)}>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 4l4 4-4 4" /></svg>
    </button>
  );

  return (
    <nav className="topic-side" aria-label="Topic tree">
      <div className="panel-head">
        <h2>Topics</h2>
        <Help>
          Your topic tree: what the papers study, in domains, topics, and subtopics, assigned by step 3c. Each paper
          has one primary subtopic, what it advances, and up to three tags elsewhere in the tree, like Zotero
          collections. Click a node to list its papers (its tagged papers come after them); the arrow folds it. The
          counts are of primary subtopics and follow the filters above the list. Papers whose assignment is stale
          (the tree changed since step 3c ran) are under “{UNASSIGNED}”. The tree is edited in topic_tree.yaml where
          the app runs; step 3c then reassigns the papers.
        </Help>
        <span className="grow" />
        <button className="link" onClick={() => setOpen(all ? new Set() : new Set(everything))}>{all ? "Fold all" : "Unfold all"}</button>
        <button className="icon" aria-label="Hide the topic tree" title="Hide" onClick={onClose}>×</button>
      </div>
      <ul className="tree" role="list">
        <li><Node sel={[]} label="All papers" n={counts.get("") ?? 0} /></li>
        {s.tree.map(d => (
          <li key={d.name}>
            <div className="node-row">
              <Twisty path={d.name} name={d.name} />
              <Node sel={[d.name]} label={d.name} n={counts.get(d.name) ?? 0} />
            </div>
            {open.has(d.name) && (
              <ul role="list">
                {d.topics.map(t => {
                  const path = d.name + SEP + t.name;
                  return (
                    <li key={t.name}>
                      <div className="node-row">
                        <Twisty path={path} name={t.name} />
                        <Node sel={[d.name, t.name]} label={t.name} n={counts.get(path) ?? 0} />
                      </div>
                      {open.has(path) && (
                        <ul role="list">
                          {t.subtopics.map(st => (
                            <li key={st.name}><Node sub sel={[d.name, t.name, st.name]} label={st.name} n={counts.get(path + SEP + st.name) ?? 0} /></li>
                          ))}
                        </ul>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </li>
        ))}
        {(counts.get(UNASSIGNED) ?? 0) > 0 && <li><Node sel={[UNASSIGNED]} label={UNASSIGNED} n={counts.get(UNASSIGNED)!} /></li>}
      </ul>
      <div className="drawer-foot">
        <button className="primary" onClick={onClose}>Show {listed} {listed === 1 ? "paper" : "papers"}</button>
      </div>
    </nav>
  );
}

/** Its primary subtopic, tags, and components are tags. `inNode`: the open node, whose path the tags leave out; `hide`:
 * a node the page already names (the open one); `hideMain`: grouped by primary subtopic. */
function PaperRow({ id, p, inNode, hide, hideMain, on, hit }: { id: string; p: Paper; inNode?: string; hide?: string; hideMain: boolean; on: boolean; hit?: Hit }) {
  const L = useStore(s => s.L), tree = useStore(s => s.D!.topic_tree), project = useStore(s => s.project), picked = useStore(s => s.picked.includes(id));
  const intent = intentOf(L, p), c = p.contribution, k = p.component;
  const meta = [p.byline, p.venue].filter(Boolean).join(" · ");
  return (
    <li className={`${on ? "on" : ""}${picked ? " picked" : ""}`}>
      <a href={paperPath(id)}
        onClick={e => {
          if (e.button !== 0 || e.shiftKey) return;  // Shift+click opens the paper's own URL in a new window
          e.preventDefault();
          if (e.metaKey || e.ctrlKey) { togglePicked(id); return; }  // Cmd/Ctrl+click selects it
          useStore.setState({ selected: id, partner: null, dialog: true });
        }}>
        <span className="pl-title">{p.title}</span>
        <span className="pl-meta">{meta}</span>
        {p.facets.goal && <span className="pl-goal">{p.facets.goal}</span>}
        {hit && (hit.why.length > 0 || hit.score !== null) && (
          <span className="pl-why">{hit.score !== null && <span className="score" title="Cosine similarity">{hit.score.toFixed(2)}</span>}{hit.why.join(" · ")}</span>
        )}
        <span className="pl-tags">
          {project?.ids?.has(id) && <Label kind="project">{project.name}</Label>}
          {intent && <Label kind="intent" title="Intent">{intent.name}{c?.new_method && c.method_is_main ? `: ${c.new_method}` : ""}</Label>}
          {k?.main && [k.main, ...k.secondary].map(x => <Label key={x} kind="comp" title={`Model component${k.about ? `: ${k.about}` : ""}`}>{x}</Label>)}
          {p.topic && [...(hideMain ? [] : [p.topic.subtopic]), ...p.topic.tags].filter(x => x !== hide).map(x =>
            <Label key={x} kind="topic" title={`${x === p.topic!.subtopic ? "Primary subtopic" : "Tag"}: ${x}`}>{nodeTag(tree, x, inNode)}</Label>)}
        </span>
      </a>
    </li>
  );
}

function FilterRow({ name, help, children }: { name: string; help: ReactNode; children: ReactNode }) {
  return (
    <div className="frow">
      <span className="frow-name">{name}<Help>{help}</Help></span>
      <div className="fchips">{children}</div>
    </div>
  );
}

/** The filter chips, each with how many papers it would leave given the other kinds' filters. */
function FilterBar({ base }: { base: Entry[] }) {
  const s = useStore(useShallow(s => ({ D: s.D!, L: s.L, f: s.topicFilters })));
  const df = useMemo(() => {  // papers per term and dataset in the whole library, to rank the distinctive ones
    const n = new Map<string, number>();
    for (const p of Object.values(s.D.papers)) for (const t of new Set([...p.terms, ...p.datasets])) n.set(t, (n.get(t) ?? 0) + 1);
    return n;
  }, [s.D]);
  const counts = useMemo(() => Object.fromEntries(FILTER_KEYS.map(k => {
    const c = new Map<string, number>();
    for (const [, p] of base) if (passes(s.L, p, s.f, [k])) for (const v of new Set(valuesOf(s.L, p, k))) c.set(v, (c.get(v) ?? 0) + 1);
    return [k, c];
  })) as Record<FilterKey, Map<string, number>>, [base, s.L, s.f]);

  const picked = (k: FilterKey, v: string) => !!s.f[k]?.includes(v);
  const top = (k: FilterKey, limit: number, score: (v: string, n: number) => number) => {
    const ranked = [...counts[k]].filter(([, n]) => n >= 2).sort((a, b) => score(b[0], b[1]) - score(a[0], a[1])).slice(0, limit).map(([v]) => v);
    return [...(s.f[k] ?? []).filter(v => !ranked.includes(v)), ...ranked];
  };
  const total = Object.keys(s.D.papers).length;
  const terms = top("term", TOP_TERMS, (v, n) => n * Math.log(total / (df.get(v) ?? 1)));
  const datasets = top("dataset", TOP_DATASETS, (_, n) => n);
  const kinds: Record<FilterKey, LabelKind> = { intent: "intent", component: "comp", term: "term", dataset: "dataset" };
  const chips = (k: FilterKey, values: string[], title?: (v: string) => string | undefined) =>
    values.filter(v => (counts[k].get(v) ?? 0) > 0 || picked(k, v)).map(v => (
      <Label key={v} kind={kinds[k]} count={counts[k].get(v) ?? 0} on={picked(k, v)} title={title?.(v) ?? v} onClick={() => toggleTopicFilter(k, v)}>{v}</Label>
    ));
  const intent = s.L["@intent"], comp = s.L["@component"];
  const [more, setMore] = useState(false);
  const [shown, setShown] = useState(() => !narrow());  // on a phone the chips would fill the screen
  const moreOpen = more || !!s.f.term?.length || !!s.f.dataset?.length;
  const active = FILTER_KEYS.reduce((n, k) => n + (s.f[k]?.length ?? 0), 0);

  if (!shown) return (
    <div className="filters-foot closed">
      <button onClick={() => setShown(true)}>Filters{active ? ` · ${active} picked` : ""}</button>
      {active > 0 && <button className="link" onClick={() => setTopicFilters({})}>Clear filters</button>}
    </div>
  );
  return (
    <div className="filters">
      <FilterRow name="Intent" help="What a paper mainly does (step 3b): develops a new method, evaluates existing ones, applies them, provides data, reviews or documents.">
        {chips("intent", intent.cats.map(c => c.name), v => intent.cats.find(c => c.name === v)?.definition)}
      </FilterRow>
      {comp && (
        <FilterRow name="Model component" help={<>The part of a model a paper works on (step 3d, from your list in components.yaml). A paper counts under each component it works on, main or secondary, so the counts can add up to more than the list.</>}>
          {chips("component", [...comp.cats.map(c => c.name), NO_COMPONENT], v => comp.cats.find(c => c.name === v)?.definition)}
        </FilterRow>
      )}
      {moreOpen ? <>
        <FilterRow name="Terms" help="The vocabulary terms (step 2) most typical of the papers listed: frequent here, rare in the library. They name concepts exactly, e.g. one scheme.">
          {chips("term", terms)}
        </FilterRow>
        <FilterRow name="Datasets" help="Datasets, campaigns and benchmarks the listed papers name most often (step 3).">
          {chips("dataset", datasets)}
        </FilterRow>
      </> : null}
      <div className="filters-foot">
        {!moreOpen && <button className="link" onClick={() => setMore(true)}>Terms and datasets…</button>}
        {hasFilters(s.f) && <button className="link" onClick={() => setTopicFilters({})}>Clear filters</button>}
        {narrow() && <button className="link" onClick={() => setShown(false)}>Hide filters</button>}
        <span className="faint">Within a row any picked value matches; across rows all must.</span>
      </div>
    </div>
  );
}

/** Model components against intent among the listed papers: where the work is, and a click to filter to a cell. */
function Overview({ base }: { base: Entry[] }) {
  const s = useStore(useShallow(s => ({ L: s.L, f: s.topicFilters })));
  const comp = s.L["@component"], intent = s.L["@intent"];
  const [open, setOpen] = useState(() => {
    try { const v = localStorage.getItem(OVERVIEW_KEY); if (v) return v === "1"; } catch { /* no storage */ }
    return !narrow();
  });
  const table = useMemo(() => {
    const n = new Map<string, number>(), rowN = new Map<string, number>(), colN = new Map<string, number>();
    for (const [, p] of base) {
      if (!passes(s.L, p, s.f, ["component", "intent"])) continue;
      const cols = valuesOf(s.L, p, "intent");
      for (const r of new Set(valuesOf(s.L, p, "component"))) {
        rowN.set(r, (rowN.get(r) ?? 0) + 1);
        for (const c of cols) n.set(`${r}\u0000${c}`, (n.get(`${r}\u0000${c}`) ?? 0) + 1);
      }
      for (const c of cols) colN.set(c, (colN.get(c) ?? 0) + 1);
    }
    return { n, rowN, colN };
  }, [base, s.L, s.f]);
  if (!comp) return null;
  const rows = [...comp.cats.map(c => c.name), NO_COMPONENT].filter(r => table.rowN.get(r));
  const cols = intent.cats.map(c => c.name).filter(c => table.colN.get(c));
  const max = Math.max(1, ...table.n.values());
  const pick = (patch: { component?: string; intent?: string }) => setTopicFilters({
    ...s.f, ...(patch.component ? { component: [patch.component] } : {}), ...(patch.intent ? { intent: [patch.intent] } : {}),
  });
  const isOn = (k: "component" | "intent", v: string) => !!s.f[k]?.includes(v);

  return (
    <details className="overview" open={open} onToggle={e => {
      const o = (e.target as HTMLDetailsElement).open;
      setOpen(o);
      try { localStorage.setItem(OVERVIEW_KEY, o ? "1" : "0"); } catch { /* no storage */ }
    }}>
      <summary>
        Model components × intent
        <Help>
          How the listed papers spread over model components (rows) and what they do with them (columns). A paper with
          two components counts in both rows. Click a cell to list its papers, a row or column name to filter by it alone.
          The term and dataset filters apply; the component and intent filters do not, so the whole table stays in view.
        </Help>
      </summary>
      {!open ? null : rows.length ? (  // a folded table would still widen the page
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th />
                {cols.map(c => (
                  <th key={c} scope="col" className="k-intent"><button className={`link${isOn("intent", c) ? " on" : ""}`} onClick={() => pick({ intent: c })}>{c}</button></th>
                ))}
                <th scope="col" className="num">all</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(r => (
                <tr key={r}>
                  <th scope="row" className="k-comp">
                    <button className={`link${isOn("component", r) ? " on" : ""}`} onClick={() => pick({ component: r })}>{r}</button>
                  </th>
                  {cols.map(c => {
                    const v = table.n.get(`${r}\u0000${c}`) ?? 0;
                    return (
                      <td key={c} className={isOn("component", r) && isOn("intent", c) ? "on" : ""}
                        style={{ ["--a" as string]: `${Math.round(8 + 50 * v / max)}%` }}>
                        {v > 0 && <button onClick={() => pick({ component: r, intent: c })} aria-label={`${r}, ${c}: ${v} papers`}>{v}</button>}
                      </td>
                    );
                  })}
                  <td className="num">{table.rowN.get(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="faint">No component labels for these papers.</p>}
    </details>
  );
}

/** Section order when grouped: the list's own order for labels, newest decade first, the rest alphabetical. */
function sectionOrder(L: ReturnType<typeof useStore.getState>["L"], group: Group, names: string[]): string[] {
  const fixed = group === "component" ? [...(L["@component"]?.cats.map(c => c.name) ?? []), NO_COMPONENT]
    : group === "intent" ? L["@intent"].cats.map(c => c.name) : null;
  const LAST = ["Not labelled", "Year unknown", UNASSIGNED];
  const rank = (x: string) => LAST.includes(x) ? 1e6 : fixed ? (fixed.includes(x) ? fixed.indexOf(x) : fixed.length) : 0;
  return [...names].sort((a, b) => rank(a) - rank(b) || (group === "decade" ? b.localeCompare(a) : a.localeCompare(b)));
}

export function TopicsView() {
  const s = useStore(useShallow(s => ({
    D: s.D!, L: s.L, sel: s.topicSel, hidden: s.hiddenTypes, selected: s.selected, f: s.topicFilters, group: s.topicGroup, project: s.project,
    set: s.topicSet, query: s.topicQuery, hits: s.topicHits, note: s.topicNote, topicK: s.topicK,
  })));
  const inSet = useMemo(() => (s.set ? new Set(s.set.ids) : null), [s.set]);  // a group of the map: only its papers
  const [onlyProject, setOnlyProject] = useState(false);
  const [side, setSide] = useState(() => !narrow());
  const [sort, setSort] = useState<Sort>("new");
  const list = useRef<HTMLDivElement>(null);
  const searching = !!s.query.q.trim();
  // The search runs over the library (the top bar's box); the list keeps its hits, best first unless sorted otherwise.
  useEffect(() => { runTopicSearch(); }, [s.D, s.hidden, s.query.kind, s.query.q, s.query.target, s.topicK]);
  useEffect(() => { setSort(now => (searching ? "relevance" : now === "relevance" ? "new" : now)); }, [searching]);
  const hitOf = useMemo(() => (s.hits ? new Map(s.hits.map((h, i) => [h.id, { h, i }])) : null), [s.hits]);

  // isShown reads the hidden types from the store, so they are a dependency
  const counts = useMemo(() => countPapers(s.D, id => isShown(id) && (!inSet || inSet.has(id)) && (!hitOf || hitOf.has(id))
    && passes(s.L, s.D.papers[id], s.f)), [s.D, s.L, s.hidden, s.f, inSet, hitOf]);
  // The node's papers before the chip filters (the chips count within them), then after them.
  const { base, baseAlso, typed } = useMemo(() => {
    const base: Entry[] = [], baseAlso: Entry[] = [];
    let typed = 0;
    for (const [id, p] of Object.entries(s.D.papers)) {
      if (!isShown(id) || (inSet && !inSet.has(id)) || (onlyProject && s.project?.ids && !s.project.ids.has(id))) continue;
      const m = membership(p, s.sel);
      if (!m) continue;
      if (hitOf && !hitOf.has(id)) { typed++; continue; }
      (m === "main" ? base : baseAlso).push([id, p]);
    }
    return { base, baseAlso, typed };
  }, [s.D, s.sel, s.hidden, hitOf, onlyProject, s.project, inSet]);
  const { main, also } = useMemo(() => {
    const cmp = (a: Entry, b: Entry) => sort === "relevance" ? (hitOf?.get(a[0])?.i ?? 0) - (hitOf?.get(b[0])?.i ?? 0) : COMPARE[sort](a[1], b[1]);
    return { main: base.filter(([, p]) => passes(s.L, p, s.f)).sort(cmp), also: baseAlso.filter(([, p]) => passes(s.L, p, s.f)).sort(cmp) };
  }, [base, baseAlso, s.L, s.f, sort, hitOf]);
  const sections = useMemo(() => {
    if (!s.group) return [["", main]] as [string, Entry[]][];
    const by = new Map<string, Entry[]>();
    for (const e of main) { const g = groupOf(s.L, e[1], s.group); by.set(g, [...(by.get(g) ?? []), e]); }
    return sectionOrder(s.L, s.group, [...by.keys()]).map(g => [g, by.get(g)!] as [string, Entry[]]);
  }, [main, s.group, s.L]);

  useEffect(() => { list.current?.scrollTo({ top: 0 }); }, [s.sel]);
  useEffect(() => {  // Esc goes up the tree, unless the pop-up or a text field has it
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement, st = useStore.getState();
      if (e.key !== "Escape" || st.dialog || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (st.topicSel.length) showTopics(st.topicSel.slice(0, -1));
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  const definition = nodeAt(s.D.topic_tree, s.sel)?.definition;
  const crumbs = [[], ...s.sel.map((_, i) => s.sel.slice(0, i + 1))];
  const inNode = s.sel[0] === UNASSIGNED ? undefined : s.sel.join(SEP) || undefined;
  const hiddenNames = s.D.types.filter(t => s.hidden.includes(t.key)).map(t => t.name.toLowerCase());
  const chipped = base.length - main.length;
  const row = (hideMain: boolean) => ([id, p]: Entry) =>
    <PaperRow key={id} id={id} p={p} inNode={inNode} hide={inNode} hideMain={hideMain} on={id === s.selected} hit={hitOf?.get(id)?.h} />;

  return (
    <main className={`topics-page${side ? " side-open" : ""}`}>
      {side && <Sidebar counts={counts} listed={main.length + also.length} onClose={() => setSide(false)} />}
      {side && <div className="scrim" onClick={() => setSide(false)} aria-hidden="true" />}
      <div className="paper-list" ref={list}>
        <header className="list-head">
          {s.set && (
            <div className="list-set">
              <span>Only the papers of <b>{s.set.label}</b> <span className="faint">· {s.set.ids.length}</span></span>
              <Help>
                The list and the topic tree's counts show only this group of the map, so you see how it spreads over the
                topics. Pick a topic to narrow it further. × shows the whole library again.
              </Help>
              <span className="grow" />
              <button className="link" onClick={showMapPage}>Back to the map</button>
              <button className="icon small" aria-label="Show all papers" title="Show all papers" onClick={clearPaperSet}>×</button>
            </div>
          )}
          <div className="list-crumbs">
            {!side && <button className="tree-btn" onClick={() => setSide(true)} aria-label="Show the topic tree">
              <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 4h11M2.5 8h11M2.5 12h11" /></svg>Topics
            </button>}
            <nav aria-label="Open topic">
              {crumbs.map((c, i) => (
                <span key={i}>
                  {i > 0 && <span className="sep">›</span>}
                  {i === crumbs.length - 1 ? <b>{i ? c[i - 1] : "All papers"}</b>
                    : <button className="link" onClick={() => showTopics(c)}>{i ? c[i - 1] : "All papers"}</button>}
                </span>
              ))}
            </nav>
          </div>
          {definition && <p className="list-def">{definition}</p>}
          <FilterBar base={[...base, ...baseAlso]} />
          <div className="list-tools">
            <span className="list-count">
              {main.length} {main.length === 1 ? "paper" : "papers"}
              {also.length > 0 && <>, {also.length} more tagged here</>}
              {(chipped > 0 || typed > 0) && <span className="faint"> ({chipped + typed} filtered out)</span>}
              {searching && <span className="faint"> · {s.note || (s.hits ? `${s.query.kind === "words" ? "matching" : "closest to"} “${s.query.q.trim()}”` : "")}</span>}
              {searching && <button className="link" onClick={() => setTopicQuery({ q: "" })}>Clear search</button>}
              {hiddenNames.length > 0 && <span className="faint"> · {hiddenNames.join(", ")} hidden</span>}
            </span>
            {s.project?.ids && (
              <label className="te-toggle"><input type="checkbox" checked={onlyProject} onChange={e => setOnlyProject(e.target.checked)} /> Only {s.project.name}</label>
            )}
            {searching && s.query.kind === "meaning" && (
              <select value={s.topicK} onChange={e => setTopicQuery({ topicK: +e.target.value })} aria-label="Papers to keep">
                {[20, 50, 100, 200].map(k => <option key={k} value={k}>Best {k}</option>)}
              </select>
            )}
            <select value={s.group} onChange={e => setTopicGroup(e.target.value as Group)} aria-label="Group by">
              {(Object.keys(GROUPS) as Group[]).filter(g => g !== "subtopic" || s.sel.length < 3).map(g => (
                <option key={g} value={g}>{g ? `Group by ${GROUPS[g].toLowerCase()}` : GROUPS[g]}</option>
              ))}
            </select>
            <select value={sort} onChange={e => setSort(e.target.value as Sort)} aria-label="Sort">
              {(Object.keys(SORTS) as Sort[]).filter(k => k !== "relevance" || searching).map(k => <option key={k} value={k}>{SORTS[k]}</option>)}
            </select>
          </div>
        </header>
        <Overview base={[...base, ...baseAlso]} />
        {main.length === 0 && also.length === 0 && (
          <p className="list-empty">{chipped + typed ? "No paper here matches the filters." : `No papers in ${selectionName(s.sel)}.`}</p>
        )}
        {sections.map(([name, entries]) => (
          <section key={name || "all"}>
            {name && <h3 className="list-sub">{name} <span className="faint">· {entries.length}</span></h3>}
            <ul className="papers">{entries.map(row(s.group === "subtopic"))}</ul>
          </section>
        ))}
        {also.length > 0 && (
          <>
            <h3 className="list-sub">
              Tagged here <span className="faint">· primary subtopic elsewhere</span>
            </h3>
            <ul className="papers">{also.map(row(false))}</ul>
          </>
        )}
      </div>
    </main>
  );
}
