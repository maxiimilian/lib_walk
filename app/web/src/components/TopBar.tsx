// The bar above the map: facet, search, coloring and the panel switches.
import { useShallow } from "zustand/react/shallow";
import { setAssistantOpen, useChat } from "../assistant/chat";
import { TARGET_NAMES } from "../api";
import { setColorBy, setFacet, setQuery, setTopicQuery, showMapPage, showStatus, showTopics, useStore } from "../store";
import { T, fmt, rich } from "../text";
import { Help } from "./Help";
import { ProjectMenu } from "./ProjectMenu";
import { SearchBox } from "./SearchBox";
import { TypesMenu } from "./TypesMenu";

const PLACEHOLDER = { words: T.search.placeholder_words, meaning: T.search.placeholder_meaning };
const SEARCH_PARTS = { hybrid: T.search.hybrid_help, keyword: T.search.keyword_help };

/** The map's search: ranks by the facet on screen; results in the panel on the right and circled on the map. */
function MapSearch() {
  const query = useStore(s => s.query);
  const kind = query.kind === "similar" ? "meaning" : query.kind === "list" ? "words" : query.kind;
  return (
    <SearchBox kind={kind} q={"q" in query ? query.q : ""} onSearch={(k, q) => setQuery({ kind: k, q })} placeholder={PLACEHOLDER} help={rich(T.search.map_help, SEARCH_PARTS)} />
  );
}

/** The Topics page's search: keyword by default; semantic ranks by a facet, what papers contribute, or all. */
function TopicsSearch() {
  const s = useStore(useShallow(s => ({ D: s.D!, query: s.topicQuery })));
  const targets = [...s.D.facet_order.filter(f => s.D.facets[f]), "contribution", "all"];
  return (
    <SearchBox kind={s.query.kind} q={s.query.q} onSearch={(kind, q) => setTopicQuery({ kind, q })} placeholder={PLACEHOLDER} help={rich(T.search.topics_help, SEARCH_PARTS)}>
      {s.query.kind === "meaning" && (
        <select className="search-target" value={s.query.target} onChange={e => setTopicQuery({ target: e.target.value })} aria-label={T.search.search_in}>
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
      <div className="brand">{T.topbar.brand}</div>

      <div className="seg" role="radiogroup" aria-label={T.topbar.view}>
        <button role="radio" aria-checked={s.page === "map"} className={s.page === "map" ? "on" : ""}
          onClick={() => s.page !== "map" && showMapPage()}>{T.topbar.pages.map}</button>
        <button role="radio" aria-checked={s.page === "topics"} className={s.page === "topics" ? "on" : ""}
          onClick={() => s.page !== "topics" && showTopics()}>{T.topbar.pages.topics}</button>
        <button role="radio" aria-checked={s.page === "status"} className={s.page === "status" ? "on" : ""}
          onClick={() => s.page !== "status" && showStatus()}>{T.topbar.pages.status}</button>
      </div>

      {s.page === "map" && <>
        <div className="group facets">
          <div className="seg" role="radiogroup" aria-label={T.topbar.facet}>
            {facets.map(f => (
              <button key={f} role="radio" aria-checked={s.facet === f} className={s.facet === f ? "on" : ""} onClick={() => setFacet(f)}>
                {D.facet_names[f]}
              </button>
            ))}
          </div>
          <Help>{rich(T.topbar.facet_help)}</Help>
        </div>

        <MapSearch />

        <div className="group">
          <label className="select">
            <span>{T.topbar.color}</span>
            <select value={s.colorBy} onChange={e => setColorBy(e.target.value)} aria-label={T.topbar.color}>
              <option value="">{T.topbar.color_by_cluster}</option>
              <optgroup label={T.topbar.color_labels}>
                {Object.entries(s.L).map(([k, l]) => <option key={k} value={k}>{fmt(T.topbar.color_by, { name: l.name.toLowerCase() })}</option>)}
              </optgroup>
              <optgroup label={T.topbar.color_facets}>
                {facets.filter(f => f !== s.facet).map(f => <option key={f} value={f}>{fmt(T.topbar.color_by_facet, { name: D.facet_names[f].toLowerCase() })}</option>)}
              </optgroup>
            </select>
          </label>
          <Help>{rich(T.topbar.color_help)}</Help>
        </div>
      </>}

      {s.page === "topics" && <TopicsSearch />}

      <span className="grow" />

      {D.offline && <button className="offline" title={T.topbar.offline_title} onClick={() => location.reload()}>{T.topbar.offline}</button>}
      <ProjectMenu />
      <TypesMenu />

      <div className="group toggles">
        <button className={`assistant-btn${assistant ? " on" : ""}`} aria-pressed={assistant} aria-label={T.topbar.assistant} title={T.topbar.assistant}
          onClick={() => setAssistantOpen(!assistant)}>
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z" /></svg><span>{T.topbar.assistant}</span>
        </button>
        <Help label={T.topbar.usage_label}>{rich(T.topbar.usage_help)}</Help>
      </div>
    </header>
  );
}
