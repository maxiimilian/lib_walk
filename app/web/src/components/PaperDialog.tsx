// The details of one paper, in a pop-up over the map.
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { groupLabel } from "../lib/clusterNames";
import { intentOf, intentText } from "../lib/labels";
import { componentsOf, nodeTag } from "../lib/topics";
import { doiLink, zoteroLink } from "../lib/ui";
import { closePaper } from "../router";
import { findSimilar, isShown, openPaper, showOnMap, togglePicked, useModel, useStore } from "../store";
import { T, fmt, rich } from "../text";
import { AddTo } from "./AddTo";
import { Help } from "./Help";
import { Label } from "./Label";

const ROLE_NAMES = T.paper.roles;
const FIT = T.paper.fit;

export function PaperDialog() {
  const m = useModel();
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, id: s.selected, partner: s.partner, open: s.dialog, facet: s.facet,
    hiddenTypes: s.hiddenTypes, picked: s.picked, inbox: s.inbox })));
  const ref = useRef<HTMLDialogElement>(null);
  const [asWritten, setAsWritten] = useState(false);
  const [passage, setPassage] = useState<string | null>(null);  // the method whose passage is open
  useEffect(() => { setAsWritten(false); setPassage(null); }, [s.id]);

  // Esc closes the pop-up and nothing behind it. Browsers close a modal dialog on Esc themselves, but not all embedded
  // ones do. An open explanation in it takes the key first (Help.tsx).
  useEffect(() => {
    if (!s.open) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePaper(); } };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [s.open]);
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
            <button className="icon close" aria-label={T.paper.close} onClick={() => closePaper()}>×</button>
            <h2 id="paper-title" tabIndex={-1}>{p.title}</h2>
            <p className="meta">{meta}</p>
            <div className="chips">
              {s.id && s.inbox.ids.has(s.id) && <Label kind="new" large title={fmt(T.new.title, { name: s.inbox.name })}>{T.new.tag}</Label>}
              {intent && (
                <Label kind="intent" large strong title={fmt(T.paper.intent_title, { definition: intent.definition ?? "" })}>
                  {intentText(intent, p)}
                </Label>
              )}
              {t && [t.subtopic, ...t.tags].map((x, i) => (
                <Label key={x} kind="topic" large title={fmt(i ? T.paper.tag_title : T.paper.primary_title, { name: x })}>
                  {nodeTag(s.D!.topic_tree, x)}{!i && FIT[t.fit] && <em> · {FIT[t.fit]}</em>}
                </Label>
              ))}
              {componentsOf(p).map(x => (
                <Label key={x} kind="comp" large title={fmt(T.paper.component_title, { about: p.component!.about })}>{x}</Label>
              ))}
              {k >= 0 && m && (
                <Label kind="group" large title={T.paper.group_title}>{fmt(T.paper.group, { facet: s.D.facet_names[m.clusters[k].facet], group: groupLabel(m, m.clusters[k]) })}</Label>
              )}
            </div>
            <div className="actions">
              <a className="btn" href={zoteroLink(p.zotero_key)}>{T.paper.open_zotero}</a>
              {p.doi && <a className="btn" href={doiLink(p.doi)} target="_blank" rel="noreferrer">{T.paper.doi}</a>}
              {p.item_type && <AddTo papers={[s.id!]} />}
              <button className={s.picked.includes(s.id!) ? "on" : ""} aria-pressed={s.picked.includes(s.id!)} onClick={() => togglePicked(s.id!)}
                title={T.paper.select_title}>
                {s.picked.includes(s.id!) ? T.paper.selected : T.paper.select}</button>
              {isShown(s.id!) ? <button onClick={() => { closePaper(true); showOnMap(s.id!); }}>{T.paper.show_on_map}</button>
                : <span className="faint">{fmt(T.paper.not_on_map, { types: s.D.types.find(x => x.key === p.type_group)?.name.toLowerCase() ?? "" })}</span>}
            </div>
          </header>

          {s.partner && (
            <div className="partner">
              {T.paper.neighbour}<b>{s.D.papers[s.partner].title}</b>
              <button className="link" onClick={() => openPaper(s.partner!, { partner: s.id })}>{T.paper.open_it}</button>
            </div>
          )}

          {c && (
            <section>
              <h3>{T.paper.contribution} <Help>{rich(T.paper.contribution_help)}</Help></h3>
              <p>{c.new_method ? <>{c.method_is_main ? T.paper.new_method : T.paper.new_method_besides}<b>{c.new_method}</b></> : T.paper.no_new_method}{" "}
                <span className="faint">{fmt(T.paper.knowledge, { knowledge: c.knowledge })}</span></p>
              {c.evidence && <blockquote>{c.evidence}</blockquote>}
            </section>
          )}

          {(p.methods.length > 0 || (c?.methods.length ?? 0) > 0) && (
            <section>
              <h3>{T.paper.methods} <Help>{rich(T.paper.methods_help)}</Help></h3>
              {p.methods.length > 0 ? (
                <ul className="roles">
                  {p.methods.map(x => (
                    <li key={x.name}>
                      <span className={`role ${x.role}`}>{ROLE_NAMES[x.role]}</span>
                      <span title={[x.kind, x.wordings && fmt(T.paper.wordings_title, { wordings: x.wordings.join("; ") })].filter(Boolean).join("\n")}>
                        {x.name}</span>
                      {x.variant && <span className="faint"> · {x.variant}</span>}
                      {x.source === "text" && (
                        <button className={`link from-text${passage === x.name ? " on" : ""}`} title={T.paper.from_text_title}
                          aria-expanded={passage === x.name} onClick={() => setPassage(passage === x.name ? null : x.name)}>
                          {T.paper.from_text}</button>
                      )}
                      {passage === x.name && <blockquote>…{x.passage}…</blockquote>}
                    </li>
                  ))}
                </ul>
              ) : null}
              {c && c.methods.length > 0 && (p.methods.length === 0 || asWritten) && (
                <ul className="roles as-written">
                  {c.methods.map((x, j) => <li key={j}><span className={`role ${x.role}`}>{ROLE_NAMES[x.role]}</span>{x.name}</li>)}
                </ul>
              )}
              {c && c.methods.length > 0 && p.methods.length > 0 && (
                <button className="link faint as-written-toggle" aria-expanded={asWritten} title={T.paper.as_written_title}
                  onClick={() => setAsWritten(!asWritten)}>
                  {asWritten ? "▾ " : "▸ "}{fmt(T.paper.as_written, { n: c.methods.length })}</button>
              )}
            </section>
          )}

          {t?.subject && (
            <section>
              <h3>{T.paper.subject}</h3>
              <p>{t.subject}</p>
            </section>
          )}

          <section>
            <h3>{T.paper.summaries}</h3>
            {[s.facet, ...Object.keys(s.D.facet_names).filter(f => f !== s.facet)].map(f => (
              <div key={f} className={`facet${f === s.facet ? " current" : ""}`}>
                <h4>{s.D!.facet_names[f]}{f === s.facet && <span className="faint">{T.paper.map_facet}</span>}</h4>
                <p>{p.facets[f] || <span className="faint">—</span>}</p>
              </div>
            ))}
          </section>

          <section>
            <h3>{T.paper.similar} <Help>{rich(T.paper.similar_help)}</Help></h3>
            <div className="actions">
              {s.D.facet_order.filter(f => s.D!.facets[f].row.has(s.id!)).map(f => (
                <button key={f} onClick={() => findSimilar(s.id!, f)}>{fmt(T.paper.similar_by, { facet: s.D!.facet_names[f].toLowerCase() })}</button>
              ))}
            </div>
          </section>

          {p.terms.length > 0 && (
            <details>
              <summary>{fmt(T.paper.terms, { n: p.terms.length })}</summary>
              <p className="faint">{p.terms.join("; ")}</p>
            </details>
          )}
        </div>
      )}
    </dialog>
  );
}
