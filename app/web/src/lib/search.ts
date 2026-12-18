// Searching the library, the same on the map and the Topics page. Keyword search looks for the query's words in a
// paper's names: title, authors, venue, the methods it proposes, modifies, evaluates, uses, or explains (step 3e: by any
// of their names, as the method list aligns them), its datasets and its vocabulary terms with their aliases (step 2);
// an acronym also matches its long form. Every word must match
// somewhere, and papers rank by where: a title or a proposed method counts more than a term. Semantic search (the
// server's embeddings) is fused with a looser keyword ranking, so names that embeddings handle poorly (MYNN, ERA5,
// Cabauw) still lift the papers that carry them.
import { targetName, type Data, type Paper } from "../api";
import { T, fmt } from "../text";

/** A paper found: its score (cosine for semantic search, null for keywords) and where the words matched. */
export type Hit = { id: string; score: number | null; why: string[] };

type Field = { text: string; weight: number; why?: string };  // `why`: shown with the result; none for title and authors
const ROLE_WEIGHT = { proposed: 4, modified: 3, evaluated: 2, used: 2, explained: 1.5 } as const;
// Words that say nothing about a paper's subject; kept out of the ranking fused with semantic search
const STOP = new Set(("a an and are as at by for from in into is of on or the to with without about using based via new novel " +
  "improved study studies analysis approach method methods model models paper toward towards").split(" "));
const COMMON = 0.15;  // in the fused ranking, words in more of the papers than this say little and are left out
const FUSE_K = 60;    // reciprocal rank fusion: 1 / (K + rank) from each ranking

const indexes = new WeakMap<Data, Map<string, Field[]>>();

function fields(D: Data, p: Paper): Field[] {
  const f: Field[] = [{ text: p.title, weight: 5 }, { text: p.authors.join("; "), weight: 4 }];
  if (p.venue) f.push({ text: p.venue, weight: 1, why: fmt(T.match.venue, { v: p.venue }) });
  const c = p.contribution;
  if (c?.new_method) f.push({ text: c.new_method, weight: 4, why: fmt(T.match.new_method, { v: c.new_method }) });
  // Methods under their aligned names (step 3e), found by any name the method list or the paper gives them; step 3b's
  // labels as written while a paper has none
  const methods = p.methods.length ? p.methods : (c?.methods ?? []).map(m => ({ ...m, variant: "", wordings: [] as string[] }));
  for (const m of methods) {
    const names = [m.name, m.variant, ...(D.method_aliases?.[m.name] ?? []), ...(m.wordings ?? [])].filter(Boolean);
    f.push({ text: names.join("; "), weight: ROLE_WEIGHT[m.role], why: fmt(T.match.method, { role: m.role, v: m.name }) });
  }
  for (const d of p.datasets) f.push({ text: d, weight: 2, why: fmt(T.match.dataset, { v: d }) });
  for (const t of new Set(p.terms)) f.push({ text: [t, ...(D.aliases?.[t] ?? [])].join("; "), weight: 1.5, why: fmt(T.match.term, { v: t }) });
  return f.map(x => ({ ...x, text: x.text.toLowerCase() }));
}

