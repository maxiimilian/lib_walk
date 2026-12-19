"""MCP server: lets other LLMs query the library's facet summaries, labels, embeddings and semantic search.

Serves the bundle the pipeline published (papers, facet embeddings, labels, with the current topic names and model
components), read-only. Semantic search embeds the query with bge-m3 on the CPU (embed.search_device), like the
clustering UI, and writes acronyms out the way the summaries do. A new bundle, or an edit of the topic tree, the
component list or renames.json, is picked up within seconds (watch()); the UI server shares this module's data.

  uv run libwalk-mcp                               # stdio (in app/), e.g. for Claude Code:
  claude mcp add libwalk -- uv run --project /path/to/lib_walk/app libwalk-mcp
  uv run libwalk-mcp --http                        # streamable HTTP on [mcp] host:port/mcp of the config
  uv run libwalk-server                            # the same over HTTP, inside the UI's server (one model in memory)
"""

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import sys
from threading import Event, Lock, Thread
import time
from typing import Literal

# config first: it picks the GPUs before torch is imported
from libwalk_core.config import COMPONENTS_PATH, METHODS_PATH, RENAMES_PATH, TOPIC_TREE_PATH, cfg
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
import numpy as np

from libwalk_core import bundle
from libwalk_core.components import load_components
from libwalk_core.library import FACETS, contribution_text, facet_text, load_library
from libwalk_core.methods import index, key, load_methods
from libwalk_core.topic_tree import SEP, load_tree

from .acronyms import build_acronyms, expand

MAX_RESULTS = 100
MAX_VECTORS = 20  # Per get_embeddings call; each vector is 1024 numbers
CHECK_EVERY = 5   # seconds between looks for a new bundle or an edited hand-kept list

Facet = Literal["goal", "method", "datasets", "data_and_regime", "findings"]
# What a semantic search can rank by: a facet's summaries, what papers contribute, or all of them (best match per paper)
Target = Literal["goal", "method", "datasets", "data_and_regime", "findings", "contribution", "all"]
NewMethod = Literal["main", "besides", "none", "any"]
Knowledge = Literal["methods", "understanding", "data", "review", "documentation", "other"]

FACET_INFO = {
    "goal": "what a paper studies: the target quantity, phenomenon or knowledge gap",
    "method": "how: the mathematical, algorithmic or modelling approach, without sites or datasets",
    "datasets": "named datasets, field campaigns, reanalyses and benchmarks",
    "data_and_regime": "the kind of data, setup, scales and physical regime",
    "findings": "what it found (left out for books, manuals and software)",
}
CONTRIBUTION_INFO = "what a paper contributes: its new method and other methods it proposes or modifies (step 3b)"
SHOWN_ROLES = ("proposed", "modified", "evaluated", "used", "explained")

INSTRUCTIONS = """\
A personal Zotero library of ~1150 papers and books on atmospheric turbulence, boundary-layer \
meteorology, optical propagation and machine learning for weather and climate. Each paper has an \
LLM-written summary per facet (goal, method, datasets, data_and_regime, findings), a bge-m3 embedding \
of each facet summary, a place in a hand-kept topic tree of domains, topics, and subtopics (a primary \
subtopic, what the paper advances, and up to three tags, like Zotero collections), and a contribution label: \
whether it proposes a new method (as main contribution, besides other results, or none), the kind of \
knowledge it adds; what a paper contributes is embedded too. Its methods (models, schemes, instruments, \
datasets, algorithms) carry one name each across the library (a hand-kept method list: 'MYNN' whether a paper \
says 'MYNN PBL scheme' or 'MYNN closure'), each with its role in the paper: proposed, modified, evaluated, used, \
or explained (a textbook or review); some were found by searching the paper's text. A \
second hand-kept list labels the model component a paper works on, if any (a turbulence scheme, cloud \
microphysics, radiation, the dynamical core, ...): a main one and up to two more, across topics.

Start with library_overview for the topic tree and label counts. search_papers ranks papers by \
meaning within one facet, so pick the facet that matches the question: a method question searches \
'method', a question about what was studied searches 'goal', who proposed or modified a kind of method \
searches 'contribution' ('method' matches papers that only use it too), and 'all' takes each paper's best match. find_papers matches words in titles, \
authors, method names and dataset names, and lists papers by label; its method filter lists the papers \
that work with a method, under any of its names. get_paper gives one paper's \
full record. Paper ids are Zotero attachment keys; zotero_key is the parent item (chapters of a book \
share it). Summaries were written by an LLM from the paper text and can be wrong in details."""

