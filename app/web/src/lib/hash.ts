/** FNV-1a of some numbers, as a short text: a key for a set of papers. */
export function fnv(values: Iterable<number>): string {
  let h = 0x811c9dc5;
  for (const v of values) h = Math.imul(h ^ v, 0x01000193);
  return (h >>> 0).toString(16);
}
