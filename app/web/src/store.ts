// What the app shows and what one can do with it: the state (zustand) and the actions that change it. Zotero's lists and
// inbox are in zotero.ts, the assistant's conversation in assistant/chat.ts.
import { create } from "zustand";
import { useShallow } from "zustand/react/shallow";
import { ApiError, saveClusters, semanticSearch, unexpectedNeighbours, type Data, type ListKind, type Pair, type PaperList } from "./api";
import { fnv } from "./lib/hash";
import { buildLabels, type Labels } from "./lib/labels";
import { computeModel, HIDDEN, idsOf, levelsOf, type Crumb, type Mode, type Model } from "./lib/model";
import { keywordSearch, semanticHits, type Hit } from "./lib/search";
import { paperId } from "./lib/slug";
import { loadJson, saveJson } from "./lib/storage";
import { type FilterKey, type Filters, type Group } from "./lib/topics";
import { narrow } from "./lib/ui";
import { T, fmt, plural } from "./text";

export type Query =
  | { kind: "words" | "meaning"; q: string }
  | { kind: "similar"; paper: string }
  | { kind: "list"; ids: string[]; note: string; own?: boolean };  // papers put on the map by the assistant, or (own) by the app; kept across facets
/** Asks the map to show these papers (null: the open group) */
export type ViewRequest = { seq: number; ids: string[] | null; closeUp?: boolean };
export type Panel = "clusters" | "neighbours" | "results";  // shown or not (the legend shows while coloring)
/** Panels that fold to their header (components/Panel.tsx) */
export type FoldId = "clusters" | "results" | "legend" | "picked" | "hints";
/** The highlighted project or bookmark list; ids: its papers here, null while loading */
export type ActiveList = PaperList & { ids: Set<string> | null };
/** An add to a list that can be undone: the Zotero items it put there, and the papers it was asked for. */
export type Added = PaperList & { kind: ListKind; items: string[]; papers: string[] };
export const LIST_KINDS: ListKind[] = ["project", "bookmark"];
/** The map, the topic tree with a list of papers, or the library's status */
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
  query: Query; results: Hit[] | null; searchNote: string; expand: boolean; topK: number;
  bridges: Pair[] | null; bridgesNote: string;
  panels: Record<Panel, boolean>;
  folded: Partial<Record<FoldId, boolean>>;  // remembered in this browser
  view: ViewRequest;
  saveNote: string;
  // LLM names of flat clusters by membership (lib/clusterNames.ts), and whether the server's LLM answers
  llmNames: Record<string, string>; llmUnnamed: Record<string, true>;  // the second: not in the server's cache either
  naming: { busy: boolean; note: string };  // the LLM naming groups (the assistant's choice), and how the last try went
  // Your lists in Zotero (zotero.ts; collections under zotero.projects_root and bookmarks_root), and the highlighted ones
  lists: Record<ListKind, { loaded: boolean; reason: string; list: PaperList[] }>;  // reason: why there are none to pick
  project: ActiveList | null; bookmark: ActiveList | null;
  adds: Added[];  // since the page was loaded, the latest last
  // Papers of zotero.inbox_collection, marked as new: `ids` papers, `items` Zotero items (some may have no paper here)
  inbox: { name: string; reason: string; ids: Set<string>; items: string[] };
  markNew: boolean;  // a star on the map at them
};

const FOLD_KEY = "folded-panels", PICKS_KEY = "picked-papers", TYPES_KEY = "hidden-item-types";  // in this browser

export const DEFAULT_LEVELS: string[] = [];  // drill-down splits by the facet's own clusters until levels are added