function index(D: Data): Map<string, Field[]> {
  let ix = indexes.get(D);
  if (!ix) { ix = new Map(Object.entries(D.papers).map(([id, p]) => [id, fields(D, p)])); indexes.set(D, ix); }
  return ix;
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** A word matches where a word starts ('les' finds 'LES' but not 'particles'); an acronym's long form matches too. */
function matcher(D: Data, word: string): RegExp {
  const long = D.acronymsLower?.get(word);
  const alts = [word, ...(long ? [long] : [])].map(w => escape(w));
  return new RegExp(`(?:^|[^\\p{L}\\p{N}])(?:${alts.join("|")})`, "u");
}

function words(q: string): string[] {
  return q.toLowerCase().split(/[\s,;]+/).map(w => w.replace(/^["'(]+|["'),.:]+$/g, "")).filter(Boolean);
}

/** The field of a paper that counts most among those the word is in. */
function bestMatch(fs: Field[], re: RegExp): Field | null {
  let best: Field | null = null;
  for (const f of fs) if ((!best || f.weight > best.weight) && re.test(f.text)) best = f;
  return best;
}

/** Papers among `ids` with every word of `q` somewhere, best first. */
export function keywordSearch(D: Data, ids: string[], q: string): Hit[] {
  const ws = words(q);
  if (!ws.length) return [];
  const ix = index(D), res = ws.map(w => matcher(D, w));
  const phrase = ws.length > 1 ? q.trim().toLowerCase() : null;
  const hits: Hit[] = [], scores = new Map<string, number>();
  for (const id of ids) {
    const fs = ix.get(id);
    if (!fs) continue;
    let score = 0;
    const why = new Set<string>();
    for (const re of res) {
      const best = bestMatch(fs, re);
      if (!best) { score = -1; break; }
      score += best.weight;
      if (best.why) why.add(best.why);
    }
    if (score < 0) continue;
    if (phrase) for (const f of fs) if (f.text.includes(phrase)) { score += 2 * f.weight; break; }
    scores.set(id, score);
    hits.push({ id, score: null, why: [...why].slice(0, 2) });
  }
  return hits.sort((a, b) => scores.get(b.id)! - scores.get(a.id)!);
}

/** The looser ranking that goes into semantic search: any of the query's rarer words, weighted by how rare. */
function anyWordRanking(D: Data, ids: string[], q: string): Map<string, { rank: number; why: string[] }> {
  const ix = index(D), n = ix.size;
  const ws = [...new Set(words(q))].filter(w => !STOP.has(w) && w.length > 1);
  const scored = new Map<string, { score: number; why: Set<string> }>();
  for (const w of ws) {
    const re = matcher(D, w), found: [string, Field][] = [];
    for (const [id, fs] of ix) {
      const best = bestMatch(fs, re);
      if (best) found.push([id, best]);
    }
    if (!found.length || found.length > COMMON * n) continue;
    const idf = Math.log(n / found.length);
    for (const [id, f] of found) {
      const e = scored.get(id) ?? { score: 0, why: new Set<string>() };
      e.score += idf * f.weight;
      if (f.why) e.why.add(f.why);
      scored.set(id, e);
    }
  }
  const keep = new Set(ids);
  const order = [...scored].filter(([id]) => keep.has(id)).sort((a, b) => b[1].score - a[1].score);
  return new Map(order.map(([id, e], i) => [id, { rank: i, why: [...e.why].slice(0, 2) }]));
}

/** The server's semantic ranking (api.semanticSearch) of the papers `keep` lets through, best first; with the query's
 * text, fused with its keyword ranking: reciprocal rank fusion, so a paper high in either list comes up, and highest
 * when both agree. The score stays the cosine; "all" notes which facet a paper matched best. */
export function semanticHits(D: Data, r: { ids: string[]; scores: number[]; cosine: number[]; matched?: string[] },
  q: string | null, keep: (id: string) => boolean): Hit[] {
  const order = r.ids.map((_, i) => i).filter(i => keep(r.ids[i])).sort((a, b) => r.scores[b] - r.scores[a]);
  const hits = order.map(i => ({ id: r.ids[i], score: r.cosine[i], why: r.matched ? [fmt(T.match.closest, { facet: targetName(D, r.matched[i]).toLowerCase() })] : [] }));
  if (!q) return hits;
  const kw = anyWordRanking(D, hits.map(h => h.id), q);
  const fused = hits.map((h, i) => {
    const k = kw.get(h.id);
    return { hit: { ...h, why: [...h.why, ...(k?.why ?? [])] }, f: 1 / (FUSE_K + i) + (k ? 1 / (FUSE_K + k.rank) : 0) };
  });
  return fused.sort((a, b) => b.f - a.f).map(x => x.hit);
}