mcp = MCPServer("libwalk", instructions=INSTRUCTIONS, log_level="WARNING")
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

# The library, replaced as a whole by load(); read them as mcp_server.papers etc., not imported by name
papers: dict[str, dict] = {}
emb: dict[str, np.ndarray] = {}            # facet or "contribution" -> normalized embeddings
ids: dict[str, list[str]] = {}             # facet or "contribution" -> paper id per row
row: dict[str, dict[str, int]] = {}        # facet or "contribution" -> paper id -> row
pair_sims: dict[str, np.ndarray] = {}      # facet or "contribution" -> sorted cosine similarities of all paper pairs
vocabulary: list[dict] = []                # step 2's entries
acronyms: dict[str, str] = {}
method_index: dict[str, dict] = {}         # key() of every name of the method list -> its entry
version = ""                               # data_version() of what is loaded
encoder = None           # SentenceTransformer, loaded in the background at startup
encoder_ready = Event()  # set once it is
_load_lock = Lock()


def data_version() -> str:
    """Changes with a new bundle and with every edit of the hand-kept lists that name the labels."""
    return bundle.version() + "".join(hashlib.sha256(f.read_bytes()).hexdigest()[:12]
                                      for f in (TOPIC_TREE_PATH, COMPONENTS_PATH, METHODS_PATH, RENAMES_PATH) if f.exists())


def load() -> None:
    """The library from the bundle, swapped in at once."""
    global papers, emb, ids, row, pair_sims, vocabulary, acronyms, method_index, version
    with _load_lock:
        v, at = data_version(), bundle.root()
        new_papers = load_library(bundle.read_json(bundle.PAPERS, {}, at), bundle.read_json(bundle.TOPICS, {}, at),
                                  bundle.read_json(bundle.COMPONENTS, {}, at), bundle.read_json(bundle.METHODS, {}, at))
        new_emb, new_ids, new_row, new_sims = {}, {}, {}, {}
        for facet in (*FACETS, "contribution"):
            path = bundle.embedding_path(facet, at)
            if not path.exists():
                continue
            npz = np.load(path)
            new_emb[facet], new_ids[facet] = npz["embedding"], npz["ids"].tolist()
            new_row[facet] = {i: r for r, i in enumerate(new_ids[facet])}
            sims = new_emb[facet] @ new_emb[facet].T
            new_sims[facet] = np.sort(sims[np.triu_indices(len(sims), 1)])
        new_vocabulary = (bundle.read_json(bundle.VOCABULARY, {}, at) or {}).get("entries", [])
        new_acronyms = build_acronyms([facet_text(p, f) for p in new_papers.values() for f in FACETS], new_vocabulary)
        papers, emb, ids, row, pair_sims = new_papers, new_emb, new_ids, new_row, new_sims
        method_index = index(load_methods() or [])
        vocabulary, acronyms, version = new_vocabulary, new_acronyms, v
    if not papers:
        print(f"No bundle in {bundle.root()} yet: the library is empty until the pipeline publishes one.", file=sys.stderr)


def watch() -> None:
    """Reload when a new bundle arrives or a hand-kept list changes (in the background, every CHECK_EVERY seconds)."""
    while True:
        time.sleep(CHECK_EVERY)
        try:
            if data_version() != version:
                load()
                print(f"Reloaded the library: {len(papers)} papers.", file=sys.stderr, flush=True)
        except Exception as e:  # e.g. a topic tree saved half-written; the next look tries again
            print(f"Could not reload the library: {e}", file=sys.stderr, flush=True)


def load_encoder() -> None:
    global encoder
    from sentence_transformers import SentenceTransformer  # slow to import; tools without search work meanwhile
    encoder = SentenceTransformer(cfg.embed.model, device=cfg.embed.search_device)
    encoder_ready.set()


def encode(texts: list[str]) -> np.ndarray:
    encoder_ready.wait()
    return encoder.encode(texts, normalize_embeddings=True, show_progress_bar=False)


# ---------- paper records ----------
def new_method_label(p: dict) -> str | None:
    c = p.get("contribution")
    return None if not c else "none" if not c["new_method"] else "main" if c["method_is_main"] else "besides"


def byline(p: dict) -> str:
    authors = p.get("authors") or []
    return ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")


