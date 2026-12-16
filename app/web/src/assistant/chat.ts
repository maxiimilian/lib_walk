// The assistant's conversation. The library server talks to the LLM (chat.py, /api/chat) and runs its tools; this
// keeps the conversation, sends each message with a note of what the app shows and the sets of papers the app picks out
// (selected by hand, the search results, the highlighted project and bookmarks; each apart), and shows the events the server streams
// back: text, tool calls, and show_papers, which the app carries out.
import { create } from "zustand";
import { llmName } from "../lib/clusterNames";
import { membership, selectionName } from "../lib/topics";
import { getModel, isShown, showPaperList, useStore } from "../store";
import { deleteSaved, listSaved, putSaved, type Saved } from "./saved";
import { choice, fetchOptions, loadSettings, storeSettings, type Options, type Settings } from "./settings";
import { T, fmt } from "../text";

export type Usage = { prompt: number; completion: number; cost: number };
/** The sets of papers that can go with a message, kept apart */
export type SetKind = "manual" | "search" | "project" | "bookmark";
export type PaperSet = { ids: string[]; label: string };
export type PaperSets = Partial<Record<SetKind, PaperSet>>;
export const SET_KINDS: SetKind[] = ["manual", "search", "project", "bookmark"];
/** A paper outside the library that the assistant suggests, from OpenAlex (literature.py). `links`: how many of the
 *  papers asked about cite it or are cited by it, e.g. {cited: "6 of 8"}. */
export type Work = {
  id: string; title: string; authors: string; year: number | null; venue: string; citations: number;
  doi: string; url: string; reason: string; links: { cited?: string; citing?: string };
};
export type Item =
  | { kind: "user"; text: string; sets: { kind: SetKind; n: number; label: string }[] }
  | { kind: "assistant"; text: string; usage?: Usage }
  | { kind: "tool"; id: string; name: string; input: Record<string, unknown> | null; status: "running" | "done" | "error"; result?: string }
  | { kind: "works"; title: string; works: Work[] }
  | { kind: "note"; text: string };

type Sent = Partial<Record<SetKind, string>>;
export type SavedChat = Saved<Item, Sent>;

type ChatState = {
  open: boolean;
  focus: number;  // asks the composer to take the focus when it changes
  view: "chat" | "settings" | "history";
  chatId: string | null;    // the saved conversation on screen, once its first exchange is done
  saved: SavedChat[] | null;  // the saved conversations, loaded when the history opens
  settings: Settings;
  options: Options | null;  // the LLMs the server offers
  optionsNote: string;
  items: Item[];
  busy: boolean;
  include: Record<SetKind, boolean>;  // which sets go with the next messages
};

type Event =
  | { type: "text"; text: string }
  | { type: "tool"; id: string; name: string; input: Record<string, unknown> | null }
  | { type: "tool_done"; id: string; result: string; error: boolean }
  | { type: "show_papers"; ids: string[]; title: string }
  | { type: "suggestions"; title: string; works: Work[] }
  | { type: "note" | "error"; text: string }
  | { type: "done"; messages: unknown[]; model: string; usage: Usage };

const OPEN_KEY = "assistant-open";

function storedOpen() {
  try { return localStorage.getItem(OPEN_KEY) === "1"; } catch { return false; }
}

export const useChat = create<ChatState>(() => ({
  open: storedOpen(), focus: 0, view: "chat", settings: loadSettings(), options: null, optionsNote: "", items: [], busy: false, chatId: null, saved: null,
  include: { manual: true, search: true, project: true, bookmark: true },
}));
const set = useChat.setState, get = useChat.getState;

