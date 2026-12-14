// The library's status (/status, library_status.py): papers that are probably in the library twice, what the pipeline
// has not done yet for each PDF in Zotero, items without a PDF, and files whose item is gone from Zotero.
import { useEffect, useState, type ReactNode } from "react";
import { libraryStatus, markNotDuplicates, type LibraryStatus, type StatusItem } from "../api";
import { paperPath } from "../lib/slug";
import { useStore } from "../store";
import { Help } from "./Help";

const LIST_LIMIT = 8;  // longer lists show this many until unfolded

const TYPE_NAMES: Record<string, string> = {
  journalArticle: "Journal article", preprint: "Preprint", book: "Book", bookSection: "Book chapter", conferencePaper: "Conference paper",
  report: "Report", thesis: "Thesis", manuscript: "Manuscript", magazineArticle: "Magazine article", webpage: "Web page",
  computerProgram: "Software", dataset: "Dataset", presentation: "Presentation", blogPost: "Blog post", standard: "Standard", document: "Document",
};
const typeName = (t: string) => TYPE_NAMES[t] ?? t;
const zoteroLink = (key: string) => `zotero://select/library/items/${key}`;

function openPaper(id: string) {
  useStore.setState({ selected: id, partner: null, dialog: true });
}

function Meta({ it }: { it: StatusItem }) {
  return (
    <span className="st-meta">
      {[it.byline || null, it.byline ? null : it.year, it.venue].filter(Boolean).join(" · ")}
      {it.doi && <> · <a href={`https://doi.org/${it.doi}`} target="_blank" rel="noreferrer">{it.doi}</a></>}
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
        <button className="link st-more" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>
      )}
    </>
  );
}

function Section({ title, count, help, children }: { title: string; count: number; help?: ReactNode; children: ReactNode }) {
  return (
    <section className="st-section">
      <h2>{title} <span className="count">{count}</span>{help && <Help>{help}</Help>}</h2>
      {count ? children : <p className="faint">None.</p>}
    </section>
  );
}

