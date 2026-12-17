// Where the map is: All › opened groups, and what splits the open group (a top-down split's next level, or the cut's distance).
// One line at any width: names are cut as room runs out, those above the open group sooner (styles.css); in full on hover.
import { useShallow } from "zustand/react/shallow";
import { clusterKey, openedGroups } from "../lib/clusterNames";
import { clusterTerms, idsOf, levelName } from "../lib/model";
import { goUp, showPaperSet, useModel, useStore } from "../store";
import { T, fmt } from "../text";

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
  const open = s.path.at(-1);
  return (
    <nav className="crumbs" aria-label={T.crumbs.label}>
      {parts.map((p, i) => (
        <span key={i} className="crumb" title={p.label}>
          {i > 0 && <span className="sep">›</span>}
          {i === parts.length - 1 ? <b>{p.label}</b> : <button className="link" onClick={() => goUp(i)}>{p.label}</button>}
          <span className="n">{p.n}</span>
        </span>
      ))}
      {open && (
        <button className="link open" title={T.crumbs.paper_list_title}
          onClick={() => showPaperSet(fmt(T.crumbs.paper_set, { facet: s.D!.facet_names[s.facet], group: parts.at(-1)!.label }), idsOf(m.F, open.members))}>
          {T.crumbs.paper_list}
        </button>
      )}
      <span className="next">{s.mode === "drill" ? fmt(T.crumbs.split_by, { name: levelName(s.D, s.L, m.levelKey).toLowerCase() }) : fmt(T.crumbs.cut_at, { d: m.threshold.toFixed(2) })}</span>
    </nav>
  );
}
