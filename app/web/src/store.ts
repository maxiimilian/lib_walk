import { create } from "zustand";
import { useShallow } from "zustand/react/shallow";
import {
  addToList, ApiError, createList, fetchLists, inboxItems, listItems, saveClusters, semanticSearch, unexpectedNeighbours, type Data,
  type ListKind, type Pair, type PaperList,
} from "./api";
import { buildLabels, type Labels } from "./lib/labels";
import { computeModel, HIDDEN, levelsOf, type Crumb, type Mode, type Model } from "./lib/model";
import { keywordSearch, semanticHits, type Hit } from "./lib/search";
import { type FilterKey, type Filters, type Group } from "./lib/topics";
import { T, fmt } from "./text";

export type Query =
  | { kind: "words" | "meaning"; q: string }
  | { kind: "similar"; paper: string }
  | { kind: "list"; ids: string[]; note: string; own?: boolean };  // papers put on the map by the assistant, or (own) by the app; kept across facets
export type Result = Hit;
/** Asks the map to show these papers (null: the open group) */
export type ViewRequest = { seq: number; ids: string[] | null; closeUp?: boolean };
export type Panel = "clusters" | "neighbours" | "results";  // shown or not (the legend shows while coloring)
/** Panels that fold to their header (components/Panel.tsx) */
export type FoldId = "clusters" | "results" | "legend" | "picked" | "hints";
/** The highlighted project or bookmark list; ids: its papers here, null while loading */
export type ActiveList = PaperList & { ids: Set<string> | null };
export const LIST_KINDS: ListKind[] = ["project", "bookmark"];
/** The map, the topic tree with a plain list of papers, the editor of the topic tree, or the library's status */
export type Page = "map" | "topics" | "status";

type State = {
  D: Data | null;
  L: Labels;
  error: string;
  page: Page;
  topicSel: string[];  // the open node of the topic tree, see lib/topics.ts
  topicFilters: Filters; topicGroup: Group;  // the list's filters and sections; kept when the node changes
  topicSet: { label: string; ids: string[] } | null;  // a group of the map whose papers alone the list shows
  topicQuery: TopicQuery; topicHits: Hit[] | null; topicNote: string; topicK: number;  // the Topics page's search
  // clustering
  facet: string; mode: Mode; levels: string[]; path: Crumb[];
  perLevel: number; minSize: number; threshold: number | null; gravity: number;
  // coloring and highlighting
  colorBy: string; legendCat: number | null; focus: number; hoverCluster: number;
  hiddenTypes: string[];
  // papers
  selected: string | null; partner: string | null; dialog: boolean;  // the open paper
  picked: string[];  // papers the user selected (Cmd/Ctrl+click), for the assistant; remembered in this browser
  // search
  query: Query; results: Result[] | null; searchNote: string; expand: boolean; topK: number;
  bridges: Pair[] | null; bridgesNote: string;
  panels: Record<Panel, boolean>;
  folded: Partial<Record<FoldId, boolean>>;  // remembered in this browser
  view: ViewRequest;
  saveNote: string;
  // LLM names of flat clusters by membership (lib/clusterNames.ts), and whether the server's LLM answers
  llmNames: Record<string, string>; llmUnnamed: Record<string, true>;  // the second: not in the server's cache either
  naming: { busy: boolean; note: string };  // the LLM naming groups (the assistant's choice), and how the last try went
  // Your lists in Zotero (collections under zotero.projects_root and bookmarks_root), and the highlighted one of each kind
  lists: Record<ListKind, { available: boolean; reason: string; root: string; list: PaperList[] }>;
  project: ActiveList | null; bookmark: ActiveList | null;
  // Papers of zotero.inbox_collection, marked as new: `ids` papers, `items` Zotero items (some may have no paper here)
  inbox: { name: string; reason: string; ids: Set<string>; items: string[] };
  markNew: boolean;  // a star on the map at them
};

const FOLD_KEY = "folded-panels";
function storedFolds(): Partial<Record<FoldId, boolean>> {
  try { const v = JSON.parse(localStorage.getItem(FOLD_KEY) ?? "null"); if (v && typeof v === "object") return v; } catch { /* no storage */ }
  return {};
}

