// The assistant panel on the right: a chat with an LLM of the server that searches the library with the MCP server's tools.
import { useEffect, useRef, useState } from "react";
import Markdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { useShallow } from "zustand/react/shallow";
import {
  loadOptions, newChat, openSaved, paperSets, removeSaved, send, SET_KINDS, setAssistantOpen, setChatView, stop, toggleInclude,
  updateSettings, useChat, type Item, type SetKind, type Usage,
} from "../assistant/chat";
import { choice, fetchModels, type BackendId, type Effort, type ModelInfo } from "../assistant/settings";
import { paperPath } from "../lib/slug";
import { openPaper, showPaperList, useStore } from "../store";
import { Help } from "./Help";

const EXAMPLES = [
  "Compare the methods of the selected papers.",
  "Which papers estimate Cn2 with machine learning, and what inputs do they use?",
  "Find papers that use the method of the open paper in other fields.",
  "What do the papers in the open group disagree on?",
];

function openPaperLink(id: string) {
  const D = useStore.getState().D;
  if (!D) return;
  const key = D.papers[id] ? id : Object.keys(D.papers).find(k => D.papers[k].zotero_key === id);
  if (key) openPaper(key, { zoom: true });
}

const MD: Components = {
  a: ({ href, children }) => href?.startsWith("paper:")
    ? <a className="paper-link" href={paperPath(href.slice(6))}
        onClick={e => { if (e.button === 0 && !e.metaKey && !e.ctrlKey) { e.preventDefault(); openPaperLink(href.slice(6)); } }}>{children}</a>
    : <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>,
};
const urlTransform = (url: string) => url.startsWith("paper:") ? url : defaultUrlTransform(url);

const TOOL_NAMES: Record<string, string> = {
  library_overview: "Looked at the topic tree", search_papers: "Searched", similar_papers: "Found similar papers",
  find_papers: "Listed papers", get_paper: "Read a paper", compare_papers: "Compared papers",
  get_embeddings: "Got embeddings", show_papers: "Showed papers on the map",
};

function toolLabel(it: Extract<Item, { kind: "tool" }>) {
  const a = it.input ?? {}, D = useStore.getState().D;
  const title = (id: unknown) => D?.papers[String(id)]?.title ?? String(id);
  const detail = a.query ? `${a.facet ?? "goal"}: “${a.query}”` : a.text ? `“${a.text}”` : a.paper_id ? title(a.paper_id)
    : a.title ? String(a.title) : Array.isArray(a.paper_ids) ? `${a.paper_ids.length} papers` : "";
  return { name: TOOL_NAMES[it.name] ?? it.name, detail };
}

function ToolRow({ it }: { it: Extract<Item, { kind: "tool" }> }) {
  const { name, detail } = toolLabel(it);
  // A list the assistant put on the map comes back with one click, also in a saved conversation
  const ids = it.name === "show_papers" && Array.isArray(it.input?.paper_ids) ? (it.input.paper_ids as unknown[]).map(String) : null;
  return (
    <div className="tool-row">
      <details className={`tool ${it.status}`}>
        <summary>
          <span className="tool-dot" aria-label={it.status} />
          <span className="tool-name">{name}</span> <span className="tool-detail">{detail}</span>
        </summary>
        <pre>{JSON.stringify(it.input, null, 1)}{it.result ? "\n\n" + it.result.slice(0, 4000) + (it.result.length > 4000 ? "\n…" : "") : ""}</pre>
      </details>
      {ids && it.status !== "running" && (
        <button className="link show-again" title="List these papers in the results panel and circle them on the map again"
          onClick={() => showPaperList(ids, String(it.input?.title ?? ""))}>Show again</button>
      )}
    </div>
  );
}

