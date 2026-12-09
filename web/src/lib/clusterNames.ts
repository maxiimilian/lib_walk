// LLM names for groups that have no name of their own (see cluster_labels.py): the clusters of a flat cut, and in
// drill-down the groups split by a clustering tree (another facet's clusters, or this facet's own levels 2, 2.3, ...),
// unlike those split by a label such as the topic. Names are kept per group membership and the facet whose tree made
// the group: the same papers get the same name whatever the threshold or path. Shortly after the groups stop changing,
// names come from the server's cache alone (which also lends a name to a group that changed by a few papers); the LLM
// names the rest only on request (the "Name groups" button), since that takes a few seconds.
import { clusterNamerStatus, nameClusters } from "../api";
import { getModel, useStore } from "../store";
import type { Cluster, Model } from "./model";

export const NAME_DELAY = 1000;  // ms the groups must stay the same before the cache is asked
const RECHECK = 30_000;          // ms before asking again whether the LLM is up, after it was not

/** A facet and a set of papers as a short key (FNV-1a of the sorted paper ids). */
export function namesKey(facet: string, ids: string[]): string {
  let h = 0x811c9dc5;
  for (const ch of [...ids].sort().join("\n")) h = Math.imul(h ^ ch.charCodeAt(0), 0x01000193);
  return `${facet}:${ids.length}:${(h >>> 0).toString(16)}`;
}

const keys = new WeakMap<Cluster, string>();
export function clusterKey(m: Model, c: Cluster): string {
  let k = keys.get(c);
  if (!k) keys.set(c, (k = namesKey(c.facet, c.members.map(i => m.F.ids[i]))));
  return k;
}

/** Groups split by a label (topic, intent, ...) carry its name; the others can get one. */
const nameable = (c: Cluster) => !c.title;

/** The LLM name of a group on screen, if it has one. */
export function llmName(m: Model, c: Cluster, s = useStore.getState()): string | undefined {
  return nameable(c) ? s.llmNames[clusterKey(m, c)] : undefined;
}

/** The groups on screen the cache had no name for, so the button can offer to name them. */
export function unnamed(m: Model | null, s = useStore.getState()): Cluster[] {
  if (!m) return [];
  return m.clusters.filter(c => { if (!nameable(c)) return false; const k = clusterKey(m, c); return s.llmUnnamed[k] && !(k in s.llmNames); });
}

let checked = 0;
async function checkStatus() {
  const s = useStore.getState();
  if (s.llm.status !== "unknown" && !(s.llm.status === "off" && Date.now() - checked > RECHECK)) return;
  checked = Date.now();
  try {
    const r = await clusterNamerStatus();
    useStore.setState({ llm: { status: r.available ? "on" : "off", model: r.model } });
  } catch {
    useStore.setState(st => ({ llm: { ...st.llm, status: "off" } }));
  }
}

/** Names for these groups, one request per facet that made them. */
async function ask(m: Model, clusters: Cluster[], cachedOnly: boolean) {
  const byFacet = new Map<string, Cluster[]>();
  clusters.forEach(c => byFacet.set(c.facet, [...(byFacet.get(c.facet) ?? []), c]));
  for (const [facet, cs] of byFacet) {
    const names = await nameClusters(facet, cs.map(c => c.members.map(i => m.F.ids[i])), cachedOnly);
    const named: Record<string, string> = {}, none: Record<string, true> = {};
    cs.forEach((c, j) => { if (names[j]) named[clusterKey(m, c)] = names[j]!; else none[clusterKey(m, c)] = true; });
    useStore.setState(st => ({ llmNames: { ...st.llmNames, ...named }, llmUnnamed: { ...st.llmUnnamed, ...none } }));
  }
}

/** Names from the server's cache for the groups on screen that have none yet; called NAME_DELAY after the last change. */
export async function lookUpClusterNames() {
  const s = useStore.getState(), m = getModel();
  if (!m || !m.clusters.some(nameable)) return;
  checkStatus();
  const todo = m.clusters.filter(c => { if (!nameable(c)) return false; const k = clusterKey(m, c); return !(k in s.llmNames) && !s.llmUnnamed[k]; });
  if (todo.length) try { await ask(m, todo, true); } catch { /* the server is down; nothing to show */ }
}

/** The "Name groups" button: the LLM names the groups on screen the cache could not. */
export async function nameUnnamedClusters() {
  const s = useStore.getState(), m = getModel(), todo = unnamed(m, s);
  if (!m || !todo.length || s.llm.status === "busy") return;
  useStore.setState(st => ({ llm: { ...st.llm, status: "busy" } }));
  try {
    await ask(m, todo, false);
    useStore.setState(st => ({ llm: { ...st.llm, status: "on" } }));
  } catch {
    checked = Date.now();
    useStore.setState(st => ({ llm: { ...st.llm, status: "off" } }));  // e.g. the LLM server was stopped
  }
}
