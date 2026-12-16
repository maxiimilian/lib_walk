// Which Zotero item types take part, for the whole app: the clusters, the map, search, the topic list. Books start
// hidden because they are long and span many topics; the choice is remembered in this browser. A funnel in the top bar,
// with a dot while a type is hidden.
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { toggleType, useStore } from "../store";
import { T, fmt } from "../text";

export function TypesMenu() {
  const s = useStore(useShallow(s => ({ D: s.D!, hidden: s.hiddenTypes })));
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
  const off = s.D.types.filter(t => s.hidden.includes(t.key)).map(t => t.name.toLowerCase());
  const summary = !off.length ? T.types.all : off.length === s.D.types.length ? T.types.none : fmt(T.types.without, { types: off.join(", ") });
  const shown = Object.values(s.D.papers).filter(p => !s.hidden.includes(p.type_group)).length;
  return (
    <div className="types-menu" ref={box}>
      <button className={`types-btn${open ? " on" : ""}`} aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}
        aria-label={`${T.types.title}: ${summary}`} title={`${T.types.title}: ${summary}`}>
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3.5h11L9.5 8.4v4.6l-3-1.6v-3z" /></svg>
        {off.length > 0 && <i aria-hidden="true" />}
      </button>
      {open && (
        <div className="types-pop" role="group" aria-label={T.types.label}>
          <p>{fmt(T.types.help, { shown, total: Object.keys(s.D.papers).length })}</p>
          <ul className="type-list">
            {s.D.types.map(t => (
              <li key={t.key}>
                <label>
                  <input type="checkbox" checked={!s.hidden.includes(t.key)} onChange={() => toggleType(t.key)} />
                  <span className="grow">{t.name}</span>
                  <span className="n">{t.count}</span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
