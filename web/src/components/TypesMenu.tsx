// Which Zotero item types take part, for the whole app: the clusters, the map, search, the topic list. Books start
// hidden because they are long and span many topics; the choice is remembered in this browser.
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { toggleType, useStore } from "../store";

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
  const summary = !off.length ? "All papers" : off.length === s.D.types.length ? "No papers" : `No ${off.join(", ")}`;
  const shown = Object.values(s.D.papers).filter(p => !s.hidden.includes(p.type_group)).length;
  return (
    <div className="types-menu" ref={box}>
      <button className={open ? "on" : ""} aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}
        title="Which Zotero item types are shown everywhere: map, clusters, search and topic list">
        {summary} <span className="caret" aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="types-pop" role="group" aria-label="Item types shown">
          <p>Left out of everything when unticked; remembered in this browser. {shown} of {Object.keys(s.D.papers).length} papers shown.</p>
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
