// What the app reads of Zotero while it is open: your lists (paper projects and bookmarks; one of each is highlighted,
// and papers can be added to it) and the inbox, whose papers are marked as new.
import { addToList, ApiError, createList, fetchLists, inboxItems, listItems, undoAddToList, type ListKind } from "./api";
import { loadText, saveText } from "./lib/storage";
import { LIST_KINDS, useStore, type ActiveList } from "./store";
import { T } from "./text";

const set = useStore.setState, get = useStore.getState;

/** The papers here of these Zotero items: every attachment of an item. */
function papersOf(items: string[]) {
  const keys = new Set(items), D = get().D!;
  return new Set(Object.keys(D.papers).filter(id => keys.has(D.papers[id].zotero_key)));
}

// ---------- your lists ----------
const LIST_KEYS: Record<ListKind, string> = { project: "highlight-project", bookmark: "highlight-bookmark" };  // per browser
const setActive = (kind: ListKind, active: ActiveList | null) => set(kind === "project" ? { project: active } : { bookmark: active });

/** The lists of both kinds (`fresh`: as they are in Zotero now); highlights again the ones this browser had. */
export const loadLists = (fresh = false) => Promise.all(LIST_KINDS.map(async kind => {
  const put = (reason: string, list = get().lists[kind].list) => set(s => ({ lists: { ...s.lists, [kind]: { loaded: true, reason, list } } }));
  try {
    const { lists } = await fetchLists(kind, fresh), saved = loadText(LIST_KEYS[kind]);
    put("", lists);
    if (lists.some(x => x.key === saved)) await selectList(kind, saved);
    else setActive(kind, null);  // e.g. deleted in Zotero
  } catch (e) {
    put(e instanceof ApiError ? e.message : T.notes.no_answer, []);
  }
}));

/** Highlight a list's papers (null: none); remembered in this browser. */
export async function selectList(kind: ListKind, key: string | null) {
  saveText(LIST_KEYS[kind], key);
  const x = get().lists[kind].list.find(x => x.key === key), now = get()[kind];
  if (!x) { setActive(kind, null); return; }
  setActive(kind, { ...x, ids: now?.key === x.key ? now.ids : null });  // a reload keeps the marks until the answer
  try {
    const { items } = await listItems(kind, x.key);
    if (get()[kind]?.key === x.key) setActive(kind, { ...x, ids: papersOf(items) });
  } catch { /* its papers stay as they were; Reload in the menu asks again */ }
}

/** Add papers to the highlighted list of a kind in Zotero; how many are in it now and how many are not. */
export async function addPapers(kind: ListKind, papers: string[]): Promise<{ added: number; failed: number }> {
  const x = get()[kind];
  if (!x) return { added: 0, failed: papers.length };
  const { items, added: put } = await addToList(kind, x.key, papers), inside = papersOf(items), now = get()[kind];
  if (put.length) set(s => ({ adds: [...s.adds, { kind, key: x.key, name: x.name, items: put, papers }] }));
  if (now?.key === x.key) {
    if (now.ids) setActive(kind, { ...now, ids: new Set([...now.ids, ...inside]) });
    else selectList(kind, x.key);  // its papers could not be read before
  }
  const added = papers.filter(id => inside.has(id)).length;
  return { added, failed: papers.length - added };
}

/** Undo the latest add: its items leave the list in Zotero again, those that were in it before stay. */
export async function undoAdd(): Promise<{ name: string; undone: number; failed: number } | null> {
  const last = get().adds.at(-1);
  if (!last) return null;
  const drop = (left: string[]) => set(s => ({ adds: s.adds.flatMap(a => a !== last ? [a] : left.length ? [{ ...a, items: left }] : []) }));
  let left: string[];
  try {
    ({ left } = await undoAddToList(last.kind, last.key, last.items));
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) drop([]);  // the list is gone: nothing to undo, so do not offer it again
    throw e;
  }
  drop(left);
  const out = papersOf(last.items.filter(i => !left.includes(i))), now = get()[last.kind];
  if (now?.key === last.key && now.ids) setActive(last.kind, { ...now, ids: new Set([...now.ids].filter(id => !out.has(id))) });
  return { name: last.name, undone: last.items.length - left.length, failed: left.length };
}

/** Make a new bookmark list in Zotero and highlight it. */
export async function newBookmarkList(name: string) {
  const made = await createList(name), b = get().lists.bookmark;
  if (!b.list.some(x => x.key === made.key)) {
    const list = [...b.list, made].sort((p, q) => p.name.localeCompare(q.name));
    set(s => ({ lists: { ...s.lists, bookmark: { ...b, list } } }));
  }
  await selectList("bookmark", made.key);
}

// ---------- the inbox ----------
const INBOX_EVERY = 15_000;  // ms between looks while the page is on screen

async function loadInbox() {
  if (!get().D || document.hidden) return;
  try {
    const r = await inboxItems(), now = get().inbox, reason = r.reason ?? "";
    if (r.name === now.name && reason === now.reason && r.items.join() === now.items.join()) return;  // nothing to redraw
    set({ inbox: { name: r.name, reason, ids: papersOf(r.items), items: r.items } });
  } catch { /* the server or Zotero is out of reach: the marks stay as they were */ }
}

/** Keeps the marks in step with Zotero: at once when the page comes back on screen, else every few seconds. */
export function watchInbox() {
  loadInbox();
  setInterval(loadInbox, INBOX_EVERY);
  document.addEventListener("visibilitychange", loadInbox);
  window.addEventListener("focus", loadInbox);
}
