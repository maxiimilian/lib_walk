// The clustering on screen, computed from the settings. Both modes cut the facet's consensus tree (average linkage):
// "flat" (shown as Distance cut) cuts the open group's part of it at one distance, and an opened group is cut again
// at a distance of its own; "drill" (Top-down split) splits the open group by the next level (a label, another
// facet's clusters, or this facet's own tree below the chosen levels, into a number of groups).
// The distances set in a facet's distance cut (`cuts`) hold everywhere: wherever another facet's clusters are used (as a
// level, to color by), they are the ones its own map shows (facetClusters).
import type { Data, Facet } from "../api";
import { fnv } from "./hash";
import { color, NOISE, type Category, type Labels } from "./labels";
import { countsUnder, cutTree, leavesOf, splitNode } from "./tree";
import { T, fmt } from "../text";

export const HIDDEN = -2;    // papers outside the open drill-down group, drawn faintly
export const EXCLUDED = -3;  // papers of a hidden item type, not shown at all
const MAX_CLUSTERS = 150;
const DEFAULT_CLUSTERS = 20;

export type Mode = "flat" | "drill";
/** An opened group */
export type Crumb = { name: string; short: string; members: number[] };
/** The distances set in the facets' distance cuts, by cutKey; what is not in it has its default. */
export type Cuts = Record<string, number>;
export type Settings = {
  facet: string; mode: Mode; levels: string[]; path: Crumb[];
  perLevel: number; minSize: number; cuts: Cuts; colorBy: string;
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

/** Where `cuts` keeps the distance of a facet's whole map (members null) or of one of its groups: by the group's papers
 * (rows of the facet), so it is found again however it was reached. */
export const cutKey = (facet: string, members: number[] | null) =>
  members ? `${facet}:${members.length}:${fnv([...members].sort((a, b) => a - b))}` : `${facet}:all`;

/** The rows of F whose item types are shown. Hidden ones leave the whole clustering. */
function keptRows(D: Data, F: Facet, hiddenTypes: string[]) {
  const hidden = new Set(hiddenTypes);
  return F.ids.flatMap((id, i) => (hidden.has(D.papers[id].type_group) ? [] : [i]));
}

type Shown = Pick<Settings, "cuts" | "minSize" | "hiddenTypes">;
/** The distance cut of a facet's whole map (members null) or of one of its groups, at the distance set there or else the
 * default: its groups (rows of the facet), largest first. */
function distanceCut(D: Data, s: Shown, facet: string, members: number[] | null) {
  const F = D.facets[facet], rows = members ?? keptRows(D, F, s.hiddenTypes), set = s.cuts[cutKey(facet, members)] ?? null;
  const heights = members ? scopeHeights(F, members) : F.heights;
  // Cutting the whole tree and keeping the group's papers equals cutting the tree restricted to them.
  const cutAt = (t: number) => {
    const raw = cutTree(F.linkage, F.ids.length, t), by = new Map<number, number[]>();
    rows.forEach(i => { if (!by.has(raw[i])) by.set(raw[i], []); by.get(raw[i])!.push(i); });
    return [...by.values()].filter(m => m.length >= s.minSize).sort((a, b) => b.length - a.length);
  };
  let threshold = clampThreshold(heights, set);
  if (members && set === null) threshold = splittingThreshold(heights, threshold, t => cutAt(t).length);
  return { heights, threshold, groups: cutAt(threshold) };
}

/** The distance a facet's whole map is cut at. */
export const mapDistance = (D: Data, cuts: Cuts, facet: string) => clampThreshold(D.facets[facet].heights, cuts[cutKey(facet, null)] ?? null);

/** A facet's clusters as its own map shows them in a distance cut, with the same numbers and colors. For an opened group
 * (within: its papers) that lies in a single cluster, that cluster's subclusters (3.1, 3.2, ...), at the distance set
 * there, and so on down. */
function facetClusters(D: Data, s: Shown, facet: string, within: string[] | null) {
  const asked = within ? rowsOf(D.facets[facet], within) : [];
  let prefix = "", { groups } = distanceCut(D, s, facet, null);
  while (asked.length) {
    const k = groups.findIndex(g => { const has = new Set(g); return asked.every(i => has.has(i)); });
    const below = k < 0 ? [] : distanceCut(D, s, facet, groups[k]).groups;
    if (below.length < 2) break;
    prefix += `${k + 1}.`;
    groups = below;
  }
  return groups.map((members, k) => ({ members, short: prefix + (k + 1), color: color(k) }));
}

/** The k largest branches of the tree restricted to these rows, largest first. */
function treeGroups(F: Facet, scope: number[], k: number, minSize: number): number[][] {
  const n = F.ids.length, mask = new Uint8Array(n);
  scope.forEach(i => { mask[i] = 1; });
  const cnt = countsUnder(F.linkage, n, mask);
  return splitNode(F.linkage, n, 2 * n - 2, k, minSize, v => cnt[v])
    .map(v => leavesOf(F.linkage, n, v).filter(i => mask[i])).sort((a, b) => b.length - a.length);
}

/** Another facet's clusters as categories of the papers. */
function facetCategories(D: Data, s: Shown, facet: string, within: string[] | null): { label: Map<string, number>; cats: Category[] } {
  const G = D.facets[facet], groups = facetClusters(D, s, facet, within), label = new Map<string, number>();
  groups.forEach((g, c) => g.members.forEach(i => label.set(G.ids[i], c)));
  const cats = groups.map(g => ({
    name: `${D.facet_names[facet]} ${g.short}`, short: g.short, color: g.color,
    definition: topTerms(G, g.members, 3).map(([t]) => t).join(", "),
  }));
  return { label, cats };
}

export function computeModel(D: Data, L: Labels, s: Settings): Model {
  const F = D.facets[s.facet], n = F.ids.length, drill = s.mode === "drill";
  const kept = keptRows(D, F, s.hiddenTypes);
  const scope = s.path.length ? s.path[s.path.length - 1].members : kept;
  const levels = levelsOf(D, L, s);
  const keyAt = (d: number) => levels[d] ?? s.facet;
  const levelKey = keyAt(s.path.length);
  const open = s.path.length ? scope : null, openIds = open && idsOf(F, open);
  const cut = drill ? null : distanceCut(D, s, s.facet, open);

  let groups: Group[];
  if (drill && L[levelKey]) {
    const { cats, of } = L[levelKey], by: number[][] = cats.map(() => []);
    scope.forEach(i => { const j = of(D.papers[F.ids[i]]); if (j >= 0) by[j].push(i); });
    groups = by.flatMap((m, j) => (m.length >= s.minSize
      ? [{ members: m, short: cats[j].short, title: cats[j].name, definition: cats[j].definition, color: cats[j].color }] : []));
  } else if (drill && levelKey !== s.facet) {
    // Another facet's clusters keep their numbers and colors; here only their papers in the open group.
    const G = D.facets[levelKey], here = new Set(scope);
    groups = facetClusters(D, s, levelKey, openIds).map(g => ({
      members: rowsOf(F, idsOf(G, g.members)).filter(i => here.has(i)),
      short: `${D.facet_names[levelKey]} ${g.short}`, color: g.color, facet: levelKey,
    })).filter(g => g.members.length >= s.minSize);
  } else {
    groups = (cut ? cut.groups : treeGroups(F, scope, s.perLevel, s.minSize)).map(members => ({ members, facet: s.facet }));
  }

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
      short = g.short ?? String(k + 1);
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
    const { label, cats } = facetCategories(D, s, s.colorBy, openIds);
    cmp = Int32Array.from(F.ids, id => label.get(id) ?? -1);
    cmpCats = cats;
  }
  return {
    F, labels, clusters, scope, kept: kept.length, levelKey, cmp, cmpCats,
    threshold: cut?.threshold ?? mapDistance(D, s.cuts, s.facet), heights: cut?.heights ?? F.heights,
  };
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
