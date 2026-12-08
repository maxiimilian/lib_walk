// Data from step_5_cluster_ui.py, and the calls the UI makes to it.

export type MethodRole = { name: string; role: "proposed" | "modified" | "evaluated" | "used" };
export type Contribution = {
  evidence: string; new_method: string; method_is_main: boolean; knowledge: string; methods: MethodRole[];
};
export type Topic = { topic: string; subject: string; subtopic: string; secondary: string[]; fit: "good" | "partial" | "poor" };
export type Paper = {
  title: string; byline: string; authors: string[]; venue: string | null; item_type: string | null;
  zotero_key: string; doi: string | null; facets: Record<string, string>; terms: string[];
  contribution: Contribution | null;  // step 3b
  topic: Topic | null;                // step 3c, for the current topic tree
};
export type TreeTopic = { name: string; definition: string; subtopics: { name: string; definition: string }[] };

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
  topic_tree: TreeTopic[] | null;
  papers: Record<string, Paper>;
};

export async function loadData(): Promise<Data> {
  const r = await fetch("api/data");
  if (!r.ok) throw new Error(`loading the library failed (${r.status})`);
  const D: Data = await r.json();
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

/** Cosine similarity of every paper in `facet` to a text query or to one paper. */
export function searchFacet(facet: string, query: { q: string; expand: boolean } | { paper: string }) {
  const params = new URLSearchParams({ facet, ...("paper" in query ? { paper: query.paper } : { q: query.q, expand: query.expand ? "1" : "0" }) });
  return getJson<{ scores: number[]; query?: string }>("api/search?" + params);
}

export type Pair = { a: string; b: string; sim: number; sim_other: number };

/** Pairs close in `facet` but far apart in `other`. */
export function unexpectedNeighbours(facet: string, other: string) {
  return getJson<{ pairs: Pair[] }>("api/bridges?" + new URLSearchParams({ facet, other })).then(r => r.pairs);
}

export async function saveClusters(body: object): Promise<string> {
  const r = await fetch("api/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new ApiError(r.status, `Saving failed (${r.status})`);
  return (await r.json()).message;
}
