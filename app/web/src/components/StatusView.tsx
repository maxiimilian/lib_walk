// The library's status (/status, status.py): papers that are probably in the library twice, what the pipeline
// has not done yet for each PDF in Zotero, items without a PDF, method names the method list lacks, and files whose
// item is gone from Zotero.
import { useEffect, useState, type ReactNode } from "react";
import { libraryStatus, markNotDuplicates, type LibraryStatus, type StatusItem } from "../api";
import { useShallow } from "zustand/react/shallow";
import { paperPath } from "../lib/slug";
import { doiLink, plainClick, zoteroLink } from "../lib/ui";
import { newPapers, openDetails, showPaperList, useStore } from "../store";
import { T, fmt, plural, rich } from "../text";
import { Help } from "./Help";

const LIST_LIMIT = 8;  // longer lists show this many until unfolded

const TYPE_NAMES: Record<string, string> = T.status.types;
const typeName = (t: string) => TYPE_NAMES[t] ?? t;

/** Opens an item in Zotero. */
const InZotero = ({ item }: { item: string }) => <a className="btn small" href={zoteroLink(item)}>{T.status.zotero}</a>;

function Meta({ it }: { it: Pick<StatusItem, "byline" | "year" | "venue" | "doi"> }) {
  return (
    <span className="st-meta">
      {[it.byline || null, it.byline ? null : it.year, it.venue].filter(Boolean).join(" · ")}
      {it.doi && <> · <a href={doiLink(it.doi)} target="_blank" rel="noreferrer">{it.doi}</a></>}
    </span>
  );
}

/** A list that shows its first LIST_LIMIT rows until unfolded. */
function Folding<T>({ rows, render }: { rows: T[]; render: (row: T, i: number) => ReactNode }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, LIST_LIMIT);
  return (
    <>
      <ul className="st-list">{shown.map(render)}</ul>
      {rows.length > LIST_LIMIT && (
        <button className="link st-more" onClick={() => setAll(!all)}>{all ? T.status.show_fewer : fmt(T.status.show_all, { n: rows.length })}</button>
      )}
    </>
  );
}

function Section({ title, count, help, children }: { title: string; count: number; help?: ReactNode; children: ReactNode }) {
  return (
    <section className="st-section">
      <h2>{title} <span className="count">{count}</span>{help && <Help>{help}</Help>}</h2>
      {count ? children : <p className="faint">{T.status.none}</p>}
    </section>
  );
}

function Duplicates({ st, onChange }: { st: LibraryStatus; onChange: (s: LibraryStatus) => void }) {
  const D = useStore(s => s.D)!;
  const [busy, setBusy] = useState("");
  // The server may have a newer library than this page
  const groups = st.duplicates.filter(g => g.ids.every(id => D.papers[id]));
  return (
    <Section title={T.status.duplicates} count={groups.length} help={rich(T.status.duplicates_help)}>
      <ol className="st-dups">
        {groups.map(g => {
          const key = g.ids.join(",");
          return (
            <li key={key} className="st-card">
              <ul className="st-members">
                {g.ids.map((id, i) => {
                  const p = D.papers[id];
                  return (
                    <li key={id}>
                      <span className={`st-type${p.item_type === "preprint" ? " pre" : ""}`}>{typeName(p.item_type ?? "")}</span>
                      <div className="st-body">
                        <a className="st-title" href={paperPath(id)}
                          onClick={e => { if (plainClick(e)) { e.preventDefault(); openDetails(id); } }}>{p.title}</a>
                        <Meta it={p} />
                        {g.ids.some(o => o !== id && D.papers[o].zotero_key === p.zotero_key) && (
                          <span className="st-meta st-same">{T.status.same_item}</span>
                        )}
                      </div>
                      <span className="st-actions">
                        {i === 0 && <span className="st-keep" title={T.status.keep_title}>{T.status.keep}</span>}
                        <InZotero item={p.zotero_key} />
                      </span>
                    </li>
                  );
                })}
              </ul>
              <div className="st-why">
                <span>{g.why.join("; ")}</span>
                <button className="small" title={T.status.dismiss_title} disabled={busy === key} onClick={() => {
                  setBusy(key);
                  markNotDuplicates(g.ids).then(onChange).finally(() => setBusy(""));
                }}>{T.status.dismiss}</button>
              </div>
            </li>
          );
        })}
      </ol>
    </Section>
  );
}

/** The papers of the Zotero inbox collection, hidden item types included. */
function NewPapers() {
  const D = useStore(s => s.D)!, inbox = useStore(s => s.inbox);
  const shown = useStore(useShallow(s => newPapers(s)));
  const here = new Set([...inbox.ids].map(id => D.papers[id].zotero_key)), elsewhere = inbox.items.filter(k => !here.has(k)).length;
  const rows = Object.entries(D.papers).filter(([id]) => inbox.ids.has(id)).sort((a, b) => a[1].title.localeCompare(b[1].title));
  return (
    <Section title={T.new.section} count={rows.length} help={rich(T.new.section_help, { name: inbox.name })}>
      {inbox.reason && <p className="sub">{inbox.reason}</p>}
      <Folding rows={rows} render={([id, p]) => (
        <li key={id}>
          <div className="st-body">
            <button className="link st-title" onClick={() => openDetails(id)}>{p.title}</button>
            <span className="st-meta">{[p.byline, p.venue, p.topic?.subtopic].filter(Boolean).join(" · ")}</span>
          </div>
          <InZotero item={p.zotero_key} />
        </li>
      )} />
      {shown.length > 0 && <button className="small st-show" onClick={() => showPaperList(shown, T.new.section, true)}>{T.new.show_on_map}</button>}
      {elsewhere > 0 && <p className="sub">{fmt(T.new.elsewhere, { n: elsewhere, items: plural(elsewhere, T.new.items) })}</p>}
    </Section>
  );
}

