import { T, fmt } from "./text";
// Data from step_5_cluster_ui.py, and the calls the UI makes to it.

export type MethodRole = { name: string; role: "proposed" | "modified" | "evaluated" | "used" };
export type Contribution = {
  evidence: string; new_method: string; method_is_main: boolean; knowledge: string; methods: MethodRole[];
};
export type Component = { main: string | null; secondary: string[]; about: string };  // step 3d; main null: no component
// step 3c: domain, topic ('Domain › Topic'), primary subtopic ('Domain › Topic › Subtopic'), up to three tags (paths at
// any level), what the paper studies, whether its model forecasts or estimates, and how well the primary fits
export type Topic = { domain: string; topic: string; subtopic: string; tags: string[]; subject: string;
  time: "forecast" | "estimation" | "neither" | ""; fit: "good" | "partial" | "poor" };
export type Paper = {
  title: string; byline: string; authors: string[]; year: number | null; venue: string | null; item_type: string | null;
  zotero_key: string; doi: string | null; facets: Record<string, string>; terms: string[];
  contribution: Contribution | null;  // step 3b
  topic: Topic | null;                // step 3c, for the current topic tree
  component: Component | null;        // step 3d, for the current component list
  datasets: string[];
  type_group: string;                 // added on load: the Zotero item type, or "other" for rare ones
};
export type ItemType = { key: string; name: string; count: number };
// `short`: an optional name for tags (display only; '' or absent for none)
export type TreeNode = { name: string; short?: string; definition: string };
export type TreeTopic = TreeNode & { subtopics: TreeNode[] };
export type TreeDomain = TreeNode & { topics: TreeTopic[] };

export type Facet = {
  ids: string[];
  xy: [number, number][];
  linkage: number[][];  // scipy rows [cluster a, cluster b, distance, size] of the consensus tree
  terms: string[][];
  // Added on load:
  row: Map<string, number>;
  df: Map<string, number>;  // papers per term
  heights: number[];        // merge distances, ascending
  shadeRadius: number;      // in layout units
};
export type Data = {
  facet_order: string[];
  facet_names: Record<string, string>;
  facets: Record<string, Facet>;
  topic_tree: TreeDomain[] | null;
  components: { name: string; definition: string; domain: string }[] | null;  // components.yaml, grouped by domain
  papers: Record<string, Paper>;
  offline: boolean;  // added on load: the copy public/sw.js kept, as the server did not answer
  types: ItemType[];  // added on load, most common first
  aliases: Record<string, string[]>;  // vocabulary term -> its other names (step 2), for the keyword search
  acronyms: Record<string, string>;   // short form -> long form, as the summaries write them
  acronymsLower: Map<string, string>; // added on load: the same in lower case
};

const TYPE_NAMES: Record<string, string> = T.data.type_groups;
const RARE_TYPE = 5;  // item types with fewer papers are grouped as "other"

function groupTypes(D: Data) {
  const raw = new Map<string, number>();
  for (const p of Object.values(D.papers)) raw.set(p.item_type ?? "other", (raw.get(p.item_type ?? "other") ?? 0) + 1);
  const count = new Map<string, number>();
  for (const p of Object.values(D.papers)) {
    const t = p.item_type ?? "other";
    p.type_group = raw.get(t)! >= RARE_TYPE ? t : "other";
    count.set(p.type_group, (count.get(p.type_group) ?? 0) + 1);
  }
  D.types = [...count].sort((a, b) => (a[0] === "other" ? 1 : b[0] === "other" ? -1 : b[1] - a[1]))
    .map(([key, n]) => ({ key, name: TYPE_NAMES[key] ?? key, count: n }));
}

export async function loadData(): Promise<Data> {
  const r = await fetch("/api/data");
  if (!r.ok) throw new Error(`loading the library failed (${r.status})`);
  const D: Data = await r.json();
  D.offline = r.headers.has("X-LibWalk-Offline");
  groupTypes(D);
  D.acronymsLower = new Map(Object.entries(D.acronyms ?? {}).map(([s, l]) => [s.toLowerCase(), l.toLowerCase()]));
  for (const f of Object.values(D.facets)) {
    f.row = new Map(f.ids.map((id, i) => [id, i]));
    f.df = new Map();
    f.terms.forEach(ts => ts.forEach(t => f.df.set(t, (f.df.get(t) ?? 0) + 1)));
    f.heights = f.linkage.map(r => r[2]).sort((a, b) => a - b);
    const xs = f.xy.map(p => p[0]), ys = f.xy.map(p => p[1]);
    f.shadeRadius = 0.025 * Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
  }
  return D;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function getJson<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new ApiError(r.status, `${r.status}`);
  return r.json();
}

