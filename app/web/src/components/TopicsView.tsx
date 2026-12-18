// The Topics page: the topic tree (TopicTree.tsx) and the open node's papers as a list, narrowed by the search, the filter
// chips, and the table of components by intent (TopicFilters.tsx), sorted, and optionally grouped.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import type { ListKind, Paper } from "../api";
import { SEP, type Labels } from "../lib/labels";
import {
  countPapers, groupsOf, GROUPS, membership, NO_COMPONENT, nodeAt, passes, selectionName, UNASSIGNED, type Entry, type Group,
} from "../lib/topics";
import { narrow } from "../lib/ui";
import {
  clearPaperSet, hiddenTypeNames, isShown, LIST_KINDS, newPapers, runTopicSearch, setTopicGroup, setTopicQuery, showMapPage, showTopics,
  TOP_KS, useStore,
} from "../store";
import { T, fmt, plural, rich } from "../text";
import { Help } from "./Help";
import { PaperRow } from "./PaperRow";
import { PickedBar } from "./SidePanels";
import { FilterBar, Overview } from "./TopicFilters";
import { TopicTree } from "./TopicTree";

type Sort = "relevance" | "new" | "old" | "title";
const SORTS: Record<Sort, string> = T.topics.sorts;

const byYear = (dir: number) => (a: Paper, b: Paper) => (a.year == null ? (b.year == null ? 0 : 1) : b.year == null ? -1 : dir * (a.year - b.year)) || a.title.localeCompare(b.title);
const COMPARE: Record<Exclude<Sort, "relevance">, (a: Paper, b: Paper) => number> = { new: byYear(-1), old: byYear(1), title: (a, b) => a.title.localeCompare(b.title) };

/** Section order when grouped: the list's own order for labels, newest decade first, the rest alphabetical. */
function sectionOrder(L: Labels, group: Group, names: string[], by: Map<string, Entry[]>): string[] {
  const fixed = group === "component" ? [...(L["@component"]?.cats.map(c => c.name) ?? []), NO_COMPONENT]
    : group === "intent" ? L["@intent"].cats.map(c => c.name) : null;
  const LAST: string[] = [T.topics.not_labelled, T.topics.year_unknown, UNASSIGNED, T.topics.no_method];
  const rank = (x: string) => LAST.includes(x) ? 1e6 : fixed ? (fixed.includes(x) ? fixed.indexOf(x) : fixed.length) : 0;
  const size = (x: string) => group === "method" ? by.get(x)!.length : 0;  // methods: the most papers first
  return [...names].sort((a, b) => rank(a) - rank(b) || size(b) - size(a)
    || (group === "decade" ? b.localeCompare(a) : a.localeCompare(b)));
}

