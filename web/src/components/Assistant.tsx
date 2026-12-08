// The assistant panel on the right: a chat with an LLM that searches the library with the MCP server's tools.
import { useEffect, useRef, useState } from "react";
import Markdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { useShallow } from "zustand/react/shallow";
import { forgetKeys, newChat, send, setAssistantOpen, setChatView, stop, updateSettings, useChat, type Item } from "../assistant/chat";
import { listModels, PROVIDERS, providerOf, ready, type Effort, type ProviderId } from "../assistant/settings";
import { paperPath } from "../lib/slug";
import { openPaper, useStore } from "../store";
import { Help } from "./Help";

const EXAMPLES = [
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
  return (
    <details className={`tool ${it.status}`}>
      <summary>
        <span className="tool-dot" aria-label={it.status} />
        <span className="tool-name">{name}</span> <span className="tool-detail">{detail}</span>
      </summary>
      <pre>{JSON.stringify(it.input, null, 1)}{it.result ? "\n\n" + it.result.slice(0, 4000) + (it.result.length > 4000 ? "\n…" : "") : ""}</pre>
    </details>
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

function Chat() {
  const s = useChat(useShallow(s => ({ items: s.items, busy: s.busy, settings: s.settings })));
  const [text, setText] = useState("");
  const list = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null);
  const p = providerOf(s.settings.provider), ps = s.settings.providers[p.id];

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
            <p>Ask about the library. The assistant searches it with the same tools the MCP server offers and can put papers on the map.</p>
            {!ready(p, ps) && <p><button className="link" onClick={() => setChatView("settings")}>Set up a provider and API key</button> first.</p>}
            <ul>{EXAMPLES.map(e => <li key={e}><button className="example" onClick={() => submit(e)}>{e}</button></li>)}</ul>
          </div>
        )}
        {s.items.map((it, i) =>
          it.kind === "user" ? <div key={i} className="msg user">{it.text}</div>
          : it.kind === "assistant" ? (
            <div key={i} className="reply">
              <div className="msg bot"><Markdown remarkPlugins={[remarkGfm]} components={MD} urlTransform={urlTransform}>{it.text}</Markdown></div>
              {!(s.busy && i === s.items.length - 1) && <CopyButton text={it.text} />}
            </div>
          )
          : it.kind === "tool" ? <ToolRow key={i} it={it} />
          : <div key={i} className="msg note">{it.text}</div>)}
        {s.busy && s.items.at(-1)?.kind !== "assistant" && <div className="typing" aria-label="Working"><i /><i /><i /></div>}
      </div>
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
  const settings = useChat(s => s.settings);
  const [models, setModels] = useState<Record<string, string[]>>({});
  const [note, setNote] = useState("");
  const [show, setShow] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const p = providerOf(settings.provider), ps = settings.providers[p.id];

  const patch = (q: Partial<typeof ps>) => updateSettings({ ...settings, providers: { ...settings.providers, [p.id]: { ...ps, ...q } } });
  const load = async () => {
    setNote("Loading models…");
    try {
      const ids = await listModels(p, ps);
      setModels(m => ({ ...m, [p.id]: ids }));
      setNote(`${ids.length} models available.`);
    } catch (e) {
      setNote(`Could not list the models: ${(e as Error).message}`);
    }
  };

  return (
    <div className="settings">
      <label className="field">
        <span>Provider</span>
        <select value={p.id} onChange={e => { updateSettings({ ...settings, provider: e.target.value as ProviderId }); setNote(""); }}>
          {PROVIDERS.map(q => <option key={q.id} value={q.id}>{q.name}{ready(q, settings.providers[q.id]) ? " ✓" : ""}</option>)}
        </select>
      </label>
      {p.id === "custom" && (
        <label className="field">
          <span>Server address</span>
          <input type="url" value={ps.baseURL ?? ""} placeholder="http://localhost:8001/v1" spellCheck={false}
            onChange={e => patch({ baseURL: e.target.value.trim() })} />
          <small>Any server with OpenAI-style <code>/chat/completions</code> and tool calls, e.g. vLLM or Ollama. It must allow requests from this page (CORS).</small>
        </label>
      )}
      <label className="field">
        <span>API key</span>
        <div className="row">
          <input type={show ? "text" : "password"} value={ps.key} placeholder={p.keyHint} autoComplete="off" spellCheck={false}
            onChange={e => patch({ key: e.target.value.trim() })} />
          <button type="button" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
        </div>
      </label>
      <label className="field">
        <span>Model</span>
        <div className="row">
          <input list={`models-${p.id}`} value={ps.model} placeholder={p.defaultModel ?? "Load the list or type a model id"} spellCheck={false}
            onChange={e => patch({ model: e.target.value.trim() })} />
          <button type="button" onClick={load} disabled={p.id !== "custom" && !ps.key}>Load list</button>
        </div>
        <datalist id={`models-${p.id}`}>{(models[p.id] ?? []).map(m => <option key={m} value={m} />)}</datalist>
      </label>
      {p.kind === "anthropic" && (
        <label className="field">
          <span>Effort</span>
          <select value={ps.effort ?? ""} onChange={e => patch({ effort: e.target.value as Effort })}>
            <option value="">model default</option>
            {(["low", "medium", "high", "xhigh"] as const).map(x => <option key={x}>{x}</option>)}
          </select>
          <small>How long the model thinks before it answers and between tool calls. Higher is slower and costs more.</small>
        </label>
      )}
      {note && <p className="sub">{note}</p>}
      <p className="privacy">
        Keys are saved in this browser only (local storage on this device) and sent only to the provider’s API, which
        this page calls directly. The library server never sees them.
      </p>
      <div className="row end">
        {confirm
          ? <><span className="sub">Delete every saved key and model?</span>
              <button type="button" onClick={() => setConfirm(false)}>Cancel</button>
              <button type="button" className="danger" onClick={() => { forgetKeys(); setConfirm(false); }}>Delete</button></>
          : <button type="button" onClick={() => setConfirm(true)}>Forget all keys</button>}
        <button type="button" className="primary" onClick={() => setChatView("chat")}>Done</button>
      </div>
    </div>
  );
}

