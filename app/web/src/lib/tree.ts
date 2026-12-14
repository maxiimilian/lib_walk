// Cutting and splitting scipy linkage trees. Node ids follow scipy: leaves 0..n-1, merge row i is node n + i.

export type Linkage = number[][];

/** Cluster representative of each leaf after the merges with distance <= t (average linkage is monotone). */
export function cutTree(Z: Linkage, n: number, t: number, maxMerges = Infinity): Int32Array {
  const parent = new Int32Array(n).map((_, i) => i);
  const find = (i: number) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  const rep = new Int32Array(2 * n);
  for (let i = 0; i < n; i++) rep[i] = i;
  for (let i = 0; i < Z.length && i < maxMerges && Z[i][2] <= t; i++) {
    const a = find(rep[Z[i][0]]), b = find(rep[Z[i][1]]);
    parent[b] = a;
    rep[n + i] = a;
  }
  return Int32Array.from({ length: n }, (_, i) => find(i));
}

export function leavesOf(Z: Linkage, n: number, v: number): number[] {
  const out: number[] = [], stack = [v];
  while (stack.length) {
    const u = stack.pop()!;
    if (u < n) out.push(u); else stack.push(Z[u - n][0], Z[u - n][1]);
  }
  return out;
}

/** Leaves in `mask` under each tree node. */
export function countsUnder(Z: Linkage, n: number, mask: Uint8Array): Int32Array {
  const cnt = new Int32Array(2 * n - 1);
  for (let i = 0; i < n; i++) cnt[i] = mask[i];
  Z.forEach(([a, b], r) => { cnt[n + r] = cnt[a] + cnt[b]; });
  return cnt;
}

/**
 * Split the highest merge among the current branches until there are k of at least minSize papers.
 * Smaller branches split off on the way stay unclustered. size(v) counts the papers of a group under v,
 * so starting from the root splits the tree restricted to that group.
 */
export function splitNode(Z: Linkage, n: number, root: number, k: number, minSize: number, size: (v: number) => number): number[] {
  if (size(root) < minSize) return [];
  const big = [root], final = new Set<number>();
  while (big.length < k) {
    let j = -1;
    big.forEach((v, i) => { if (v >= n && !final.has(v) && (j < 0 || Z[v - n][2] > Z[big[j] - n][2])) j = i; });
    if (j < 0) break;
    const v = big[j], kids = Z[v - n].slice(0, 2).filter(c => size(c) >= minSize);
    if (kids.length) big.splice(j, 1, ...kids); else final.add(v);  // keep it whole rather than dissolve it
  }
  return big;
}