export function StatusView() {
  const D = useStore(s => s.D)!;
  const [st, setSt] = useState<LibraryStatus | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const load = (fresh = false) => {
    setLoading(true);
    libraryStatus(fresh).then(s => { setSt(s); setError(""); }, e => setError((e as Error).message)).finally(() => setLoading(false));
  };
  useEffect(() => load(), []);

  const stuck = st?.stages.filter(x => x.papers.length) ?? [];
  const nStuck = stuck.reduce((n, x) => n + x.papers.length, 0);
  const expected = new Set(st?.no_pdf_expected ?? []);
  const noPdf = st?.no_pdf.filter(x => !expected.has(x.item_type)) ?? [], noPdfOther = st?.no_pdf.filter(x => expected.has(x.item_type)) ?? [];

  return (
    <main className="status-page">
      <header className="page-bar">
        <div className="page-bar-inner">
          <h1>{T.status.title}</h1>
          <span className="grow" />
          <button className="link" onClick={() => load(true)} disabled={loading}>{loading ? T.status.checking : T.status.check_again}</button>
          <p className="page-status">
            {error ? <span className="error-text">{fmt(T.status.load_failed, { error })}</span>
              : st?.available ? fmt(T.status.as_of, { checked: new Date(st.checked * 1000).toLocaleString(), synced: new Date(st.synced * 1000).toLocaleString() })
              : st ? st.reason : T.status.loading}
          </p>
        </div>
      </header>
      {st?.available && (
        <div className="page-body">
          <dl className="st-counts">
            {(Object.keys(T.status.counts) as (keyof typeof T.status.counts)[]).map(k => (
              <div key={k}><dt>{T.status.counts[k]}</dt><dd>{st.counts[k]}</dd></div>
            ))}
          </dl>

          <NewPapers />
          <Duplicates st={st} onChange={setSt} />

          <Section title={T.status.stuck} count={nStuck} help={rich(T.status.stuck_help)}>
            {stuck.map(x => (
              <div key={x.key} className="st-stage">
                <h3>{x.label} <span className="count">{x.papers.length}</span></h3>
                <p className="faint">{x.hint}</p>
                <Folding rows={x.papers} render={p => (
                  <li key={p.id}>
                    <div className="st-body">
                      {D.papers[p.id] ? <button className="link st-title" onClick={() => openDetails(p.id)}>{p.title}</button>
                        : <span className="st-title">{p.title}</span>}
                      <span className="st-meta">{[p.byline, p.year && !p.byline ? p.year : null, p.why, p.file].filter(Boolean).join(" · ")}</span>
                    </div>
                    <InZotero item={p.zotero_key} />
                  </li>
                )} />
              </div>
            ))}
          </Section>

          <Section title={T.status.no_pdf} count={st.no_pdf.length} help={rich(T.status.no_pdf_help)}>
            <Folding rows={noPdf} render={it => (
              <li key={it.zotero_key}>
                <span className="st-type">{typeName(it.item_type)}</span>
                <div className="st-body">
                  <span className="st-title">{it.title}</span>
                  <Meta it={it} />
                  {it.other.length > 0 && <span className="st-meta">{fmt(T.status.attached, { files: it.other.join(", ") })}</span>}
                </div>
                <InZotero item={it.zotero_key} />
              </li>
            )} />
            {noPdfOther.length > 0 && (
              <details className="st-other">
                <summary>{fmt(T.status.no_pdf_other, { n: noPdfOther.length })}</summary>
                <Folding rows={noPdfOther} render={it => (
                  <li key={it.zotero_key}>
                    <span className="st-type">{typeName(it.item_type)}</span>
                    <div className="st-body"><span className="st-title">{it.title}</span><Meta it={it} /></div>
                    <InZotero item={it.zotero_key} />
                  </li>
                )} />
              </details>
            )}
          </Section>

          {st.unlisted_methods && (
            <Section title={T.status.unlisted} count={st.unlisted_methods.length} help={rich(T.status.unlisted_help)}>
              <Folding rows={st.unlisted_methods} render={u => (
                <li key={u.name}>
                  <div className="st-body"><span className="st-title">{u.name}</span>
                    <span className="st-meta">{u.papers.length} {plural(u.papers.length, T.word.paper)}</span></div>
                  <button className="small" onClick={() => showPaperList(u.papers, u.name, true)}>{T.new.show_on_map}</button>
                </li>
              )} />
            </Section>
          )}

          <Section title={T.status.orphans} count={st.orphans.length} help={rich(T.status.orphans_help)}>
            <Folding rows={st.orphans} render={o => (
              <li key={o.id}><div className="st-body"><span className="st-title">{o.file}</span><span className="st-meta">{o.why}</span></div></li>
            )} />
          </Section>
        </div>
      )}
    </main>
  );
}
