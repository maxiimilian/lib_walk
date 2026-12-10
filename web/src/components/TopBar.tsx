// The bar above the map: facet, search, coloring and the panel switches.
import { useShallow } from "zustand/react/shallow";
import { setAssistantOpen, useChat } from "../assistant/chat";
import { TARGET_NAMES } from "../api";
import { setColorBy, setFacet, setQuery, setTopicQuery, showMapPage, showStatus, showTopics, useStore } from "../store";
import { Help } from "./Help";
import { ProjectMenu } from "./ProjectMenu";
import { SearchBox } from "./SearchBox";
import { TypesMenu } from "./TypesMenu";

const PLACEHOLDER = {
  words: "Search titles, authors, methods, datasets, terms…",
  meaning: "Describe what you look for, e.g. closure for stable boundary layers",
};
const KEYWORD_HELP = <>
  <b>Keyword</b> finds papers with every word of your query in their names: title, authors, venue, the methods they
  propose, modify, evaluate or use, their datasets and vocabulary terms (with the terms' other names; an acronym also
  finds its long form). Words match where a word starts. A title or a proposed method ranks above a term, and each
  result says where the words matched.<br />
</>;
const HYBRID_HELP = <>
  Semantic results are also ranked by the query's rarer words in those names, and both rankings are merged, so names
  that embeddings handle poorly (MYNN, ERA5, Cabauw) still lift the papers that carry them.<br />
</>;

/** The map's search: ranks by the facet on screen; results in the panel on the right and circled on the map. */
function MapSearch() {
  const query = useStore(s => s.query);
  const kind = query.kind === "similar" ? "meaning" : query.kind === "list" ? "words" : query.kind;
  return (
    <SearchBox kind={kind} q={"q" in query ? query.q : ""} onSearch={(k, q) => setQuery({ kind: k, q })} placeholder={PLACEHOLDER} help={<>
      <b>Semantic</b> ranks the papers by how close their summary of the map's facet is in meaning to your
      description (bge-m3 embeddings), so the same query finds different papers in Goal and in Method.<br />
      {HYBRID_HELP}{KEYWORD_HELP}
      Matches are circled on the map. Press / to search.
    </>} />
  );
}

/** The Topics page's search: keyword by default; semantic ranks by a facet, what papers contribute, or all. */
function TopicsSearch() {
  const s = useStore(useShallow(s => ({ D: s.D!, query: s.topicQuery })));
  const targets = [...s.D.facet_order.filter(f => s.D.facets[f]), "contribution", "all"];
  return (
    <SearchBox kind={s.query.kind} q={s.query.q} onSearch={(kind, q) => setTopicQuery({ kind, q })} placeholder={PLACEHOLDER} help={<>
      Searches the whole library; the list shows the papers found within the open topic, and the tree's counts follow.<br />
      <b>Semantic</b> ranks the papers by how close they are in meaning to your description (bge-m3 embeddings): by one
      facet's summaries, by what they contribute (their new method and the methods they propose or modify, so it finds
      who proposed something rather than who used it), or by all of them, each paper by its best match. It keeps the
      best 50 (more under the list's options).<br />
      {HYBRID_HELP}{KEYWORD_HELP}
      Press / to search.
    </>}>
      {s.query.kind === "meaning" && (
        <select className="search-target" value={s.query.target} onChange={e => setTopicQuery({ target: e.target.value })} aria-label="Search in">
          {targets.map(t => <option key={t} value={t}>{s.D.facet_names[t] ?? TARGET_NAMES[t]}</option>)}
        </select>
      )}
    </SearchBox>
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
        <button role="radio" aria-checked={s.page === "topics"} className={s.page === "topics" ? "on" : ""}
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

        <MapSearch />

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

      {s.page === "topics" && <TopicsSearch />}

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