function HistoryView() {
  const s = useChat(useShallow(s => ({ saved: s.saved, chatId: s.chatId })));
  const [armed, setArmed] = useState("");  // a delete waits for a second click
  if (!s.saved) return <div className="settings"><p className="sub">Loading…</p></div>;
  const when = (t: number) => new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  return (
    <div className="history">
      <p className="sub">
        Conversations are saved in this browser after every answer (not on the server). Open one to read it or go on
        with it, with the LLM chosen now.
      </p>
      {!s.saved.length && <p className="sub">No saved conversations yet.</p>}
      <ul>
        {s.saved.map(c => (
          <li key={c.id} className={c.id === s.chatId ? "on" : ""}>
            <button className="history-open" onClick={() => openSaved(c)}>
              <span className="history-title">{c.title}</span>
              <span className="history-meta">
                {when(c.updated)} · {plural(c.items.filter(it => it.kind === "user").length, "question", "questions")} · {c.key.split("/").slice(1).join("/")}
              </span>
            </button>
            <button className={`icon small${armed === c.id ? " armed" : ""}`} title={armed === c.id ? "Click again to delete" : "Delete"}
              aria-label={armed === c.id ? `Confirm: delete “${c.title}”` : `Delete “${c.title}”`}
              onClick={() => { if (armed === c.id) { removeSaved(c.id); setArmed(""); } else setArmed(c.id); }}>
              {armed === c.id ? "Delete?" : "×"}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {  // no Clipboard API outside https and localhost, e.g. on the Tailscale address
    const t = document.createElement("textarea");
    t.value = text;
    t.style.position = "fixed"; t.style.opacity = "0";
    document.body.append(t);
    t.select();
    const ok = document.execCommand("copy");
    t.remove();
    if (!ok) throw new Error("copy refused");
  }
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"" | "done" | "failed">("");
  const copy = () => {
    // paper:ID links mean nothing outside this page; point them at the paper's URL here
    const md = text.replace(/\]\(paper:([^)\s]+)\)/g, (_, id) => `](${location.origin}${paperPath(id)})`);
    copyText(md).then(() => setState("done"), () => setState("failed"));
    setTimeout(() => setState(""), 1500);
  };
  return (
    <button className="copy" onClick={copy} title="Copy this reply as Markdown" aria-label="Copy as Markdown">
      {state === "done" ? <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3 3 7-7" /></svg>
        : <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="2.5" width="10" height="12" rx="1.5" /><path d="M6 2.5h4v2H6z" /></svg>}
      {state === "done" ? "Copied" : state === "failed" ? "Could not copy" : "Copy as Markdown"}
    </button>
  );
}

function usageText(u: Usage) {
  const k = (n: number) => n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
  return `${k(u.prompt)} tokens in, ${k(u.completion)} out` + (u.cost ? ` · $${u.cost < 0.01 ? u.cost.toFixed(4) : u.cost.toFixed(2)}` : "");
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
function setName(kind: SetKind, n: number, label: string) {
  return kind === "manual" ? plural(n, "selected paper", "selected papers")
    : kind === "search" ? plural(n, "search result", "search results") : `${plural(n, "paper", "papers")} of ${label}`;
}
const SET_HELP: Record<SetKind, string> = {
  manual: "Papers you selected with Cmd/Ctrl+click: their full records go with your message.",
  search: "The results list on the map (a search, similar papers, or the assistant's own list): titles and goals go with your message.",
  project: "The papers of the highlighted paper project: titles and goals go with your message.",
};

/** The sets of papers that go with the next message, each apart; a click leaves one out (or takes it back in). */
function ContextChips() {
  const st = useStore(useShallow(s => ({ D: s.D, picked: s.picked, results: s.results, query: s.query, project: s.project,
    open: s.panels.results, page: s.page, facet: s.facet })));
  const include = useChat(s => s.include);
  const sets = paperSets({ ...useStore.getState(), ...st, panels: { ...useStore.getState().panels, results: st.open } });
  const kinds = SET_KINDS.filter(k => sets[k]);
  if (!kinds.length) return null;
  return (
    <div className="composer-sets" aria-label="Papers that go with your message">
      {kinds.map(k => (
        <button key={k} type="button" className={`set-chip ${k}${include[k] ? " on" : ""}`} aria-pressed={include[k]}
          title={`${SET_HELP[k]} ${include[k] ? "Click to leave them out." : "Left out; click to include them."}`}
          onClick={() => toggleInclude(k)}>
          <i />{setName(k, sets[k]!.ids.length, sets[k]!.label)}
        </button>
      ))}
    </div>
  );
}

function Chat() {
  const s = useChat(useShallow(s => ({ items: s.items, busy: s.busy, settings: s.settings, options: s.options, focus: s.focus })));
  const [text, setText] = useState("");
  const list = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null);
  const c = choice(s.options, s.settings), ready = !!c && c.backend.available && !!c.model;

  useEffect(() => { if (s.focus) box.current?.focus(); }, [s.focus]);

  useEffect(() => {
    const el = list.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 120) el.scrollTop = el.scrollHeight;
  }, [s.items]);
  useEffect(() => {  // grow with the text, up to a limit
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight + 2, 160) + "px";
    el.style.overflowY = el.scrollHeight > 160 ? "auto" : "hidden";
  }, [text]);

  const submit = (t = text) => {
    if (!t.trim() || s.busy) return;
    send(t.trim());
    setText("");
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  };

  return (
    <>
      <div className="chat" ref={list}>
        {!s.items.length && (
          <div className="chat-empty">
            <p>
              Ask about the library. The assistant searches it with the same tools the MCP server offers and can put papers
              on the map. It sees the papers you select (Cmd/Ctrl+click), the search results and the highlighted project, each
              apart; the chips above the message box leave a set out.
            </p>
            {s.options && !ready && <p>{c ? `${c.backend.name} does not answer right now. ` : "The server has no LLM set up for the assistant. "}
              <button className="link" onClick={() => setChatView("settings")}>Settings</button></p>}
            <ul>{EXAMPLES.map(e => <li key={e}><button className="example" onClick={() => submit(e)}>{e}</button></li>)}</ul>
          </div>
        )}
        {s.items.map((it, i) =>
          it.kind === "user" ? (
            <div key={i} className="msg user">{it.text}{it.sets.length > 0 && (
              <span className="msg-sets">with {it.sets.map(x => setName(x.kind, x.n, x.label)).join(" · ")}</span>
            )}</div>
          )
          : it.kind === "assistant" ? (
            <div key={i} className="reply">
              <div className="msg bot"><Markdown remarkPlugins={[remarkGfm]} components={MD} urlTransform={urlTransform}>{it.text}</Markdown></div>
              {!(s.busy && i === s.items.length - 1) && <div className="reply-foot">
                <CopyButton text={it.text} />
                {it.usage && <span className="usage">{usageText(it.usage)}</span>}
              </div>}
            </div>
          )
          : it.kind === "tool" ? <ToolRow key={i} it={it} />
          : <div key={i} className="msg note">{it.text}</div>)}
        {s.busy && s.items.at(-1)?.kind !== "assistant" && <div className="typing" aria-label="Working"><i /><i /><i /></div>}
      </div>
      <ContextChips />
      <form className="composer" onSubmit={e => { e.preventDefault(); submit(); }}>
        <textarea ref={box} rows={1} value={text} placeholder="Ask about the library…" aria-label="Message"
          onChange={e => setText(e.target.value)}
          onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }} />
        {s.busy
          ? <button type="button" className="send" onClick={stop}>Stop</button>
          : <button type="submit" className="send primary" disabled={!text.trim()}>Send</button>}
      </form>
    </>
  );
}

