// The bar above the map: page, facet, search, your collections, item types, and the assistant.
import { useShallow } from "zustand/react/shallow";
import { setAssistantOpen, useChat } from "../assistant/chat";
import { searchTargets, targetName } from "../api";
import { setFacet, setQuery, setTopicQuery, showMapPage, showStatus, showTopics, useStore, type Page } from "../store";
import { T, rich } from "../text";
import { CollectionsMenu } from "./CollectionsMenu";
import { Help } from "./Help";
import { SearchBox } from "./SearchBox";
import { Seg } from "./Seg";
import { TypesMenu } from "./TypesMenu";

const PAGES: [Page, string][] = [["map", T.topbar.pages.map], ["topics", T.topbar.pages.topics], ["status", T.topbar.pages.status]];
const SHOW: Record<Page, () => void> = { map: showMapPage, topics: () => showTopics(), status: showStatus };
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
  return (
    <SearchBox kind={s.query.kind} q={s.query.q} onSearch={(kind, q) => setTopicQuery({ kind, q })} placeholder={PLACEHOLDER} help={rich(T.search.topics_help, SEARCH_PARTS)}>
      {s.query.kind === "meaning" && (
        <select className="search-target" value={s.query.target} onChange={e => setTopicQuery({ target: e.target.value })} aria-label={T.search.search_in}>
          {searchTargets(s.D).map(t => <option key={t} value={t}>{targetName(s.D, t)}</option>)}
        </select>
      )}
    </SearchBox>
  );
}

export function TopBar() {
  const s = useStore(useShallow(s => ({ D: s.D, facet: s.facet, page: s.page })));
  const assistant = useChat(s => s.open);
  if (!s.D) return null;
  const D = s.D;
  return (
    <header className="topbar">
      <div className="brand">{T.topbar.brand}</div>

      <Seg label={T.topbar.view} options={PAGES} value={s.page} onChange={p => { if (p !== s.page) SHOW[p](); }} />

      {s.page === "map" && <>
        <div className="group facets">
          <Seg label={T.topbar.facet} options={D.facet_order.map(f => [f, D.facet_names[f]] as const)} value={s.facet} onChange={setFacet} />
          <Help>{rich(T.topbar.facet_help)}</Help>
        </div>

        <MapSearch />
      </>}

      {s.page === "topics" && <TopicsSearch />}

      <span className="grow" />

      {D.offline && <button className="offline" title={T.topbar.offline_title} onClick={() => location.reload()}>{T.topbar.offline}</button>}
      <CollectionsMenu />
      <TypesMenu />

      <div className="group toggles">
        <button className={`assistant-btn${assistant ? " on" : ""}`} aria-pressed={assistant} aria-label={T.topbar.assistant} title={T.topbar.assistant}
          onClick={() => setAssistantOpen(!assistant)}>
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z" /></svg><span>{T.topbar.assistant}</span>
        </button>
      </div>
    </header>
  );
}
