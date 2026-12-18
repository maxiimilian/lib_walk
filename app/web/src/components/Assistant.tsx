// The assistant panel on the right: a chat with an LLM of the server that searches the library with the MCP server's tools.
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import Markdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { useShallow } from "zustand/react/shallow";
import {
  loadOptions, newChat, openSaved, paperSets, removeSaved, send, SET_KINDS, setAssistantOpen, setChatView, stop, toggleInclude,
  updateSettings, useChat, type Item, type SetKind, type Usage, type Work,
} from "../assistant/chat";
import { choice, fetchModels, type BackendId, type Effort, type ModelInfo } from "../assistant/settings";
import { paperId, paperPath } from "../lib/slug";
import { loadText, saveText } from "../lib/storage";
import { plainClick } from "../lib/ui";
import { openPaper, showPaperList, useStore } from "../store";
import { T, fmt, plural as pick, rich } from "../text";
import { Help } from "./Help";

function openPaperLink(id: string) {
  const D = useStore.getState().D, key = D && paperId(D, id);
  if (key) openPaper(key, { zoom: true });
}

const MD: Components = {
  a: ({ href, children }) => href?.startsWith("paper:")
    ? <a className="paper-link" href={paperPath(href.slice(6))}
        onClick={e => { if (plainClick(e)) { e.preventDefault(); openPaperLink(href.slice(6)); } }}>{children}</a>
    : <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>,
};
const urlTransform = (url: string) => url.startsWith("paper:") ? url : defaultUrlTransform(url);

const TOOL_NAMES: Record<string, string> = T.assistant.tools;

function toolLabel(it: Extract<Item, { kind: "tool" }>) {
  const a = it.input ?? {}, D = useStore.getState().D;
  const title = (id: unknown) => D?.papers[String(id)]?.title ?? String(id);
  const n = Array.isArray(a.paper_ids) ? fmt(T.assistant.n_papers, { n: a.paper_ids.length }) : "";
  const detail = it.name === "search_literature" ? `“${a.query ?? ""}”`
    : it.name === "related_literature" ? `${a.direction === "citing" ? T.assistant.works.tool_citing : T.assistant.works.tool_cited} ${n}`
    : a.query ? `${a.facet ?? "goal"}: “${a.query}”` : a.text ? `“${a.text}”` : a.paper_id ? title(a.paper_id)
    : a.title ? String(a.title) : n;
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
        <button className="link show-again" title={T.assistant.show_again_title}
          onClick={() => showPaperList(ids, String(it.input?.title ?? ""))}>{T.assistant.show_again}</button>
      )}
    </div>
  );
}

/** Copies a text; the state says how it went, for a moment. */
function useCopy() {
  const [state, setState] = useState<"" | "done" | "failed">("");
  const copy = (text: string) => {
    copyText(text).then(() => setState("done"), () => setState("failed"));
    setTimeout(() => setState(""), 1500);
  };
  return { copy, done: state === "done", said: (label: string) => state === "done" ? T.assistant.copied : state === "failed" ? T.assistant.copy_failed : label };
}