function SettingsView() {
  const st = useChat(useShallow(s => ({ settings: s.settings, options: s.options, note: s.optionsNote })));
  const [models, setModels] = useState<ModelInfo[] | null>(null);
  const [note, setNote] = useState("");
  const c = choice(st.options, st.settings), settings = st.settings;
  const patch = (q: Partial<typeof settings>) => updateSettings({ ...settings, ...q });
  const openrouter = c?.backend.provider === "openrouter";
  const own = c && settings.backend === c.backend.id ? settings.model : "";  // the model typed for this LLM

  useEffect(() => {
    if (!openrouter || models) return;
    setNote("Loading OpenRouter's models…");
    fetchModels().then(ms => { setModels(ms); setNote(""); }, e => setNote(`Could not list the models: ${(e as Error).message}`));
  }, [openrouter, models]);
  const price = (m: ModelInfo) => `$${m.prompt.toFixed(2)} / $${m.completion.toFixed(2)} per M tokens`;
  const info = models?.find(m => m.id === c?.model);

  return (
    <div className="settings">
      {st.note && <p className="sub">{st.note}</p>}
      {st.options && !st.options.backends.length && (
        <p className="sub">The server has no LLM for the assistant: name one under <code>llms</code> in its config (a
          local server, or OpenRouter with its key set).</p>
      )}
      {c && (
        <label className="field">
          <span>LLM</span>
          <select value={c.backend.id} onChange={e => patch({ backend: e.target.value as BackendId, model: "" })}>
            {st.options!.backends.map(b => <option key={b.id} value={b.id}>{b.name} ({b.model}{b.provider === "openrouter" ? ", OpenRouter" : ""}){b.available ? "" : " – not answering"}</option>)}
          </select>
          <small>
            {c.backend.provider === "local" ? <>An LLM server the config names (<code>llms.{c.backend.id}</code>), e.g. Qwen from start_vllm_qwen.sh.
              It must be started with tool calls on.</>
              : <>On OpenRouter, with the server's key; any other model with tool calls below. Costs are charged to that key.</>}
            {!c.backend.available && <> It does not answer right now. <button type="button" className="link" onClick={() => loadOptions(true)}>Check again</button></>}
          </small>
        </label>
      )}
      {openrouter && (
        <>
          <label className="field">
            <span>Model</span>
            <input list="openrouter-models" value={own} placeholder={c!.backend.model || "e.g. anthropic/claude-sonnet-5.5"} spellCheck={false}
              onChange={e => patch({ backend: c!.backend.id, model: e.target.value.trim() })} />
            <datalist id="openrouter-models">{(models ?? []).map(m => <option key={m.id} value={m.id}>{m.name} · {price(m)}</option>)}</datalist>
            <small>{info ? `${info.name}: ${price(info)}${info.context ? `, ${Math.round(info.context / 1000)}k context` : ""}.`
              : own ? "Not in OpenRouter's list of models with tool calls." : `Empty: the LLM's own, ${c!.backend.model}.`}</small>
          </label>
          <label className="field">
            <span>Reasoning</span>
            <select value={settings.effort} onChange={e => patch({ effort: e.target.value as Effort })}>
              <option value="">model default</option>
              {(["none", "low", "medium", "high"] as const).map(x => <option key={x}>{x}</option>)}
            </select>
            <small>How long the model thinks before it answers and between tool calls. Higher is slower and costs more.</small>
          </label>
        </>
      )}
      {note && <p className="sub">{note}</p>}
      <p className="privacy">
        The library server talks to the LLM and runs the assistant's tools; API keys stay in its configuration. Your
        messages, what the app shows and the selected papers' records go to the LLM you pick here.
      </p>
      <div className="row end">
        <button type="button" className="primary" onClick={() => setChatView("chat")}>Done</button>
      </div>
    </div>
  );
}

export function AssistantPanel() {
  const s = useChat(useShallow(s => ({ open: s.open, view: s.view, settings: s.settings, options: s.options, n: s.items.length })));
  if (!s.open) return null;
  const model = choice(s.options, s.settings)?.model;
  return (
    <aside className="assistant" aria-label="Assistant">
      <header className="panel-head">
        <h2>Assistant</h2>
        <Help>
          Ask questions about the library in your own words. The assistant is an LLM of the library server (the local
          one or an OpenRouter model, ⚙); it searches the library with the MCP server’s tools (search by meaning per
          facet, find by words and labels, read a paper, compare papers) and can list papers on the map. Click a paper’s
          title in an answer to open it, and a step like “Searched” to see what it sent and got back. It sees what the
          map shows (facet, open group, open paper) and gets three sets of papers, kept apart: those you selected
          (Cmd/Ctrl+click, full records), the search results and the highlighted paper project (titles and goals), so you
          can ask about them directly. The chips above the message box leave a set out; a set that has not changed since
          an earlier message is not sent again. Answers rest on the LLM-written summaries, so check the details in the paper.
        </Help>
        <span className="grow" />
        {s.view === "chat" && (
          <button className="model-chip" title="Provider and model" onClick={() => setChatView("settings")}>
            {model || "No LLM"}
          </button>
        )}
        {s.view === "chat" && s.n > 0 && <button className="icon small" title="New conversation" aria-label="New conversation" onClick={newChat}>⟲</button>}
        <button className={`icon small${s.view === "history" ? " on" : ""}`} title="Saved conversations" aria-label="Saved conversations"
          onClick={() => setChatView(s.view === "history" ? "chat" : "history")}>
          <svg className="history-icon" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.8" /><path d="M8 4.8V8l2.2 1.6" /></svg>
        </button>
        <button className={`icon small${s.view === "settings" ? " on" : ""}`} title="Settings" aria-label="Settings"
          onClick={() => setChatView(s.view === "settings" ? "chat" : "settings")}>⚙</button>
        <button className="icon" aria-label="Close the assistant" title="Close" onClick={() => setAssistantOpen(false)}>×</button>
      </header>
      {s.view === "settings" ? <SettingsView /> : s.view === "history" ? <HistoryView /> : <Chat />}
    </aside>
  );
}
