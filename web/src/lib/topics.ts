// Which papers belong to a node of the topic tree: [] is the whole library, [topic], [topic, subtopic], or
// [UNASSIGNED] for papers step 3c has not assigned to the current tree.
import type { Data, Paper, TreeTopic } from "../api";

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

/** Drops the parts of a selection the tree no longer has (e.g. from an old link). */
export function validSelection(tree: TreeTopic[] | null, sel: string[]): string[] {
  if (sel[0] === UNASSIGNED) return [UNASSIGNED];
  const t = tree?.find(t => t.name === sel[0]);
  if (!t) return [];
  return t.subtopics.some(s => s.name === sel[1]) ? [t.name, sel[1]] : [t.name];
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