/** Open or close the panel; `focus` puts the cursor in the message box. */
export function setAssistantOpen(open: boolean, focus = false) {
  try { localStorage.setItem(OPEN_KEY, open ? "1" : "0"); } catch { /* no storage */ }
  set(s => ({ open, focus: focus ? s.focus + 1 : s.focus, view: focus ? "chat" : s.view }));
  if (open) loadOptions();
}
export const toggleInclude = (k: SetKind) => set(s => ({ include: { ...s.include, [k]: !s.include[k] } }));
export const setChatView = (view: ChatState["view"]) => {
  set({ view });
  if (view === "settings") loadOptions(true);
  if (view === "history") listSaved<Item, Sent>().then(saved => set({ saved }));
};
export function updateSettings(settings: Settings) {
  storeSettings(settings);
  set({ settings });
}
/** Ask the server which LLMs it offers (again with `fresh`, e.g. after the local one was started). */
export async function loadOptions(fresh = false) {
  if (get().options && !fresh) return;
  try {
    set({ options: await fetchOptions(), optionsNote: "" });
  } catch (e) {
    set({ optionsNote: fmt(T.notes.chat_options_failed, { error: (e as Error).message }) });
  }
}
if (storedOpen()) loadOptions();

// ---------- the conversation ----------
// The messages each exchange added, as the server returned them (OpenAI chat format, reasoning included), sent again
// with the next message. `sent`: each set of papers as it last went with a message, so an unchanged set goes as a short
// note instead of all its records again. Every finished exchange saves the conversation in this browser (saved.ts).
let history: { key: string; messages: unknown[]; sent: Sent; created: number } | null = null;
let abort: AbortController | null = null;
const SAVED_RESULT_CHARS = 4000;  // tool results are kept this long for the panel (it shows no more)

export function newChat() {
  abort?.abort();
  history = null;
  set({ items: [], busy: false, chatId: null, view: "chat" });
}
export const stop = () => abort?.abort();

async function saveChat() {
  const s = get();
  if (!history?.messages.length) return;
  const id = s.chatId ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
  const first = s.items.find(it => it.kind === "user");
  const title = first?.kind === "user" ? first.text.replace(/\s+/g, " ").slice(0, 120) : T.notes.chat_untitled;
  const items = s.items.map(it => it.kind === "tool" && it.result && it.result.length > SAVED_RESULT_CHARS
    ? { ...it, result: it.result.slice(0, SAVED_RESULT_CHARS) } : it);
  if (await putSaved<Item, Sent>({ id, title, created: history.created, updated: Date.now(), key: history.key,
    messages: history.messages, sent: history.sent, items })) set({ chatId: id });
}

/** Reopen a saved conversation, to read it or go on with it. */
export function openSaved(chat: SavedChat) {
  abort?.abort();
  history = { key: chat.key, messages: [...chat.messages], sent: { ...chat.sent }, created: chat.created };
  set({ items: chat.items, busy: false, chatId: chat.id, view: "chat" });
}
export async function removeSaved(id: string) {
  await deleteSaved(id);
  if (get().chatId === id) set({ chatId: null });  // what is on screen stays, and is saved anew on the next exchange
  set({ saved: await listSaved<Item, Sent>() });
}

/** The messages for another LLM: providers' reasoning blocks belong to the model that wrote them. */
const withoutReasoning = (ms: unknown[]) => ms.map(m => {
  if (!m || typeof m !== "object" || !("reasoning_details" in m)) return m;
  const { reasoning_details: _, ...rest } = m as Record<string, unknown>;
  return rest;
});

// ---------- what the app shows, sent with each message ----------
type AppState = ReturnType<typeof useStore.getState>;

/** The sets of papers the app picks out now: selected by hand, the results list on the map, the highlighted project and bookmark list. */
export function paperSets(s: AppState = useStore.getState()): PaperSets {
  const out: PaperSets = {};
  if (!s.D) return out;
  if (s.picked.length) out.manual = { ids: s.picked, label: "" };
  if (s.page === "map" && s.panels.results && s.results?.length) {
    const Q = s.query, facet = s.D.facet_names[s.facet]?.toLowerCase();
    const label = Q.kind === "list" && Q.own ? `listed by the user: ${Q.note}` : Q.kind === "list" ? `listed by you with show_papers: ${Q.note}`
      : Q.kind === "similar" ? `closest by ${facet} to ${Q.paper} '${s.D.papers[Q.paper]?.title}'`
      : Q.kind === "meaning" ? `closest by ${facet} to '${Q.q}'` : `titles, authors or new methods containing '${Q.q}'`;
    out.search = { ids: s.results.map(r => r.id), label };
  }
  if (s.project?.ids?.size) out.project = { ids: [...s.project.ids], label: s.project.name };
  if (s.bookmark?.ids?.size) out.bookmark = { ids: [...s.bookmark.ids], label: s.bookmark.name };
  return out;
}

