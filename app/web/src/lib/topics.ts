// Which papers belong to a node of the topic tree: [] is the whole library, [topic], [topic, subtopic], or
// [UNASSIGNED] for papers step 3c has not assigned to the current tree.
import type { Data, Paper, TreeTopic } from "../api";
import { intentOf, type Labels } from "./labels";
import { bySlug, slug } from "./slug";

export const UNASSIGNED = "Not assigned";
const SEP = " › ";

/** "main" if the node is the paper's own (sub)topic, "also" if it is one of its secondary subtopics. */
export function membership(p: Paper, sel: string[]): "main" | "also" | null {
  const t = p.topic;
  if (!sel.length) return "main";
  if (sel[0] === UNASSIGNED) return t ? null : "main";
  if (!t) return null;
  if (sel.length === 1) {
    if (t.topic === sel[0]) return "main";
    return t.secondary.some(x => x.startsWith(sel[0] + SEP)) ? "also" : null;
  }
  const full = sel[0] + SEP + sel[1];
  return t.subtopic === full ? "main" : t.secondary.includes(full) ? "also" : null;
}

const tags = new WeakMap<TreeTopic[], Map<string, [string, string]>>();

/** How a tag names a subtopic ('Topic › Subtopic'): with the short names the tree gives, and without its topic when
 * that is `inTopic` (the page's open topic). Only for display: everything else keeps the full name. */
export function subtopicTag(tree: TreeTopic[] | null, full: string, inTopic?: string): string {
  if (!tree) return full;
  let m = tags.get(tree);
  if (!m) {
    m = new Map(tree.flatMap(t => t.subtopics.map(s => [t.name + SEP + s.name, [t.short || t.name, s.short || s.name]] as const)));
    tags.set(tree, m);
  }
  const [topic, sub] = m.get(full) ?? full.split(SEP);
  return sub === undefined ? full : inTopic && full.startsWith(inTopic + SEP) ? sub : topic + SEP + sub;
}

/** The node named by URL parts (slugs or names); drops the parts the tree no longer has (e.g. from an old link). */
export function validSelection(tree: TreeTopic[] | null, parts: string[]): string[] {
  if (!parts.length) return [];
  if (slug(parts[0]) === slug(UNASSIGNED)) return [UNASSIGNED];
  const t = bySlug(tree ?? [], parts[0], t => t.name);
  if (!t) return [];
  const st = parts[1] === undefined ? undefined : bySlug(t.subtopics, parts[1], s => s.name);
  return st ? [t.name, st.name] : [t.name];
}

/** Papers per node (own topic only), keyed by topic name, full subtopic name, "" (all) and UNASSIGNED. */
export function countPapers(D: Data, shown: (id: string) => boolean): Map<string, number> {
  const n = new Map<string, number>();
  const add = (k: string) => n.set(k, (n.get(k) ?? 0) + 1);
  for (const [id, p] of Object.entries(D.papers)) {
    if (!shown(id)) continue;
    add("");
    if (!p.topic) { add(UNASSIGNED); continue; }
    add(p.topic.topic);
    add(p.topic.subtopic);
  }
  return n;
}

export const selectionName = (sel: string[]) => sel.length ? sel.join(SEP) : "All papers";

// ---------- filters: intent, model component, vocabulary terms, named datasets ----------
// Within one kind a paper needs any of the picked values, across kinds all of them. A paper has every
// component it works on (main and secondary), so a paper about turbulence and clouds is under both.
export const FILTER_KEYS = ["intent", "component", "term", "dataset"] as const;
export type FilterKey = typeof FILTER_KEYS[number];
export type Filters = Partial<Record<FilterKey, string[]>>;
export const NO_COMPONENT = "No model component";
export const GROUPS = { "": "No grouping", component: "Model component", intent: "Intent", subtopic: "Subtopic", decade: "Decade" } as const;
export type Group = keyof typeof GROUPS;

export function valuesOf(L: Labels, p: Paper, key: FilterKey): string[] {
  if (key === "intent") { const c = intentOf(L, p); return c ? [c.name] : []; }
  if (key === "component") { const k = p.component; return !k ? [] : k.main ? [k.main, ...k.secondary] : [NO_COMPONENT]; }
  return key === "term" ? p.terms : p.datasets;
}

/** Whether a paper passes the filters, leaving out the kinds in `skip` (for counting the chips of a kind). */
export function passes(L: Labels, p: Paper, filters: Filters, skip: FilterKey[] = []): boolean {
  return FILTER_KEYS.every(k => {
    const want = filters[k];
    if (skip.includes(k) || !want?.length) return true;
    const have = valuesOf(L, p, k);
    return want.some(v => have.includes(v));
  });
}

export const hasFilters = (f: Filters) => FILTER_KEYS.some(k => f[k]?.length);

/** Every value a kind of filter can take, for reading them back from a URL. */
export function allValues(D: Data, L: Labels, key: FilterKey): string[] {
  if (key === "intent") return L["@intent"].cats.map(c => c.name);
  if (key === "component") return [...(D.components ?? []).map(c => c.name), NO_COMPONENT];
  const all = new Set<string>();
  for (const p of Object.values(D.papers)) for (const v of key === "term" ? p.terms : p.datasets) all.add(v);
  return [...all];
}

/** The section a paper is listed under when the list is grouped. */
export function groupOf(L: Labels, p: Paper, group: Group): string {
  if (group === "component") return !p.component ? "Not labelled" : p.component.main ?? NO_COMPONENT;
  if (group === "intent") return intentOf(L, p)?.name ?? "Not labelled";
  if (group === "subtopic") return p.topic?.subtopic.split(SEP)[1] ?? UNASSIGNED;
  return p.year ? `${Math.floor(p.year / 10) * 10}s` : "Year unknown";
}
