// A floating panel with a header: title (with a count), help, extra buttons, a fold button that shrinks it to its
// header (– / +, also by tapping the title when folded) and an optional close button. Fold states live in the store,
// per panel id, and are remembered in this browser; on a phone a folded panel leaves the map free.
import type { ReactNode } from "react";
import { toggleFold, useStore, type FoldId } from "../store";
import { T, fmt } from "../text";
import { Help } from "./Help";

export function Panel({ id, title, count, help, before, actions, onClose, closeLabel = T.panel.close, label, className = "", children }: {
  id: FoldId;
  title: ReactNode;
  count?: number;
  help?: ReactNode;
  before?: ReactNode;    // left of the title, e.g. a back link
  actions?: ReactNode;   // right of the title, while unfolded
  onClose?: () => void;
  closeLabel?: string;
  label: string;         // what the panel is, for screen readers and the buttons' labels
  className?: string;
  children: ReactNode;
}) {
  const folded = useStore(s => !!s.folded[id]);
  const heading = <h2>{title}{count !== undefined && <span className="count">{count}</span>}</h2>;
  return (
    <section className={`panel ${className}${folded ? " folded" : ""}`} aria-label={label}>
      <header className="panel-head">
        {before}
        {folded
          ? <button className="link fold-title" aria-expanded={false} onClick={() => toggleFold(id, false)}>{heading}</button>
          : heading}
        {help && !folded && <Help>{help}</Help>}
        <span className="grow" />
        {!folded && actions}
        <button className="icon" aria-expanded={!folded} aria-label={fmt(folded ? T.panel.unfold : T.panel.fold, { name: label.toLowerCase() })}
          title={folded ? T.panel.unfold_title : T.panel.fold_title} onClick={() => toggleFold(id)}>{folded ? "+" : "–"}</button>
        {onClose && <button className="icon" aria-label={closeLabel} title={closeLabel} onClick={onClose}>×</button>}
      </header>
      {!folded && children}
    </section>
  );
}
