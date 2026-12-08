// The topic tree as a sidebar (topics and their subtopics, folding) and a plain list of the open node's papers.
import { useEffect, useMemo, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import type { Paper } from "../api";
import { intentOf } from "../lib/labels";
import { paperPath } from "../lib/slug";
import { countPapers, membership, selectionName, UNASSIGNED } from "../lib/topics";
import { isShown, showTopics, useStore } from "../store";
import { TypesBox } from "./ClusterPanel";
import { Help } from "./Help";

type Sort = "new" | "old" | "title";
const SORTS: Record<Sort, string> = { new: "Newest first", old: "Oldest first", title: "Title" };
const narrow = () => window.innerWidth < 760;

const byYear = (dir: number) => (a: Paper, b: Paper) => (a.year == null ? (b.year == null ? 0 : 1) : b.year == null ? -1 : dir * (a.year - b.year)) || a.title.localeCompare(b.title);
const COMPARE: Record<Sort, (a: Paper, b: Paper) => number> = { new: byYear(-1), old: byYear(1), title: (a, b) => a.title.localeCompare(b.title) };

/** On a phone the tree is a drawer over the list; it stays open while you pick, and `listed` names what closing shows. */
function Sidebar({ counts, listed, onClose }: { counts: Map<string, number>; listed: number; onClose: () => void }) {
  const s = useStore(useShallow(s => ({ tree: s.D!.topic_tree ?? [], sel: s.topicSel })));
  const [open, setOpen] = useState<Set<string>>(() => new Set(s.sel.slice(0, 1)));
  useEffect(() => { if (s.sel[0]) setOpen(o => o.has(s.sel[0]) ? o : new Set(o).add(s.sel[0])); }, [s.sel]);

  const toggle = (t: string) => setOpen(o => { const n = new Set(o); if (n.has(t)) n.delete(t); else n.add(t); return n; });
  const pick = (sel: string[]) => showTopics(sel);  // picking a topic also unfolds it (the effect above)
  const on = (sel: string[]) => sel.length === s.sel.length && sel.every((x, i) => x === s.sel[i]);
  const all = s.tree.length > 0 && open.size >= s.tree.length;
  const Node = ({ sel, label, n, sub }: { sel: string[]; label: string; n: number; sub?: boolean }) => (
    <button className={`node${sub ? " sub" : ""}${on(sel) ? " on" : ""}${n ? "" : " empty"}`} aria-current={on(sel) ? "true" : undefined}
      onClick={() => pick(sel)}>
      <span className="node-name">{label}</span><span className="n">{n}</span>
    </button>
  );

  return (
    <nav className="topic-side" aria-label="Topic tree">
      <div className="panel-head">
        <h2>Topics</h2>
        <Help>
          Your topic tree: what the papers study, two levels deep, assigned by step 3c. Click a topic or subtopic to
          list its papers; the arrow folds it. Papers whose assignment is stale (the tree changed since step 3c ran)
          are under “{UNASSIGNED}”. Edit opens the tree editor; step 3c then reassigns the papers.
        </Help>
        <span className="grow" />
        <a className="link" href="/tree" title="Edit the topic tree: names, definitions, moving subtopics">Edit</a>
        <button className="link" onClick={() => setOpen(all ? new Set() : new Set(s.tree.map(t => t.name)))}>{all ? "Fold all" : "Unfold all"}</button>
        <button className="icon" aria-label="Hide the topic tree" title="Hide" onClick={onClose}>×</button>
      </div>
      <ul className="tree" role="list">
        <li><Node sel={[]} label="All papers" n={counts.get("") ?? 0} /></li>
        {s.tree.map(t => {
          const isOpen = open.has(t.name);
          return (
            <li key={t.name}>
              <div className="node-row">
                <button className={`twisty${isOpen ? " open" : ""}`} aria-expanded={isOpen}
                  aria-label={`${isOpen ? "Fold" : "Unfold"} ${t.name}`} onClick={() => toggle(t.name)}>
                  <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 4l4 4-4 4" /></svg>
                </button>
                <Node sel={[t.name]} label={t.name} n={counts.get(t.name) ?? 0} />
              </div>
              {isOpen && (
                <ul role="list">
                  {t.subtopics.map(st => (
                    <li key={st.name}><Node sub sel={[t.name, st.name]} label={st.name} n={counts.get(`${t.name} › ${st.name}`) ?? 0} /></li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
        {(counts.get(UNASSIGNED) ?? 0) > 0 && <li><Node sel={[UNASSIGNED]} label={UNASSIGNED} n={counts.get(UNASSIGNED)!} /></li>}
      </ul>
      <TypesBox />
      <div className="drawer-foot">
        <button className="primary" onClick={onClose}>Show {listed} {listed === 1 ? "paper" : "papers"}</button>
      </div>
    </nav>
  );
}

/** `inTopic`: the list is one topic's, so the paper's subtopic is named without it. */
function PaperRow({ id, p, showTopic, inTopic, on }: { id: string; p: Paper; showTopic: boolean; inTopic?: string; on: boolean }) {
  const L = useStore(s => s.L);
  const intent = intentOf(L, p), c = p.contribution;
  const meta = [p.byline, p.venue].filter(Boolean).join(" · ");
  return (
    <li className={on ? "on" : ""}>
      <a href={paperPath(id)}
        onClick={e => {
          if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;  // a new tab opens the paper's own URL
          e.preventDefault();
          useStore.setState({ selected: id, partner: null, dialog: true });
        }}>
        <span className="pl-title">{p.title}</span>
        <span className="pl-meta">{meta}</span>
        {p.facets.goal && <span className="pl-goal">{p.facets.goal}</span>}
        <span className="pl-tags">
          {intent && <span className="tag" style={{ ["--c" as string]: intent.color }}><i />{intent.name}{c?.new_method && c.method_is_main ? `: ${c.new_method}` : ""}</span>}
          {showTopic && p.topic && <span className="tag plain">{p.topic.topic === inTopic ? p.topic.subtopic.slice(inTopic.length + 3) : p.topic.subtopic}</span>}
        </span>
      </a>
    </li>
  );
}

export function TopicsView() {
  const s = useStore(useShallow(s => ({ D: s.D!, sel: s.topicSel, hidden: s.hiddenTypes, selected: s.selected })));
  const [side, setSide] = useState(() => !narrow());
  const [sort, setSort] = useState<Sort>("new");
  const [filter, setFilter] = useState("");
  const list = useRef<HTMLDivElement>(null);

  // isShown reads the hidden types from the store, so they are a dependency
  const counts = useMemo(() => countPapers(s.D, id => isShown(id)), [s.D, s.hidden]);
  const { main, also, filtered } = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const main: [string, Paper][] = [], also: [string, Paper][] = [];
    let filtered = 0;
    for (const [id, p] of Object.entries(s.D.papers)) {
      if (!isShown(id)) continue;
      const m = membership(p, s.sel);
      if (!m) continue;
      if (q && ![p.title, ...p.authors, p.venue ?? "", p.contribution?.new_method ?? ""].join(" ").toLowerCase().includes(q)) { filtered++; continue; }
      (m === "main" ? main : also).push([id, p]);
    }
    const cmp = COMPARE[sort];
    main.sort((a, b) => cmp(a[1], b[1]));
    also.sort((a, b) => cmp(a[1], b[1]));
    return { main, also, filtered };
  }, [s.D, s.sel, s.hidden, sort, filter]);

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

  const tree = s.D.topic_tree ?? [];
  const topic = tree.find(t => t.name === s.sel[0]);
  const definition = s.sel.length === 2 ? topic?.subtopics.find(x => x.name === s.sel[1])?.definition : topic?.definition;
  const crumbs = [[], ...s.sel.map((_, i) => s.sel.slice(0, i + 1))];
  const showTopic = s.sel.length < 2;  // in a subtopic every paper has the same one
  const hiddenNames = s.D.types.filter(t => s.hidden.includes(t.key)).map(t => t.name.toLowerCase());

  return (
    <main className={`topics-page${side ? " side-open" : ""}`}>
      {side && <Sidebar counts={counts} listed={main.length + also.length} onClose={() => setSide(false)} />}
      {side && <div className="scrim" onClick={() => setSide(false)} aria-hidden="true" />}
      <div className="paper-list" ref={list}>
        <header className="list-head">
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
          <div className="list-tools">
            <span className="list-count">
              {main.length} {main.length === 1 ? "paper" : "papers"}
              {also.length > 0 && <>, {also.length} more as a secondary subject</>}
              {filtered > 0 && <span className="faint"> ({filtered} filtered out)</span>}
              {hiddenNames.length > 0 && <span className="faint"> · {hiddenNames.join(", ")} hidden</span>}
            </span>
            <span className="grow" />
            <input type="search" value={filter} placeholder="Filter by title, author, venue…" aria-label="Filter the list"
              onChange={e => setFilter(e.target.value)}
              onKeyDown={e => { if (e.key === "Escape") { e.stopPropagation(); setFilter(""); } }} />
            <select value={sort} onChange={e => setSort(e.target.value as Sort)} aria-label="Sort">
              {(Object.keys(SORTS) as Sort[]).map(k => <option key={k} value={k}>{SORTS[k]}</option>)}
            </select>
          </div>
        </header>
        {main.length === 0 && also.length === 0 && (
          <p className="list-empty">{filtered ? "No paper here matches the filter." : `No papers in ${selectionName(s.sel)}.`}</p>
        )}
        <ul className="papers">
          {main.map(([id, p]) => <PaperRow key={id} id={id} p={p} showTopic={showTopic} inTopic={s.sel.length === 1 ? s.sel[0] : undefined} on={id === s.selected} />)}
        </ul>
        {also.length > 0 && (
          <>
            <h3 className="list-sub">
              Also about this <span className="faint">· {s.sel.length === 2 ? "a secondary subtopic" : "secondary subtopics here, main subject elsewhere"}</span>
            </h3>
            <ul className="papers">
              {also.map(([id, p]) => <PaperRow key={id} id={id} p={p} showTopic on={id === s.selected} />)}
            </ul>
          </>
        )}
      </div>
    </main>
  );
}
