// The assistant's conversation. The library server talks to the LLM (chat.py, /api/chat) and runs its tools; this
// keeps the conversation, sends each message with a note of what the app shows and the selected papers, and shows the
// events the server streams back: text, tool calls, and show_papers, which the app carries out.
import { create } from "zustand";
import { llmName } from "../lib/clusterNames";
import { membership, selectionName } from "../lib/topics";
import { getModel, isShown, showPaperList, useStore } from "../store";
import { choice, fetchOptions, loadSettings, storeSettings, type Options, type Settings } from "./settings";

export type Usage = { prompt: number; completion: number; cost: number };
export type Item =
  | { kind: "user"; text: string; picked: number }
  | { kind: "assistant"; text: string; usage?: Usage }
  | { kind: "tool"; id: string; name: string; input: Record<string, unknown> | null; status: "running" | "done" | "error"; result?: string }
  | { kind: "note"; text: string };

type ChatState = {
  open: boolean;
  focus: number;  // asks the composer to take the focus when it changes
  view: "chat" | "settings";
  settings: Settings;
  options: Options | null;  // the LLMs the server offers
  optionsNote: string;
  items: Item[];
  busy: boolean;
};

type Event =
  | { type: "text"; text: string }
  | { type: "tool"; id: string; name: string; input: Record<string, unknown> | null }
  | { type: "tool_done"; id: string; result: string; error: boolean }
  | { type: "show_papers"; ids: string[]; title: string }
  | { type: "note" | "error"; text: string }
  | { type: "done"; messages: unknown[]; model: string; usage: Usage };

const OPEN_KEY = "assistant-open";

function storedOpen() {
  try { return localStorage.getItem(OPEN_KEY) === "1"; } catch { return false; }
}

export const useChat = create<ChatState>(() => ({
  open: storedOpen(), focus: 0, view: "chat", settings: loadSettings(), options: null, optionsNote: "", items: [], busy: false,
}));
const set = useChat.setState, get = useChat.getState;

/** Open or close the panel; `focus` puts the cursor in the message box. */
export function setAssistantOpen(open: boolean, focus = false) {
  try { localStorage.setItem(OPEN_KEY, open ? "1" : "0"); } catch { /* no storage */ }
  set(s => ({ open, focus: focus ? s.focus + 1 : s.focus, view: focus ? "chat" : s.view }));
  if (open) loadOptions();
}
export const setChatView = (view: ChatState["view"]) => { set({ view }); if (view === "settings") loadOptions(true); };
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
    set({ optionsNote: `Could not ask the server: ${(e as Error).message}` });
  }
}
if (storedOpen()) loadOptions();

// ---------- the conversation ----------
// The messages each exchange added, as the server returned them (OpenAI chat format, reasoning included), sent again
// with the next message. A new LLM or model starts a new conversation.
let history: { key: string; messages: unknown[] } | null = null;
let abort: AbortController | null = null;

export function newChat() {
  abort?.abort();
  history = null;
  set({ items: [], busy: false });
}
export const stop = () => abort?.abort();

