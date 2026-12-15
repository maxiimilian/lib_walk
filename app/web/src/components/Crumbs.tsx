// Where the map is: All › opened groups, and what splits the open group (a top-down split's next level, or the cut's distance).
import { useShallow } from "zustand/react/shallow";
import { clusterKey, openedGroups } from "../lib/clusterNames";
import { clusterTerms, levelName } from "../lib/model";
import { goUp, showPaperSet, useModel, useStore } from "../store";
import { T, fmt } from "../text";

// Longer names are cut, those above the open group sooner; the full one on hover.
const OPEN_LENGTH = 60, ABOVE_LENGTH = 34;
const cut = (name: string, n: number) => (name.length > n ? name.slice(0, n - 2) + "…" : name);

export function Crumbs() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, path: s.path, mode: s.mode, levels: s.levels, facet: s.facet, names: s.llmNames })));
  if (!m || !s.D || (s.mode !== "drill" && !s.path.length)) return null;
  // A group split by a clustering tree is its number and, as in the cluster list, its LLM name or else its terms.
  const groups = openedGroups();
  const parts = [{ label: T.crumbs.all, n: m.kept }, ...s.path.map((p, d) => {
    const g = groups[d];
    const name = g && (s.names[clusterKey(m, g)] ?? clusterTerms(m.F, s.D!.facets[g.facet] ?? m.F, g.members, 3).map(([w]) => w).join(", "));
    return { label: name ? `${p.short} · ${name}` : p.short, n: p.members.length };
  })];
  const open = s.path.at(-1), shown = parts.map((p, i) => cut(p.label, i === parts.length - 1 ? OPEN_LENGTH : ABOVE_LENGTH));
  return (
    <nav className="crumbs" aria-label={T.crumbs.label}>
      {parts.map((p, i) => (
        <span key={i} title={shown[i] === p.label ? undefined : p.label}>
          {i > 0 && <span className="sep">›</span>}
          {i === parts.length - 1 ? <b>{shown[i]}</b> : <button className="link" onClick={() => goUp(i)}>{shown[i]}</button>}
          <span className="n">{p.n}</span>
        </span>
      ))}
      {open && (
        <button className="link open" title={T.crumbs.paper_list_title}
          onClick={() => showPaperSet(fmt(T.crumbs.paper_set, { facet: s.D!.facet_names[s.facet], group: parts.at(-1)!.label }), open.members.map(i => m.F.ids[i]))}>
          {T.crumbs.paper_list}
        </button>
      )}
      <span className="next">{s.mode === "drill" ? fmt(T.crumbs.split_by, { name: levelName(s.D, s.L, m.levelKey).toLowerCase() }) : fmt(T.crumbs.cut_at, { d: m.threshold.toFixed(2) })}</span>
    </nav>
  );
}