const initial: State = {
  D: null, L: {}, error: "", page: "map", topicSel: [], topicFilters: {}, topicGroup: "", topicSet: null,
  topicQuery: { kind: "words", q: "", target: "all" }, topicHits: null, topicNote: "", topicK: 50,
  facet: "", mode: "drill", levels: DEFAULT_LEVELS, path: [],
  perLevel: 6, minSize: 5, threshold: null, gravity: 0,
  colorBy: "", legendCat: null, focus: -1, hoverCluster: -1, hiddenTypes: loadJson(TYPES_KEY, ["book"]),  // books are long and broad, so they start hidden
  selected: null, partner: null, dialog: false, picked: loadJson<string[]>(PICKS_KEY, []),
  query: { kind: "meaning", q: "" }, results: null, searchNote: "", expand: true, topK: 20,
  bridges: null, bridgesNote: "",
  // On a phone the cluster list would cover half the map, so it starts closed there.
  panels: { clusters: !narrow(), neighbours: false, results: false },
  folded: loadJson(FOLD_KEY, {}),
  view: { seq: 0, ids: null },
  saveNote: "",
  llmNames: {}, llmUnnamed: {}, naming: { busy: false, note: "" },
  lists: { project: { loaded: false, reason: "", list: [] }, bookmark: { loaded: false, reason: "", list: [] } },
  project: null, bookmark: null, adds: [], inbox: { name: "", reason: "", ids: new Set(), items: [] }, markNew: true,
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
export const TOP_KS = [20, 50, 100, 200];  // how many hits of a semantic search the list can keep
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
    set({ topicHits: null, topicNote: searchError(e) });
  }
}
/** Why a semantic search gave nothing, for the user. */
function searchError(e: unknown) {
  const status = e instanceof ApiError ? e.status : 0;
  return status === 503 ? T.notes.model_loading : status === 404 ? T.notes.no_summary : T.notes.search_failed;
}

export function showMapPage() {
  set({ page: "map" });
  showOpenGroup();
}

export const showOpenGroup = () => set(s => ({ view: { seq: s.view.seq + 1, ids: null } }));
const showPapers = (ids: string[], closeUp = false) => set(s => ({ view: { seq: s.view.seq + 1, ids, closeUp } }));

// ---------- distance cuts remembered in this browser: the whole map's per facet, and each opened group's ----------
const CUTS_KEY = "group-cuts", MAX_CUTS = 300;
const groupCuts = loadJson<Record<string, number>>(CUTS_KEY, {});  // by groupCutKey, oldest first
/** A group by its facet and papers (rows of the facet), so it is found again however it was reached; null: the whole map. */
const groupCutKey = (facet: string, members: number[] | null) =>
  members ? `${facet}:${members.length}:${fnv([...members].sort((a, b) => a - b))}` : `${facet}:all`;
function rememberCut(s: State, threshold: number | null) {
  if (s.mode !== "flat") return;
  const key = groupCutKey(s.facet, s.path.at(-1)?.members ?? null);
  delete groupCuts[key];
  if (threshold !== null) groupCuts[key] = threshold;
  const keys = Object.keys(groupCuts);
  keys.slice(0, Math.max(0, keys.length - MAX_CUTS)).forEach(k => delete groupCuts[k]);
  saveJson(CUTS_KEY, groupCuts);
}

/** The distance last set for the facet's whole map (members null) or for one of its groups; null: the default. */
export const savedCut = (facet: string, members: number[] | null): number | null => groupCuts[groupCutKey(facet, members)] ?? null;

/** Closes every opened group. A distance cut goes back to the distance of the whole map, which its first group kept. */
const closeGroups = (s: State) => ({ path: [] as Crumb[], threshold: s.path[0]?.cut !== undefined ? s.path[0].cut : s.threshold });

// ---------- actions ----------
export function init(D: Data) {
  const facet = D.facet_order[0];
  set(s => ({ D, L: buildLabels(D), facet, threshold: savedCut(facet, null), picked: s.picked.filter(id => D.papers[id]) }));
  showOpenGroup();
}

// ---------- the selection: papers picked with Cmd/Ctrl+click or Shift+drag, to add to a list or ask the assistant about ----------
function setPicked(picked: string[]) {
  const more = picked.length > get().picked.length;
  saveJson(PICKS_KEY, picked);
  set({ picked });
  if (more && get().folded.picked) toggleFold("picked", false);
}
/** Add these papers to the selection (a box drawn on the map). */
export const addPicked = (ids: string[]) => { if (ids.length) setPicked([...new Set([...get().picked, ...ids])]); };
/** Select all of these papers (one, or a group's), or, if all are selected already, drop them. */
export function togglePicked(...ids: string[]) {
  const now = new Set(get().picked);
  if (ids.every(id => now.has(id))) setPicked([...now].filter(id => !ids.includes(id))); else addPicked(ids);
}
export const clearPicked = () => setPicked([]);
export const showPicked = () => showPapers(get().picked);
/** A click on a paper in a list or on the map: with Cmd or Ctrl it selects the paper, otherwise opens it. */
export function clickPaper(e: { metaKey: boolean; ctrlKey: boolean }, id: string, open: () => void) {
  if (e.metaKey || e.ctrlKey) togglePicked(id); else open();
}

