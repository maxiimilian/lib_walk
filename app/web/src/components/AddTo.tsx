// "Add to": puts papers into the highlighted project or bookmark list (or either, when both are highlighted), one joined
// button per list. Greyed out while neither is. The same control for the selection and for one paper.
import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import type { ListKind } from "../api";
import { LIST_KINDS, useStore } from "../store";
import { T, fmt } from "../text";
import { addPapers } from "../zotero";

export function AddTo({ papers }: { papers: string[] }) {
  const s = useStore(useShallow(s => ({ D: s.D!, project: s.project, bookmark: s.bookmark })));
  const [busy, setBusy] = useState<ListKind | null>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const what = papers.join();
  useEffect(() => setNote(null), [what, s.project?.key, s.bookmark?.key]);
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
              onClick={() => {
                setBusy(k);
                setNote(null);
                addPapers(k, missing).then(
                  r => setNote({ text: fmt(r.failed ? T.add.some_failed : T.add.done, { ...r, name: x.name }), bad: !!r.failed }),
                  e => setNote({ text: (e as Error).message, bad: true }),
                ).finally(() => setBusy(null));
              }}>
              {busy === k ? <span className="spinner" aria-hidden="true" /> : missing.length ? <i className={`list-mark ${k}`} aria-hidden="true" /> : <span aria-hidden="true">✓</span>}
              <span className="project-name">{x.name}</span>
            </button>
          );
        })}
      </span>
      {note && <span role="status" className={note.bad ? "error-text" : "faint"}>{note.text}</span>}
    </span>
  );
}