function setLines(sets: PaperSets) {
  const out = [];
  if (sets.manual) out.push(`papers selected by hand: ${sets.manual.ids.length}, ringed orange on the map (<selected_papers>)`);
  if (sets.search) out.push(`results list: ${sets.search.ids.length} papers, ${sets.search.label}, circled on the map (<search_results>)`);
  if (sets.project) out.push(`highlighted paper project: ${sets.project.label}, ${sets.project.ids.length} papers, ringed on the map (<project_papers>)`);
  if (sets.bookmark) out.push(`highlighted bookmark list: ${sets.bookmark.label}, ${sets.bookmark.ids.length} papers, ringed on the map (<bookmarked_papers>)`);
  return out;
}

function viewNote(sets: PaperSets) {
  const s = useStore.getState(), m = getModel();
  if (!s.D || !m) return "";
  if (s.page === "status") {
    const what = "the library's status (possible duplicates, PDFs the pipeline has not finished, items without a PDF)";
    return `\n\n<view>${[`page: ${what}`, ...setLines(sets)].join("\n")}</view>`;
  }
  if (s.page === "topics") {
    const n = Object.entries(s.D.papers).filter(([id, p]) => isShown(id) && (!s.topicSet || s.topicSet.ids.includes(id)) && membership(p, s.topicSel) === "main").length;
    const parts = [`page: topic list (no map)`, `open node: ${selectionName(s.topicSel)} (${n} papers before filters)`];
    if (s.topicSet) parts.splice(1, 0, `list limited to the ${s.topicSet.ids.length} papers of ${s.topicSet.label}`);
    const f = Object.entries(s.topicFilters).filter(([, v]) => v?.length).map(([k, v]) => `${k}: ${v!.join(" or ")}`);
    if (f.length) parts.push(`list filtered by ${f.join("; ")}`);
    if (s.topicGroup) parts.push(`grouped by ${s.topicGroup}`);
    const Q = s.topicQuery;
    if (Q.q.trim() && s.topicHits) parts.push(`list limited to a ${Q.kind === "words" ? "keyword" : `semantic (${Q.target})`} search for "${Q.q.trim()}": ${s.topicHits.length} papers`);
    if (s.hiddenTypes.length) parts.push(`hidden item types: ${s.hiddenTypes.join(", ")}`);
    if (s.dialog && s.selected) parts.push(`paper open: ${s.selected} "${s.D.papers[s.selected]?.title}"`);
    return `\n\n<view>${[...parts, ...setLines(sets)].join("\n")}</view>`;
  }
  const parts = [`facet: ${s.D.facet_names[s.facet]}`, `mode: ${s.mode === "drill" ? "top-down split (a set number of groups per level)" : `distance cut at ${m.threshold.toFixed(2)}`}`];
  parts.push(`open group: ${s.path.length ? s.path.map(p => p.name).join(" › ") + ` (${s.path.at(-1)!.members.length} papers)` : `all ${m.kept} papers`}`);
  if (s.mode === "drill") parts.push(`its groups: ${m.clusters.slice(0, 12).map(c => `${c.name}${llmName(m, c) ? ` "${llmName(m, c)}"` : ""} (${c.members.length})`).join("; ")}`);
  else parts.push(`groups of the cut: ${m.clusters.slice(0, 20).map(c => `${c.short}${llmName(m, c) ? ` "${llmName(m, c)}"` : ""} (${c.members.length})`).join("; ")}`);
  if (s.colorBy) parts.push(`colored by: ${s.L[s.colorBy]?.name ?? s.D.facet_names[s.colorBy] + " clusters"}`);
  if (s.hiddenTypes.length) parts.push(`hidden item types: ${s.hiddenTypes.join(", ")}`);
  if (s.dialog && s.selected) parts.push(`paper open: ${s.selected} "${s.D.papers[s.selected]?.title}"`);
  return `\n\n<view>${[...parts, ...setLines(sets)].join("\n")}</view>`;
}