export function TopicsView() {
  const s = useStore(useShallow(s => ({
    D: s.D!, L: s.L, sel: s.topicSel, hidden: s.hiddenTypes, selected: s.selected, f: s.topicFilters, group: s.topicGroup, project: s.project, bookmark: s.bookmark,
    set: s.topicSet, query: s.topicQuery, hits: s.topicHits, note: s.topicNote, topicK: s.topicK, inbox: s.inbox, picked: s.picked,
  })));
  const picked = useMemo(() => new Set(s.picked), [s.picked]);
  const inSet = useMemo(() => (s.set ? new Set(s.set.ids) : null), [s.set]);  // a group of the map: only its papers
  // All papers, or only the new ones or those of the highlighted project or bookmark list
  const [want, setOnly] = useState<"" | "new" | ListKind>("");
  const anyNew = useStore(s => newPapers(s).length > 0);
  const marked = LIST_KINDS.filter(k => s[k]?.ids);
  // A choice ends when there is nothing of it left, e.g. the last new paper leaves the inbox
  const only = want === "new" ? (anyNew ? want : "") : want && marked.includes(want) ? want : "";
  const onlyIds = only === "new" ? s.inbox.ids : only ? s[only]!.ids : null;
  const [side, setSide] = useState(() => !narrow());
  const [sort, setSort] = useState<Sort>("new");
  const list = useRef<HTMLDivElement>(null);
  const searching = !!s.query.q.trim();
  // The search runs over the library (the top bar's box); the list keeps its hits, best first unless sorted otherwise.
  useEffect(() => { runTopicSearch(); }, [s.D, s.hidden, s.query.kind, s.query.q, s.query.target, s.topicK]);
  useEffect(() => { setSort(now => (searching ? "relevance" : now === "relevance" ? "new" : now)); }, [searching]);
  const hitOf = useMemo(() => (s.hits ? new Map(s.hits.map((h, i) => [h.id, { h, i }])) : null), [s.hits]);

  // The papers the page is limited to, before the search and the chips
  const inScope = useCallback((id: string) => isShown(id) && (!inSet || inSet.has(id)) && (!onlyIds || onlyIds.has(id)),
    [s.D, s.hidden, inSet, onlyIds]);  // isShown reads the hidden types from the store
  const counts = useMemo(() => countPapers(s.D, id => inScope(id) && (!hitOf || hitOf.has(id)) && passes(s.L, s.D.papers[id], s.f)),
    [s.D, s.L, s.f, inScope, hitOf]);
  // The node's papers before the chip filters (the chips count within them), then after them.
  const { base, baseAlso, typed } = useMemo(() => {
    const base: Entry[] = [], baseAlso: Entry[] = [];
    let typed = 0;
    for (const [id, p] of Object.entries(s.D.papers)) {
      if (!inScope(id)) continue;
      const m = membership(p, s.sel);
      if (!m) continue;
      if (hitOf && !hitOf.has(id)) { typed++; continue; }
      (m === "main" ? base : baseAlso).push([id, p]);
    }
    return { base, baseAlso, typed };
  }, [s.D, s.sel, inScope, hitOf]);
  const listed = useMemo(() => [...base, ...baseAlso], [base, baseAlso]);
  const { main, also } = useMemo(() => {
    const cmp = (a: Entry, b: Entry) => sort === "relevance" ? (hitOf?.get(a[0])?.i ?? 0) - (hitOf?.get(b[0])?.i ?? 0) : COMPARE[sort](a[1], b[1]);
    return { main: base.filter(([, p]) => passes(s.L, p, s.f)).sort(cmp), also: baseAlso.filter(([, p]) => passes(s.L, p, s.f)).sort(cmp) };
  }, [base, baseAlso, s.L, s.f, sort, hitOf]);
  const sections = useMemo(() => {
    if (!s.group) return [["", main]] as [string, Entry[]][];
    const by = new Map<string, Entry[]>();
    for (const e of main) for (const g of groupsOf(s.L, e[1], s.group)) { const es = by.get(g); if (es) es.push(e); else by.set(g, [e]); }
    return sectionOrder(s.L, s.group, [...by.keys()], by).map(g => [g, by.get(g)!] as [string, Entry[]]);
  }, [main, s.group, s.L]);

  useEffect(() => { list.current?.scrollTo({ top: 0 }); }, [s.sel]);

  const definition = nodeAt(s.D.topic_tree, s.sel)?.definition;
  const crumbs = [[], ...s.sel.map((_, i) => s.sel.slice(0, i + 1))];
  const inNode = s.sel[0] === UNASSIGNED ? undefined : s.sel.join(SEP) || undefined;
  const hiddenNames = hiddenTypeNames();
  const chipped = base.length - main.length;
  // a method the list is grouped or filtered by shows on each row with its variant ('Mellor-Yamada · level 2.5')
  const shownMethods = (section: string) => [...(s.group === "method" ? [section] : []), ...(s.f.method ?? [])].join("\n") || undefined;
  const row = (hideMain: boolean, methods?: string) => ([id, p]: Entry) =>
    <PaperRow key={id} id={id} p={p} L={s.L} tree={s.D.topic_tree} inNode={inNode} hideMain={hideMain} on={id === s.selected} picked={picked.has(id)}
      hit={hitOf?.get(id)?.h} inbox={s.inbox.ids.has(id) ? s.inbox.name : undefined}
      project={s.project?.ids?.has(id) ? s.project.name : undefined} bookmark={s.bookmark?.ids?.has(id) ? s.bookmark.name : undefined}
      methods={methods} />;

  return (
    <main className={`topics-page${side ? " side-open" : ""}`}>
      {side && <TopicTree counts={counts} listed={main.length + also.length} onClose={() => setSide(false)} />}
      {side && <div className="scrim" onClick={() => setSide(false)} aria-hidden="true" />}
      <div className="paper-list" ref={list}>
        <header className="list-head">
          {s.set && (
            <div className="list-set">
              <span>{T.topics.set_only}<b>{s.set.label}</b> <span className="faint">· {s.set.ids.length}</span></span>
              <Help>{rich(T.topics.set_help)}</Help>
              <span className="grow" />
              <button className="link" onClick={showMapPage}>{T.topics.back_to_map}</button>
              <button className="icon small" aria-label={T.topics.show_all} title={T.topics.show_all} onClick={clearPaperSet}>×</button>
            </div>
          )}
          <div className="list-crumbs">
            {!side && <button className="tree-btn" onClick={() => setSide(true)} aria-label={T.topics.show}>
              <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 4h11M2.5 8h11M2.5 12h11" /></svg>{T.topics.title}
            </button>}
            <nav aria-label={T.topics.open_topic}>
              {crumbs.map((c, i) => (
                <span key={i}>
                  {i > 0 && <span className="sep">›</span>}
                  {i === crumbs.length - 1 ? <b>{i ? c[i - 1] : T.topics.all_papers}</b>
                    : <button className="link" onClick={() => showTopics(c)}>{i ? c[i - 1] : T.topics.all_papers}</button>}
                </span>
              ))}
            </nav>
          </div>
          {definition && <p className="list-def">{definition}</p>}
          <FilterBar base={listed} />
          <div className="list-tools">
            <span className="list-count">
              {fmt(T.topics.count, { n: main.length, papers: plural(main.length, T.word.paper) })}
              {also.length > 0 && fmt(T.topics.tagged_count, { n: also.length })}
              {(chipped > 0 || typed > 0) && <span className="faint">{fmt(T.topics.filtered_out, { n: chipped + typed })}</span>}
              {searching && <span className="faint"> · {s.note || (s.hits ? fmt(s.query.kind === "words" ? T.topics.matching : T.topics.closest, { q: s.query.q.trim() }) : "")}</span>}
              {searching && <button className="link" onClick={() => setTopicQuery({ q: "" })}>{T.topics.clear_search}</button>}
              {hiddenNames.length > 0 && <span className="faint">{fmt(T.topics.hidden_types, { types: hiddenNames.join(", ") })}</span>}
            </span>
            {(anyNew || marked.length > 0) && (
              <select value={only} onChange={e => setOnly(e.target.value as typeof want)} aria-label={T.topics.only_label}>
                <option value="">{T.topics.all_papers}</option>
                {anyNew && <option value="new">{T.new.only}</option>}
                {marked.map(k => <option key={k} value={k}>{fmt(T.topics.only_list, { name: s[k]!.name })}</option>)}
              </select>
            )}
            {searching && s.query.kind === "meaning" && (
              <select value={s.topicK} onChange={e => setTopicQuery({ topicK: +e.target.value })} aria-label={T.topics.keep}>
                {TOP_KS.map(k => <option key={k} value={k}>{fmt(T.topics.best_n, { n: k })}</option>)}
              </select>
            )}
            <select value={s.group} onChange={e => setTopicGroup(e.target.value as Group)} aria-label={T.topics.group_label}>
              {(Object.keys(GROUPS) as Group[]).filter(g => g !== "subtopic" || s.sel.length < 3).map(g => (
                <option key={g} value={g}>{g ? fmt(T.topics.group_by, { name: GROUPS[g].toLowerCase() }) : GROUPS[g]}</option>
              ))}
            </select>
            <select value={sort} onChange={e => setSort(e.target.value as Sort)} aria-label={T.topics.sort_label}>
              {(Object.keys(SORTS) as Sort[]).filter(k => k !== "relevance" || searching).map(k => <option key={k} value={k}>{SORTS[k]}</option>)}
            </select>
          </div>
        </header>
        <Overview base={listed} />
        {main.length === 0 && also.length === 0 && (
          <p className="list-empty">{chipped + typed ? T.topics.no_match : fmt(T.topics.empty, { name: selectionName(s.sel) })}</p>
        )}
        {sections.map(([name, entries]) => (
          <section key={name || "all"}>
            {name && <h3 className="list-sub">{name} <span className="faint">· {entries.length}</span></h3>}
            <ul className="papers">{entries.map(row(s.group === "subtopic", shownMethods(name)))}</ul>
          </section>
        ))}
        {also.length > 0 && (
          <>
            <h3 className="list-sub">
              {T.topics.tagged_here} <span className="faint">· {T.topics.tagged_here_note}</span>
            </h3>
            <ul className="papers">{also.map(row(false, shownMethods("")))}</ul>
          </>
        )}
        <PickedBar />
      </div>
    </main>
  );
}
