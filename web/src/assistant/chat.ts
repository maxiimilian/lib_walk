// The assistant's conversation: an LLM that answers with the MCP server's tools (served by the library
// server under /api/tools) and one tool of the app's own, show_papers. The browser calls the provider.
import type Anthropic from "@anthropic-ai/sdk";
import { create } from "zustand";
import { llmName } from "../lib/clusterNames";
import { membership, selectionName } from "../lib/topics";
import { getModel, isShown, showPaperList, useStore } from "../store";
import { baseURLOf, forgetSettings, loadSettings, providerOf, ready, storeSettings, type Provider, type ProviderSettings, type Settings } from "./settings";

type ToolDef = { name: string; description: string; input_schema: Record<string, unknown> };
type ToolCall = { id: string; name: string; input: Record<string, unknown> | null };
type ToolOutcome = { text: string; error: boolean };

export type Item =
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string }
  | { kind: "tool"; name: string; input: Record<string, unknown> | null; status: "running" | "done" | "error"; result?: string }
  | { kind: "note"; text: string };

type ChatState = {
  open: boolean;
  view: "chat" | "settings";
  settings: Settings;
  items: Item[];
  busy: boolean;
};

const OPEN_KEY = "assistant-open";
const MAX_ROUNDS = 16;  // model calls per message; each tool round is one

function storedOpen() {
  try { return localStorage.getItem(OPEN_KEY) === "1"; } catch { return false; }
}

export const useChat = create<ChatState>(() => ({ open: storedOpen(), view: "chat", settings: loadSettings(), items: [], busy: false }));
const set = useChat.setState, get = useChat.getState;

export function setAssistantOpen(open: boolean) {
  try { localStorage.setItem(OPEN_KEY, open ? "1" : "0"); } catch { /* no storage */ }
  set({ open });
}
export function forgetKeys() {
  forgetSettings();
  set({ settings: loadSettings() });
}
export const setChatView = (view: ChatState["view"]) => set({ view });
export function updateSettings(settings: Settings) {
  storeSettings(settings);
  set({ settings });
}

// ---------- the conversation sent to the provider ----------
// Kept in the provider's own message format and only appended to, so a provider's reasoning blocks go back
// unchanged. A new provider starts a new conversation.
let history: { provider: string; messages: unknown[] } | null = null;
let abort: AbortController | null = null;

export function newChat() {
  abort?.abort();
  history = null;
  set({ items: [], busy: false });
}
export const stop = () => abort?.abort();

// ---------- tools ----------
let toolCache: Promise<{ instructions: string; tools: ToolDef[] }> | null = null;
function loadTools() {
  toolCache ??= fetch("/api/tools").then(r => {
    if (!r.ok) throw new Error(`The library server has no tools (${r.status}).`);
    return r.json();
  }).catch(e => { toolCache = null; throw e; });
  return toolCache;
}

const SHOW_PAPERS: ToolDef = {
  name: "show_papers",
  description: "Show papers in the app the user is looking at: lists them in the results panel and circles them on the "
    + "map, zoomed to fit. Use it when the user wants to see or explore a set of papers you found, not for every search.",
  input_schema: {
    type: "object",
    properties: {
      paper_ids: { type: "array", items: { type: "string" }, description: "Paper ids (attachment keys)" },
      title: { type: "string", description: "A heading for the list, e.g. 'Large-eddy simulations of stable boundary layers'" },
    },
    required: ["paper_ids", "title"],
  },
};

/** JSON schemas as pydantic writes them, reduced to what every provider accepts (no titles, no null unions). */
function simplify(schema: unknown): unknown {
  if (Array.isArray(schema)) return schema.map(simplify);
  if (!schema || typeof schema !== "object") return schema;
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(schema)) {
    if (k === "title" || (k === "default" && v === null)) continue;
    if (k === "anyOf" && Array.isArray(v)) {
      const rest = v.filter(x => (x as { type?: string }).type !== "null");
      if (rest.length === 1) { Object.assign(out, simplify(rest[0])); continue; }
    }
    out[k] = k === "properties" ? Object.fromEntries(Object.entries(v as object).map(([p, s]) => [p, simplify(s)])) : simplify(v);
  }
  return out;
}

