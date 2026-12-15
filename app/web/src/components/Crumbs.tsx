// Where the map is: All › opened groups, and what splits the open group (a top-down split's next level, or the cut's distance).
import { useShallow } from "zustand/react/shallow";
import { namesKey } from "../lib/clusterNames";
import { levelName, levelsOf } from "../lib/model";
import { goUp, showPaperSet, useModel, useStore } from "../store";
import { T, fmt } from "../text";

export function Crumbs() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, path: s.path, mode: s.mode, levels: s.levels, facet: s.facet, names: s.llmNames })));
  if (!m || !s.D || (s.mode !== "drill" && !s.path.length)) return null;
  // An opened group split by a clustering tree shows its LLM name, if it has one (the level's facet made it).
  const levels = levelsOf(s.D, s.L, s);
  const fullName = (p: (typeof s.path)[number], d: number) => {
    const facet = s.mode === "flat" ? s.facet : levels[d] ?? s.facet;
    return s.L[facet] ? "" : s.names[namesKey(facet, p.members.map(i => m.F.ids[i]))] ?? "";
  };
  const named = (p: (typeof s.path)[number], d: number) => {
    const name = fullName(p, d);
    return name ? ` ${name.length > 32 ? name.slice(0, 30) + "…" : name}` : "";
  };
  const parts = [fmt(T.crumbs.all, { n: m.kept }), ...s.path.map((p, d) => `${p.short}${named(p, d)} ${p.members.length}`)];
  return (
    <nav className="crumbs" aria-label={T.crumbs.label}>
      {parts.map((p, i) => (
        <span key={i}>
          {i > 0 && <span className="sep">›</span>}
          {i === parts.length - 1 ? <b>{p}</b> : <button className="link" onClick={() => goUp(i)}>{p}</button>}
        </span>
      ))}
      {s.path.length > 0 && (() => {
        const open = s.path[s.path.length - 1];
        return (
          <button className="link" title={T.crumbs.paper_list_title}
            onClick={() => showPaperSet(fmt(T.crumbs.paper_set, { facet: s.D!.facet_names[s.facet], group: [open.short, fullName(open, s.path.length - 1)].filter(Boolean).join(" · ") }), open.members.map(i => m.F.ids[i]))}>
            {T.crumbs.paper_list}
          </button>
        );
      })()}
      <span className="next">{s.mode === "drill" ? fmt(T.crumbs.split_by, { name: levelName(s.D, s.L, m.levelKey).toLowerCase() }) : fmt(T.crumbs.cut_at, { d: m.threshold.toFixed(2) })}</span>
    </nav>
  );
}