function Duplicates({ st, onChange }: { st: LibraryStatus; onChange: (s: LibraryStatus) => void }) {
  const D = useStore(s => s.D)!;
  const [busy, setBusy] = useState("");
  return (
    <Section title="Possible duplicates" count={st.duplicates.length} help={<>
      Papers that are probably the same work: the same DOI or title on two Zotero items, similar titles with similar
      goal summaries (e.g. a preprint renamed when published), or one item with the same paper attached twice. Each
      group lists first the version most worth keeping: published before preprint, then the newer, then the one with a
      DOI. To clean up in Zotero: items of the same type merge in “Duplicate Items”; for a preprint and its journal
      version, move the PDF or notes you want to the journal item and delete the preprint. “Not duplicates” keeps a
      group off this list (data/not_duplicates.yaml), e.g. two editions of a book.
    </>}>
      <ol className="st-dups">
        {st.duplicates.map(g => {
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
                          onClick={e => { if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); openPaper(id); } }}>{p.title}</a>
                        <Meta it={{ ...p, item_type: p.item_type ?? "", byline: p.byline }} />
                        {g.ids.some(o => o !== id && D.papers[o].zotero_key === p.zotero_key) && (
                          <span className="st-meta st-same">another PDF of the same Zotero item</span>
                        )}
                      </div>
                      <span className="st-actions">
                        {i === 0 && <span className="st-keep" title="The version most worth keeping: published, newer, with a DOI">keep</span>}
                        <a className="btn small" href={zoteroLink(p.zotero_key)}>Zotero</a>
                      </span>
                    </li>
                  );
                })}
              </ul>
              <div className="st-why">
                <span>{g.why.join("; ")}</span>
                <button className="small" disabled={busy === key} onClick={() => {
                  setBusy(key);
                  markNotDuplicates(g.ids).then(onChange).finally(() => setBusy(""));
                }}>Not duplicates</button>
              </div>
            </li>
          );
        })}
      </ol>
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
          <h1>Library status</h1>
          <span className="grow" />
          <button className="link" onClick={() => load(true)} disabled={loading}>{loading ? "Checking…" : "Check again"}</button>
          <p className="page-status">
            {error ? <span className="error-text">Could not load the status: {error}</span>
              : st?.available ? `As of the pipeline's last run, ${new Date(st.checked * 1000).toLocaleString()}; its copy of the `
                + `Zotero library from ${new Date(st.synced * 1000).toLocaleString()}.`
              : st ? st.reason : "Loading…"}
          </p>
        </div>
      </header>
      {st?.available && (
        <div className="page-body">
          <dl className="st-counts">
            <div><dt>Zotero items</dt><dd>{st.counts.items}</dd></div>
            <div><dt>with a PDF</dt><dd>{st.counts.with_pdf}</dd></div>
            <div><dt>PDFs</dt><dd>{st.counts.pdfs}</dd></div>
            <div><dt>files found</dt><dd>{st.counts.files}</dd></div>
            <div><dt>on the map</dt><dd>{st.counts.on_map}</dd></div>
          </dl>

          <Duplicates st={st} onChange={setSt} />

          <Section title="PDFs the pipeline has not finished" count={nStuck} help={<>
            Each PDF attachment in Zotero is listed under the first step it still lacks, with what to do about it.
          </>}>
            {stuck.map(x => (
              <div key={x.key} className="st-stage">
                <h3>{x.label} <span className="count">{x.papers.length}</span></h3>
                <p className="faint">{x.hint}</p>
                <Folding rows={x.papers} render={p => (
                  <li key={p.id}>
                    <div className="st-body">
                      {D.papers[p.id] ? <button className="link st-title" onClick={() => openPaper(p.id)}>{p.title}</button>
                        : <span className="st-title">{p.title}</span>}
                      <span className="st-meta">{[p.byline, p.year && !p.byline ? p.year : null, p.why, p.file].filter(Boolean).join(" · ")}</span>
                    </div>
                    <a className="btn small" href={zoteroLink(p.zotero_key)}>Zotero</a>
                  </li>
                )} />
              </div>
            ))}
          </Section>

          <Section title="Items without a PDF" count={st.no_pdf.length} help={<>
            Zotero items with no PDF attached, so the pipeline cannot read them. Web pages, software, datasets and the
            like seldom have one; they are listed apart.
          </>}>
            <Folding rows={noPdf} render={it => (
              <li key={it.zotero_key}>
                <span className="st-type">{typeName(it.item_type)}</span>
                <div className="st-body">
                  <span className="st-title">{it.title}</span>
                  <Meta it={it} />
                  {it.other.length > 0 && <span className="st-meta">attached: {it.other.join(", ")}</span>}
                </div>
                <a className="btn small" href={zoteroLink(it.zotero_key)}>Zotero</a>
              </li>
            )} />
            {noPdfOther.length > 0 && (
              <details className="st-other">
                <summary>{noPdfOther.length} web pages, software, datasets and the like</summary>
                <Folding rows={noPdfOther} render={it => (
                  <li key={it.zotero_key}>
                    <span className="st-type">{typeName(it.item_type)}</span>
                    <div className="st-body"><span className="st-title">{it.title}</span><Meta it={it} /></div>
                    <a className="btn small" href={zoteroLink(it.zotero_key)}>Zotero</a>
                  </li>
                )} />
              </details>
            )}
          </Section>

          <Section title="Files no longer in Zotero" count={st.orphans.length} help={<>
            Files among those paths.pdfs matches whose attachment was deleted or trashed in Zotero. Step 4 leaves them
            out of the map; delete them from the storage copy if you no longer need them.
          </>}>
            <Folding rows={st.orphans} render={o => (
              <li key={o.id}><div className="st-body"><span className="st-title">{o.file}</span><span className="st-meta">{o.why}</span></div></li>
            )} />
          </Section>
        </div>
      )}
    </main>
  );
}