const PICKS_KEY = "picked-papers";
function storedPicks(): string[] {
  try { const v = JSON.parse(localStorage.getItem(PICKS_KEY) ?? "null"); if (Array.isArray(v)) return v.map(String); } catch { /* no storage */ }
  return [];
}

const TYPES_KEY = "hidden-item-types";
function storedHiddenTypes(): string[] {
  try { const v = JSON.parse(localStorage.getItem(TYPES_KEY) ?? "null"); if (Array.isArray(v)) return v; } catch { /* no storage */ }
  return ["book"];  // books are long and broad, so they start hidden
}

export const DEFAULT_LEVELS: string[] = [];  // drill-down splits by the facet's own clusters until levels are added

const initial: State = {
  D: null, L: {}, error: "", page: "map", topicSel: [], topicFilters: {}, topicGroup: "", topicSet: null,
  topicQuery: { kind: "words", q: "", target: "all" }, topicHits: null, topicNote: "", topicK: 50,
  facet: "", mode: "drill", levels: DEFAULT_LEVELS, path: [],
  perLevel: 6, minSize: 5, threshold: null, gravity: 0,
  colorBy: "", legendCat: null, focus: -1, hoverCluster: -1, hiddenTypes: storedHiddenTypes(),
  selected: null, partner: null, dialog: false, picked: storedPicks(),
  query: { kind: "meaning", q: "" }, results: null, searchNote: "", expand: true, topK: 20,
  bridges: null, bridgesNote: "",
  // On a phone the cluster list would cover half the map, so it starts closed there.
  panels: { clusters: typeof window === "undefined" || window.innerWidth >= 760, neighbours: false, results: false },
  folded: storedFolds(),
  view: { seq: 0, ids: null },
  saveNote: "",
  llmNames: {}, llmUnnamed: {}, naming: { busy: false, note: "" },
  lists: { project: { available: false, reason: "", root: "", list: [] }, bookmark: { available: false, reason: "", root: "", list: [] } },
  project: null, bookmark: null, inbox: { name: "", reason: "", ids: new Set(), items: [] }, markNew: true,
};

export const useStore = create<State>(() => initial);
const set = useStore.setState, get = useStore.getState;

// ---------- the model on screen, recomputed only when its inputs change ----------
let cache: { deps: unknown[]; model: Model } | null = null;
export function getModel(s: State = get()): Model | null {
  if (!s.D || !s.facet) return null;
  const deps = [s.D, s.L, s.facet, s.mode, s.levels, s.path, s.perLevel, s.minSize, s.threshold, s.colorBy, s.hiddenTypes];
  if (cache && cache.deps.every((d, i) => d === deps[i])) return cache.model;
  const model = computeModel(s.D, s.L, s);
  cache = { deps, model };
  return model;
}
export const useModel = () => useStore(useShallow(s => ({ m: getModel(s) }))).m;

export const showTopics = (topicSel: string[] = get().topicSel) => set({ page: "topics", topicSel });
export const showStatus = () => set({ page: "status", dialog: false });
/** Pick or drop one value of a filter; `only` replaces the kind's values (the overview table's cells). */
export function toggleTopicFilter(key: FilterKey, value: string) {
  const f = get().topicFilters, now = f[key] ?? [];
  set({ topicFilters: { ...f, [key]: now.includes(value) ? now.filter(v => v !== value) : [...now, value] } });
}
export const setTopicFilters = (topicFilters: Filters) => set({ topicFilters });
export const setTopicGroup = (topicGroup: Group) => set({ topicGroup });
/** The Topics page listing only these papers (a group of the map), from the whole tree and without filters. */
export const showPaperSet = (label: string, ids: string[]) =>
  set({ page: "topics", topicSel: [], topicFilters: {}, topicSet: { label, ids }, dialog: false });
export const clearPaperSet = () => set({ topicSet: null });

/** The Topics page's search: keyword (the default there) or semantic, which ranks by a facet, what papers contribute
 * or all of them (target), and keeps the best topicK. The list then shows the hits within the open node. */
