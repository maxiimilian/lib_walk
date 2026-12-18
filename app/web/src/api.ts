// The library as the server sends it (server.py, /api/data), and every call the app makes to the server, except the
// assistant's (assistant/).
import { T, fmt } from "./text";

export type MethodRole = { name: string; role: "proposed" | "modified" | "evaluated" | "used" };
// step 3e: a method under the method list's name (listed) or the paper's own; from step 3b's labels (with the paper's
// wordings) or found in the text (with a passage). Strongest role first.
export type Method = {
  name: string; variant: string; role: "proposed" | "modified" | "evaluated" | "used" | "explained"; kind: string;
  listed: boolean; source: "3b" | "text"; wordings?: string[]; passage?: string;
};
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
  methods: Method[];                  // step 3e, aligned to the current method list ([] before it ran)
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
  facet_order: string[];  // on load: without those that have no map
  facet_names: Record<string, string>;
  facets: Record<string, Facet>;
  topic_tree: TreeDomain[] | null;
  components: { name: string; definition: string; domain: string }[] | null;  // components.yaml, grouped by domain
  papers: Record<string, Paper>;
  offline: boolean;  // added on load: the copy public/sw.js kept, as the server did not answer
  types: ItemType[];  // added on load, most common first
  aliases: Record<string, string[]>;  // vocabulary term -> its other names (step 2), for the keyword search
  method_aliases: Record<string, string[]>;  // a listed method -> the method list's other names for it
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
    p.methods ??= [];  // a library kept offline from before step 3e
    count.set(p.type_group, (count.get(p.type_group) ?? 0) + 1);
  }
  D.types = [...count].sort((a, b) => (a[0] === "other" ? 1 : b[0] === "other" ? -1 : b[1] - a[1]))
    .map(([key, n]) => ({ key, name: TYPE_NAMES[key] ?? key, count: n }));
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

/** A call to the server: POST with a body, else GET. Throws an ApiError with the server's reason, or else `failed`. */
async function call(path: string, o: { body?: object; method?: string; failed?: string } = {}): Promise<Response> {
  const r = await fetch(path, o.body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(o.body) } : { method: o.method });
  if (r.ok) return r;
  const { error } = await r.json().catch(() => ({})) as { error?: string };
  throw new ApiError(r.status, error ?? fmt(o.failed ?? T.notes.server_status, { status: r.status }));
}
export const getJson = <T>(path: string): Promise<T> => call(path).then(r => r.json());
const postJson = <T>(path: string, body: object, failed?: string): Promise<T> => call(path, { body, failed }).then(r => r.json());

export async function loadData(): Promise<Data> {
  const r = await call("/api/data");
  const D: Data = await r.json();
  D.offline = r.headers.has("X-LibWalk-Offline");
  D.facet_order = D.facet_order.filter(f => D.facets[f]);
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

/** What a semantic search can rank by: a facet, what papers contribute, or all of them (each paper by its best). */
export const searchTargets = (D: Data) => [...D.facet_order, ...Object.keys(T.data.targets)];
const TARGET_NAMES: Record<string, string> = T.data.targets;
export const targetName = (D: Data, target: string) => D.facet_names[target] ?? TARGET_NAMES[target] ?? target;

/** How close each paper of the target is to a text query or (within a facet) to one paper: ids with the score to
 * rank by, the cosine and, for "all", which facet (or "contribution") each matched best. */
export function semanticSearch(target: string, query: { q: string; expand: boolean } | { paper: string }) {
  const params = new URLSearchParams({ facet: target, ...("paper" in query ? { paper: query.paper } : { q: query.q, expand: query.expand ? "1" : "0" }) });
  return getJson<{ ids: string[]; scores: number[]; cosine: number[]; matched?: string[]; query?: string }>("/api/search?" + params);
}

export type Pair = { a: string; b: string; sim: number; sim_other: number };

/** Pairs close in `facet` but far apart in `other`. */
export function unexpectedNeighbours(facet: string, other: string) {
  return getJson<{ pairs: Pair[] }>("/api/bridges?" + new URLSearchParams({ facet, other })).then(r => r.pairs);
}

export const saveClusters = (body: object) => postJson<{ message: string }>("/api/save", body, T.notes.save_failed).then(r => r.message);

/** A short name per cluster (lists of paper ids): from the server's cache alone, or else from the LLM `llm` (the
 * assistant's choice); null where none. */
export const nameClusters = (facet: string, clusters: string[][], cachedOnly: boolean, llm?: { backend: string; model: string }) =>
  postJson<{ labels: (string | null)[] }>("/api/cluster-labels", { facet, clusters, cached_only: cachedOnly, ...llm }).then(r => r.labels);

/** Forget every cached group name. */
export const clearClusterNames = () => call("/api/cluster-labels", { method: "DELETE" });

/** Your lists of papers in Zotero, read live through the server (paper_lists.py): the collections under
 * zotero.projects_root and zotero.bookmarks_root. */
export type ListKind = "project" | "bookmark";
export type PaperList = { key: string; name: string };
export const fetchLists = (kind: ListKind, fresh: boolean) => getJson<{ lists: PaperList[] }>(`/api/lists/${kind}${fresh ? "?fresh=1" : ""}`);
/** Zotero item keys of a list's papers (its subcollections included). */
export const listItems = (kind: ListKind, key: string) => getJson<{ items: string[] }>(`/api/lists/${kind}/${encodeURIComponent(key)}`);

/** The Zotero item keys in zotero.inbox_collection now; their papers are marked as new. */
export const inboxItems = () => getJson<{ name: string; reason?: string; items: string[] }>("/api/inbox");

/** Add papers to a list; the Zotero item keys that are in it now (Zotero can refuse some), and of them those just `added`. */
export const addToList = (kind: ListKind, key: string, papers: string[]) =>
  postJson<{ items: string[]; added: string[] }>(`/api/lists/${kind}/${encodeURIComponent(key)}/add`, { papers }, T.notes.add_failed);
/** Take the items an add put into a list out again; those still in it (Zotero can refuse some). */
export const undoAddToList = (kind: ListKind, key: string, items: string[]) =>
  postJson<{ left: string[] }>(`/api/lists/${kind}/${encodeURIComponent(key)}/undo`, { items }, T.notes.undo_failed);
/** A new bookmark list, or the existing one of that name. */
export const createList = (name: string) => postJson<PaperList>("/api/lists/bookmark", { name }, T.notes.create_failed);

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
  unlisted_methods?: { name: string; papers: string[] }[];  // step 3e: names in 2+ papers the method list lacks
  duplicates: { ids: string[]; why: string[] }[];
};
export const libraryStatus = (fresh = false) => getJson<LibraryStatus>(`/api/status${fresh ? "?fresh=1" : ""}`);
export const markNotDuplicates = (ids: string[]) => postJson<LibraryStatus>("/api/status/not-duplicates", { ids }, T.notes.save_failed);