/** What a semantic search ranks: a facet, what papers contribute, or all of them (each paper by its best). */
export type SearchTarget = string;  // a facet key, "contribution" or "all"
export const TARGET_NAMES: Record<string, string> = T.data.targets;

/** How close each paper of the target is to a text query or (within a facet) to one paper: ids with the score to
 * rank by, the cosine and, for "all", which facet (or "contribution") each matched best. */
export function semanticSearch(target: SearchTarget, query: { q: string; expand: boolean } | { paper: string }) {
  const params = new URLSearchParams({ facet: target, ...("paper" in query ? { paper: query.paper } : { q: query.q, expand: query.expand ? "1" : "0" }) });
  return getJson<{ ids: string[]; scores: number[]; cosine: number[]; matched?: string[]; query?: string }>("/api/search?" + params);
}

export type Pair = { a: string; b: string; sim: number; sim_other: number };

/** Pairs close in `facet` but far apart in `other`. */
export function unexpectedNeighbours(facet: string, other: string) {
  return getJson<{ pairs: Pair[] }>("/api/bridges?" + new URLSearchParams({ facet, other })).then(r => r.pairs);
}

export async function saveClusters(body: object): Promise<string> {
  const r = await fetch("/api/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new ApiError(r.status, fmt(T.notes.save_failed, { status: r.status }));
  return (await r.json()).message;
}

/** A short name per cluster (lists of paper ids): from the server's cache alone, or else from the LLM `llm` (the
 * assistant's choice); null where none. */
export async function nameClusters(facet: string, clusters: string[][], cachedOnly: boolean,
  llm?: { backend: string; model: string }): Promise<(string | null)[]> {
  const r = await fetch("/api/cluster-labels", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ facet, clusters, cached_only: cachedOnly, ...llm }) });
  if (!r.ok) throw new ApiError(r.status, `${r.status}`);
  return (await r.json()).labels;
}

/** Forget every cached group name. */
export async function clearClusterNames(): Promise<void> {
  const r = await fetch("/api/cluster-labels", { method: "DELETE" });
  if (!r.ok) throw new ApiError(r.status, `${r.status}`);
}

/** Your lists of papers in Zotero, read live through the server (paper_lists.py): the collections under
 * zotero.projects_root and zotero.bookmarks_root. */
export type ListKind = "project" | "bookmark";
export type PaperList = { key: string; name: string };
export const fetchLists = (kind: ListKind) =>
  getJson<{ available: boolean; reason?: string; root: string; lists: PaperList[] }>(`/api/lists/${kind}`);
/** Zotero item keys of a list's papers (its subcollections included). */
export const listItems = (kind: ListKind, key: string) => getJson<{ items: string[] }>(`/api/lists/${kind}/${encodeURIComponent(key)}`);

/** The Zotero item keys in zotero.inbox_collection now; their papers are marked as new. */
export const inboxItems = () => getJson<{ available: boolean; name: string; reason?: string; items: string[] }>("/api/inbox");

async function postList<R>(path: string, body: object): Promise<R> {
  const r = await fetch(`/api/lists/${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const res = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(r.status, res.error ?? fmt(T.notes.add_failed, { status: r.status }));
  return res;
}
/** Add papers to a list; the Zotero item keys that are in it now (Zotero can refuse some). */
export const addToList = (kind: ListKind, key: string, papers: string[]) =>
  postList<{ items: string[] }>(`${kind}/${encodeURIComponent(key)}/add`, { papers });
/** A new bookmark list, or the existing one of that name. */
export const createList = (name: string) => postList<PaperList>("bookmark", { name });

/** The status page (status.py): the pipeline's progress per Zotero PDF as of the bundle, items without one, likely duplicates. */
export type StatusItem = {
  zotero_key: string; title: string; item_type: string; venue: string | null; doi: string | null; year: number | null; byline: string;
};
export type StatusPaper = StatusItem & { id: string; file: string | null; why?: string };
export type LibraryStatus = {
  available: boolean; reason?: string; synced: number; checked: number;  // Zotero copy; the pipeline's check (publish)
  counts: { items: number; with_pdf: number; pdfs: number; files: number; on_map: number };
  stages: { key: string; label: string; hint: string; papers: StatusPaper[] }[];
  no_pdf: (StatusItem & { other: string[] })[];
  no_pdf_expected: string[];
  orphans: { id: string; file: string; why: string }[];
  duplicates: { ids: string[]; why: string[] }[];
};
export const libraryStatus = (fresh = false) => getJson<LibraryStatus>(`/api/status${fresh ? "?fresh=1" : ""}`);
export async function markNotDuplicates(ids: string[]): Promise<LibraryStatus> {
  const r = await fetch("/api/status/not-duplicates", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
  if (!r.ok) throw new ApiError(r.status, fmt(T.notes.save_failed, { status: r.status }));
  return r.json();
}
