// Your lists in Zotero: one paper project (collections under zotero.projects_root) and one bookmark list (under
// zotero.bookmarks_root) at a time. Their papers are marked on the map and in the topic list, and "Add to" (AddTo.tsx)
// puts papers into them. Remembered in this browser. New bookmark lists can be made here; the rest happens in Zotero.
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import type { ListKind } from "../api";
import { LIST_KINDS, loadLists, newBookmarkList, selectList, useStore } from "../store";
import { T, fmt, rich } from "../text";

function NewList({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState<string | null>(null);  // null: not asked for yet
  const [state, setState] = useState<{ busy: boolean; error: string }>({ busy: false, error: "" });
  if (name === null) return <button className="link" onClick={() => setName("")}>{T.lists.add}</button>;
  return (
    <form className="new-list" onSubmit={e => {
      e.preventDefault();
      if (!name.trim() || state.busy) return;
      setState({ busy: true, error: "" });
      newBookmarkList(name).then(onDone, err => setState({ busy: false, error: (err as Error).message }));
    }}>
      <input autoFocus type="text" value={name} maxLength={200} placeholder={T.lists.name} aria-label={T.lists.name} onChange={e => setName(e.target.value)} />
      <button className="primary" disabled={!name.trim() || state.busy}>{T.lists.create}</button>
      {state.error && <span className="error-text">{state.error}</span>}
    </form>
  );
}

function Section({ kind, onDone }: { kind: ListKind; onDone: () => void }) {
  const s = useStore(useShallow(s => ({ lists: s.lists[kind], active: s[kind] })));
  return (
    <section>
      <h3>{T.lists.kinds[kind]}</h3>
      {s.lists.available ? (
        <ul className="project-list" role="radiogroup" aria-label={T.lists.kinds[kind]}>
          {[null, ...s.lists.list].map(x => {
            // A click on the highlighted one ends its highlighting, like None.
            const on = (s.active?.key ?? null) === (x?.key ?? null);
            return (
              <li key={x?.key ?? ""}>
                <button role="radio" aria-checked={on} className={on ? "on" : ""} onClick={() => { selectList(kind, on || !x ? null : x.key); onDone(); }}>
                  {x && <i className={`list-mark ${kind}`} aria-hidden="true" />}<span className="project-name">{x?.name ?? T.lists.none}</span>
                  {x && on && s.active?.ids && <span className="n">{s.active.ids.size}</span>}
                </button>
              </li>
            );
          })}
        </ul>
      ) : <p>{s.lists.reason}</p>}
      {kind === "bookmark" && s.lists.available && <NewList onDone={onDone} />}
    </section>
  );
}

export function CollectionsMenu() {
  const s = useStore(useShallow(s => ({ lists: s.lists, project: s.project, bookmark: s.bookmark })));
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", close); };
  }, [open]);
  if (LIST_KINDS.every(k => !s.lists[k].available && !s.lists[k].reason)) return null;  // not asked yet
  const active = LIST_KINDS.filter(k => s[k]);
  return (
    <div className="types-menu project-menu" ref={box}>
      <button className={active.length ? "on" : ""} aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}
        title={active.length ? active.map(k => fmt(T.lists.active[k], { name: s[k]!.name, n: s[k]!.ids?.size ?? "…" })).join("\n") : T.lists.title}>
        {active.length ? active.map(k => <span key={k} className="project-item"><i className={`list-mark ${k}`} aria-hidden="true" /><span className="project-name">{s[k]!.name}</span></span>)
          : T.lists.button}
        <span className="caret" aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="types-pop" role="group" aria-label={T.lists.button}>
          <p>{rich(T.lists.help)}</p>
          {LIST_KINDS.map(k => <Section key={k} kind={k} onDone={() => setOpen(false)} />)}
          <button className="link" onClick={() => loadLists()}>{T.lists.reload}</button>
        </div>
      )}
    </div>
  );
}
