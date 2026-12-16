// URL parts: names become lowercase slugs ('Cn2 Profiling and Forecasting' -> 'cn2-profiling-and-forecasting'), and are found
// again by comparing slugs, so older links with the plain names still work.
import type { Data } from "../api";

export const slug = (s: string) =>
  s.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

/** The item whose name has the same slug as a URL part. */
export function bySlug<T>(items: Iterable<T>, part: string, name: (x: T) => string): T | undefined {
  const s = slug(part);
  for (const x of items) if (slug(name(x)) === s) return x;
  return undefined;
}

export const paperPath = (id: string) => `/paper/${id.toLowerCase()}`;

/** A paper's attachment key from that or its Zotero item key, in any case (URLs have them in lower case). */
export function paperId(D: Data, part: string): string | undefined {
  if (D.papers[part]) return part;
  const k = part.toLowerCase();
  return Object.keys(D.papers).find(id => id.toLowerCase() === k)
    ?? Object.keys(D.papers).find(id => D.papers[id].zotero_key.toLowerCase() === k);
}