async function runTool(call: ToolCall): Promise<ToolOutcome> {
  if (!call.input) return { text: "The tool input was not valid JSON.", error: true };
  if (call.name === SHOW_PAPERS.name) {
    const { paper_ids, title } = call.input as { paper_ids?: unknown; title?: unknown };
    if (!Array.isArray(paper_ids)) return { text: "paper_ids must be a list of paper ids.", error: true };
    const r = showPaperList(paper_ids.map(String), String(title ?? ""));
    return { text: `Shown ${r.shown} papers.` + (r.missing.length ? ` Not on this map (hidden item type or no summary in this facet): ${r.missing.join(", ")}` : ""), error: false };
  }
  try {
    const r = await fetch(`/api/tools/${encodeURIComponent(call.name)}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(call.input),
    });
    if (!r.ok) return { text: `The library server answered ${r.status}.`, error: true };
    const body: { result?: string; error?: string } = await r.json();
    return body.error !== undefined ? { text: body.error, error: true } : { text: body.result ?? "", error: false };
  } catch (e) {
    return { text: `The library server could not be reached: ${(e as Error).message}`, error: true };
  }
}

// ---------- prompts ----------
function systemPrompt(instructions: string) {
  return `You are the research assistant in "Library map", a web app for exploring the user's research library.

${instructions}

In the app, the user explores the library on a map, one facet at a time: papers with similar summaries of that facet lie close together and are grouped into clusters, which open level by level (by default topic, then subtopic, then intent). Each user message ends with a <view> note saying what the map shows; use it when the user says "this group" or "this paper".

When you name a paper, link it as [its title](paper:ID) with its id (the attachment key); the user can click it to open its details. Use show_papers to put the papers of an answer on the map when the user would want to look at them. Be concise and say when an answer rests on the LLM-written summaries rather than on the papers. Answer in the user's language.`;
}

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
  return `\n\n<view>${parts.join("\n")}</view>`;
}

// ---------- one model call per provider kind ----------
type Turn = { calls: ToolCall[]; stop: string };

async function anthropicTurn(s: ProviderSettings, system: string, tools: ToolDef[], messages: Anthropic.Beta.BetaMessageParam[],
  signal: AbortSignal, onText: (t: string) => void): Promise<Turn> {
  const { default: Anthropic } = await import("@anthropic-ai/sdk");
  const client = new Anthropic({ apiKey: s.key, baseURL: s.baseURL || undefined, dangerouslyAllowBrowser: true });
  // On a safety decline these models hand the request to a fallback model instead of stopping.
  const fallback = /^claude-(fable-5|opus-5|sonnet-5-5)/.test(s.model);
  const stream = client.beta.messages.stream({
    model: s.model, max_tokens: 32000, system, messages,
    tools: tools.map(t => ({ name: t.name, description: t.description, input_schema: t.input_schema as Anthropic.Beta.BetaTool.InputSchema })),
    cache_control: { type: "ephemeral" },  // later rounds reuse the conversation so far
    ...(s.effort ? { output_config: { effort: s.effort } } : {}),
    ...(fallback ? { betas: ["server-side-fallback-2026-07-01"], fallbacks: "default" as const } : {}),
  }, { signal });
  stream.on("text", onText);
  const msg = await stream.finalMessage();
  messages.push({ role: "assistant", content: msg.content as Anthropic.Beta.BetaContentBlockParam[] });
  const calls = msg.content.flatMap(b => b.type === "tool_use" ? [{ id: b.id, name: b.name, input: b.input as Record<string, unknown> }] : []);
  return { calls, stop: msg.stop_reason ?? "" };
}

type OpenAIMessage = Record<string, unknown>;

async function openaiTurn(p: Provider, s: ProviderSettings, system: string, tools: ToolDef[], messages: OpenAIMessage[],
  signal: AbortSignal, onText: (t: string) => void): Promise<Turn> {
  const r = await fetch(baseURLOf(p, s) + "/chat/completions", {
    method: "POST", signal,
    headers: { "Content-Type": "application/json", ...(s.key ? { Authorization: `Bearer ${s.key}` } : {}) },
    body: JSON.stringify({
      model: s.model, stream: true, messages: [{ role: "system", content: system }, ...messages],
      tools: tools.map(t => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input_schema } })),
    }),
  });
  if (!r.ok) throw new Error(`${p.name} answered ${r.status}: ${(await r.text()).slice(0, 400)}`);
  // Server-sent events; tool calls arrive in pieces, keyed by index.
  type Call = { id: string; name: string; args: string; extra?: unknown };
  const calls: Call[] = [];
  let text = "", stop = "", buf = "";
  const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line.startsWith("data:") || line === "data: [DONE]") continue;
      const chunk = JSON.parse(line.slice(5));
      if (chunk.error) throw new Error(`${p.name}: ${chunk.error.message ?? JSON.stringify(chunk.error)}`);
      const choice = chunk.choices?.[0];
      if (!choice) continue;
      if (choice.delta?.content) { text += choice.delta.content; onText(choice.delta.content); }
      for (const d of choice.delta?.tool_calls ?? []) {
        const i = d.index ?? (d.id || !calls.length ? calls.length : calls.length - 1);
        const c = calls[i] ??= { id: "", name: "", args: "" };
        if (d.id) c.id = d.id;
        if (d.function?.name) c.name += d.function.name;
        if (d.function?.arguments) c.args += d.function.arguments;
        if (d.extra_content) c.extra = d.extra_content;  // Gemini's thought signature, which must go back with the call
      }
      if (choice.finish_reason) stop = choice.finish_reason;
    }
  }
  calls.forEach((c, i) => { c.id ||= `call_${Date.now()}_${i}`; });
  messages.push({
    role: "assistant", content: text || null,
    ...(calls.length ? { tool_calls: calls.map(c => ({ id: c.id, type: "function", function: { name: c.name, arguments: c.args || "{}" }, ...(c.extra ? { extra_content: c.extra } : {}) })) } : {}),
  });
  const parse = (a: string) => { try { return JSON.parse(a || "{}"); } catch { return null; } };
  return { calls: calls.map(c => ({ id: c.id, name: c.name, input: parse(c.args) })), stop };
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
function settleTool(index: number, out: ToolOutcome) {
  set(s => ({ items: s.items.map((it, i) => i === index && it.kind === "tool" ? { ...it, status: out.error ? "error" : "done", result: out.text } : it) }));
}

