// LLM names for groups that have no name of their own (see cluster_labels.py): the clusters of a flat cut, and in
// drill-down the groups split by a clustering tree (another facet's clusters, or this facet's own levels 2, 2.3, ...),
// unlike those split by a label such as the topic. Names are kept per group membership and the facet whose tree made
// the group: the same papers get the same name whatever the threshold or path. Shortly after the groups stop changing,
// names come from the server's cache alone (which also lends a name to a group that changed by a few papers); the LLM
// the assistant has chosen (local or OpenRouter) names the rest only on request ("Name N groups" below the cluster
// list), since that takes a few seconds. Opened groups, named in the path above the map, are looked up and named alike. "Redo all" forgets every cached name and names the groups on screen anew.
import { clearClusterNames, nameClusters } from "../api";
import { useChat } from "../assistant/chat";
import { choice } from "../assistant/settings";
import { getModel, useStore } from "../store";
import { levelsOf, type Cluster, type Crumb, type Model } from "./model";
import { T, fmt } from "../text";

export const NAME_DELAY = 1000;  // ms the groups must stay the same before the cache is asked

/** A facet and a set of papers as a short key (FNV-1a of the sorted paper ids). */
export function namesKey(facet: string, ids: string[]): string {
  let h = 0x811c9dc5;
  for (const ch of [...ids].sort().join("\n")) h = Math.imul(h ^ ch.charCodeAt(0), 0x01000193);
  return `${facet}:${ids.length}:${(h >>> 0).toString(16)}`;
}

/** What a name depends on: a cluster on screen, or an opened group. */
type Nameable = Pick<Cluster, "facet" | "members">;

const keys = new WeakMap<Nameable, string>();
export function clusterKey(m: Model, c: Nameable): string {
  let k = keys.get(c);
  if (!k) keys.set(c, (k = namesKey(c.facet, c.members.map(i => m.F.ids[i]))));
  return k;
}

/** Groups split by a label (topic, intent, ...) carry its name; the others can get one. */
export const nameable = (c: Cluster) => !c.title;

/** The opened groups split by a clustering tree, with the facet whose tree made each; null for one split by a label. */
const opened = new WeakMap<Crumb, Nameable>();
export function openedGroups(s = useStore.getState()): (Nameable | null)[] {
  if (!s.D) return [];
  const levels = levelsOf(s.D, s.L, s);
  return s.path.map((p, d) => {
    const facet = s.mode === "flat" ? s.facet : levels[d] ?? s.facet;
    if (s.L[facet]) return null;
    let g = opened.get(p);
    if (!g || g.facet !== facet) opened.set(p, (g = { facet, members: p.members }));
    return g;
  });
}
/** Every group on screen a name can be made for: the clusters and the opened groups they are in. */
const toName = (m: Model, s: ReturnType<typeof useStore.getState>): Nameable[] =>
  [...openedGroups(s).filter(g => g !== null), ...m.clusters.filter(nameable)];

/** The LLM name of a group on screen, if it has one. */
export function llmName(m: Model, c: Cluster, s = useStore.getState()): string | undefined {
  return nameable(c) ? s.llmNames[clusterKey(m, c)] : undefined;
}

/** A group as text for tooltips and the like: its number with its LLM name if it has one ('4 · Deep learning ...'),
 * else its own short name (a label's, or the number). */
export function groupLabel(m: Model, c: Cluster, s = useStore.getState()): string {
  const name = llmName(m, c, s);
  return name ? `${c.short} · ${name}` : c.short;
}

/** The groups on screen the cache had no name for, so the button can offer to name them. */
export function unnamed(m: Model | null, s = useStore.getState()): Nameable[] {
  if (!m) return [];
  return toName(m, s).filter(c => { const k = clusterKey(m, c); return s.llmUnnamed[k] && !(k in s.llmNames); });
}

/** The groups on screen the cache has not been asked about yet (it is, NAME_DELAY after the groups stop changing). */
export function notLookedUp(m: Model | null, s = useStore.getState()): number {
  if (!m) return 0;
  return toName(m, s).filter(c => { const k = clusterKey(m, c); return !(k in s.llmNames) && !s.llmUnnamed[k]; }).length;
}

/** The LLM that names groups: the one the assistant has chosen (⚙ in its panel); null if none is set up or answering. */
export function namerOf(st = useChat.getState()) {
  const c = choice(st.options, st.settings);
  return c && c.backend.available && c.model ? { backend: c.backend.id, model: c.model, name: c.backend.provider === "local" ? c.model : `${c.model} (OpenRouter)` } : null;
}

/** Names for these groups, one request per facet that made them. */
async function ask(m: Model, clusters: Nameable[], cachedOnly: boolean, llm?: { backend: string; model: string }) {
  const byFacet = new Map<string, Nameable[]>();
  clusters.forEach(c => byFacet.set(c.facet, [...(byFacet.get(c.facet) ?? []), c]));
  let failed = 0;
  for (const [facet, cs] of byFacet) {
    const names = await nameClusters(facet, cs.map(c => c.members.map(i => m.F.ids[i])), cachedOnly, llm);
    failed += names.filter(x => !x).length;
    const named: Record<string, string> = {}, none: Record<string, true> = {};
    cs.forEach((c, j) => { if (names[j]) named[clusterKey(m, c)] = names[j]!; else none[clusterKey(m, c)] = true; });
    useStore.setState(st => ({ llmNames: { ...st.llmNames, ...named }, llmUnnamed: { ...st.llmUnnamed, ...none } }));
  }
  return failed;
}

/** Names from the server's cache for the groups on screen that have none yet; called NAME_DELAY after the last change. */
export async function lookUpClusterNames() {
  const s = useStore.getState(), m = getModel();
  if (!m) return;
  const todo = toName(m, s).filter(c => { const k = clusterKey(m, c); return !(k in s.llmNames) && !s.llmUnnamed[k]; });
  if (todo.length) try { await ask(m, todo, true); } catch { /* the server is down; nothing to show */ }
}

/** Have the assistant's LLM name groups on screen: those without a name ("Name N groups"), or, after forgetting every
 * cached name, all of them ("Redo all"). */
export async function nameClustersWithLlm(redo = false) {
  const s = useStore.getState(), m = getModel(), llm = namerOf();
  if (!m || s.naming.busy) return;
  if (!llm) { useStore.setState({ naming: { busy: false, note: T.notes.naming_no_llm } }); return; }
  const todo = redo ? toName(m, s) : unnamed(m, s);
  if (!todo.length) return;
  useStore.setState({ naming: { busy: true, note: "" } });
  try {
    if (redo) {
      await clearClusterNames();
      useStore.setState({ llmNames: {}, llmUnnamed: Object.fromEntries(todo.map(c => [clusterKey(m, c), true])) });
    }
    const failed = await ask(m, todo, false, llm);
    useStore.setState({ naming: { busy: false, note: failed ? fmt(T.notes.naming_partial, { llm: llm.name, failed, n: todo.length }) : "" } });
  } catch (e) {
    useStore.setState({ naming: { busy: false, note: fmt(T.notes.naming_failed, { error: (e as Error).message === "503" ? fmt(T.notes.naming_no_answer, { llm: llm.name }) : (e as Error).message }) } });
  }
}
