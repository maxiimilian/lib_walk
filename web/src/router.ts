// Keeps the address bar in step with the view, so that every view and every paper has a URL and the
// browser's back and forward buttons move through them.
//   /<facet>/<mode>[/<open group>/<open subgroup>...][?color=<label or facet>&levels=<a,b,c>&cut=<d0,d1,..>]
//                             mode: flat (distance cut) or drill (top-down split); cut: a distance cut's distance per
//                             level, the whole map's first (empty: the one last set there in this browser, else the default)
//   /topics[/<topic>[/<subtopic>]][?intent=<a,b>&component=..&term=..&dataset=..&group=<g>]
//                                    the topic tree and the (filtered, grouped) list of papers of its open node
//                    [&set=<name>&papers=<id,id,..>]  only these papers (a group of the map, "Paper list")
//   /tree                     the editor of the topic tree
//   /status                   the library's status: the pipeline's progress, missing PDFs, likely duplicates
//   /paper/<attachment key>   the details of one paper, over the view it was opened from
// Every part is a lowercase slug (lib/slug.ts): labels by their name ('new-method'), facets by their key
// ('data-and-regime'). Open groups are named by their short names, which the clustering reproduces from the same settings.
import { DEFAULT_LEVELS, getModel, savedCut, setColorBy, setFacet, showOpenGroup, useStore } from "./store";
import type { Crumb, Mode } from "./lib/model";
import { bySlug, paperId, paperPath, slug } from "./lib/slug";
import { allValues, FILTER_KEYS, GROUPS, validSelection, type Filters, type Group } from "./lib/topics";

type State = ReturnType<typeof useStore.getState>;
const here = () => location.pathname + location.search;
const sameList = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i]);

/** A label ('@topic') or facet ('goal') as a URL part. */
const keySlug = (s: State, k: string) => slug(s.L[k]?.name ?? k);
/** A label or facet from a URL part; also takes the plain keys of older links. */
const keyOf = (s: State, part: string) =>
  bySlug([...Object.keys(s.L), ...s.D!.facet_order.filter(f => s.D!.facets[f])], part, k => s.L[k]?.name ?? k)
  ?? bySlug([...Object.keys(s.L)], part, k => k);

function mapUrl(s: State) {
  const q = new URLSearchParams();
  if (s.colorBy) q.set("color", keySlug(s, s.colorBy));
  if (!sameList(s.levels, DEFAULT_LEVELS)) q.set("levels", s.levels.map(k => keySlug(s, k)).join(","));
  if (s.mode === "flat") {
    const cuts = [...s.path.map(p => p.cut ?? null), s.threshold];
    if (cuts.some(t => t !== null)) q.set("cut", cuts.map(t => (t === null ? "" : t.toFixed(4))).join(","));
  }
  const path = "/" + [s.facet, s.mode, ...s.path.map(p => p.short)].map(slug).join("/");
  return path + query(q);
}
const query = (q: URLSearchParams) => q.size ? `?${String(q).replaceAll("%2C", ",")}` : "";  // slugs need no escaping; keep the commas readable
function topicsUrl(s: State) {
  const q = new URLSearchParams();
  for (const k of FILTER_KEYS) if (s.topicFilters[k]?.length) q.set(k, s.topicFilters[k]!.map(slug).join(","));
  if (s.topicGroup) q.set("group", s.topicGroup);
  if (s.topicSet) { q.set("set", s.topicSet.label); q.set("papers", s.topicSet.ids.join(",")); }
  const Q = s.topicQuery;
  if (Q.q.trim()) {
    q.set("q", Q.q.trim());
    if (Q.kind === "meaning") {
      q.set("by", "semantic");
      if (Q.target !== "all") q.set("in", slug(Q.target));
      if (s.topicK !== 50) q.set("n", String(s.topicK));
    }
  }
  return "/" + ["topics", ...s.topicSel].map(slug).join("/") + query(q);
}
const viewUrl = (s: State) => s.page === "topics" ? topicsUrl(s) : s.page === "status" ? "/status" : mapUrl(s);
function urlOf(s: State) {
  return s.dialog && s.selected ? paperPath(s.selected) : viewUrl(s);
}

let applying = false;    // changes made from the URL must not push a new entry
// We called history.back() to close a paper and wait for its popstate: "restore" returns to the view the
// paper was opened from, "keep" keeps what is on screen now (Show on map moves the view to the paper).
let expectBack: false | "restore" | "keep" = false;