export type TopicQuery = { kind: "words" | "meaning"; q: string; target: string };
export function setTopicQuery(patch: Partial<TopicQuery> & { topicK?: number }) {
  const { topicK, ...q } = patch;
  set(s => ({ topicQuery: { ...s.topicQuery, ...q }, topicK: topicK ?? s.topicK }));  // the Topics page runs the search
}
let topicSeq = 0;
export async function runTopicSearch() {
  const s = get(), Q = s.topicQuery, seq = ++topicSeq;
  if (!s.D || !Q.q.trim()) { set({ topicHits: null, topicNote: "" }); return; }
  if (Q.kind === "words") {
    const topicHits = keywordSearch(s.D, Object.keys(s.D.papers).filter(id => isShown(id, s)), Q.q);
    set({ topicHits, topicNote: "" });
    return;
  }
  set({ topicNote: T.notes.searching });
  try {
    const r = await semanticSearch(Q.target, { q: Q.q, expand: s.expand });
    if (seq !== topicSeq) return;
    const st = get();
    set({ topicHits: semanticHits(st.D!, r, Q.q, id => isShown(id, st)).slice(0, st.topicK),
      topicNote: r.query && r.query !== Q.q ? fmt(T.notes.searched_for, { query: r.query }) : "" });
  } catch (e) {
    if (seq !== topicSeq) return;
    set({ topicHits: null, topicNote: e instanceof ApiError && e.status === 503 ? T.notes.model_loading : T.notes.search_failed });
  }
}

export function showMapPage() {
  set({ page: "map" });
  showOpenGroup();
}

export const showOpenGroup = () => set(s => ({ view: { seq: s.view.seq + 1, ids: null } }));
const showPapers = (ids: string[], closeUp = false) => set(s => ({ view: { seq: s.view.seq + 1, ids, closeUp } }));

// ---------- distance cuts remembered in this browser: the whole map's per facet, and each opened group's ----------
const CUTS_KEY = "group-cuts", MAX_CUTS = 300;
let groupCuts: Record<string, number> = {};  // by groupCutKey, oldest first
try { groupCuts = JSON.parse(localStorage.getItem(CUTS_KEY) ?? "{}") ?? {}; } catch { /* no storage */ }
/** A group by its facet and papers (rows of the facet), so it is found again however it was reached; null: the whole map. */
function groupCutKey(facet: string, members: number[] | null) {
  if (!members) return `${facet}:all`;
  let h = 2166136261;
  for (const i of [...members].sort((a, b) => a - b)) { h ^= i; h = Math.imul(h, 16777619); }
  return `${facet}:${members.length}:${(h >>> 0).toString(16)}`;
}
function rememberCut(s: State, threshold: number | null) {
  if (s.mode !== "flat") return;
  const key = groupCutKey(s.facet, s.path.at(-1)?.members ?? null);
  delete groupCuts[key];
  if (threshold !== null) groupCuts[key] = threshold;
  const keys = Object.keys(groupCuts);
  keys.slice(0, Math.max(0, keys.length - MAX_CUTS)).forEach(k => delete groupCuts[k]);
  try { localStorage.setItem(CUTS_KEY, JSON.stringify(groupCuts)); } catch { /* no storage: kept until the page reloads */ }
}

/** The distance last set for the facet's whole map (members null) or for one of its groups; null: the default. */
export const savedCut = (facet: string, members: number[] | null): number | null => groupCuts[groupCutKey(facet, members)] ?? null;

/** Closes every opened group. A distance cut goes back to the distance of the whole map, which its first group kept. */
const closeGroups = (s: State) => ({ path: [] as Crumb[], threshold: s.path[0]?.cut !== undefined ? s.path[0].cut : s.threshold });

// ---------- actions ----------
export function init(D: Data) {
  const facet = D.facet_order.find(f => D.facets[f])!;
  set(s => ({ D, L: buildLabels(D), facet, threshold: savedCut(facet, null), picked: s.picked.filter(id => D.papers[id]) }));
  showOpenGroup();
  loadLists();
  watchInbox();
}

