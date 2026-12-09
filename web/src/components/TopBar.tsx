// The bar above the map: facet, search, coloring and the panel switches.
import { useEffect, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { setAssistantOpen, useChat } from "../assistant/chat";
import { setColorBy, setFacet, setQuery, showMapPage, showStatus, showTopics, useStore } from "../store";
import { Help } from "./Help";
import { ProjectMenu } from "./ProjectMenu";
import { TypesMenu } from "./TypesMenu";

const PLACEHOLDER = {
  words: "Search titles, authors, new methods…",
  meaning: "Describe what you look for, e.g. closure for stable boundary layers",
};

function SearchBox() {
  const s = useStore(useShallow(s => ({ query: s.query })));
  const kind = s.query.kind === "similar" ? "meaning" : s.query.kind === "list" ? "words" : s.query.kind;
  const typed = "q" in s.query ? s.query.q : "";
  const [text, setText] = useState(typed);
  const input = useRef<HTMLInputElement>(null), timer = useRef(0);

  useEffect(() => { if (!typed) setText(""); }, [s.query, typed]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  const submit = (q: string, k: "words" | "meaning", delay: number) => {
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setQuery({ kind: k, q }), delay);
  };
  return (
    <div className="search">
      <div className="seg small" role="radiogroup" aria-label="Search by">
        {(["meaning", "words"] as const).map(k => (
          <button key={k} role="radio" aria-checked={kind === k} className={kind === k ? "on" : ""}
            onClick={() => submit(text, k, 0)}>{k === "words" ? "Keyword" : "Semantic"}</button>
        ))}
      </div>
      <input ref={input} type="search" value={text} placeholder={PLACEHOLDER[kind]} aria-label="Search"
        onChange={e => { setText(e.target.value); submit(e.target.value, kind, kind === "meaning" ? 450 : 120); }}
        onKeyDown={e => { if (e.key === "Enter") submit(text, kind, 0); if (e.key === "Escape") { e.stopPropagation(); input.current?.blur(); } }} />
      <Help>
        <b>Semantic</b> ranks the papers by how close their summary of the map's facet is in meaning to your
        description (bge-m3 embeddings), so the same query finds different papers in Goal and in Method.<br />
        <b>Keyword</b> finds the exact text in titles, authors and the names of new methods.<br />
        Matches are circled on the map. Press / to search.
      </Help>
    </div>
  );
}

export function TopBar() {
  const s = useStore(useShallow(s => ({ D: s.D, L: s.L, facet: s.facet, colorBy: s.colorBy, page: s.page })));
  const assistant = useChat(s => s.open);
  if (!s.D) return null;
  const D = s.D;
  const facets = D.facet_order.filter(f => D.facets[f]);
  return (
    <header className="topbar">
      <div className="brand">LibWalk</div>

      <div className="seg" role="radiogroup" aria-label="View">
        <button role="radio" aria-checked={s.page === "map"} className={s.page === "map" ? "on" : ""}
          onClick={() => s.page !== "map" && showMapPage()}>Map</button>
        <button role="radio" aria-checked={s.page === "topics" || s.page === "tree"} className={s.page === "topics" || s.page === "tree" ? "on" : ""}
          onClick={() => s.page !== "topics" && showTopics()}>Topics</button>
        <button role="radio" aria-checked={s.page === "status"} className={s.page === "status" ? "on" : ""}
          onClick={() => s.page !== "status" && showStatus()}>Status</button>
      </div>

      {s.page === "map" && <>
        <div className="group facets">
          <div className="seg" role="radiogroup" aria-label="Facet">
            {facets.map(f => (
              <button key={f} role="radio" aria-checked={s.facet === f} className={s.facet === f ? "on" : ""} onClick={() => setFacet(f)}>
                {D.facet_names[f]}
              </button>
            ))}
          </div>
          <Help>
            Each paper has a short summary per facet: what it studies (Goal), how (Method), its named datasets, the kind of
            data and regime, and its findings. The map places papers with similar summaries of the chosen facet close
            together, and the clusters follow that facet.
          </Help>
        </div>

        <SearchBox />

        <div className="group">
          <label className="select">
            <span>Color</span>
            <select value={s.colorBy} onChange={e => setColorBy(e.target.value)} aria-label="Color">
              <option value="">by cluster</option>
              <optgroup label="Labels">
                {Object.entries(s.L).map(([k, l]) => <option key={k} value={k}>by {l.name.toLowerCase()}</option>)}
              </optgroup>
              <optgroup label="Another facet's clusters">
                {facets.filter(f => f !== s.facet).map(f => <option key={f} value={f}>by {D.facet_names[f].toLowerCase()} clusters</option>)}
              </optgroup>
            </select>
          </label>
          <Help>
            Colors the points by a label (topic, subtopic, intent, new method, kind of knowledge) or by another facet's
            clusters, while the shading keeps this facet's clusters. A group with many colors holds papers alike in this
            facet but different in the other: good places to find links between fields. A legend appears on the right.
          </Help>
        </div>
      </>}

      <span className="grow" />

      <ProjectMenu />
      <TypesMenu />

      <div className="group toggles">
        <button className={`assistant-btn${assistant ? " on" : ""}`} aria-pressed={assistant} aria-label="Assistant" title="Assistant"
          onClick={() => setAssistantOpen(!assistant)}>
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z" /></svg><span>Assistant</span>
        </button>
        <Help label="How to use the map">
          <b>Explore:</b> scroll or pinch to zoom, drag to pan, double-click to zoom in. Hover a paper for its title,
          click it for the details. Click a group's name on the map or in the cluster list to open it (top-down split) or
          zoom to it (distance cut, where Split opens it). Panels close with ×; the buttons at the bottom of the map bring them back.<br />
          <b>Keys:</b> Esc goes back a level or closes the pop-up; / starts a search.<br />
          <b>Topics:</b> the topic tree with a plain list of each topic's papers; edit the tree from there.<br />
          <b>Status:</b> what the pipeline has not done yet, Zotero items without a PDF, and papers that are probably in
          the library twice.<br />
          <b>Select:</b> Cmd+click (Ctrl+click) papers to ask the assistant about them.<br />
          <b>Assistant:</b> ask an LLM of the library server (the local one or OpenRouter) about the library; it
          searches with the MCP server's tools and sees your selection, the search results and the highlighted project.
        </Help>
      </div>
    </header>
  );
}
