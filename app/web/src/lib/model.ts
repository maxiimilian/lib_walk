// The clustering on screen, computed from the settings. Both modes cut the facet's consensus tree (average linkage):
// "flat" (shown as Distance cut) cuts the open group's part of it at one distance, and an opened group is cut again
// at a distance of its own; "drill" (Top-down split) splits the open group by the next level (a label, another
// facet's clusters, or this facet's own tree below the chosen levels) into a number of groups.
import type { Data, Facet } from "../api";
import { color, NOISE, type Category, type Labels } from "./labels";
import { countsUnder, cutTree, leavesOf, splitNode } from "./tree";
import { T, fmt } from "../text";

export const HIDDEN = -2;    // papers outside the open drill-down group, drawn faintly
export const EXCLUDED = -3;  // papers of a hidden item type, not shown at all
const MAX_CLUSTERS = 150;
const DEFAULT_CLUSTERS = 20;

export type Mode = "flat" | "drill";
/** An opened group. cut: in a distance cut, the distance of the level it was opened from (null: that level's default). */
export type Crumb = { name: string; short: string; members: number[]; cut?: number | null };
export type Settings = {
  facet: string; mode: Mode; levels: string[]; path: Crumb[];
  perLevel: number; minSize: number; threshold: number | null; colorBy: string;
  hiddenTypes: string[];  // item types left out of everything
};
type Group = { members: number[]; short?: string; title?: string; definition?: string; facet?: string; color?: string };
export type Cluster = {
  k: number; members: number[]; short: string; name: string; color: string;
  title?: string; definition?: string;
  facet: string;  // whose terms describe it
  cx: number; cy: number;
};
export type Model = {
  F: Facet;
  labels: Int32Array;    // cluster of each row of F, -1 unclustered, HIDDEN outside the open group
  clusters: Cluster[];
  scope: number[];       // rows in the open group
  kept: number;          // rows of the item types shown
  levelKey: string;      // what splits the open group
  threshold: number;
  cmp: Int32Array | null;  // category of each row when coloring by something else, -1 none
  cmpCats: Category[];
  heights: number[];     // merge distances of the open group's part of the tree, ascending (the distance curve)
};

export const levelsOf = (D: Data, L: Labels, s: Pick<Settings, "levels" | "facet">) =>
  s.levels.filter(k => L[k] || (D.facets[k] && k !== s.facet));

export const levelName = (D: Data, L: Labels, k: string) => (L[k] ? L[k].name : fmt(T.labels.facet_clusters, { facet: D.facet_names[k] }));

/** The distances a cut can take: from MAX_CLUSTERS clusters to one. h: merge distances, ascending. */
export function thresholdRange(h: number[]): [number, number] {
  return h.length ? [h[Math.max(h.length - MAX_CLUSTERS, 0)], h[h.length - 1]] : [0, 1];
}
function defaultThreshold(h: number[]) {
  const k = Math.max(2, Math.min(DEFAULT_CLUSTERS, Math.floor((h.length + 1) / 10)));
  return h.length ? h[Math.max(h.length - k, 0)] : 0;
}
const clampThreshold = (h: number[], t: number | null) => {
  const [lo, hi] = thresholdRange(h);
  return t === null ? defaultThreshold(h) : Math.min(Math.max(t, lo), hi);
};
/** An opened group's default distance: `start`, or the largest one below it that gives at least two groups, as the first
 * merges undone often only peel off a few papers, too few for a group. `start` if none does. */
function splittingThreshold(h: number[], start: number, groupsAt: (t: number) => number) {
  if (groupsAt(start) > 1) return start;
  const [lo] = thresholdRange(h);
  return [...new Set(h)].reverse().find(t => t < start && t >= lo && groupsAt(t) > 1) ?? start;
}

/** Merge distances of the tree restricted to these rows: the merges with members of the group on both sides. */
function scopeHeights(F: Facet, scope: number[]): number[] {
  const n = F.ids.length, mask = new Uint8Array(n);
  scope.forEach(i => { mask[i] = 1; });
  const cnt = countsUnder(F.linkage, n, mask);
  return F.linkage.flatMap(([a, b, h]) => (cnt[a] && cnt[b] ? [h] : [])).sort((x, y) => x - y);
}