function apply() {
  const s = useStore.getState(), D = s.D!;
  const segs = location.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  if (urlOf(s) === here()) return;
  applying = true;
  try {
    if (segs[0] === "paper") {
      // A paper opens over whatever view is on screen (the default one on a fresh load).
      const id = paperId(D, segs[1] ?? "");
      if (id) useStore.setState({ selected: id, partner: null, dialog: true });
      return;
    }
    if (segs[0] === "status") {
      useStore.setState({ dialog: false, page: "status" });
      return;
    }
    if (segs[0] === "topics") {
      const q = new URLSearchParams(location.search), topicFilters: Filters = {};
      for (const k of FILTER_KEYS) {
        const parts = q.get(k)?.split(",").filter(Boolean) ?? [];
        if (!parts.length) continue;
        const all = allValues(D, s.L, k);
        topicFilters[k] = parts.flatMap(x => bySlug(all, x, v => v) ?? []);
      }
      const g = q.get("group") ?? "", topicGroup = (g in GROUPS ? g : "") as Group;
      const ids = q.get("papers")?.split(",").filter(id => D.papers[id]) ?? [];
      const old = s.topicSet, same = old && old.label === q.get("set") && sameList(old.ids, ids);
      const topicSet = ids.length ? (same ? old : { label: q.get("set") || "a group of the map", ids }) : null;
      const targets = [...D.facet_order.filter(f => D.facets[f]), "contribution", "all"];
      const topicQuery = { kind: q.get("by") === "semantic" ? "meaning" as const : "words" as const, q: q.get("q") ?? "",
        target: bySlug(targets, q.get("in") ?? "all", t => t) ?? "all" };
      const n = +(q.get("n") ?? 50), topicK = [20, 50, 100, 200].includes(n) ? n : 50;
      useStore.setState({ dialog: false, page: "topics", topicSel: validSelection(D.topic_tree, segs.slice(1)), topicFilters, topicGroup,
        topicSet, topicQuery, topicK });
      return;
    }
    const q = new URLSearchParams(location.search);
    const facet = bySlug(D.facet_order.filter(f => D.facets[f]), segs[0] ?? "", f => f) ?? s.facet;
    const mode: Mode = segs[1] === "flat" || segs[1] === "drill" ? segs[1] : s.mode;
    const levels = q.get("levels")?.split(",").flatMap(x => keyOf(s, x) ?? []) ?? DEFAULT_LEVELS;
    const cuts = mode === "flat" ? (q.get("cut") ?? "").split(",").map(x => (x && isFinite(+x) ? +x : null)) : [];
    // A level without a distance in the URL gets the one last set there in this browser, else its default.
    const cutAt = (d: number, path: Crumb[]) => cuts[d] ?? savedCut(facet, d ? path[d - 1].members : null);
    const color = q.get("color") ? keyOf(s, q.get("color")!) ?? "" : "";
    const groups = segs.slice(2);
    const before = mapUrl(s);
    useStore.setState({ dialog: false, page: "map" });
    setFacet(facet);
    if (color !== useStore.getState().colorBy) setColorBy(s.L[color] || (D.facets[color] && color !== facet) ? color : "");
    if (!sameList(levels, s.levels) || mode !== s.mode) useStore.setState({ levels, mode, focus: -1 });
    // Reopen the groups one level at a time, by name (a distance cut at that level's distance).
    let path: Crumb[] = [];
    for (const g of groups) {
      if (mode === "flat") useStore.setState({ path, threshold: cutAt(path.length, path) });
      else useStore.setState({ path });
      const c = bySlug(getModel()?.clusters ?? [], g, c => c.short);
      if (!c) break;
      path = [...path, { name: c.name, short: c.short, members: c.members, ...(mode === "flat" ? { cut: cutAt(path.length, path) } : {}) }];
    }
    if (mode === "flat") useStore.setState({ path, threshold: cutAt(path.length, path) });
    else useStore.setState({ path });
    if (mapUrl(useStore.getState()) !== before) { useStore.setState({ focus: -1 }); showOpenGroup(); }
  } finally {
    applying = false;
  }
  // A group that no longer exists (e.g. other settings) is dropped from the address.
  if (urlOf(useStore.getState()) !== here()) history.replaceState(history.state, "", urlOf(useStore.getState()));
}

// Parameters that change as you drag or type: a change of them alone replaces the history entry instead of adding one.
const TRANSIENT = ["cut", "q", "by", "in", "n"];
function withoutTransient(url: string) {
  const u = new URL(url, location.origin);
  TRANSIENT.forEach(k => u.searchParams.delete(k));
  return u.pathname + u.search;
}

function sync() {
  const s = useStore.getState();
  if (!s.D || !s.facet || applying || expectBack) return;
  const url = urlOf(s);
  if (url === here()) return;
  // Moving the distance slider or typing a search: one entry, not one per step.
  if (withoutTransient(url) === withoutTransient(here())) { history.replaceState(history.state, "", url); return; }
  // Remember whether a paper was opened from a view, so that closing it can go back to that view.
  history.pushState({ fromView: s.dialog && !location.pathname.startsWith("/paper/") }, "", url);
}

/** Close the paper pop-up: back to the view it was opened from, if that is the previous entry. */
export function closePaper(keepView = false) {
  if (!useStore.getState().dialog) return;  // also called when the pop-up closes because the URL changed
  const fromView = history.state?.fromView;
  if (fromView) expectBack = keepView ? "keep" : "restore";
  useStore.setState({ dialog: false });
  if (fromView) history.back();
}

export function startRouter() {
  let scheduled = false;
  useStore.subscribe(() => {
    if (scheduled) return;
    scheduled = true;
    queueMicrotask(() => { scheduled = false; sync(); });  // one entry per action, however many updates it makes
  });
  window.addEventListener("popstate", () => {
    const closing = expectBack;
    expectBack = false;
    if (closing === "keep") {
      // Our own step back from a paper, but the view has moved on since: a new entry after the old view.
      const url = urlOf(useStore.getState());
      if (url !== here()) history.pushState({ fromView: false }, "", url);
      return;
    }
    apply();
  });
  if (location.pathname === "/") history.replaceState({ fromView: false }, "", urlOf(useStore.getState()));
  else apply();
}