def brief(paper_id: str, score: float | None = None, facet: str | None = None) -> dict:
    """One search result: enough to judge relevance and to call get_paper."""
    p, c, t = papers[paper_id], papers[paper_id].get("contribution"), papers[paper_id].get("topic")
    out = {"id": paper_id, "zotero_key": p.get("zotero_key"), "title": p["title"], "authors": byline(p),
           "year": p.get("year"), "item_type": p.get("item_type")}
    if score is not None:
        out["score"] = round(float(score), 3)
    if t:
        out["subtopic"] = t["subtopic"]
        if t["tags"]:
            out["tags"] = t["tags"]
    if (k := p.get("component")) and k["main"]:
        out["component"] = k["main"] + "".join(f"; also {x}" for x in k["secondary"])
    if ms := [f"{m['name']} ({m['role']})" for m in p.get("methods") or []][:8]:
        out["methods"] = ms
    if c:
        out["new_method"] = {"main": c["new_method"], "besides": c["new_method"] + " (besides other results)",
                             "none": None}[new_method_label(p)]
        out["knowledge"] = c["knowledge"]
    if facet:
        out[facet] = facet_text(p, facet)
    return out


def resolve(paper_id: str) -> str:
    """An attachment key, or a Zotero item key that belongs to exactly one paper."""
    if paper_id in papers:
        return paper_id
    matches = [i for i, p in papers.items() if p.get("zotero_key") == paper_id]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ToolError(f"Zotero item {paper_id} has {len(matches)} parts (e.g. book chapters): {', '.join(matches)}")
    raise ToolError(f"No paper with id {paper_id}")


def method_matches(p: dict, method: str) -> bool:
    """Whether the paper has a method with this name (any of the list's names for it, case-insensitive), or one whose
    name contains it."""
    return any(m["name"] in method_names(method) or method.casefold() in m["name"].casefold()
               for m in p.get("methods") or [])


@lru_cache(maxsize=64)
def _method_names(method: str, loaded: str) -> frozenset[str]:
    k = key(method)
    names = {e["name"] for e in (method_index.get(k),) if e}
    return frozenset(names | {m["name"] for p in papers.values() for m in p.get("methods") or []
                              if any(key(w) == k for w in m.get("wordings", []))})


def method_names(method: str) -> frozenset[str]:
    """The aligned names a method's name stands for: the list's entry with that name or other name, and the names of
    the methods papers word that way ('MYNN PBL scheme' -> MYNN). Cached per loaded library."""
    return _method_names(method, version)


def keep(p: dict, topic: str | None, new_method: NewMethod | None, knowledge: Knowledge | None,
         year_min: int | None, year_max: int | None, component: str | None = None, method: str | None = None) -> bool:
    if method and not method_matches(p, method):
        return False
    if component:
        k = p.get("component") or {}
        if not any(component.lower() in x.lower() for x in [k.get("main") or "", *k.get("secondary", [])] if x):
            return False
    if topic:
        t = p.get("topic")
        if not t or not any(topic.lower() in x.lower() for x in [t["subtopic"], *t["tags"]]):
            return False
    if new_method:
        label = new_method_label(p)
        if label is None or (label not in ("main", "besides") if new_method == "any" else label != new_method):
            return False
    if knowledge and (p.get("contribution") or {}).get("knowledge") != knowledge:
        return False
    year = int(p["year"]) if str(p.get("year") or "").isdigit() else None
    if (year_min or year_max) and year is None:
        return False
    return not ((year_min and year < year_min) or (year_max and year > year_max))


def target_text(p: dict, target: str) -> str:
    return contribution_text(p) if target == "contribution" else facet_text(p, target)


def target_scores(target: str, query: np.ndarray) -> tuple[list[str], np.ndarray, np.ndarray, list[str] | None]:
    """How close each paper is to a query embedding: (paper ids, scores to rank by, cosine, the target each matched).

    One target: its cosine, for its papers. "all": every paper of any target, by the mean of its two best targets, each
    target's cosine taken relative to its mean over the papers, as their levels differ (short dataset lists score
    higher). On seven test queries this ranked better than a paper's single best target (which a target with a long
    tail, often data and regime, took over) and than z-scores (the same).
    """
    if target != "all":
        s = emb[target] @ query
        return ids[target], s, s, None
    per: dict[str, list[tuple[float, float, str]]] = {}
    for t in emb:
        s = emb[t] @ query
        for i, ci, si in zip(ids[t], s - s.mean(), s):
            per.setdefault(i, []).append((float(ci), float(si), t))
    out = list(per)
    best = [max(per[i]) for i in out]
    rank = np.array([np.mean(sorted(c for c, _, _ in per[i])[-2:]) for i in out])
    return out, rank, np.array([b[1] for b in best]), [b[2] for b in best]