/** The largest branches of facet G's tree restricted to `scope` (rows of F). Papers missing from G stay unclustered. */
function treeGroups(F: Facet, G: Facet, scope: number[], k: number, minSize: number): number[][] {
  const n = G.ids.length, mask = new Uint8Array(n);
  rowsOf(G, idsOf(F, scope)).forEach(j => { mask[j] = 1; });
  const cnt = countsUnder(G.linkage, n, mask);
  return splitNode(G.linkage, n, 2 * n - 2, k, minSize, v => cnt[v])
    .map(v => leavesOf(G.linkage, n, v).filter(j => mask[j]).map(j => F.row.get(G.ids[j])!));
}

/** Clusters of facet G with the same count as on screen, largest first; names and colors by rank. */
function facetCategories(D: Data, facet: string, k: number): { label: Map<string, number>; cats: Category[] } {
  const G = D.facets[facet], n = G.ids.length, members = new Map<number, number[]>();
  cutTree(G.linkage, n, Infinity, n - k).forEach((r, i) => {
    if (!members.has(r)) members.set(r, []);
    members.get(r)!.push(i);
  });
  const groups = [...members.values()].sort((a, b) => b.length - a.length);
  const label = new Map<string, number>();
  groups.forEach((m, c) => m.forEach(i => label.set(G.ids[i], c)));
  const cats = groups.map((m, c) => ({
    name: `${D.facet_names[facet]} ${c + 1}`, short: String(c + 1), color: color(c),
    definition: topTerms(G, m, 3).map(([t]) => t).join(", "),
  }));
  return { label, cats };
}

export function computeModel(D: Data, L: Labels, s: Settings): Model {
  const F = D.facets[s.facet], n = F.ids.length, drill = s.mode === "drill";
  // Hidden item types leave the whole clustering, like papers outside an open drill-down group.
  const hidden = new Set(s.hiddenTypes);
  const kept = F.ids.flatMap((id, i) => (hidden.has(D.papers[id].type_group) ? [] : [i]));
  const scope = s.path.length ? s.path[s.path.length - 1].members : kept;
  const levels = levelsOf(D, L, s);
  const keyAt = (d: number) => levels[d] ?? s.facet;
  const levelKey = keyAt(s.path.length);
  // An opened group of a distance cut is cut again at a distance of its own, on its part of the tree.
  const heights = !drill && s.path.length ? scopeHeights(F, scope) : F.heights;
  // Cutting the whole tree and keeping the open group's papers equals cutting the tree restricted to them.
  const cutAt = (t: number) => {
    const raw = cutTree(F.linkage, n, t), members = new Map<number, number[]>();
    scope.forEach(i => { if (!members.has(raw[i])) members.set(raw[i], []); members.get(raw[i])!.push(i); });
    return [...members.values()].filter(m => m.length >= s.minSize);
  };
  let threshold = clampThreshold(heights, s.threshold);
  if (!drill && s.path.length && s.threshold === null) threshold = splittingThreshold(heights, threshold, t => cutAt(t).length);

  let groups: Group[];
  if (drill && L[levelKey]) {
    const { cats, of } = L[levelKey], by: number[][] = cats.map(() => []);
    scope.forEach(i => { const j = of(D.papers[F.ids[i]]); if (j >= 0) by[j].push(i); });
    groups = by.flatMap((m, j) => (m.length >= s.minSize
      ? [{ members: m, short: cats[j].short, title: cats[j].name, definition: cats[j].definition, color: cats[j].color }] : []));
  } else if (drill) {
    groups = treeGroups(F, D.facets[levelKey], scope, s.perLevel, s.minSize).map(m => ({ members: m, facet: levelKey }));
  } else {
    groups = cutAt(threshold).map(m => ({ members: m, facet: s.facet }));
  }
  if (!groups[0]?.title) groups.sort((a, b) => b.members.length - a.members.length);

  const labels = new Int32Array(n).fill(EXCLUDED);
  kept.forEach(i => { labels[i] = HIDDEN; });
  scope.forEach(i => { labels[i] = -1; });
  const parent = s.path[s.path.length - 1], d = s.path.length;
  const clusters = groups.map((g, k): Cluster => {
    g.members.forEach(i => { labels[i] = k; });
    // This facet's own levels are numbered 3, 3.1, 3.1.2; other levels by their name, e.g. "Goal 2".
    let short: string, name: string;
    if (d && (!drill || (g.facet === s.facet && keyAt(d - 1) === s.facet))) {
      short = `${parent.short}.${k + 1}`;
      name = `${parent.name}.${k + 1}`;
    } else {
      short = g.short ?? (!drill || g.facet === s.facet ? String(k + 1) : `${D.facet_names[g.facet!]} ${k + 1}`);
      name = parent ? `${parent.name} / ${short}` : short;
    }
    let cx = 0, cy = 0;
    g.members.forEach(i => { cx += F.xy[i][0]; cy += F.xy[i][1]; });
    return {
      k, members: g.members, short, name, color: g.color ?? color(k), title: g.title, definition: g.definition,
      facet: g.facet ?? s.facet, cx: cx / g.members.length, cy: cy / g.members.length,
    };
  });

  let cmp: Int32Array | null = null, cmpCats: Category[] = [];
  if (L[s.colorBy]) {
    const { of, cats } = L[s.colorBy];
    cmp = Int32Array.from(F.ids, id => of(D.papers[id]));
    cmpCats = cats;
  } else if (D.facets[s.colorBy] && s.colorBy !== s.facet) {
    const { label, cats } = facetCategories(D, s.colorBy, Math.max(2, clusters.length));
    cmp = Int32Array.from(F.ids, id => label.get(id) ?? -1);
    cmpCats = cats;
  }
  return { F, labels, clusters, scope, kept: kept.length, levelKey, threshold, cmp, cmpCats, heights };
}