/** Papers the library lacks, as the assistant suggested them, with links and their DOIs for Zotero. */
function WorkList({ title, works }: { title: string; works: Work[] }) {
  const { copy, said } = useCopy();
  const W = T.assistant.works, dois = works.map(w => w.doi).filter(Boolean);
  return (
    <section className="works" aria-label={title || W.title}>
      <header>
        <h3>{title || W.title}</h3>
        {dois.length > 0 && <button className="link" title={W.copy_title} onClick={() => copy(dois.join("\n"))}>{said(W.copy)}</button>}
      </header>
      <ol>
        {works.map(w => (
          <li key={w.id}>
            <a href={w.url} target="_blank" rel="noreferrer noopener">{w.title}</a>
            <span className="work-meta">{[w.authors, w.year, w.venue].filter(Boolean).join(" · ")}</span>
            {w.reason && <span className="work-reason">{w.reason}</span>}
            <span className="work-meta">{[w.links.cited && fmt(W.cited, { links: w.links.cited }),
              w.links.citing && fmt(W.citing, { links: w.links.citing }),
              `${w.citations.toLocaleString("en")} ${pick(w.citations, W.citations)}`].filter(Boolean).join(" · ")}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function HistoryView() {
  const s = useChat(useShallow(s => ({ saved: s.saved, chatId: s.chatId })));
  const [armed, setArmed] = useState("");  // a delete waits for a second click
  if (!s.saved) return <div className="settings"><p className="sub">{T.history.loading}</p></div>;
  const when = (t: number) => new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  return (
    <div className="history">
      <p className="sub">{T.history.intro}</p>
      {!s.saved.length && <p className="sub">{T.history.empty}</p>}
      <ul>
        {s.saved.map(c => (
          <li key={c.id} className={c.id === s.chatId ? "on" : ""}>
            <button className="history-open" onClick={() => openSaved(c)}>
              <span className="history-title">{c.title}</span>
              <span className="history-meta">
                {when(c.updated)} · {count(c.items.filter(it => it.kind === "user").length, T.history.question)} · {c.key.split("/").slice(1).join("/")}
              </span>
            </button>
            <button className={`icon small${armed === c.id ? " armed" : ""}`} title={armed === c.id ? T.history.confirm : T.history.delete}
              aria-label={fmt(armed === c.id ? T.history.confirm_label : T.history.delete_label, { title: c.title })}
              onClick={() => { if (armed === c.id) { removeSaved(c.id); setArmed(""); } else setArmed(c.id); }}>
              {armed === c.id ? T.history.delete_armed : "×"}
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

/** A list of suggested works as Markdown, with what the list on screen says about each. */
function worksMarkdown({ title, works }: { title: string; works: Work[] }) {
  const W = T.assistant.works;
  const lines = works.map((w, i) => {
    const meta = [w.authors, w.year, w.venue].filter(Boolean).join(" · ");
    const links = [w.links.cited && fmt(W.cited, { links: w.links.cited }), w.links.citing && fmt(W.citing, { links: w.links.citing }),
      `${w.citations.toLocaleString("en")} ${pick(w.citations, W.citations)}`].filter(Boolean).join(" · ");
    return [`${i + 1}. [${w.title.replace(/[[\]]/g, "\\$&")}](${w.url})${meta ? ` — ${meta}` : ""}`, w.reason && `   ${w.reason}`, `   ${links}`]
      .filter(Boolean).join("\n\n");
  });
  return `### ${title || W.title}\n\n${lines.join("\n\n")}`;
}

/** Copies a reply as Markdown, followed by the lists of suggested works its exchange showed. */
function CopyButton({ text, works = [] }: { text: string; works?: Extract<Item, { kind: "works" }>[] }) {
  const { copy, done, said } = useCopy();
  // paper:ID links mean nothing outside this page; point them at the paper's URL here
  const md = () => [text.replace(/\]\(paper:([^)\s]+)\)/g, (_, id) => `](${location.origin}${paperPath(id)})`), ...works.map(worksMarkdown)]
    .filter(Boolean).join("\n\n");
  return (
    <button className="copy" onClick={() => copy(md())} title={T.assistant.copy_title} aria-label={T.assistant.copy}>
      {done ? <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3 3 7-7" /></svg>
        : <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="2.5" width="10" height="12" rx="1.5" /><path d="M6 2.5h4v2H6z" /></svg>}
      {said(T.assistant.copy)}
    </button>
  );
}

/** The lists of suggested works of the exchange that the reply at `i` ends: all of them go with its last reply, none
 *  with an earlier one, wherever they stand among its replies. */
function exchangeWorks(items: Item[], i: number) {
  const isEnd = (it: Item) => it.kind === "user";
  for (let j = i + 1; j < items.length && !isEnd(items[j]); j++) if (items[j].kind === "assistant") return [];
  let start = i;
  while (start > 0 && !isEnd(items[start - 1])) start--;
  let end = i + 1;
  while (end < items.length && !isEnd(items[end])) end++;
  return items.slice(start, end).filter((it): it is Extract<Item, { kind: "works" }> => it.kind === "works");
}

function usageText(u: Usage) {
  const k = (n: number) => n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
  return fmt(T.assistant.usage, { in: k(u.prompt), out: k(u.completion) }) + (u.cost ? ` · $${u.cost < 0.01 ? u.cost.toFixed(4) : u.cost.toFixed(2)}` : "");
}

const count = (n: number, forms: { one: string; other: string }) => `${n} ${pick(n, forms)}`;
function setName(kind: SetKind, n: number, label: string) {
  return kind === "manual" ? count(n, T.assistant.set_names.manual)
    : kind === "search" ? count(n, T.assistant.set_names.search)
    : fmt(T.assistant.set_names[kind], { papers: count(n, T.word.paper), label });
}
const SET_HELP: Record<SetKind, string> = T.assistant.set_help;

/** The sets of papers that go with the next message, each apart; a click leaves one out (or takes it back in). */
function ContextChips() {
  // What paperSets reads, so that the chips follow it
  useStore(useShallow(s => [s.D, s.picked, s.results, s.query, s.project, s.bookmark, s.panels.results, s.page, s.facet]));
  const include = useChat(s => s.include), sets = paperSets();
  const kinds = SET_KINDS.filter(k => sets[k]);
  if (!kinds.length) return null;
  return (
    <div className="composer-sets" aria-label={T.assistant.sets_label}>
      {kinds.map(k => (
        <button key={k} type="button" className={`set-chip ${k}${include[k] ? " on" : ""}`} aria-pressed={include[k]}
          title={`${SET_HELP[k]} ${include[k] ? T.assistant.set_included : T.assistant.set_left_out}`}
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
            <p>{rich(T.assistant.intro)}</p>
            {s.options && !ready && <p>{c ? fmt(T.assistant.not_answering, { name: c.backend.name }) : T.assistant.no_llm}
              <button className="link" onClick={() => setChatView("settings")}>{T.assistant.settings}</button></p>}
            <ul>{T.assistant.examples.map(e => <li key={e}><button className="example" onClick={() => submit(e)}>{e}</button></li>)}</ul>
          </div>
        )}
        {s.items.map((it, i) =>
          it.kind === "user" ? (
            <div key={i} className="msg user">{it.text}{it.sets.length > 0 && (
              <span className="msg-sets">{fmt(T.assistant.with_sets, { sets: it.sets.map(x => setName(x.kind, x.n, x.label)).join(" · ") })}</span>
            )}</div>
          )
          : it.kind === "assistant" ? (
            <div key={i} className="reply">
              <div className="msg bot"><Markdown remarkPlugins={[remarkGfm]} components={MD} urlTransform={urlTransform}>{it.text}</Markdown></div>
              {!(s.busy && i === s.items.length - 1) && <div className="reply-foot">
                <CopyButton text={it.text} works={exchangeWorks(s.items, i)} />
                {it.usage && <span className="usage">{usageText(it.usage)}</span>}
              </div>}
            </div>
          )
          : it.kind === "works" ? <WorkList key={i} title={it.title} works={it.works} />
          : it.kind === "tool" ? <ToolRow key={i} it={it} />
          : <div key={i} className="msg note">{it.text}</div>)}
        {s.busy && s.items.at(-1)?.kind !== "assistant" && <div className="typing" aria-label={T.assistant.working}><i /><i /><i /></div>}
      </div>
      <ContextChips />
      <form className="composer" onSubmit={e => { e.preventDefault(); submit(); }}>
        <textarea ref={box} rows={1} value={text} placeholder={T.assistant.placeholder} aria-label={T.assistant.message}
          onChange={e => setText(e.target.value)}
          onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }} />
        {s.busy
          ? <button type="button" className="send" onClick={stop}>{T.assistant.stop}</button>
          : <button type="submit" className="send primary" disabled={!text.trim()}>{T.assistant.send}</button>}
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
    setNote(T.settings.loading_models);
    fetchModels().then(ms => { setModels(ms); setNote(""); }, e => setNote(fmt(T.settings.models_failed, { error: (e as Error).message })));
  }, [openrouter, models]);
  const price = (m: ModelInfo) => fmt(T.settings.price, { prompt: m.prompt.toFixed(2), completion: m.completion.toFixed(2) });
  const info = models?.find(m => m.id === c?.model);

  return (
    <div className="settings">
      {st.note && <p className="sub">{st.note}</p>}
      {st.options && !st.options.backends.length && (
        <p className="sub">{rich(T.settings.no_llm)}</p>
      )}
      {c && (
        <label className="field">
          <span>{T.settings.llm}</span>
          <select value={c.backend.id} onChange={e => patch({ backend: e.target.value as BackendId, model: "" })}>
            {st.options!.backends.map(b => <option key={b.id} value={b.id}>{b.name} ({b.model}{b.provider === "openrouter" ? T.settings.openrouter : ""}){b.available ? "" : T.settings.not_answering_option}</option>)}
          </select>
          <small>
            {c.backend.provider === "local" ? rich(T.settings.local_help, { id: c.backend.id }) : rich(T.settings.openrouter_help)}
            {!c.backend.available && <>{T.settings.not_answering}<button type="button" className="link" onClick={() => loadOptions(true)}>{T.settings.check_again}</button></>}
          </small>
        </label>
      )}
      {openrouter && (
        <>
          <label className="field">
            <span>{T.settings.model}</span>
            <input list="openrouter-models" value={own} placeholder={c!.backend.model || T.settings.model_placeholder} spellCheck={false}
              onChange={e => patch({ backend: c!.backend.id, model: e.target.value.trim() })} />
            <datalist id="openrouter-models">{(models ?? []).map(m => <option key={m.id} value={m.id}>{m.name} · {price(m)}</option>)}</datalist>
            <small>{info ? fmt(T.settings.model_info, { name: info.name, price: price(info), context: info.context ? fmt(T.settings.model_context, { k: Math.round(info.context / 1000) }) : "" })
              : own ? T.settings.not_listed : fmt(T.settings.own_model, { model: c!.backend.model })}</small>
          </label>
          <label className="field">
            <span>{T.settings.reasoning}</span>
            <select value={settings.effort} onChange={e => patch({ effort: e.target.value as Effort })}>
              <option value="">{T.settings.reasoning_default}</option>
              {(["none", "low", "medium", "high"] as const).map(x => <option key={x}>{x}</option>)}
            </select>
            <small>{T.settings.reasoning_help}</small>
          </label>
        </>
      )}
      {note && <p className="sub">{note}</p>}
      <p className="privacy">{T.settings.privacy}</p>
      <div className="row end">
        <button type="button" className="primary" onClick={() => setChatView("chat")}>{T.settings.done}</button>
      </div>
    </div>
  );
}

const WIDTH_KEY = "assistant-width";  // in this browser; px

/** The panel's left edge: drag it (or focus it and press the arrow keys) for another width, double-click for the default.
 * It sets the panel's --width itself, so that a drag does not render the conversation again; styles.css limits it. */
function ResizeEdge() {
  const edge = useRef<HTMLDivElement>(null), drag = useRef<{ x: number; width: number } | null>(null);
  const [width, setWidth] = useState<number | null>(() => Number(loadText(WIDTH_KEY)) || null);  // null: the default
  const panel = () => edge.current!.parentElement!;
  const now = () => Math.round(panel().getBoundingClientRect().width);
  useLayoutEffect(() => {
    if (width === null) panel().style.removeProperty("--width"); else panel().style.setProperty("--width", `${width}px`);
    edge.current!.setAttribute("aria-valuenow", String(now()));
  }, [width]);
  const keep = (w: number | null) => { setWidth(w); saveText(WIDTH_KEY, w === null ? null : String(w)); };
  const down = (e: PointerEvent) => {
    if (e.button !== 0) return;
    edge.current!.setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, width: now() };
  };
  const move = (e: PointerEvent) => { if (drag.current) setWidth(drag.current.width + drag.current.x - e.clientX); };
  const up = (e: PointerEvent) => {
    if (drag.current && e.clientX !== drag.current.x) keep(now());  // as wide as the limits let it get
    drag.current = null;
  };
  const key = (e: KeyboardEvent) => {
    const step = e.key === "ArrowLeft" ? 40 : e.key === "ArrowRight" ? -40 : 0;
    if (!step) return;
    e.preventDefault();
    panel().style.setProperty("--width", `${now() + step}px`);
    keep(now());
  };
  return (
    <div ref={edge} className="resize-edge" role="separator" aria-orientation="vertical" aria-label={T.assistant.resize} tabIndex={0}
      title={T.assistant.resize_title} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onKeyDown={key} onDoubleClick={() => keep(null)} />
  );
}

export function AssistantPanel() {
  const s = useChat(useShallow(s => ({ open: s.open, view: s.view, settings: s.settings, options: s.options, n: s.items.length })));
  if (!s.open) return null;
  const model = choice(s.options, s.settings)?.model;
  return (
    <aside className="assistant" aria-label={T.assistant.title}>
      <ResizeEdge />
      <header className="panel-head">
        <h2>{T.assistant.title}</h2>
        <Help>{rich(T.assistant.help)}</Help>
        <span className="grow" />
        {s.view === "chat" && (
          <button className="model-chip" title={T.assistant.model_chip} onClick={() => setChatView("settings")}>
            {model || T.assistant.no_model}
          </button>
        )}
        {s.view === "chat" && s.n > 0 && <button className="icon small" title={T.assistant.new} aria-label={T.assistant.new} onClick={newChat}>⟲</button>}
        <button className={`icon small${s.view === "history" ? " on" : ""}`} title={T.assistant.saved} aria-label={T.assistant.saved}
          onClick={() => setChatView(s.view === "history" ? "chat" : "history")}>
          <svg className="history-icon" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.8" /><path d="M8 4.8V8l2.2 1.6" /></svg>
        </button>
        <button className={`icon small${s.view === "settings" ? " on" : ""}`} title={T.assistant.settings} aria-label={T.assistant.settings}
          onClick={() => setChatView(s.view === "settings" ? "chat" : "settings")}>⚙</button>
        <button className="icon" aria-label={T.assistant.close} title={T.assistant.close_title} onClick={() => setAssistantOpen(false)}>×</button>
      </header>
      {s.view === "settings" ? <SettingsView /> : s.view === "history" ? <HistoryView /> : <Chat />}
    </aside>
  );
}
