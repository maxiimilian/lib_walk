// The topic tree as the Topics page's sidebar: domains, topics, and subtopics, folding, each with its papers' count.
import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { SEP } from "../lib/labels";
import { UNASSIGNED } from "../lib/topics";
import { showTopics, useStore } from "../store";
import { T, fmt, plural, rich } from "../text";
import { Help } from "./Help";

/** On a phone the tree is a drawer over the list; it stays open while you pick, and `listed` names what closing shows. */
export function TopicTree({ counts, listed, onClose }: { counts: Map<string, number>; listed: number; onClose: () => void }) {
  const s = useStore(useShallow(s => ({ tree: s.D!.topic_tree ?? [], sel: s.topicSel })));
  // unfolded nodes by path; picking a node unfolds it and the nodes above it
  const [open, setOpen] = useState<Set<string>>(() => new Set(s.sel.map((_, i) => s.sel.slice(0, i + 1).join(SEP))));
  useEffect(() => {
    const paths = s.sel.slice(0, 2).map((_, i) => s.sel.slice(0, i + 1).join(SEP));
    if (s.sel[0] !== UNASSIGNED) setOpen(o => paths.every(x => o.has(x)) ? o : new Set([...o, ...paths]));
  }, [s.sel]);

  const toggle = (t: string) => setOpen(o => { const n = new Set(o); if (n.has(t)) n.delete(t); else n.add(t); return n; });
  const on = (sel: string[]) => sel.length === s.sel.length && sel.every((x, i) => x === s.sel[i]);
  const everything = s.tree.flatMap(d => [d.name, ...d.topics.map(t => d.name + SEP + t.name)]);
  const all = everything.length > 0 && everything.every(x => open.has(x));
  // Functions, not components: those would be new ones on every render, and a picked node would lose the focus.
  const node = (sel: string[], label = sel.at(-1)!) => {
    const n = counts.get(sel.join(SEP)) ?? 0;
    return (  // picking a topic also unfolds it (the effect above)
      <button className={`node${sel.length === 3 ? " sub" : ""}${on(sel) ? " on" : ""}${n ? "" : " empty"}`} aria-current={on(sel) ? "true" : undefined}
        onClick={() => showTopics(sel)}>
        <span className="node-name">{label}</span><span className="n">{n}</span>
      </button>
    );
  };
  const twisty = (path: string, name: string) => (
    <button className={`twisty${open.has(path) ? " open" : ""}`} aria-expanded={open.has(path)}
      aria-label={fmt(open.has(path) ? T.topics.fold : T.topics.unfold, { name })} onClick={() => toggle(path)}>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 4l4 4-4 4" /></svg>
    </button>
  );

  return (
    <nav className="topic-side" aria-label={T.topics.tree_label}>
      <div className="panel-head">
        <h2>{T.topics.title}</h2>
        <Help>{rich(T.topics.help, { unassigned: UNASSIGNED })}</Help>
        <span className="grow" />
        <button className="link" onClick={() => setOpen(all ? new Set() : new Set(everything))}>{all ? T.topics.fold_all : T.topics.unfold_all}</button>
        <button className="icon" aria-label={T.topics.hide} title={T.topics.hide} onClick={onClose}>×</button>
      </div>
      <ul className="tree" role="list">
        <li>{node([], T.topics.all_papers)}</li>
        {s.tree.map(d => (
          <li key={d.name}>
            <div className="node-row">
              {twisty(d.name, d.name)}
              {node([d.name])}
            </div>
            {open.has(d.name) && (
              <ul role="list">
                {d.topics.map(t => {
                  const path = d.name + SEP + t.name;
                  return (
                    <li key={t.name}>
                      <div className="node-row">
                        {twisty(path, t.name)}
                        {node([d.name, t.name])}
                      </div>
                      {open.has(path) && (
                        <ul role="list">
                          {t.subtopics.map(st => (
                            <li key={st.name}>{node([d.name, t.name, st.name])}</li>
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
        {(counts.get(UNASSIGNED) ?? 0) > 0 && <li>{node([UNASSIGNED])}</li>}
      </ul>
      <div className="drawer-foot">
        <button className="primary" onClick={onClose}>{fmt(T.topics.show_n, { n: listed, papers: plural(listed, T.word.paper) })}</button>
      </div>
    </nav>
  );
}
