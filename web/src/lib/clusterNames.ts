// LLM names for the clusters of a flat cut (see cluster_labels.py), kept per cluster membership: the same papers get the
// same name whatever the threshold. Shortly after the clusters stop changing, names come from the server's cache alone
// (which also lends a name to a cluster that changed by a few papers); the LLM names the rest only on request (the
// "Name groups" button), since that takes a few seconds.
import { clusterNamerStatus, nameClusters } from "../api";
import { getModel, useStore } from "../store";
import type { Cluster, Model } from "./model";

export const NAME_DELAY = 1000;  // ms the clusters must stay the same before the cache is asked
const RECHECK = 30_000;          // ms before asking again whether the LLM is up, after it was not

const keys = new WeakMap<Cluster, string>();
/** The cluster's facet and members as a short key (FNV-1a of the sorted paper ids). */
export function clusterKey(m: Model, facet: string, c: Cluster): string {
  let k = keys.get(c);
  if (!k) {
    let h = 0x811c9dc5;
    for (const ch of c.members.map(i => m.F.ids[i]).sort().join("\n")) h = Math.imul(h ^ ch.charCodeAt(0), 0x01000193);
    k = `${facet}:${c.members.length}:${(h >>> 0).toString(16)}`;
    keys.set(c, k);
  }
  return k;
}

/** The LLM name of a cluster on screen, if it has one (flat cuts only). */
export function llmName(m: Model, c: Cluster, s = useStore.getState()): string | undefined {
  return s.mode === "flat" ? s.llmNames[clusterKey(m, s.facet, c)] : undefined;
}

/** The clusters on screen the cache had no name for, so the button can offer to name them. */
export function unnamed(m: Model | null, s = useStore.getState()): Cluster[] {
  if (!m || s.mode !== "flat") return [];
  return m.clusters.filter(c => { const k = clusterKey(m, s.facet, c); return s.llmUnnamed[k] && !(k in s.llmNames); });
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

async function ask(m: Model, facet: string, clusters: Cluster[], cachedOnly: boolean) {
  const names = await nameClusters(facet, clusters.map(c => c.members.map(i => m.F.ids[i])), cachedOnly);
  const named: Record<string, string> = {}, none: Record<string, true> = {};
  clusters.forEach((c, j) => { if (names[j]) named[clusterKey(m, facet, c)] = names[j]!; else none[clusterKey(m, facet, c)] = true; });
  useStore.setState(st => ({ llmNames: { ...st.llmNames, ...named }, llmUnnamed: { ...st.llmUnnamed, ...none } }));
}

/** Names from the server's cache for the clusters on screen that have none yet; called NAME_DELAY after the last change. */
export async function lookUpClusterNames() {
  const s = useStore.getState(), m = getModel();
  if (s.mode !== "flat" || !m || !m.clusters.length) return;
  checkStatus();
  const todo = m.clusters.filter(c => { const k = clusterKey(m, s.facet, c); return !(k in s.llmNames) && !s.llmUnnamed[k]; });
  if (todo.length) try { await ask(m, s.facet, todo, true); } catch { /* the server is down; nothing to show */ }
}

/** The "Name groups" button: the LLM names the clusters on screen the cache could not. */
export async function nameUnnamedClusters() {
  const s = useStore.getState(), m = getModel(), todo = unnamed(m, s);
  if (!m || !todo.length || s.llm.status === "busy") return;
  useStore.setState(st => ({ llm: { ...st.llm, status: "busy" } }));
  try {
    await ask(m, s.facet, todo, false);
    useStore.setState(st => ({ llm: { ...st.llm, status: "on" } }));
  } catch {
    checked = Date.now();
    useStore.setState(st => ({ llm: { ...st.llm, status: "off" } }));  // e.g. the LLM server was stopped
  }
}
