// The details of one paper, in a pop-up over the map.
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { llmName } from "../lib/clusterNames";
import { intentOf } from "../lib/labels";
import { closePaper } from "../router";
import { addPaperToProject, findSimilar, isShown, openPaper, showOnMap, togglePicked, useModel, useStore } from "../store";
import { Help } from "./Help";

const ROLE_NAMES = { proposed: "new here", modified: "modified here", evaluated: "evaluated", used: "used" } as const;
const FIT = { good: "", partial: "fits partly", poor: "fits poorly" } as const;

export function PaperDialog() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, id: s.selected, partner: s.partner, open: s.dialog, facet: s.facet,
    hiddenTypes: s.hiddenTypes, project: s.project, picked: s.picked })));
  const [adding, setAdding] = useState<{ id: string; note: string; err?: boolean } | null>(null);
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const d = ref.current!;
    if (s.open && s.id && !d.open) d.showModal();
    // Start reading at the title rather than with the close button focused.
    if (s.open) { d.scrollTop = 0; d.querySelector<HTMLElement>("#paper-title")?.focus(); }
    if (!s.open && d.open) d.close();
  }, [s.open, s.id]);

  const p = s.D && s.id ? s.D.papers[s.id] : null;
  const row = m && s.id ? m.F.row.get(s.id) : undefined, k = row !== undefined ? m!.labels[row] : -1;
  const c = p?.contribution, t = p?.topic, intent = p && intentOf(s.L, p);
  const meta = p ? [p.byline, p.venue, p.item_type?.replace(/([A-Z])/g, " $1").toLowerCase()].filter(Boolean).join(" · ") : "";

  return (
    <dialog ref={ref} className="paper" onClose={() => closePaper()} aria-labelledby="paper-title"
      onClick={e => { if (e.target === ref.current) closePaper(); }}>
      {p && s.D && (
        <div className="paper-inner">
          <header>
            <button className="icon close" aria-label="Close" onClick={() => closePaper()}>×</button>
            <h2 id="paper-title" tabIndex={-1}>{p.title}</h2>
            <p className="meta">{meta}</p>
            <div className="chips">
              {intent && (
                <span className="chip strong" style={{ ["--c" as string]: intent.color }} title={intent.definition}>
                  <i />{intent.name}{c?.new_method && c.method_is_main ? `: ${c.new_method}` : ""}
                </span>
              )}
              {t && (
                <span className="chip" title={t.subject}>
                  {t.subtopic}{FIT[t.fit] && <em> · {FIT[t.fit]}</em>}
                </span>
              )}
              {p.component?.main && (
                <span className="chip" style={{ ["--c" as string]: s.L["@component"]?.cats.find(x => x.name === p.component!.main)?.color }}
                  title={`Model component: ${p.component.about}`}>
                  <i />{p.component.main}{p.component.secondary.length > 0 && <em> · also {p.component.secondary.join(", ")}</em>}
                </span>
              )}
              {k >= 0 && m && (
                <span className="chip" style={{ ["--c" as string]: m.clusters[k].color }} title="Its group on the map">
                  <i />{llmName(m, m.clusters[k]) ?? m.clusters[k].name}
                </span>
              )}
            </div>
            <div className="actions">
              <a className="btn" href={`zotero://select/library/items/${p.zotero_key}`}>Open in Zotero</a>
              {p.doi && <a className="btn" href={`https://doi.org/${p.doi}`} target="_blank" rel="noreferrer">DOI ↗</a>}
              {s.project?.ids && p.item_type && (s.project.ids.has(s.id!)
                ? <span className="chip project-chip"><i />In {s.project.name}</span>
                : <button className="primary" disabled={adding?.id === s.id && !adding.err && adding.note === "…"} onClick={() => {
                    const id = s.id!;
                    setAdding({ id, note: "…" });
                    addPaperToProject(id).then(note => setAdding({ id, note }), e => setAdding({ id, note: (e as Error).message, err: true }));
                  }}>Add to {s.project.name}</button>)}
              {adding?.id === s.id && adding.note !== "…" && <span className={adding.err ? "te-err" : "faint"}>{adding.note}</span>}
              <button className={s.picked.includes(s.id!) ? "on" : ""} aria-pressed={s.picked.includes(s.id!)} onClick={() => togglePicked(s.id!)}
                title="Selected papers go with your messages to the assistant (Cmd/Ctrl+click on the map or in a list)">
                {s.picked.includes(s.id!) ? "✓ Selected" : "Select"}</button>
              {isShown(s.id!) ? <button onClick={() => { closePaper(true); showOnMap(s.id!); }}>Show on map</button>
                : <span className="faint">Not on the map: {s.D.types.find(x => x.key === p.type_group)?.name.toLowerCase()} are hidden</span>}
            </div>
          </header>

          {s.partner && (
            <div className="partner">
              Unexpected neighbour: <b>{s.D.papers[s.partner].title}</b>
              <button className="link" onClick={() => openPaper(s.partner!, { partner: s.id })}>Open it</button>
            </div>
          )}

          {c && (
            <section>
              <h3>Contribution <Help>From step 3b, which reads the start and end of the paper and judges what it delivers, not how it describes itself.</Help></h3>
              <p>{c.new_method ? <>New method{c.method_is_main ? "" : ", besides other results"}: <b>{c.new_method}</b></> : "No new method."}{" "}
                <span className="faint">Adds knowledge about {c.knowledge}.</span></p>
              {c.evidence && <blockquote>{c.evidence}</blockquote>}
              {c.methods.length > 0 && (
                <ul className="roles">
                  {c.methods.map((x, j) => <li key={j}><span className={`role ${x.role}`}>{ROLE_NAMES[x.role]}</span>{x.name}</li>)}
                </ul>
              )}
            </section>
          )}

          {t && (t.secondary.length > 0 || t.subject) && (
            <section>
              <h3>Subject</h3>
              <p>{t.subject}</p>
              {t.secondary.length > 0 && <p className="faint">Also: {t.secondary.join("; ")}</p>}
            </section>
          )}

          <section>
            <h3>Summaries</h3>
            {[s.facet, ...s.D.facet_order.filter(f => f !== s.facet)].map(f => (
              <div key={f} className={`facet${f === s.facet ? " current" : ""}`}>
                <h4>{s.D!.facet_names[f]}{f === s.facet && <span className="faint"> · the map's facet</span>}</h4>
                <p>{p.facets[f] || <span className="faint">—</span>}</p>
              </div>
            ))}
          </section>

          <section>
            <h3>Find similar papers <Help>Ranks the library by how close each paper's summary of that facet is to this one's, and switches the map to that facet.</Help></h3>
            <div className="actions">
              {s.D.facet_order.filter(f => s.D!.facets[f]?.row.has(s.id!)).map(f => (
                <button key={f} onClick={() => findSimilar(s.id!, f)}>by {s.D!.facet_names[f].toLowerCase()}</button>
              ))}
            </div>
          </section>

          {p.terms.length > 0 && (
            <details>
              <summary>Vocabulary terms ({p.terms.length})</summary>
              <p className="faint">{p.terms.join("; ")}</p>
            </details>
          )}
        </div>
      )}
    </dialog>
  );
}
