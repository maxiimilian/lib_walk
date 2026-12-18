// Which papers belong to a node of the topic tree: [] is the whole library, [domain], [domain, topic],
// [domain, topic, subtopic], or [UNASSIGNED] for papers step 3c has not assigned to the current tree. A paper has one
// primary subtopic and up to three tags, each a node at any level, like Zotero collections.
import type { Data, Paper, TreeDomain } from "../api";
import { intentOf, SEP, type Labels } from "./labels";
import { bySlug, slug } from "./slug";
import { T } from "../text";

export const UNASSIGNED = T.topics.unassigned;
const within = (path: string, node: string) => path === node || path.startsWith(node + SEP);

/** "main" if the node holds the paper's primary subtopic, "also" if it holds one of its tags. */
export function membership(p: Paper, sel: string[]): "main" | "also" | null {
  const t = p.topic;
  if (!sel.length) return "main";
  if (sel[0] === UNASSIGNED) return t ? null : "main";
  if (!t) return null;
  const node = sel.join(SEP);
  return within(t.subtopic, node) ? "main" : t.tags.some(x => within(x, node)) ? "also" : null;
}

const shorts = new WeakMap<TreeDomain[], Map<string, string>>();

/** How a tag names a node (a path 'Domain › Topic › Subtopic', or shorter): with the tree's short names, without the
 * domain (topic names are unique), and without what it shares with `inNode` (the page's open node). A domain is named
 * by itself. Only for display: everything else keeps the full path. */
export function nodeTag(tree: TreeDomain[] | null, path: string, inNode?: string): string {
  const parts = path.split(SEP);
  if (!tree) return parts.length > 1 ? parts.slice(1).join(SEP) : path;
  let m = shorts.get(tree);
  if (!m) {
    m = new Map();
    for (const d of tree) {
      m.set(d.name, d.short || d.name);
      for (const t of d.topics) {
        m.set(d.name + SEP + t.name, t.short || t.name);
        for (const st of t.subtopics) m.set([d.name, t.name, st.name].join(SEP), st.short || st.name);
      }
    }
    shorts.set(tree, m);
  }
  const named = parts.map((_, i) => m!.get(parts.slice(0, i + 1).join(SEP)) ?? parts[i]);
  if (parts.length === 1) return named[0];
  const open = inNode ? inNode.split(SEP) : [];
  let skip = 1;  // the domain
  while (skip < parts.length - 1 && open[skip] === parts[skip] && open[0] === parts[0]) skip++;
  return named.slice(skip).join(SEP);
}

/** The node named by URL parts (slugs or names); drops the parts the tree no longer has (e.g. from an old link). */
export function validSelection(tree: TreeDomain[] | null, parts: string[]): string[] {
  if (!parts.length) return [];
  if (slug(parts[0]) === slug(UNASSIGNED)) return [UNASSIGNED];
  const d = bySlug(tree ?? [], parts[0], d => d.name);
  if (!d) return [];
  const t = parts[1] === undefined ? undefined : bySlug(d.topics, parts[1], t => t.name);
  if (!t) return [d.name];
  const st = parts[2] === undefined ? undefined : bySlug(t.subtopics, parts[2], s => s.name);
  return st ? [d.name, t.name, st.name] : [d.name, t.name];
}

/** The tree's node at a selection, for its definition. */
export function nodeAt(tree: TreeDomain[] | null, sel: string[]): { name: string; definition: string } | undefined {
  const d = tree?.find(d => d.name === sel[0]);
  const t = sel.length > 1 ? d?.topics.find(t => t.name === sel[1]) : undefined;
  return sel.length === 1 ? d : sel.length === 2 ? t : t?.subtopics.find(s => s.name === sel[2]);
}

/** Papers per node (by primary subtopic only), keyed by path, "" (all) and UNASSIGNED. */
export function countPapers(D: Data, shown: (id: string) => boolean): Map<string, number> {
  const n = new Map<string, number>();
  const add = (k: string) => n.set(k, (n.get(k) ?? 0) + 1);
  for (const [id, p] of Object.entries(D.papers)) {
    if (!shown(id)) continue;
    add("");
    if (!p.topic) { add(UNASSIGNED); continue; }
    add(p.topic.domain);
    add(p.topic.topic);
    add(p.topic.subtopic);
  }
  return n;
}

export const selectionName = (sel: string[]) => sel.length ? sel.join(SEP) : T.topics.all_papers;

// ---------- filters: intent, model component, method, vocabulary terms, named datasets ----------
// Within one kind a paper needs any of the picked values, across kinds all of them. A paper has every
// component it works on (main and secondary), so a paper about turbulence and clouds is under both, and every
// method the method list names (step 3e), whatever its role.
export const FILTER_KEYS = ["intent", "component", "method", "term", "dataset"] as const;
export type FilterKey = typeof FILTER_KEYS[number];
export type Filters = Partial<Record<FilterKey, string[]>>;
export const NO_COMPONENT = T.topics.no_component;
export const GROUPS = { "": T.topics.groups.none, component: T.topics.groups.component, intent: T.topics.groups.intent, method: T.topics.groups.method, subtopic: T.topics.groups.subtopic, decade: T.topics.groups.decade } as const;
export type Group = keyof typeof GROUPS;

export function valuesOf(L: Labels, p: Paper, key: FilterKey): string[] {
  if (key === "intent") { const c = intentOf(L, p); return c ? [c.name] : []; }
  if (key === "component") return !p.component ? [] : p.component.main ? componentsOf(p) : [NO_COMPONENT];
  if (key === "method") return methodsOf(p);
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

/** A paper of a list, with its id */
export type Entry = [string, Paper];

/** The methods of the method list a paper works with (step 3e), strongest role first. */
export const methodsOf = (p: Paper) => p.methods.filter(m => m.listed).map(m => m.name);

/** A paper's model components, the main one first; none if it works on no component. */
export const componentsOf = (p: Paper) => (p.component?.main ? [p.component.main, ...p.component.secondary] : []);

/** Every value a kind of filter can take, for reading them back from a URL. */
export function allValues(D: Data, L: Labels, key: FilterKey): string[] {
  if (key === "intent") return L["@intent"].cats.map(c => c.name);
  if (key === "component") return [...(D.components ?? []).map(c => c.name), NO_COMPONENT];
  const all = new Set<string>();
  for (const p of Object.values(D.papers)) for (const v of valuesOf(L, p, key)) all.add(v);
  return [...all];
}

/** The sections a paper is listed under when the list is grouped: one, or under method each of its methods. */
export function groupsOf(L: Labels, p: Paper, group: Group): string[] {
  if (group === "method") { const ms = methodsOf(p); return ms.length ? ms : [T.topics.no_method]; }
  return [groupOf(L, p, group)];
}

function groupOf(L: Labels, p: Paper, group: Group): string {
  if (group === "component") return !p.component ? T.topics.not_labelled : p.component.main ?? NO_COMPONENT;
  if (group === "intent") return intentOf(L, p)?.name ?? T.topics.not_labelled;
  if (group === "subtopic") return p.topic?.subtopic.split(SEP).slice(1).join(SEP) ?? UNASSIGNED;
  return p.year ? `${Math.floor(p.year / 10) * 10}s` : T.topics.year_unknown;
}