// ---------- the selection: papers picked with Cmd/Ctrl+click or Shift+drag, to add to a list or ask the assistant about ----------
function setPicked(picked: string[]) {
  try { localStorage.setItem(PICKS_KEY, JSON.stringify(picked)); } catch { /* no storage */ }
  set({ picked });
}
/** Select a paper, or drop it from the selection. */
export const togglePicked = (id: string) => {
  const now = get().picked;
  setPicked(now.includes(id) ? now.filter(x => x !== id) : [...now, id]);
  if (!now.includes(id) && get().folded.picked) toggleFold("picked", false);
};
/** Select all of these papers, or, if all are selected already, drop them. */
export function togglePickedMany(ids: string[]) {
  const now = get().picked, all = ids.every(id => now.includes(id));
  setPicked(all ? now.filter(x => !ids.includes(x)) : [...now, ...ids.filter(id => !now.includes(id))]);
}
/** Add these papers to the selection (a box drawn on the map). */
export function addPicked(ids: string[]) {
  if (!ids.length) return;
  setPicked([...new Set([...get().picked, ...ids])]);
  if (get().folded.picked) toggleFold("picked", false);
}
export const clearPicked = () => setPicked([]);
export const showPicked = () => showPapers(get().picked);
/** A click on a paper in a list or on the map: with Cmd or Ctrl it selects the paper, otherwise opens it. */
export function clickPaper(e: { metaKey: boolean; ctrlKey: boolean }, id: string, open: () => void) {
  if (e.metaKey || e.ctrlKey) togglePicked(id); else open();
}

// ---------- new papers: what the Zotero inbox collection holds now ----------
const INBOX_EVERY = 15_000;  // ms between looks while the page is on screen

async function loadInbox() {
  const D = get().D;
  if (!D || document.hidden) return;
  try {
    const r = await inboxItems(), now = get().inbox, reason = r.reason ?? "";
    if (r.name === now.name && reason === now.reason && r.items.join() === now.items.join()) return;  // nothing to redraw
    const keys = new Set(r.items);
    const ids = new Set(Object.keys(D.papers).filter(id => keys.has(D.papers[id].zotero_key)));
    set({ inbox: { name: r.name, reason, ids, items: r.items } });
  } catch { /* the server or Zotero is out of reach: the marks stay as they were */ }
}
let watching = false;
/** Keeps the marks in step with Zotero: at once when the page comes back on screen, else every few seconds. */
function watchInbox() {
  loadInbox();
  if (watching) return;
  watching = true;
  setInterval(loadInbox, INBOX_EVERY);
  document.addEventListener("visibilitychange", loadInbox);
  window.addEventListener("focus", loadInbox);
}

// ---------- your lists in Zotero: paper projects and bookmarks ----------
const LIST_KEYS: Record<ListKind, string> = { project: "highlight-project", bookmark: "highlight-bookmark" };  // per browser
const setActive = (kind: ListKind, active: ActiveList | null) => set(kind === "project" ? { project: active } : { bookmark: active });

/** The lists of both kinds; reselects the ones this browser had highlighted. */
export const loadLists = () => Promise.all(LIST_KINDS.map(async kind => {
  const put = (x: State["lists"][ListKind]) => set(s => ({ lists: { ...s.lists, [kind]: x } }));
  try {
    const r = await fetchLists(kind);
    put({ available: r.available, reason: r.reason ?? "", root: r.root, list: r.lists });
    let saved: string | null = null;
    try { saved = localStorage.getItem(LIST_KEYS[kind]); } catch { /* no storage */ }
    if (saved && r.lists.some(x => x.key === saved)) await selectList(kind, saved);
  } catch {
    put({ available: false, reason: T.notes.no_answer, root: "", list: [] });
  }
}));

/** Highlight a list's papers (null: none); remembered in this browser. */
export async function selectList(kind: ListKind, key: string | null) {
  try { if (key) localStorage.setItem(LIST_KEYS[kind], key); else localStorage.removeItem(LIST_KEYS[kind]); } catch { /* no storage */ }
  const x = get().lists[kind].list.find(x => x.key === key);
  if (!x) { setActive(kind, null); return; }
  setActive(kind, { ...x, ids: null });
  try {
    const { items } = await listItems(kind, x.key);
    if (get()[kind]?.key === x.key) setActive(kind, { ...x, ids: papersOf(items) });
  } catch { /* its papers stay unmarked; Reload in the menu asks again */ }
}

/** The papers here of these Zotero items: every attachment of an item. */
function papersOf(items: string[]) {
  const keys = new Set(items), D = get().D!;
  return new Set(Object.keys(D.papers).filter(id => keys.has(D.papers[id].zotero_key)));
}