// ---------- sending a message ----------
const push = (item: Item) => set(s => ({ items: [...s.items, item] }));
function appendText(t: string) {
  set(s => {
    const last = s.items.at(-1);
    if (last?.kind === "assistant") return { items: [...s.items.slice(0, -1), { ...last, text: last.text + t }] };
    return { items: [...s.items, { kind: "assistant", text: t }] };
  });
}
function settleTool(id: string, result: string, error: boolean) {
  set(s => ({ items: s.items.map(it => it.kind === "tool" && it.id === id ? { ...it, status: error ? "error" : "done", result } : it) }));
}
function addUsage(usage: Usage) {
  set(s => {
    const i = s.items.findLastIndex(it => it.kind === "assistant");
    return i < 0 ? {} : { items: s.items.map((it, j) => j === i && it.kind === "assistant" ? { ...it, usage } : it) };
  });
}

/** The server's events, one JSON object per line. */
async function* events(body: NonNullable<Response["body"]>): AsyncGenerator<Event> {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (line) yield JSON.parse(line);
    }
  }
}

export async function send(text: string) {
  const st = get();
  if (st.busy || !text.trim()) return;
  const c = choice(st.options, st.settings);
  if (!c || !c.backend.available || !c.model) { setChatView("settings"); return; }
  const key = `${c.backend.id}/${c.model}`;
  if (!history) history = { key, messages: [], sent: {}, created: Date.now() };
  else if (history.key !== key) {  // e.g. a saved conversation, or another model picked in the settings
    if (history.messages.length) push({ kind: "note", text: fmt(T.notes.chat_continuing, { model: c.model }) });
    history = { ...history, key, messages: withoutReasoning(history.messages) };
  }
  const conv = history, all = paperSets();
  const sets: PaperSets = Object.fromEntries(SET_KINDS.filter(k => all[k] && st.include[k]).map(k => [k, all[k]]));
  const sigs = Object.fromEntries(Object.entries(sets).map(([k, v]) => [k, v.label + "|" + v.ids.join(",")]));
  const context = Object.fromEntries(Object.entries(sets).map(([k, v]) =>
    [k, { ...v, same: conv.sent[k as SetKind] === sigs[k] }]));
  abort = new AbortController();
  const signal = abort.signal;
  set({ busy: true });
  push({ kind: "user", text, sets: SET_KINDS.filter(k => sets[k]).map(k => ({ kind: k, n: sets[k]!.ids.length, label: sets[k]!.label })) });
  let done = false;
  try {
    const r = await fetch("/api/chat", {
      method: "POST", signal, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: conv.messages, text, view: viewNote(sets), context,
        backend: c.backend.id, model: c.model, effort: c.backend.provider === "openrouter" ? st.settings.effort : "" }),
    });
    if (!r.ok || !r.body) throw new Error(fmt(T.notes.server_status, { status: r.status }));
    for await (const ev of events(r.body)) {
      if (ev.type === "text") appendText(ev.text);
      else if (ev.type === "tool") push({ kind: "tool", id: ev.id, name: ev.name, input: ev.input, status: "running" });
      else if (ev.type === "tool_done") settleTool(ev.id, ev.result, ev.error);
      else if (ev.type === "show_papers") showPaperList(ev.ids, ev.title);
      else if (ev.type === "suggestions") push({ kind: "works", title: ev.title, works: ev.works });
      else if (ev.type === "note" || ev.type === "error") push({ kind: "note", text: ev.text });
      else if (ev.type === "done") {
        conv.messages.push(...ev.messages);
        Object.assign(conv.sent, sigs);
        if (ev.usage.prompt) addUsage(ev.usage);
        done = true;
      }
    }
    // Without "done" the exchange broke off (the error came as a note); the conversation goes on without it.
  } catch (e) {
    const stopped = signal.aborted || (e as Error).name === "AbortError";
    push({ kind: "note", text: stopped ? T.notes.chat_stopped
      : fmt(T.notes.chat_unreachable, { error: (e as Error).message }) });
  } finally {
    set(s => ({ busy: false, items: s.items.map(it => it.kind === "tool" && it.status === "running" ? { ...it, status: "error" } : it) }));
    abort = null;
    if (done) saveChat();
    else if (!signal.aborted) loadOptions(true);  // e.g. the local LLM went away
  }
}
