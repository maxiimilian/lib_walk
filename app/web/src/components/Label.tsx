// A paper's label (intent, model component, subtopic, ...), the same everywhere: shaded by its kind, not by its value,
// so a list reads by kind at a glance. The shades (--k-* in styles.css) keep clear of the contribution roles' colors
// (new here, modified here, evaluated), the selection's orange and the accent. Per-value colors are only for the map.
import type { ReactNode } from "react";

export type LabelKind = "intent" | "comp" | "method" | "topic" | "group" | "term" | "dataset" | "project" | "bookmark" | "new";

type Props = {
  kind: LabelKind;
  children: ReactNode;
  title?: string;
  large?: boolean;   // the paper's details: a little larger
  strong?: boolean;  // the paper's main label, in bold
  // as a filter: a button with the number of papers it would leave
  onClick?: () => void; on?: boolean; count?: number;
};

export function Label({ kind, children, title, large, strong, onClick, on, count }: Props) {
  const cls = `label k-${kind}${large ? " large" : ""}${strong ? " strong" : ""}`;
  if (!onClick) return <span className={cls} title={title}>{(kind === "project" || kind === "bookmark") && <i />}{children}</span>;
  return (
    <button className={`${cls}${on ? " on" : ""}${count === 0 ? " empty" : ""}`} aria-pressed={on} title={title} onClick={onClick}>
      <span className="label-name">{children}</span>{count !== undefined && <span className="n">{count}</span>}
    </button>
  );
}