def percentile(facet: str, sim: float) -> float:
    """Share of all paper pairs in the facet that are less similar: cosine values alone are hard to read."""
    s = pair_sims[facet]
    return round(100 * np.searchsorted(s, sim) / len(s), 1)


def ranked(target: str, query: np.ndarray, top_k: int, filters: dict, exclude: str | None = None) -> list[dict]:
    pids, rank, cos, best = target_scores(target, query)
    out = []
    for r in np.argsort(-rank):
        i, t = pids[r], best[r] if best else target
        if i != exclude and keep(papers[i], **filters):
            out.append({**brief(i, cos[r]), **({"matched": t} if best else {}), t: target_text(papers[i], t),
                        "percentile": percentile(t, cos[r])})
            if len(out) == top_k:
                break
    return out


# ---------- tools ----------
@mcp.tool(annotations=READ_ONLY)
def library_overview() -> dict:
    """The library at a glance: facets, the topic tree (domains, topics, subtopics) with definitions and
    paper counts ('papers': primary subtopic there or below; 'tagged': tagged with that very node), the
    counts of each contribution label, the model components (grouped by domain) with paper counts, and the 60
    methods most papers work with (roles proposed to explained), by kind. Call this first to learn the topic,
    component, and method names used as filters."""
    primary = Counter(p["topic"]["subtopic"] for p in papers.values() if p.get("topic"))
    tagged = Counter(x for p in papers.values() if p.get("topic") for x in p["topic"]["tags"])
    tree = load_tree() or []
    under = lambda path: sum(n for k, n in primary.items() if k == path or k.startswith(path + SEP))
    return {
        "papers": len(papers),
        "item_types": dict(Counter(p.get("item_type") for p in papers.values()).most_common()),
        "facets": {f: {"description": FACET_INFO[f], "papers": len(ids[f])} for f in FACETS if f in emb},
        "contribution_index": {"description": CONTRIBUTION_INFO, "papers": len(ids.get("contribution", []))},
        "topic_tree": [{
            "domain": d["name"], "definition": d["definition"], "papers": under(d["name"]), "tagged": tagged[d["name"]],
            "topics": [{
                "topic": (tp := d["name"] + SEP + t["name"]), "definition": t["definition"], "papers": under(tp),
                "tagged": tagged[tp],
                "subtopics": [{"subtopic": (sp := tp + SEP + s["name"]), "definition": s["definition"],
                               "papers": primary[sp], "tagged": tagged[sp]} for s in t["subtopics"]],
            } for t in d["topics"]],
        } for d in tree],
        "new_method": dict(Counter(new_method_label(p) for p in papers.values() if p.get("contribution"))),
        "knowledge": dict(Counter(p["contribution"]["knowledge"] for p in papers.values() if p.get("contribution"))),
        "model_components": [{
            "component": k["name"], "domain": k["domain"], "definition": k["definition"],
            "papers_main": sum((p.get("component") or {}).get("main") == k["name"] for p in papers.values()),
            "papers_any": sum(k["name"] in [(p.get("component") or {}).get("main"), *(p.get("component") or {}).get("secondary", [])]
                              for p in papers.values()),
        } for k in load_components() or []],
        "top_methods": top_methods(60),
    }


def top_methods(n: int) -> list[dict]:
    """The listed methods most papers work with: [{method, kind, papers}]."""
    count, kinds = Counter(), {}
    for p in papers.values():
        for m in p.get("methods") or []:
            if m["listed"] and m["role"] in SHOWN_ROLES:
                count[m["name"]] += 1
                kinds[m["name"]] = m["kind"]
    return [{"method": name, "kind": kinds[name], "papers": c} for name, c in count.most_common(n)]


