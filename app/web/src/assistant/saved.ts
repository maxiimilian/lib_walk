// Conversations with the assistant, saved in this browser (IndexedDB: a conversation with its tool results can take a
// few hundred kB, too much for localStorage's ~5 MB). Nothing goes to the server. Every call fails quietly to an empty
// result where the browser keeps no storage (e.g. some private windows).

const DB = "libwalk", STORE = "chats";

export type Saved<Item, Sent> = {
  id: string; title: string; created: number; updated: number;
  key: string;          // the LLM and model it last ran with, "<backend>/<model>"
  messages: unknown[];  // what goes back to the server (OpenAI chat format)
  sent: Sent;           // the paper sets as they last went with a message
  items: Item[];        // what the panel shows
};

let db: Promise<IDBDatabase> | null = null;
function open(): Promise<IDBDatabase> {
  db ??= new Promise((resolve, reject) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE, { keyPath: "id" });
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => { db = null; reject(r.error); };
  });
  return db;
}

async function run<T>(mode: IDBTransactionMode, f: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const s = (await open()).transaction(STORE, mode).objectStore(STORE);
  return new Promise((resolve, reject) => {
    const r = f(s);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

/** All saved conversations, the most recent first. */
export async function listSaved<I, S>(): Promise<Saved<I, S>[]> {
  try {
    return ((await run("readonly", s => s.getAll())) as Saved<I, S>[]).sort((a, b) => b.updated - a.updated);
  } catch {
    return [];
  }
}

export async function putSaved<I, S>(chat: Saved<I, S>): Promise<boolean> {
  try { await run("readwrite", s => s.put(chat)); return true; } catch { return false; }
}

export async function deleteSaved(id: string): Promise<void> {
  try { await run("readwrite", s => s.delete(id)); } catch { /* no storage */ }
}