/** The rows of facet F that these papers have (those without one are left out), and the other way around. */
export const rowsOf = (F: Facet, ids: Iterable<string>) => [...ids].flatMap(id => F.row.get(id) ?? []);
export const idsOf = (F: Facet, rows: number[]) => rows.map(i => F.ids[i]);

/** Terms of facet G that set these rows of G apart from the library (tf-idf), with their counts. */
function topTerms(G: Facet, rows: number[], k = 6): [string, number][] {
  const counts = new Map<string, number>(), N = G.terms.length;
  rows.forEach(j => G.terms[j].forEach(t => counts.set(t, (counts.get(t) ?? 0) + 1)));
  return [...counts].map(([t, c]) => [t, c, c * Math.log(N / G.df.get(t)!)] as const)
    .sort((a, b) => b[2] - a[2]).slice(0, k).map(([t, c]) => [t, c]);
}

/** Distinctive terms of a cluster (rows of F), in the vocabulary of facet G. */
export const clusterTerms = (F: Facet, G: Facet, members: number[], k = 6) =>
  topTerms(G, rowsOf(G, idsOf(F, members)), k);

/** How the members spread over the compared categories: effective number (exp of the entropy) and counts. */
export function spread(cmp: Int32Array, members: number[]) {
  const counts = new Map<number, number>();
  members.forEach(i => { const l = cmp[i]; if (l >= 0) counts.set(l, (counts.get(l) ?? 0) + 1); });
  const N = [...counts.values()].reduce((a, b) => a + b, 0);
  let h = 0;
  for (const c of counts.values()) h -= (c / N) * Math.log(c / N);
  return { eff: N ? Math.exp(h) : 0, counts: [...counts].sort((a, b) => b[1] - a[1]), total: N };
}

export const pointColor = (m: Model, i: number) => {
  if (m.cmp) { const c = m.cmp[i]; return c < 0 ? NOISE : m.cmpCats[c].color; }
  const k = m.labels[i];
  return k < 0 ? NOISE : m.clusters[k].color;
};