export async function send(text: string) {
  const { settings, busy } = get();
  const p = providerOf(settings.provider), s = settings.providers[p.id];
  if (busy || !text.trim()) return;
  if (!ready(p, s)) { set({ view: "settings" }); return; }
  if (history?.provider !== p.id) {
    if (history) push({ kind: "note", text: `Switched to ${p.name}: the conversation starts over.` });
    history = { provider: p.id, messages: [] };
  }
  const messages = history.messages, before = messages.length;
  abort = new AbortController();
  const signal = abort.signal;
  set({ busy: true });
  push({ kind: "user", text });
  try {
    const { instructions, tools: serverTools } = await loadTools();
    const tools = [...serverTools, SHOW_PAPERS].map(t => ({ ...t, input_schema: simplify(t.input_schema) as Record<string, unknown> }));
    const system = systemPrompt(instructions);
    messages.push({ role: "user", content: text + viewNote() });
    for (let round = 0; ; round++) {
      if (round === MAX_ROUNDS) { push({ kind: "note", text: `Stopped after ${MAX_ROUNDS} rounds of tool calls.` }); break; }
      const turn = p.kind === "anthropic"
        ? await anthropicTurn(s, system, tools, messages as Anthropic.Beta.BetaMessageParam[], signal, appendText)
        : await openaiTurn(p, s, system, tools, messages as OpenAIMessage[], signal, appendText);
      if (turn.stop === "refusal") push({ kind: "note", text: "The model declined to answer this." });
      if (turn.stop === "max_tokens" || turn.stop === "length") push({ kind: "note", text: "The answer hit the length limit." });
      if (!turn.calls.length) break;
      const start = get().items.length;
      turn.calls.forEach(c => push({ kind: "tool", name: c.name, input: c.input, status: "running" }));
      const outs = await Promise.all(turn.calls.map(async (c, i) => {
        const out = await runTool(c);
        settleTool(start + i, out);
        return out;
      }));
      if (signal.aborted) throw new DOMException("Stopped", "AbortError");
      if (p.kind === "anthropic") {
        messages.push({ role: "user", content: turn.calls.map((c, i) => ({ type: "tool_result", tool_use_id: c.id, content: outs[i].text, is_error: outs[i].error })) });
      } else {
        turn.calls.forEach((c, i) => messages.push({ role: "tool", tool_call_id: c.id, content: outs[i].text }));
      }
    }
  } catch (e) {
    // The provider gets the conversation as it was before this message, which it may have half-answered.
    messages.splice(before);
    const stopped = signal.aborted || (e as Error).name === "AbortError" || (e as Error).name === "APIUserAbortError";
    push({ kind: "note", text: stopped ? "Stopped. This exchange is left out of the conversation." : errorText(e) });
  } finally {
    set(st => ({ busy: false, items: st.items.map(it => it.kind === "tool" && it.status === "running" ? { ...it, status: "error" } : it) }));
    abort = null;
  }
}

function errorText(e: unknown) {
  const err = e as { status?: number; message?: string; error?: { error?: { message?: string } } };
  const detail = err.error?.error?.message ?? err.message ?? String(e);
  if (err.status === 401) return `The API key was refused: ${detail}`;
  if (err.status === 429) return `Rate limited or out of credit: ${detail}`;
  if (e instanceof TypeError) return `The request did not get through (${detail}). The provider may not allow calls from a browser, or the address is wrong.`;
  return `Error: ${detail}`;
}