@mcp.tool(annotations=READ_ONLY)
def search_papers(query: str, facet: Target = "goal", top_k: int = 10, expand_acronyms: bool = True,
                  topic: str | None = None, new_method: NewMethod | None = None, knowledge: Knowledge | None = None,
                  year_min: int | None = None, year_max: int | None = None, component: str | None = None,
                  method: str | None = None) -> dict:
    """Rank papers by meaning: cosine similarity of the query's bge-m3 embedding to each paper's
    summary of one facet. Phrase the query like a summary of that facet (e.g. for 'method': 'a
    mass-flux scheme for shallow convection'). 'contribution' searches what papers contribute (their new
    method and the methods they propose or modify), so it finds who proposed something rather than who used
    it. 'all' ranks each paper by its best facet or contribution (named in 'matched'). Each result has its
    score, its percentile among all paper pairs of the facet (above ~99 is very close) and the facet summary.

    Filters: topic matches any part of a paper's primary subtopic or tags ('Domain › Topic › Subtopic',
    case-insensitive); component matches any
    part of a model component's name, main or secondary (e.g. 'microphysics', 'turbulence'); method keeps papers
    that work with a method (any of its names, e.g. 'MYNN PBL scheme' finds MYNN; or part of a name); new_method
    'main', 'besides', 'none' or 'any' (main or besides); knowledge; publication years.
    With expand_acronyms, acronyms in the query are written out as the summaries do ('LES' ->
    'large-eddy simulation (LES)'); the reply's query_used shows what was searched."""
    if facet not in emb and facet != "all":
        raise ToolError(f"Facet {facet} has no embeddings")
    q = expand(query, acronyms) if expand_acronyms else query
    filters = dict(topic=topic, new_method=new_method, knowledge=knowledge, year_min=year_min, year_max=year_max,
                   component=component, method=method)
    return {"query_used": q, "facet": facet, "results": ranked(facet, encode([q])[0], min(top_k, MAX_RESULTS), filters)}


@mcp.tool(annotations=READ_ONLY)
def similar_papers(paper_id: str, facet: Facet = "method", top_k: int = 10, topic: str | None = None,
                   new_method: NewMethod | None = None, knowledge: Knowledge | None = None,
                   year_min: int | None = None, year_max: int | None = None, component: str | None = None,
                   method: str | None = None) -> dict:
    """Papers whose summary of one facet is closest to this paper's, e.g. facet 'method' for papers
    using a similar approach regardless of topic. Same filters and result format as search_papers."""
    paper_id = resolve(paper_id)
    if facet not in emb or paper_id not in row[facet]:
        raise ToolError(f"Paper {paper_id} has no {facet} summary")
    filters = dict(topic=topic, new_method=new_method, knowledge=knowledge, year_min=year_min, year_max=year_max,
                   component=component, method=method)
    return {"paper": brief(paper_id, facet=facet), "facet": facet,
            "results": ranked(facet, emb[facet][row[facet][paper_id]], min(top_k, MAX_RESULTS), filters, exclude=paper_id)}


