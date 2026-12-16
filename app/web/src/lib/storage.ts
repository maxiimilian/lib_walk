// What this browser remembers. Every call fails quietly where the browser keeps no storage (e.g. some private windows):
// then a choice lasts until the page reloads.

export function loadText(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
/** null forgets the key. */
export function saveText(key: string, value: string | null) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch { /* no storage */ }
}

/** A stored value of the same kind as `fallback` (a list, or an object), else the fallback. */
export function loadJson<T extends object>(key: string, fallback: T): T {
  try {
    const v = JSON.parse(loadText(key) ?? "null");
    if (v && typeof v === "object" && Array.isArray(v) === Array.isArray(fallback)) return v;
  } catch { /* not JSON */ }
  return fallback;
}
export const saveJson = (key: string, value: object) => saveText(key, JSON.stringify(value));