/** Add papers to the highlighted list of a kind in Zotero; how many are in it now and how many are not. */
export async function addPapers(kind: ListKind, papers: string[]): Promise<{ added: number; failed: number }> {
  const x = get()[kind];
  if (!x) return { added: 0, failed: papers.length };
  const inside = papersOf((await addToList(kind, x.key, papers)).items), now = get()[kind];
  if (now?.key === x.key && now.ids) setActive(kind, { ...now, ids: new Set([...now.ids, ...inside]) });
  const added = papers.filter(id => inside.has(id)).length;
  return { added, failed: papers.length - added };
}

/** Make a new bookmark list in Zotero and highlight it. */
export async function newBookmarkList(name: string) {
  const made = await createList(name), b = get().lists.bookmark;
  if (!b.list.some(x => x.key === made.key)) {
    const list = [...b.list, made].sort((p, q) => p.name.localeCompare(q.name));
    set(s => ({ lists: { ...s.lists, bookmark: { ...b, list } } }));
  }
  await selectList("bookmark", made.key);
}

export function setFacet(facet: string) {
  const s = get();
  if (facet === s.facet || !s.D) return;
  // Each facet has its own distance: the one last set there, else its default.
  set({
    facet, path: [], focus: -1, legendCat: null, partner: null, bridges: null, bridgesNote: "",
    colorBy: s.colorBy === facet ? "" : s.colorBy, threshold: savedCut(facet, null),
  });
  if (s.query.kind !== "words") runSearch(); else refreshWordSearch();
  showOpenGroup();
}

/** The two modes open groups differently, so switching closes them. */
export function setMode(mode: Mode) {
  const s = get();
  if (mode === s.mode) return;
  set({ mode, ...closeGroups(s), focus: -1 });
  showOpenGroup();
}
export function setLevels(levels: string[]) {
  set({ levels, path: [], focus: -1 });
  showOpenGroup();
}
/** Show or hide papers of one item type everywhere; remembered in this browser. */
export function toggleType(key: string) {
  const s = get(), hiddenTypes = s.hiddenTypes.includes(key) ? s.hiddenTypes.filter(t => t !== key) : [...s.hiddenTypes, key];
  try { localStorage.setItem(TYPES_KEY, JSON.stringify(hiddenTypes)); } catch { /* no storage */ }
  set({ hiddenTypes, ...closeGroups(s), focus: -1, legendCat: null });
  if (s.query.kind === "words") refreshWordSearch(); else runSearch();
  showOpenGroup();
}
/** The papers marked as new, without hidden item types. */
export const newPapers = (s: State = get()) => [...s.inbox.ids].filter(id => isShown(id, s));
export const isShown = (id: string, s: State = get()) => !!s.D && !s.hiddenTypes.includes(s.D.papers[id].type_group);

export function setSetting(patch: Partial<Pick<State, "perLevel" | "minSize" | "threshold" | "gravity" | "expand" | "topK">>) {
  if (patch.threshold !== undefined) rememberCut(get(), patch.threshold);
  set(patch);
}

/** A click on a group: in a distance cut it zooms to the group (again: back), in a top-down split it opens it. */
export function openCluster(k: number) {
  const m = getModel(), s = get();
  if (!m) return;
  if (s.mode === "flat") {
    const focus = s.focus === k ? -1 : k;
    set({ focus });
    if (focus < 0) showOpenGroup(); else showPapers(m.clusters[k].members.map(i => m.F.ids[i]));
    return;
  }
  splitCluster(k);
}
/** Open a group: the map shows only its papers, split again (a distance cut at a distance of its own). */
export function splitCluster(k: number) {
  const m = getModel(), s = get();
  if (!m) return;
  const c = m.clusters[k];
  if (c.members.length < 2) return;
  const crumb: Crumb = { name: c.name, short: c.short, members: c.members };
  if (s.mode === "flat") crumb.cut = s.threshold;
  // A distance cut starts the group at the distance it had last time, else at its default.
  const threshold = savedCut(s.facet, c.members);
  set({ path: [...s.path, crumb], focus: -1, hoverCluster: -1, ...(s.mode === "flat" ? { threshold } : {}) });
  showOpenGroup();
}
export function goUp(level: number) {
  const s = get();
  if (level >= s.path.length) return;
  const cut = s.path[level].cut;
  set({ path: s.path.slice(0, level), focus: -1, ...(cut !== undefined ? { threshold: cut } : {}) });
  showOpenGroup();
}
/** Esc on the map, or a click on its empty part while a group is open or picked out: unfocus, then go up a level, then show everything. */
export function back() {
  const s = get();
  if (s.focus >= 0) { set({ focus: -1 }); showOpenGroup(); }
  else if (s.path.length) goUp(s.path.length - 1);
  else showOpenGroup();
}
export const showAll = () => { set({ focus: -1 }); if (get().path.length) goUp(0); else showOpenGroup(); };

