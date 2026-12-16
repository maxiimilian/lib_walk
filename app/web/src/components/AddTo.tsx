// "Add to": puts papers into the highlighted project or bookmark list (or either, when both are highlighted), one joined
// button per list, and Undo after it. Greyed out while neither is. The same control for the selection and for one paper.
import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import type { ListKind } from "../api";
import { LIST_KINDS, useStore } from "../store";
import { T, fmt } from "../text";
import { addPapers, undoAdd } from "../zotero";

export function AddTo({ papers }: { papers: string[] }) {
  const s = useStore(useShallow(s => ({ D: s.D!, project: s.project, bookmark: s.bookmark, last: s.adds.at(-1) })));
  const [busy, setBusy] = useState<ListKind | "undo" | null>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const what = papers.join();
  useEffect(() => setNote(null), [what, s.project?.key, s.bookmark?.key]);
  const last = s.last?.papers.every(id => papers.includes(id)) ? s.last : null;  // the latest add, if it was of these papers
  // What went wrong, else the add that Undo would take back, else how the undo went
  const shown = note?.bad || !last ? note : { text: fmt(T.add.done, { name: last.name, added: last.items.length }), bad: false };
  const run = (what: ListKind | "undo", job: Promise<typeof note>) => {
    setBusy(what);
    setNote(null);
    job.then(setNote, e => setNote({ text: (e as Error).message, bad: true })).finally(() => setBusy(null));
  };
  const kinds = LIST_KINDS.filter(k => s[k]);
  // aria-disabled rather than disabled, so that the hint also shows on hover and focus
  if (!kinds.length) return <button className="add-none" aria-disabled="true" title={T.add.none}>{T.add.button}</button>;
  return (
    <span className="add-to">
      <span className="add-join" role="group" aria-label={T.add.label}>
        <span className="add-label">{T.add.label}</span>
        {kinds.map(k => {
          const x = s[k]!;
          const missing = papers.filter(id => s.D.papers[id].item_type && !x.ids?.has(id));
          return (
            <button key={k} disabled={!missing.length || !!busy} title={fmt(missing.length ? T.add.title : T.add.all_in, { n: missing.length, name: x.name })}
              onClick={() => run(k, addPapers(k, missing).then(r =>
                r.failed ? { text: fmt(T.add.some_failed, { ...r, name: x.name }), bad: true } : null))}>
              {busy === k ? <span className="spinner" aria-hidden="true" /> : missing.length ? <i className={`list-mark ${k}`} aria-hidden="true" /> : <span aria-hidden="true">✓</span>}
              <span className="project-name">{x.name}</span>
            </button>
          );
        })}
      </span>
      {shown && <span role="status" className={shown.bad ? "error-text" : "faint"}>{shown.text}</span>}
      {last && <button className="link" disabled={!!busy} title={fmt(T.add.undo_title, { name: last.name, n: last.items.length })}
        onClick={() => run("undo", undoAdd().then(r => r && { text: fmt(r.failed ? T.add.undo_refused : T.add.undone, r), bad: !!r.failed }))}>{T.add.undo}</button>}
    </span>
  );
}