// ---------- what the app shows, sent with each message ----------
function viewNote() {
  const s = useStore.getState(), m = getModel();
  if (!s.D || !m) return "";
  if (s.page === "topics") {
    const n = Object.entries(s.D.papers).filter(([id, p]) => isShown(id) && membership(p, s.topicSel) === "main").length;
    const parts = [`page: topic list (no map)`, `open node: ${selectionName(s.topicSel)} (${n} papers before filters)`];
    const f = Object.entries(s.topicFilters).filter(([, v]) => v?.length).map(([k, v]) => `${k}: ${v!.join(" or ")}`);
    if (f.length) parts.push(`list filtered by ${f.join("; ")}`);
    if (s.topicGroup) parts.push(`grouped by ${s.topicGroup}`);
    if (s.hiddenTypes.length) parts.push(`hidden item types: ${s.hiddenTypes.join(", ")}`);
    if (s.project?.ids) parts.push(`highlighted paper project: ${s.project.name} (${s.project.ids.size} papers)`);
    if (s.dialog && s.selected) parts.push(`paper open: ${s.selected} "${s.D.papers[s.selected]?.title}"`);
    if (s.picked.length) parts.push(`selected papers: ${s.picked.length} (their records follow)`);
    return `\n\n<view>${parts.join("\n")}</view>`;
  }
  const parts = [`facet: ${s.D.facet_names[s.facet]}`, `mode: ${s.mode === "drill" ? "drill-down" : "flat clustering"}`];
  parts.push(`open group: ${s.path.length ? s.path.map(p => p.name).join(" › ") + ` (${s.path.at(-1)!.members.length} papers)` : `all ${m.kept} papers`}`);
  if (s.mode === "drill") parts.push(`its groups: ${m.clusters.slice(0, 12).map(c => `${c.name}${llmName(m, c) ? ` "${llmName(m, c)}"` : ""} (${c.members.length})`).join("; ")}`);
  else parts.push(`flat clusters: ${m.clusters.slice(0, 20).map(c => `${c.short}${llmName(m, c) ? ` "${llmName(m, c)}"` : ""} (${c.members.length})`).join("; ")}`);
  if (s.colorBy) parts.push(`colored by: ${s.L[s.colorBy]?.name ?? s.D.facet_names[s.colorBy] + " clusters"}`);
  if (s.hiddenTypes.length) parts.push(`hidden item types: ${s.hiddenTypes.join(", ")}`);
  if (s.project?.ids) parts.push(`highlighted paper project: ${s.project.name} (${s.project.ids.size} papers, ringed on the map)`);
  if (s.dialog && s.selected) parts.push(`paper open: ${s.selected} "${s.D.papers[s.selected]?.title}"`);
  if (s.picked.length) parts.push(`selected papers: ${s.picked.length}, ringed on the map (their records follow)`);
  return `\n\n<view>${parts.join("\n")}</view>`;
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
  if (history?.key !== key) {
    if (history?.messages.length) push({ kind: "note", text: `Switched to ${c.model}: the conversation starts over.` });
    history = { key, messages: [] };
  }
  const conv = history, picked = useStore.getState().picked;
  abort = new AbortController();
  const signal = abort.signal;
  set({ busy: true });
  push({ kind: "user", text, picked: picked.length });
  let done = false;
  try {
    const r = await fetch("/api/chat", {
      method: "POST", signal, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: conv.messages, text, view: viewNote(), selection: picked,
        backend: c.backend.id, model: c.model, effort: c.backend.id === "openrouter" ? st.settings.effort : "" }),
    });
    if (!r.ok || !r.body) throw new Error(`The server answered ${r.status}.`);
    for await (const ev of events(r.body)) {
      if (ev.type === "text") appendText(ev.text);
      else if (ev.type === "tool") push({ kind: "tool", id: ev.id, name: ev.name, input: ev.input, status: "running" });
      else if (ev.type === "tool_done") settleTool(ev.id, ev.result, ev.error);
      else if (ev.type === "show_papers") showPaperList(ev.ids, ev.title);
      else if (ev.type === "note" || ev.type === "error") push({ kind: "note", text: ev.text });
      else if (ev.type === "done") {
        conv.messages.push(...ev.messages);
        if (ev.usage.prompt) addUsage(ev.usage);
        done = true;
      }
    }
    // Without "done" the exchange broke off (the error came as a note); the conversation goes on without it.
  } catch (e) {
    const stopped = signal.aborted || (e as Error).name === "AbortError";
    push({ kind: "note", text: stopped ? "Stopped. This exchange is left out of the conversation."
      : `The library server could not be reached: ${(e as Error).message}` });
  } finally {
    set(s => ({ busy: false, items: s.items.map(it => it.kind === "tool" && it.status === "running" ? { ...it, status: "error" } : it) }));
    abort = null;
    if (!done && !signal.aborted) loadOptions(true);  // e.g. the local LLM went away
  }
}