export function setColorBy(colorBy: string) {
  set(s => ({ colorBy, legendCat: null, bridges: null, bridgesNote: "", partner: null,
    panels: { ...s.panels, neighbours: false }, folded: { ...s.folded, legend: false } }));
}
export const setLegendCat = (c: number | null) => set(s => ({ legendCat: s.legendCat === c ? null : c }));
export const setHoverCluster = (k: number) => set({ hoverCluster: k });
export const togglePanel = (p: Panel, open?: boolean) => set(s => ({ panels: { ...s.panels, [p]: open ?? !s.panels[p] } }));
/** Fold a panel to its header, or unfold it; remembered in this browser. */
export function toggleFold(id: FoldId, folded?: boolean) {
  const next = { ...get().folded, [id]: folded ?? !get().folded[id] };
  try { localStorage.setItem(FOLD_KEY, JSON.stringify(next)); } catch { /* no storage */ }
  set({ folded: next });
}
const unfoldResults = () => { if (get().folded.results) toggleFold("results", false); };  // new results are shown

/** Select a paper and show its details; opens the whole facet if the paper is outside the open group. */
export function openPaper(id: string, opts: { zoom?: boolean; partner?: string | null } = {}) {
  const m = getModel(), s = get();
  if (!m) return;
  const row = m.F.row.get(id);
  if (row !== undefined && m.labels[row] === HIDDEN) set(closeGroups(s));
  if (s.focus >= 0 && row !== undefined && m.labels[row] !== s.focus) set({ focus: -1 });
  set({ selected: id, partner: opts.partner ?? null, dialog: true });
  if (opts.zoom) showPapers(opts.partner ? [id, opts.partner] : [id], !opts.partner);
}
export const closeDialog = () => set({ dialog: false });
export function showOnMap(id: string) {
  set({ dialog: false, selected: id, page: "map" });
  const m = getModel();
  const row = m?.F.row.get(id);
  if (m && row !== undefined && m.labels[row] === HIDDEN) set(closeGroups(get()));
  showPapers([id], true);
}

/** A list of papers from the assistant, or (own) from the app itself: shown like search results and circled on the map. Takes attachment or Zotero item keys. */
export function showPaperList(ids: string[], note: string, own = false) {
  const s = get(), m = getModel();
  if (!s.D || !m) return { shown: 0, missing: ids };
  const byItem = new Map<string, string>();
  for (const [id, p] of Object.entries(s.D.papers)) if (!byItem.has(p.zotero_key)) byItem.set(p.zotero_key, id);
  const known = [...new Set(ids.flatMap(raw => { const id = s.D!.papers[raw] ? raw : byItem.get(raw); return id ? [id] : []; }))];
  const found = known.filter(id => m.F.row.has(id) && isShown(id, s));
  const missing = ids.filter(raw => !found.includes(raw) && !found.includes(byItem.get(raw) ?? ""));
  searchSeq++;
  if (found.some(id => m.labels[m.F.row.get(id)!] === HIDDEN)) set({ ...closeGroups(s), focus: -1 });
  set(st => ({ page: "map", query: { kind: "list", ids: known, note, own }, panels: { ...st.panels, results: true, clusters: st.panels.clusters && !narrow() } }));
  unfoldResults();
  refreshList();
  if (found.length) showPapers(found);
  return { shown: found.length, missing };
}