export function setFacet(facet: string) {
  const s = get();
  if (facet === s.facet || !s.D) return;
  // Each facet has its own distance: the one last set there, else its default.
  set({
    facet, path: [], focus: -1, legendCat: null, partner: null, bridges: null, bridgesNote: "",
    colorBy: s.colorBy === facet ? "" : s.colorBy, threshold: savedCut(facet, null),
  });
  runSearch();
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
  saveJson(TYPES_KEY, hiddenTypes);
  set({ hiddenTypes, ...closeGroups(s), focus: -1, legendCat: null });
  runSearch();
  showOpenGroup();
}
/** The names of the hidden item types, in lower case for a sentence. */
export const hiddenTypeNames = (s: State = get()) =>
  (s.D?.types ?? []).filter(t => s.hiddenTypes.includes(t.key)).map(t => t.name.toLowerCase());
/** The papers marked as new, without hidden item types. */
export const newPapers = (s: State = get()) => [...s.inbox.ids].filter(id => isShown(id, s));
/** Whether the app shows a paper: its item type is not hidden, and it was there when the page loaded (the server may
 * have a newer library by now). */
export function isShown(id: string, s: State = get()) {
  const p = s.D?.papers[id];
  return !!p && !s.hiddenTypes.includes(p.type_group);
}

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
    if (focus < 0) showOpenGroup(); else showPapers(idsOf(m.F, m.clusters[k].members));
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
/** Esc, or a click on the empty map while a group is open or picked out: on the map unfocus, then go up a level, then
 * show everything; on the Topics page go up the tree. */
export function back() {
  const s = get();
  if (s.page === "topics" && s.topicSel.length) showTopics(s.topicSel.slice(0, -1));
  if (s.page !== "map") return;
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
  saveJson(FOLD_KEY, next);
  set({ folded: next });
}

/** Show a paper's details, whatever the map shows. */
export const openDetails = (id: string) => set({ selected: id, partner: null, dialog: true });
/** Select a paper on the map and show its details; opens the whole facet if the paper is outside the open group. */
export function openPaper(id: string, opts: { zoom?: boolean; partner?: string | null } = {}) {
  const m = getModel(), s = get();
  if (!m) return;
  const row = m.F.row.get(id);
  if (row !== undefined && m.labels[row] === HIDDEN) set(closeGroups(s));
  if (s.focus >= 0 && row !== undefined && m.labels[row] !== s.focus) set({ focus: -1 });
  set({ selected: id, partner: opts.partner ?? null, dialog: true });
  if (opts.zoom) showPapers(opts.partner ? [id, opts.partner] : [id], !opts.partner);
}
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
  if (!s.D || !m) return;
  const D = s.D, known = [...new Set(ids.flatMap(raw => paperId(D, raw) ?? []))];
  const found = known.filter(id => m.F.row.has(id) && isShown(id, s));
  searchSeq++;
  if (found.some(id => m.labels[m.F.row.get(id)!] === HIDDEN)) set({ ...closeGroups(s), focus: -1 });
  showResults({ page: "map", query: { kind: "list", ids: known, note, own } });
  refreshList();
  if (found.length) showPapers(found);
}

// ---------- search ----------
let searchSeq = 0;
function refreshWordSearch() {
  const s = get(), q = s.query.kind === "words" ? s.query.q.trim().toLowerCase() : "";
  if (!s.D || !q) { set({ results: null, searchNote: "" }); return; }
  const results = keywordSearch(s.D, s.D.facets[s.facet].ids.filter(id => isShown(id, s)), q);
  set({ results, searchNote: fmt(T.notes.matching, { n: results.length, papers: plural(results.length, T.word.paper) }) });
}

/** The assistant's list, restricted to the papers on this facet's map. */
function refreshList() {
  const s = get(), Q = s.query;
  if (!s.D || Q.kind !== "list") return;
  const F = s.D.facets[s.facet];
  const results = Q.ids.filter(id => F.row.has(id) && isShown(id, s)).map(id => ({ id, score: null, why: [] }));
  const off = Q.ids.length - results.length;
  set({ results, searchNote: Q.note + (off ? fmt(T.notes.off_map, { off, n: Q.ids.length }) : "") });
}

/** Search results are shown: their panel opens, on a phone in place of the cluster list. */
const showResults = (patch: Partial<State>) => {
  set(s => ({ ...patch, panels: { ...s.panels, results: true, clusters: s.panels.clusters && !narrow() } }));
  if (get().folded.results) toggleFold("results", false);
};
export function setQuery(query: Query) {
  showResults({ query });
  runSearch();
}

/** Search again, e.g. for another facet or after hiding an item type. */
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
    set({ results: null, searchNote: searchError(e) });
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
