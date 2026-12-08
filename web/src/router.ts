// Keeps the address bar in step with the view, so that every view and every paper has a URL and the
// browser's back and forward buttons move through them.
//   /<facet>/<mode>[/<open group>/<open subgroup>...][?color=<label or facet>&levels=<a,b,c>]
//   /topics[/<topic>[/<subtopic>]]   the topic tree and the list of papers of its open node
//   /paper/<attachment key>   the details of one paper, over the view it was opened from
// Open groups are named by their short names, which the clustering reproduces from the same settings.
import { DEFAULT_LEVELS, getModel, setColorBy, setFacet, showOpenGroup, useStore } from "./store";
import type { Crumb, Mode } from "./lib/model";
import { validSelection } from "./lib/topics";

type State = ReturnType<typeof useStore.getState>;
const here = () => location.pathname + location.search;
const sameList = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i]);

function mapUrl(s: State) {
  const q = new URLSearchParams();
  if (s.colorBy) q.set("color", s.colorBy);
  if (!sameList(s.levels, DEFAULT_LEVELS)) q.set("levels", s.levels.join(","));
  const path = "/" + [s.facet, s.mode, ...s.path.map(p => p.short)].map(encodeURIComponent).join("/");
  return path + (q.size ? `?${q}` : "");
}
const viewUrl = (s: State) => s.page === "topics" ? "/" + ["topics", ...s.topicSel].map(encodeURIComponent).join("/") : mapUrl(s);
function urlOf(s: State) {
  return s.dialog && s.selected ? `/paper/${encodeURIComponent(s.selected)}` : viewUrl(s);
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
      if (D.papers[segs[1]]) useStore.setState({ selected: segs[1], partner: null, dialog: true });
      return;
    }
    if (segs[0] === "topics") {
      useStore.setState({ dialog: false, page: "topics", topicSel: validSelection(D.topic_tree, segs.slice(1)) });
      return;
    }
    const q = new URLSearchParams(location.search);
    const facet = D.facets[segs[0]] ? segs[0] : s.facet;
    const mode: Mode = segs[1] === "flat" || segs[1] === "drill" ? segs[1] : s.mode;
    const levels = q.get("levels")?.split(",").filter(Boolean) ?? DEFAULT_LEVELS;
    const color = q.get("color") ?? "";
    const groups = segs.slice(2);
    const before = mapUrl(s);
    useStore.setState({ dialog: false, page: "map" });
    setFacet(facet);
    if (color !== useStore.getState().colorBy) setColorBy(s.L[color] || (D.facets[color] && color !== facet) ? color : "");
    if (!sameList(levels, s.levels) || mode !== s.mode) useStore.setState({ levels, mode, focus: -1 });
    // Reopen the groups one level at a time, by name.
    let path: Crumb[] = [];
    for (const g of groups) {
      useStore.setState({ path });
      const c = getModel()?.clusters.find(c => c.short === g);
      if (!c) break;
      path = [...path, { name: c.name, short: c.short, members: c.members }];
    }
    useStore.setState({ path });
    if (mapUrl(useStore.getState()) !== before) { useStore.setState({ focus: -1 }); showOpenGroup(); }
  } finally {
    applying = false;
  }
  // A group that no longer exists (e.g. other settings) is dropped from the address.
  if (urlOf(useStore.getState()) !== here()) history.replaceState(history.state, "", urlOf(useStore.getState()));
}

function sync() {
  const s = useStore.getState();
  if (!s.D || !s.facet || applying || expectBack) return;
  const url = urlOf(s);
  if (url === here()) return;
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