@mcp.tool(annotations=READ_ONLY)
def find_papers(text: str = "", topic: str | None = None, new_method: NewMethod | None = None,
                knowledge: Knowledge | None = None, year_min: int | None = None, year_max: int | None = None,
                component: str | None = None, method: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    """List papers by words and labels. text matches (case-insensitive) titles, authors, the names of
    new methods, the papers' methods (aligned names and the papers' own wordings) and dataset names; leave
    it empty to list every paper that passes the filters. Same filters as search_papers ('method' lists the
    papers that work with a method, under any of its names). Sorted by year, newest first; page with limit and
    offset."""
    t = text.lower()
    hits = [
        i for i, p in papers.items()
        if keep(p, topic, new_method, knowledge, year_min, year_max, component, method) and (not t or t in " ".join(
            [p["title"], *(p.get("authors") or []), (p.get("contribution") or {}).get("new_method", ""),
             *(p.get("datasets") or []), *(m["name"] for m in p.get("methods") or []),
             *(w for m in p.get("methods") or [] for w in m.get("wordings", []))]).lower())
    ]
    hits.sort(key=lambda i: str(papers[i].get("year") or ""), reverse=True)
    limit = min(limit, MAX_RESULTS)
    return {"total": len(hits), "offset": offset, "results": [brief(i) for i in hits[offset:offset + limit]]}


@mcp.tool(annotations=READ_ONLY)
def get_paper(paper_id: str) -> dict:
    """One paper's full record: Zotero metadata, the summary of every facet, named datasets, its
    vocabulary terms, topic (domain, topic, primary subtopic, up to three tags anywhere in the tree,
    how well the primary fits, its subject in a few words, whether its model forecasts or estimates), model
    component (main, up to two more, what part of a model it works on), contribution (new method, whether it is
    the main contribution, kind of knowledge, the sentence the label rests on, and its main methods as the paper
    words them), and methods: each under the method list's name, with its variant, its role (proposed,
    modified, evaluated, used, explained), and its source: 'labels' (from the contribution's methods, with the
    paper's wordings) or 'text' (found in the paper's text, with a passage). paper_id is an attachment key or a
    Zotero item key."""
    paper_id = resolve(paper_id)
    p = papers[paper_id]
    return {
        "id": paper_id, **{k: p.get(k) for k in ("zotero_key", "title", "authors", "year", "venue", "doi", "item_type")},
        "summaries": {f: facet_text(p, f) or None for f in FACETS if f != "datasets"},
        "datasets": p.get("datasets") or [],
        "terms": p.get("terms"),
        "topic": p.get("topic"),
        "model_component": p.get("component"),
        "contribution": (c := p.get("contribution")) and {
            **{k: v for k, v in c.items() if k != "methods"}, "methods_as_written": c["methods"]},
        "methods": [{"name": m["name"], **({"variant": m["variant"]} if m["variant"] else {}), "role": m["role"],
                     **({"kind": m["kind"]} if m["kind"] else {}),
                     "source": "labels" if m["source"] == "3b" else "text",
                     **({"wordings": m["wordings"]} if m["source"] == "3b" else {"passage": m["passage"]})}
                    for m in p.get("methods") or []],
    }


@mcp.tool(annotations=READ_ONLY)
def compare_papers(paper_ids: list[str], facets: list[Facet] | None = None) -> dict:
    """How similar two or more papers are in each facet: cosine similarity of their summary
    embeddings for every pair, with its percentile among all paper pairs of the facet (above ~95:
    close; below ~50: unrelated). Shows e.g. papers with the same goal but different methods."""
    pids = [resolve(i) for i in paper_ids]
    if len(pids) < 2:
        raise ToolError("Give at least two papers")
    out = {"papers": {i: papers[i]["title"] for i in pids}, "pairs": []}
    for a in range(len(pids)):
        for b in range(a + 1, len(pids)):
            sims = {}
            for f in facets or [f for f in FACETS if f in emb]:
                if pids[a] in row[f] and pids[b] in row[f]:
                    s = float(emb[f][row[f][pids[a]]] @ emb[f][row[f][pids[b]]])
                    sims[f] = {"cosine": round(s, 3), "percentile": percentile(f, s)}
            out["pairs"].append({"a": pids[a], "b": pids[b], "facets": sims})
    return out


@mcp.tool(annotations=READ_ONLY)
def get_embeddings(facet: Facet, paper_ids: list[str] | None = None, texts: list[str] | None = None) -> dict:
    """Raw bge-m3 embeddings (1024 dimensions, L2-normalized, so the dot product is the cosine): of
    papers' summaries of one facet, and of any texts embedded the same way (e.g. to compare your own
    descriptions with the papers). At most 20 vectors per call; for ranking use search_papers."""
    paper_ids, texts = [resolve(i) for i in paper_ids or []], texts or []
    if len(paper_ids) + len(texts) > MAX_VECTORS:
        raise ToolError(f"At most {MAX_VECTORS} vectors per call")
    missing = [i for i in paper_ids if i not in row.get(facet, {})]
    if missing:
        raise ToolError(f"No {facet} summary for {', '.join(missing)}")
    return {
        "model": cfg.embed.model, "facet": facet,
        "papers": {i: np.round(emb[facet][row[facet][i]].astype(float), 5).tolist() for i in paper_ids},
        "texts": [np.round(v.astype(float), 5).tolist() for v in encode(texts)] if texts else [],
    }


def serve_http(host: str = cfg.mcp.host, port: int = cfg.mcp.port) -> None:
    """Streamable HTTP on host:port/mcp (uvicorn; blocks). The UI server runs it in a thread of its own process, so
    the two share the library and the encoder; uvicorn leaves the signals to the main thread there."""
    # Host headers this server answers to; others are refused (DNS rebinding protection). Behind Docker or a
    # proxy, clients use another name and port than the bound ones: list the name in mcp.allowed_hosts.
    names = [host, "localhost", "127.0.0.1", *cfg.mcp.allowed_hosts]
    security = TransportSecuritySettings(allowed_hosts=[h for n in names for h in (n, f"{n}:*")])
    mcp.run("streamable-http", host=host, port=port, transport_security=security)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--http", action="store_true",
                        help="serve streamable HTTP instead of stdio (libwalk-server does this too, sharing its model)")
    parser.add_argument("--host", default=cfg.mcp.host)
    parser.add_argument("--port", type=int, default=cfg.mcp.port)
    args = parser.parse_args()
    load()
    Thread(target=load_encoder, daemon=True).start()
    Thread(target=watch, daemon=True).start()
    if args.http:
        serve_http(args.host, args.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
