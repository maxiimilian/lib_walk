// Pick one of your paper projects (Zotero collections under zotero.projects_root) to highlight its papers on the map
// and in the topic list; the paper pop-up then offers to add a paper to it. Remembered in this browser.
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadProjects, selectProject, useStore } from "../store";
import { T, rich } from "../text";

export function ProjectMenu() {
  const s = useStore(useShallow(s => ({ projects: s.projects, project: s.project })));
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
  if (!s.projects.available && !s.projects.reason) return null;  // not asked yet
  const p = s.project;
  return (
    <div className="types-menu project-menu" ref={box}>
      <button className={p ? "on" : ""} aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}
        title={s.projects.available ? T.project.title : s.projects.reason}>
        {p ? <><i className="project-dot" aria-hidden="true" /><span className="project-name">{p.name}</span>{p.ids ? ` · ${p.ids.size}` : " …"}</> : T.project.button}
        <span className="caret" aria-hidden="true"> ▾</span>
      </button>
      {open && (
        <div className="types-pop" role="group" aria-label={T.project.label}>
          {s.projects.available ? <>
            <p>{rich(T.project.help, { root: s.projects.root })}</p>
            <ul className="project-list">
              <li><button className={!p ? "on" : ""} onClick={() => { selectProject(null); setOpen(false); }}>{T.project.none}</button></li>
              {s.projects.list.map(x => (
                <li key={x.key}>
                  <button className={p?.key === x.key ? "on" : ""} onClick={() => { selectProject(x.key); setOpen(false); }}>{x.name}</button>
                </li>
              ))}
            </ul>
            <button className="link" onClick={() => loadProjects()}>{T.project.reload}</button>
          </> : <p>{s.projects.reason}</p>}
        </div>
      )}
    </div>
  );
}