// ---------- search ----------
let searchSeq = 0;
function refreshWordSearch() {
  const s = get(), q = s.query.kind === "words" ? s.query.q.trim().toLowerCase() : "";
  if (!s.D || !q) { set({ results: null, searchNote: "" }); return; }
  const results = keywordSearch(s.D, s.D.facets[s.facet].ids.filter(id => isShown(id, s)), q);
  set({ results, searchNote: `${results.length} papers match` });
}

/** The assistant's list, restricted to the papers on this facet's map. */
function refreshList() {
  const s = get(), Q = s.query;
  if (!s.D || Q.kind !== "list") return;
  const F = s.D.facets[s.facet];
  const results = Q.ids.filter(id => F.row.has(id) && isShown(id, s)).map(id => ({ id, score: null, why: [] }));
  const off = Q.ids.length - results.length;
  set({ results, searchNote: Q.note + (off ? ` (${off} of ${Q.ids.length} not on this map)` : "") });
}

const narrow = () => window.innerWidth < 760;

export function setQuery(query: Query) {
  set(s => ({ query, panels: { ...s.panels, results: true, clusters: s.panels.clusters && !narrow() } }));
  unfoldResults();
  runSearch();
}

export async function runSearch() {
  const s = get(), Q = s.query, seq = ++searchSeq;
  if (Q.kind === "words") { refreshWordSearch(); return; }
  if (Q.kind === "list") { refreshList(); return; }
  if (Q.kind === "meaning" && !Q.q.trim()) { set({ results: null, searchNote: "" }); return; }
  set({ searchNote: T.notes.searching });
  try {
    const r = await semanticSearch(s.facet, Q.kind === "similar" ? { paper: Q.paper } : { q: Q.q, expand: s.expand });
    if (seq !== searchSeq) return;
    const results = semanticHits(s.D!, r, Q.kind === "meaning" ? Q.q : null, id => (Q.kind !== "similar" || id !== Q.paper) && isShown(id))
      .slice(0, get().topK);
    const name = get().D!.facet_names[s.facet].toLowerCase();
    set({ results, searchNote: r.query && Q.kind === "meaning" && r.query !== Q.q ? fmt(T.notes.searched_facet_for, { facet: name, query: r.query }) : fmt(T.notes.closest_by, { facet: name }) });
  } catch (e) {
    if (seq !== searchSeq) return;
    const status = e instanceof ApiError ? e.status : 0;
    set({ results: null, searchNote: status === 503 ? T.notes.model_loading
      : status === 404 ? T.notes.no_summary : T.notes.search_failed });
  }
}

export function findSimilar(id: string, facet: string) {
  set({ dialog: false, page: "map" });
  setFacet(facet);
  setQuery({ kind: "similar", paper: id });
}
export const clearSearch = () => { searchSeq++; set(s => ({ query: { kind: s.query.kind === "meaning" ? "meaning" : "words", q: "" }, results: null, searchNote: "" })); };

// ---------- unexpected neighbours ----------
export async function loadNeighbours() {
  const s = get(), facet = s.facet, other = s.colorBy;
  set(st => ({ bridgesNote: T.notes.searching, bridges: null, panels: { ...st.panels, neighbours: true } }));
  try {
    const bridges = await unexpectedNeighbours(facet, other);
    if (get().facet === facet && get().colorBy === other) set({ bridges, bridgesNote: "" });
  } catch {
    set({ bridgesNote: T.notes.search_failed });
  }
}

// ---------- saving ----------
export async function save() {
  const s = get(), m = getModel();
  if (!m || !s.D) return;
  const clusters = Object.fromEntries(m.F.ids.flatMap((id, i) => {
    const k = m.labels[i];
    return k < -1 ? [] : [[id, k < 0 ? -1 : m.clusters[k].name]];  // only the open group's papers
  }));
  const common = { facet: s.facet, mode: s.mode, hidden_types: s.hiddenTypes, levels: levelsOf(s.D, s.L, s), parent: s.path.at(-1)?.name ?? null, min_size: s.minSize };
  const body = s.mode === "drill"
    ? { ...common, clusters_per_level: s.perLevel, clusters }
    : { ...common, threshold: m.threshold, clusters };
  set({ saveNote: T.notes.saving });
  try { set({ saveNote: await saveClusters(body) }); } catch (e) { set({ saveNote: (e as Error).message }); }
}