export function AssistantPanel() {
  const s = useChat(useShallow(s => ({ open: s.open, view: s.view, settings: s.settings, n: s.items.length })));
  if (!s.open) return null;
  const p = providerOf(s.settings.provider), model = s.settings.providers[p.id].model;
  return (
    <aside className="assistant" aria-label="Assistant">
      <header className="panel-head">
        <h2>Assistant</h2>
        <Help>
          Ask questions about the library in your own words. The assistant is an LLM from the provider you choose; it
          searches the library with the MCP server’s tools (search by meaning per facet, find by words and labels, read a
          paper, compare papers) and can list papers on the map. Click a paper’s title in an answer to open it, and a
          step like “Searched” to see what it sent and got back. It sees what the map shows (facet, open group, open
          paper). Answers rest on the LLM-written summaries, so check the details in the paper.
        </Help>
        <span className="grow" />
        {s.view === "chat" && (
          <button className="model-chip" title="Provider and model" onClick={() => setChatView("settings")}>
            {model || "No model"}
          </button>
        )}
        {s.view === "chat" && s.n > 0 && <button className="icon small" title="New conversation" aria-label="New conversation" onClick={newChat}>⟲</button>}
        <button className={`icon small${s.view === "settings" ? " on" : ""}`} title="Settings" aria-label="Settings"
          onClick={() => setChatView(s.view === "settings" ? "chat" : "settings")}>⚙</button>
        <button className="icon" aria-label="Close the assistant" title="Close" onClick={() => setAssistantOpen(false)}>×</button>
      </header>
      {s.view === "settings" ? <SettingsView /> : <Chat />}
    </aside>
  );
}
