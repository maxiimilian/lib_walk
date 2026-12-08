// Where the map is in the drill-down: All › opened groups, and what splits the open group next.
import { useShallow } from "zustand/react/shallow";
import { levelName } from "../lib/model";
import { goUp, useModel, useStore } from "../store";

export function Crumbs() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, path: s.path, mode: s.mode })));
  if (!m || !s.D || (s.mode !== "drill" && !s.path.length)) return null;
  const parts = [`All ${m.F.ids.length}`, ...s.path.map(p => `${p.short} ${p.members.length}`)];
  return (
    <nav className="crumbs" aria-label="Open group">
      {parts.map((p, i) => (
        <span key={i}>
          {i > 0 && <span className="sep">›</span>}
          {i === parts.length - 1 ? <b>{p}</b> : <button className="link" onClick={() => goUp(i)}>{p}</button>}
        </span>
      ))}
      <span className="next">{s.mode === "drill" ? `split by ${levelName(s.D, s.L, m.levelKey).toLowerCase()}` : "flat cut"}</span>
    </nav>
  );
}
