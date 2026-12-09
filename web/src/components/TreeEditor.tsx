// Editing the topic tree (topic_tree.yaml): names and definitions, order, moving subtopics, starting a subtopic from a
// group of another's papers. Each subtopic lists the papers step 3c put there, so the tree can be fixed against them.
// Saving writes the file only if it did not change since this page loaded it; the server then keeps papers under
// renamed or moved subtopics until step 3c reassigns them. Unsaved edits are kept in the browser.
import { useEffect, useMemo, useRef, useState } from "react";
import { reloadData, showTopics, useStore } from "../store";
import { Help } from "./Help";

type TreePaper = { id: string; title: string; byline: string; subject: string; label: string; secondary: string[];
  fit: "good" | "partial" | "poor"; current: boolean };
type Group = { terms: string[]; members: string[] };
type TreeData = { tree: { name: string; definition: string; subtopics: { name: string; definition: string }[] }[];
  file: string; sep: string; papers: TreePaper[]; groups: Record<string, Group[]> };
type ESub = { id: number; key: string | null; name: string; definition: string; open: boolean; seed?: string[] };
type ETopic = { id: number; name: string; definition: string; subs: ESub[] };
type Draft = { file: string; at: number; topics: ETopic[] };

const DRAFT_KEY = "topic-tree-draft";
let uid = 0;

function readDraft(): Draft | null {
  try { return JSON.parse(localStorage.getItem(DRAFT_KEY) ?? "null"); } catch { return null; }
}
function writeDraft(d: Draft | null) {
  try { if (d) localStorage.setItem(DRAFT_KEY, JSON.stringify(d)); else localStorage.removeItem(DRAFT_KEY); } catch { /* no storage */ }
}

/** Deleting needs a second tap within 3 s: on a phone there is no undo. */
function DeleteButton({ onDelete, label }: { onDelete: () => void; label: string }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => { if (!armed) return; const t = setTimeout(() => setArmed(false), 3000); return () => clearTimeout(t); }, [armed]);
  return (
    <button className={`danger${armed ? " armed" : ""}`} aria-label={armed ? `Confirm: delete ${label}` : `Delete ${label}`}
      onClick={() => (armed ? onDelete() : setArmed(true))}>{armed ? "Tap again to delete" : "Delete"}</button>
  );
}

function PaperLine({ p }: { p: TreePaper }) {
  const also = p.secondary.length ? ` · also ${p.secondary.join("; ")}` : "";
  return (
    <li className="te-paper">
      <span className={`fit ${p.fit}`}>{p.fit}</span>
      <div>
        <button className="link te-title" onClick={() => useStore.setState({ selected: p.id, partner: null, dialog: true })}>{p.title}</button>
        <div className="faint">{p.subject} — {p.byline}{also}</div>
      </div>
    </li>
  );
}

export function TreeEditor() {
  const [data, setData] = useState<TreeData | null>(null);
  const [topics, setTopics] = useState<ETopic[]>([]);
  const [dirty, setDirty] = useState(false);
  const [onlyPoor, setOnlyPoor] = useState(false);
  const [status, setStatus] = useState({ text: "Loading the tree…", err: false });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [focusId, setFocusId] = useState<number | null>(null);
  const saving = useRef(false);

  async function load(open = new Set<string>()) {
    const r = await fetch("/api/tree");
    if (!r.ok) throw new Error(`${r.status}`);
    const d: TreeData = await r.json();
    setData(d);
    setTopics(d.tree.map(t => ({ id: ++uid, name: t.name, definition: t.definition,
      subs: t.subtopics.map(s => { const key = t.name + d.sep + s.name; return { id: ++uid, key, name: s.name, definition: s.definition, open: open.has(key) }; }) })));
    setDirty(false);
    const saved = readDraft();
    setDraft(saved && saved.file === d.file ? saved : null);
    return d;
  }
  useEffect(() => {
    load().then(d => setStatus({ text: `${d.papers.length} papers, ${d.tree.length} topics`, err: false }))
      .catch(e => setStatus({ text: `Could not load the tree: ${e.message}`, err: true }));
  }, []);
  useEffect(() => {  // leaving with unsaved edits asks first (they are also kept in the browser)
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => {
    if (focusId === null) return;
    const el = document.getElementById(`te-n${focusId}`) as HTMLInputElement | null;
    el?.closest("section, .te-sub")?.scrollIntoView({ block: "start" });
    el?.focus({ preventScroll: true });
    setFocusId(null);
  }, [focusId, topics]);

  const paperById = useMemo(() => new Map((data?.papers ?? []).map(p => [p.id, p])), [data]);
  const byLabel = useMemo(() => {
    const m = new Map<string, TreePaper[]>();
    for (const p of data?.papers ?? []) m.set(p.label, [...(m.get(p.label) ?? []), p]);
    return m;
  }, [data]);
  const secondaryN = useMemo(() => {
    const m = new Map<string, number>();
    for (const p of data?.papers ?? []) for (const l of p.secondary) m.set(l, (m.get(l) ?? 0) + 1);
    return m;
  }, [data]);
  const shown = (ids: string[]) => ids.map(i => paperById.get(i)).filter((p): p is TreePaper => !!p && (!onlyPoor || p.fit !== "good"));
  const papersOf = (s: ESub) => (s.key ? shown((byLabel.get(s.key) ?? []).map(p => p.id)) : []);

  /** Every edit goes through here: it changes a copy, marks the page dirty and keeps a draft in the browser. */
  function edit(fn: (t: ETopic[]) => void, focus?: number) {
    const next = structuredClone(topics);
    fn(next);
    setTopics(next);
    setDirty(true);
    setStatus({ text: "Unsaved changes", err: false });
    if (data) writeDraft({ file: data.file, at: Date.now(), topics: next });
    if (focus !== undefined) setFocusId(focus);
  }
  const find = (t: ETopic[], id: number) => t.find(x => x.id === id)!;
  const swap = <T,>(list: T[], i: number, d: number) => { const j = i + d; if (j >= 0 && j < list.length) [list[i], list[j]] = [list[j], list[i]]; };
  const newTopic = (t: ETopic[]) => { const n: ETopic = { id: ++uid, name: "", definition: "", subs: [] }; t.push(n); return n; };
  const target = (t: ETopic[], value: string) => (value === "new" ? newTopic(t) : find(t, +value));

  async function save() {
    if (!data || saving.current) return;
    saving.current = true;
    setStatus({ text: "Saving…", err: false });
    try {
      const tree = topics.map(t => ({ name: t.name, definition: t.definition,
        subtopics: t.subs.map(s => ({ name: s.name, definition: s.definition, key: s.key })) }));
      const r = await fetch("/api/tree/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ file: data.file, tree }) });
      const res = await r.json();
      if (!r.ok) { setStatus({ text: res.error, err: true }); return; }
      if (res.changed) {
        // The server lists papers under the new names now: start the next edit from them, and refresh the app's labels.
        await load(new Set(topics.flatMap(t => t.subs.filter(s => s.open).map(s => t.name + data.sep + s.name))));
        await reloadData();
      }
      writeDraft(null);
      setDraft(null);
      setDirty(false);
      setStatus({ text: res.message, err: false });
    } catch (e) {
      setStatus({ text: `Could not reach the server: ${(e as Error).message}`, err: true });
    } finally {
      saving.current = false;
    }
  }

  if (!data) return <main className="tree-editor"><p className={status.err ? "te-err" : "faint"}>{status.text}</p></main>;
  const stale = data.papers.filter(p => !p.current).length;
  const keys = new Set(topics.flatMap(t => t.subs.map(s => s.key)));
  const lost = [...byLabel].filter(([label]) => !keys.has(label));
  const topicOptions = (exclude?: number) => <>
    {topics.filter(x => x.id !== exclude).map(x => <option key={x.id} value={x.id}>{x.name || "(unnamed topic)"}</option>)}
    <option value="new">a new topic</option>
  </>;

  return (
    <main className="tree-editor">
      <header className="te-bar">
        <div className="te-bar-inner">
          <button className="link" onClick={() => showTopics()}>‹ Topics</button>
          <h1>Edit the topic tree</h1>
          <Help>
            The tree step 3c assigns papers to: what each paper studies. Rename, define, reorder, move or delete topics and
            subtopics, or start a subtopic from a group of another one's papers. Every subtopic lists its papers (large ones
            grouped by their goal clusters), with how well step 3c found they fit. Saving writes topic_tree.yaml; papers stay
            under renamed or moved subtopics until step 3c reassigns them, which any change of names or definitions makes it
            do for the whole library.
          </Help>
          <span className="grow" />
          <label className="te-toggle"><input type="checkbox" checked={onlyPoor} onChange={e => setOnlyPoor(e.target.checked)} /> Only partial or poor fits</label>
          <button className="primary" disabled={!dirty} onClick={save}>Save</button>
          <p className={`te-status${status.err ? " te-err" : ""}`} role="status">{status.text}</p>
        </div>
      </header>
      <div className="te-body">
        {stale > 0 && (
          <div className="te-banner">{stale} of {data.papers.length} papers were placed by step 3c with an earlier version of the tree.
            They show where that run put them; rerun step 3c to reassign them.</div>
        )}
        {draft && !dirty && (
          <div className="te-banner">
            Unsaved edits from {new Date(draft.at).toLocaleString()} are stored in this browser.
            <div className="te-row">
              <button className="primary" onClick={() => { uid = Math.max(uid, ...draft.topics.flatMap(t => [t.id, ...t.subs.map(s => s.id)])); setTopics(draft.topics); setDirty(true); setDraft(null); setStatus({ text: "Unsaved changes", err: false }); }}>Restore</button>
              <button onClick={() => { writeDraft(null); setDraft(null); }}>Discard</button>
            </div>
          </div>
        )}
        <nav className="te-index" aria-label="Topics">
          {topics.map(t => (
            <a key={t.id} href={`#te-t${t.id}`} onClick={e => { e.preventDefault(); document.getElementById(`te-t${t.id}`)?.scrollIntoView({ block: "start" }); }}>
              {t.name || "(unnamed)"}<b>{t.subs.reduce((a, s) => a + papersOf(s).length, 0)}</b>
            </a>
          ))}
        </nav>

        {topics.map((t, i) => (
          <section key={t.id} className="te-topic" id={`te-t${t.id}`}>
            <div className="te-head">
              <input id={`te-n${t.id}`} className="te-name big" value={t.name} placeholder="Topic name" aria-label="Topic name"
                onChange={e => edit(x => { find(x, t.id).name = e.target.value; })} />
              <span className="n">{t.subs.reduce((a, s) => a + papersOf(s).length, 0)} papers</span>
            </div>
            <textarea rows={1} value={t.definition} placeholder="Optional: what the topic covers" aria-label="Topic definition"
              onChange={e => edit(x => { find(x, t.id).definition = e.target.value; })} />
            {t.subs.map((s, j) => {
              const ps = papersOf(s), poor = ps.filter(p => p.fit === "poor").length, count = ps.length + (s.seed?.length ?? 0);
              const groups = s.key ? data.groups[s.key] : undefined, nSec = s.key ? secondaryN.get(s.key) ?? 0 : 0;
              const sub = (x: ETopic[]) => find(x, t.id).subs.find(y => y.id === s.id)!;
              return (
                <div key={s.id} className="te-sub">
                  <input id={`te-n${s.id}`} className="te-name" value={s.name} placeholder="Subtopic name" aria-label="Subtopic name"
                    onChange={e => edit(x => { sub(x).name = e.target.value; })} />
                  <textarea rows={2} value={s.definition} placeholder="What belongs here, and where it ends against its neighbours"
                    aria-label="Subtopic definition" onChange={e => edit(x => { sub(x).definition = e.target.value; })} />
                  <div className="te-meta">
                    {count ? (
                      <button className="link" aria-expanded={s.open} onClick={() => setTopics(topics.map(x => x.id !== t.id ? x : { ...x, subs: x.subs.map(y => y.id === s.id ? { ...y, open: !y.open } : y) }))}>
                        {count} papers{poor ? ` · ${poor} poor` : ""} {s.open ? "▴" : "▾"}
                      </button>
                    ) : <span>{s.key ? "no papers" : "new"}</span>}
                    {nSec > 0 && <span>+{nSec} as secondary</span>}
                  </div>
                  {s.open && (
                    <div className="te-papers">
                      {!s.key && s.seed && <>
                        <p className="faint">Started from these papers; step 3c places them once it reruns.</p>
                        <ul>{shown(s.seed).map(p => <PaperLine key={p.id} p={p} />)}</ul>
                      </>}
                      {s.key && !groups && <ul>{ps.map(p => <PaperLine key={p.id} p={p} />)}</ul>}
                      {groups && <>
                        <p className="faint">Grouped by the goal clustering, with each group's distinctive terms.</p>
                        {groups.map((g, k) => {
                          const gp = shown(g.members);
                          if (!gp.length) return null;
                          return (
                            <div key={k} className="te-group">
                              <div className="te-gh"><b>{gp.length} papers</b> · {g.terms.length ? g.terms.join("; ") : "no goal summary"}</div>
                              <select value="" aria-label="Make a subtopic of these papers" onChange={e => {
                                const v = e.target.value, n: ESub = { id: ++uid, key: null, name: "", definition: "", open: true, seed: g.members };
                                edit(x => { target(x, v).subs.push(n); }, n.id);
                              }}>
                                <option value="" disabled>Make a subtopic in…</option>
                                {topicOptions()}
                              </select>
                              <ul>{gp.map(p => <PaperLine key={p.id} p={p} />)}</ul>
                            </div>
                          );
                        })}
                      </>}
                    </div>
                  )}
                  <div className="te-tools">
                    <button aria-label="Move up" onClick={() => edit(x => swap(find(x, t.id).subs, j, -1))}>↑</button>
                    <button aria-label="Move down" onClick={() => edit(x => swap(find(x, t.id).subs, j, 1))}>↓</button>
                    <select value="" aria-label="Move to another topic" onChange={e => {
                      const v = e.target.value;
                      edit(x => { const from = find(x, t.id), [moved] = from.subs.splice(j, 1); target(x, v).subs.push(moved); }, s.id);
                    }}>
                      <option value="" disabled>Move to…</option>
                      {topicOptions(t.id)}
                    </select>
                    <span className="grow" />
                    <DeleteButton label={s.name || "subtopic"} onDelete={() => edit(x => { find(x, t.id).subs.splice(j, 1); })} />
                  </div>
                </div>
              );
            })}
            <div className="te-tools">
              <button onClick={() => { const n: ESub = { id: ++uid, key: null, name: "", definition: "", open: false }; edit(x => { find(x, t.id).subs.push(n); }, n.id); }}>+ Subtopic</button>
              <span className="grow" />
              <button aria-label="Move topic up" onClick={() => edit(x => swap(x, i, -1))}>↑</button>
              <button aria-label="Move topic down" onClick={() => edit(x => swap(x, i, 1))}>↓</button>
              <DeleteButton label={t.name || "topic"} onDelete={() => edit(x => { x.splice(i, 1); })} />
            </div>
          </section>
        ))}
        <button className="te-add" onClick={() => { let id = 0; edit(x => { id = newTopic(x).id; }); setFocusId(id); }}>+ Add topic</button>

        {lost.length > 0 && (
          <section className="te-lost">
            <h2>Papers from subtopics no longer in the tree</h2>
            <p className="faint">Step 3c placed these in a subtopic that was since renamed or deleted; its next run reassigns them.</p>
            {lost.map(([label, ps]) => {
              const list = shown(ps.map(p => p.id));
              return list.length ? (
                <div key={label} className="te-group">
                  <div className="te-gh"><b>{label}</b> · {list.length}</div>
                  <ul>{list.map(p => <PaperLine key={p.id} p={p} />)}</ul>
                </div>
              ) : null;
            })}
          </section>
        )}
      </div>
    </main>
  );
}
