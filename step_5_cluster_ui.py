"""Step 5: Interactive clustering UI. Pick a facet, explore and tune the clustering, and save the clusters.

Papers are clustered by step 4's consensus tree (over 8 UMAP 15-D runs) and drawn on its 2-D UMAP.
This server is the API: it sends the cluster trees and paper data once (/api/data), and the browser app
in web/ (React, built with `npm run build`) cuts them, draws and zooms, so every control updates
instantly. Two modes: a flat cut of the tree at one distance, or drill-down, which splits the papers
level by level (by topic and contribution labels, another facet's clusters, then this facet's own tree).
/tree edits the topic tree (topic_tree.md) and lists each subtopic's papers, so it can be fixed from a
phone; rerun step 3c afterwards. Run it, then open http://localhost:8050 (from another machine:
ssh -L 8050:localhost:8050 <host>, or set CLUSTER_UI_HOST to the Tailscale address).

Semantic search compares a query's bge-m3 embedding with each paper's embedding of the facet
on screen. It runs on CPU (~0.1 s per query), so the UI needs no GPU. Acronyms in the query can be
written out the way the summaries write them ('LES' -> 'large-eddy simulation (LES)').

The app's assistant panel uses the MCP server's tools (mcp_server.py), served here as /api/tools. The
browser calls the LLM provider itself with the user's API key, which never reaches this server.
"""

import asyncio
import gzip
import hashlib
import json
from collections import Counter
import os
import re
from pathlib import Path
from threading import Thread

from flask import Flask, Response, abort, request, send_file, send_from_directory
import numpy as np
from scipy.cluster.hierarchy import cophenet, linkage, to_tree
from scipy.spatial.distance import squareform
from sentence_transformers import SentenceTransformer

from acronyms import build_acronyms, expand
import cluster_labels
from components import current_components, load_components
import mcp_server
from step_2_build_vocab import VOCAB_PATH
from step_4_embed import EMBED_MODEL, FACETS, OUTPUT_DIR as EMBED_DIR, PAPERS_PATH, TOPIC_DIR, facet_text
from topic_tree import SEP, TREE_HEADER, TREE_PATH, format_tree, labels, load_tree, tree_hash, tree_problems

OUTPUT_DIR = Path("data/6_clusters")
WEB_DIST = Path(__file__).with_name("web") / "dist"  # the UI, built with `npm run build` in web/
TREE_PAGE = Path(__file__).with_name("tree_editor.html")
# Subtopic renames made on /tree since step 3c ran: {assignment tree version: {label then: label now}}
RENAMES_PATH = TOPIC_DIR / "renames.json"
# e.g. CLUSTER_UI_HOST=$(tailscale ip -4) to reach the UI over Tailscale
HOST = os.environ.get("CLUSTER_UI_HOST", "127.0.0.1")
PORT = int(os.environ.get("CLUSTER_UI_PORT", "8050"))
SEARCH_DEVICE = "cpu"  # One short query at a time is fast enough on CPU and keeps the GPUs free

FACET_NAMES = {
    "goal": "Goal", "method": "Method", "datasets": "Datasets", "data_and_regime": "Data & regime",
    "findings": "Findings",
}
# Vocabulary facets from step 2 that label the clusters of each summary facet.
FACET_TERMS = {
    "goal": ("goals",),
    "method": ("methods",),
    "datasets": ("data_regimes",),
    "data_and_regime": ("data_regimes",),
    "findings": ("goals", "methods", "data_regimes"),
}
BRIDGE_NEIGHBORS = 10  # Unexpected neighbours: candidate pairs per paper, its nearest in the facet on screen
BRIDGE_PAIRS = 100
TREE_GROUP_MIN = 25      # The tree editor groups a subtopic's papers by goal cluster from this many papers
TREE_GROUP_MAX = 18      # Largest goal group
TREE_GROUP_MIN_SIZE = 3  # Smaller goal groups are pooled
TREE_GROUP_TERMS = 6


def byline(p: dict) -> str:
    """'Smith, Jones et al. (2021)' from the Zotero metadata."""
    authors = p.get("authors") or []
    names = ", ".join(authors[:2]) + (" et al." if len(authors) > 2 else "")
    year = f" ({p['year']})" if p.get("year") else ""
    return (names + year).strip()


def build_payload() -> dict:
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    topics, components = current_topics(), current_components()
    facets = {}
    for facet in FACETS:
        path = EMBED_DIR / f"{facet}.npz"
        if not path.exists():  # step 4 skips facets that too few papers have
            continue
        npz = np.load(path)
        ids = npz["ids"].tolist()
        facets[facet] = {
            "ids": ids,
            "xy": np.round(npz["plot_space"].astype(float), 4).tolist(),
            # Rows [cluster a, cluster b, distance, size] in scipy's format; the browser cuts them.
            "linkage": np.round(npz["consensus_linkage"], 6).tolist(),
            "terms": [sorted({t for vf in FACET_TERMS[facet] for t in papers[i]["terms"][vf]}) for i in ids],
        }
    return {
        "facet_order": list(FACETS),
        "facet_names": FACET_NAMES,
        "facets": facets,
        "topic_tree": load_tree(),
        "components": load_components(),
        "papers": {
            i: {
                "title": p["title"], "byline": byline(p), "authors": p.get("authors") or [],
                "year": p.get("year"), "venue": p.get("venue"), "item_type": p.get("item_type"),
                "zotero_key": p.get("zotero_key", i), "doi": p.get("doi"),
                "facets": {f: facet_text(p, f) for f in FACETS},
                "terms": [t for vf in ("goals", "methods", "data_regimes") for t in p["terms"][vf]],
                "contribution": p.get("contribution"),  # step 3b, None until it has run
                "topic": topics.get(i),                 # step 3c, under the current tree's names
                "component": components.get(i),         # step 3d: {main (None: no component), secondary, about}
                "datasets": p.get("datasets") or [],
            }
            for i, p in papers.items()
        },
    }


app = Flask(__name__)
payload_gz = b""
embeddings: dict[str, np.ndarray] = {}    # facet -> normalized bge-m3 embeddings, rows in payload order
row_of: dict[str, dict[str, int]] = {}    # facet -> paper id -> row
encoder: SentenceTransformer | None = None  # loaded in the background at startup
acronyms: dict[str, str] = {}               # short form -> long form, from the summaries and vocabulary
paper_parent: dict[str, str] = {}           # paper id -> Zotero item key (chapters share their book's)
library: dict[str, dict] = {}               # papers.json
goal_distance: np.ndarray = np.empty(0)     # cophenetic distances of the goal consensus tree


def load_encoder() -> None:
    global encoder
    encoder = SentenceTransformer(EMBED_MODEL, device=SEARCH_DEVICE)
    mcp_server.encoder = encoder  # the assistant's tools search with the same model
    mcp_server.encoder_ready.set()


@app.get("/")
def page():
    if not (WEB_DIST / "index.html").exists():
        return "The UI is not built yet: cd web && npm install && npm run build", 503
    return send_from_directory(WEB_DIST, "index.html")


@app.get("/<path:route>")
def app_route(route: str):
    """Every other address is a view of the app (/goal/drill/..., /paper/<key>), which reads it itself."""
    if route.startswith(("api/", "assets/")):
        abort(404)
    return page()


@app.get("/assets/<path:name>")
def assets(name: str):
    return send_from_directory(WEB_DIST / "assets", name, max_age=31536000)  # file names carry a content hash


@app.get("/api/data")
def data():
    return Response(payload_gz, mimetype="application/json", headers={"Content-Encoding": "gzip"})


@app.get("/api/search")
def search():
    """Cosine similarity of every paper in the facet to a text query (q) or to one paper (paper).

    With expand=1, acronyms in q are written out first; the reply's `query` is what was searched.
    """
    facet = request.args.get("facet")
    if facet not in embeddings:
        abort(400)
    emb = embeddings[facet]
    if paper := request.args.get("paper"):
        if paper not in row_of[facet]:
            abort(404)
        query = emb[row_of[facet][paper]]
    else:
        q = request.args.get("q", "").strip()
        if not q:
            abort(400)
        if encoder is None:
            abort(503)  # still loading
        if request.args.get("expand") == "1":
            q = expand(q, acronyms)
        query = encoder.encode(q, normalize_embeddings=True)
        return {"scores": np.round((emb @ query).astype(float), 4).tolist(), "query": q}
    return {"scores": np.round((emb @ query).astype(float), 4).tolist()}


@app.get("/api/cluster-labels")
def cluster_labels_status():
    """Whether cluster names can be asked for: the LLM of llm.py (the local Qwen) answers."""
    return cluster_labels.status()


@app.post("/api/cluster-labels")
def cluster_labels_names():
    """Names for the clusters of a flat cut, {facet, clusters: [[paper id, ...], ...], cached_only} -> {labels: [name or null]}.

    cached_only answers from the cache alone (also while the LLM is down); otherwise the LLM names the rest.
    """
    body = request.get_json(silent=True) or {}
    facet, clusters = body.get("facet"), body.get("clusters")
    if facet not in embeddings or not isinstance(clusters, list) or len(clusters) > 200:
        abort(400)
    clusters = [[i for i in c if i in library] for c in clusters]
    if body.get("cached_only"):
        return {"labels": cluster_labels.cached_names(facet, clusters)}
    if not cluster_labels.status()["available"]:
        abort(503)
    texts = {i: facet_text(library[i], facet) for c in clusters for i in c}
    terms = {i: [t for vf in FACET_TERMS[facet] for t in library[i]["terms"][vf]] for i in row_of[facet]}
    return {"labels": cluster_labels.name_clusters(facet, FACET_NAMES[facet], clusters, texts, embeddings[facet],
                                                   row_of[facet], terms)}


@app.get("/api/bridges")
def bridges():
    """Unexpected neighbours: pairs close in `facet` but far apart in `other`.

    Candidates are each paper's nearest neighbours in `facet`; they are ranked by how much more
    similar they are there than in `other`, both as z-scores over all pairs. Chapters of the same
    Zotero item are skipped.
    """
    facet, other = request.args.get("facet"), request.args.get("other")
    if facet not in embeddings or other not in embeddings or facet == other:
        abort(400)
    ids = [i for i in row_of[facet] if i in row_of[other]]
    a = embeddings[facet][[row_of[facet][i] for i in ids]]
    b = embeddings[other][[row_of[other][i] for i in ids]]
    sim_a, sim_b = a @ a.T, b @ b.T
    off = ~np.eye(len(ids), dtype=bool)
    z = (sim_a - sim_a[off].mean()) / sim_a[off].std() - (sim_b - sim_b[off].mean()) / sim_b[off].std()
    np.fill_diagonal(sim_a, -np.inf)
    parent = [paper_parent[i] for i in ids]
    pairs = {}
    for x, row in enumerate(sim_a):
        for y in np.argpartition(-row, BRIDGE_NEIGHBORS)[:BRIDGE_NEIGHBORS]:
            if parent[x] != parent[y]:
                pairs[(min(x, y), max(x, y))] = z[x, y]
    top = sorted(pairs, key=pairs.get, reverse=True)[:BRIDGE_PAIRS]
    return {"pairs": [
        {"a": ids[x], "b": ids[y], "sim": round(float(sim_a[x, y]), 3), "sim_other": round(float(sim_b[x, y]), 3)}
        for x, y in top
    ]}


def tree_file_version() -> str:
    return hashlib.sha256(TREE_PATH.read_bytes()).hexdigest()[:12] if TREE_PATH.exists() else ""


def goal_groups(members: list[str]) -> list[dict]:
    """A subtopic's papers split by the library-wide goal tree, with each group's distinctive goal terms.

    The largest group splits until none has more than TREE_GROUP_MAX papers; groups of fewer than
    TREE_GROUP_MIN_SIZE (outliers split off on the way) are pooled into a last, unnamed group, together
    with papers that have no goal summary.
    """
    rows = row_of["goal"]
    inside = [i for i in members if i in rows]
    r = [rows[i] for i in inside]
    # The goal tree's distances are ultrametric, so average linkage on them restores its subtree.
    nodes = [to_tree(linkage(squareform(goal_distance[np.ix_(r, r)], checks=False), "average"))]
    while (big := max(nodes, key=lambda n: n.count)).count > TREE_GROUP_MAX:
        nodes = [n for n in nodes if n is not big] + [big.left, big.right]  # nodes compare equal by height
    df = Counter(t for p in library.values() for t in set(p["terms"]["goals"]))
    groups, rest = [], [i for i in members if i not in rows]
    for n in sorted(nodes, key=lambda n: -n.count):
        ids = [inside[x] for x in n.pre_order()]
        if len(ids) < TREE_GROUP_MIN_SIZE:
            rest += ids
            continue
        tf = Counter(t for i in ids for t in set(library[i]["terms"]["goals"]))
        terms = sorted(tf, key=lambda t: tf[t] * np.log(len(library) / df[t]), reverse=True)[:TREE_GROUP_TERMS]
        groups.append({"terms": terms, "members": ids})
    return groups + ([{"terms": [], "members": rest}] if rest else [])


def read_assignments() -> dict[str, dict]:
    """Step 3c's assignments as stored, with the labels of the tree each was made with."""
    return {path.stem: json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(TOPIC_DIR.glob("*.json")) if path.stem in library}


def load_renames() -> dict[str, dict[str, str]]:
    return json.loads(RENAMES_PATH.read_text(encoding="utf-8")) if RENAMES_PATH.exists() else {}


def current_topics() -> dict[str, dict]:
    """Each paper's step 3c assignment under the names of the current tree: renames made on /tree since
    step 3c ran are applied, and subtopics the tree no longer has are dropped."""
    valid, renames, out = set(labels(load_tree() or [])), load_renames(), {}
    for i, a in read_assignments().items():
        now = renames.get(a["tree"], {})
        sub = now.get(a["subtopic"], a["subtopic"])
        if sub in valid:
            out[i] = {"topic": sub.split(SEP)[0], "subject": a["subject"], "subtopic": sub, "fit": a["fit"],
                      "secondary": [x for x in (now.get(t, t) for t in a["secondary"]) if x in valid]}
    return out


def sync_tool_topics() -> None:
    """The assistant's tools list papers under the current tree's names, like the map."""
    topics = current_topics()
    for i, p in mcp_server.papers.items():
        p["topic"] = topics.get(i)


@app.get("/api/tools")
def tools():
    """The MCP server's tools and instructions, for the assistant in the app."""
    return {
        "instructions": mcp_server.INSTRUCTIONS,
        "tools": [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                  for t in asyncio.run(mcp_server.mcp.list_tools())],
    }


@app.post("/api/tools/<name>")
def call_tool(name: str):
    """Runs one tool; errors go back to the model as text, so it can correct its call."""
    try:
        r = asyncio.run(mcp_server.mcp.call_tool(name, request.get_json(silent=True) or {}))
    except Exception as e:
        return {"error": str(e)}
    text = "\n".join(c.text for c in r.content if c.type == "text")
    return {"error": text} if r.is_error else {"result": text}


@app.get("/tree")
def tree_page():
    return send_file(TREE_PAGE)


@app.get("/api/tree")
def tree_data():
    """The tree as topic_tree.md has it, and every paper's step 3c assignment, current or not."""
    topics = load_tree() or []
    version = tree_hash(topics) if topics else None
    renames = load_renames()
    papers, by_label = [], {}
    for i, a in read_assignments().items():
        now = renames.get(a["tree"], {})
        label, p = now.get(a["subtopic"], a["subtopic"]), library[i]
        papers.append({
            "id": i, "title": p["title"], "byline": byline(p), "subject": a["subject"], "label": label,
            "secondary": [now.get(s, s) for s in a["secondary"]], "fit": a["fit"], "current": a["tree"] == version,
        })
        by_label.setdefault(label, []).append(i)
    return {
        "tree": topics, "file": tree_file_version(), "sep": SEP, "papers": papers,
        "groups": {label: goal_groups(ids) for label, ids in by_label.items() if len(ids) >= TREE_GROUP_MIN},
    }


@app.post("/api/tree/save")
def tree_save():
    """Write the edited tree to topic_tree.md, unless the file changed since the editor loaded it.

    Each subtopic comes with the label its papers are listed under (`key`, none for a new one), so
    renamed and moved subtopics keep their papers until step 3c reassigns them.
    """
    global payload_gz
    body = request.get_json()
    if body.get("file") != tree_file_version():
        return {"error": f"{TREE_PATH.name} changed since this page loaded it. Reload, then redo the edits."}, 409
    clean = lambda s: " ".join(str(s or "").split())
    topics = [
        {"name": clean(t.get("name")), "definition": clean(t.get("definition")), "subtopics": [
            {"name": clean(s.get("name")), "definition": clean(s.get("definition"))} for s in t.get("subtopics", [])]}
        for t in body.get("tree", [])
    ]
    if not topics:
        return {"error": "The tree is empty."}, 400
    if problems := tree_problems(topics):
        return {"error": " ".join(problems)}, 400
    if topics == load_tree():
        return {"file": tree_file_version(), "changed": False, "message": "No changes to save."}
    TREE_PATH.write_text(format_tree(topics, TREE_HEADER), encoding="utf-8")
    moved = {s["key"]: t["name"] + SEP + c["name"]
             for t, raw in zip(topics, body["tree"]) for c, s in zip(t["subtopics"], raw["subtopics"]) if s.get("key")}
    renames, updated = load_renames(), {}
    for a in read_assignments().values():
        then, now = a["tree"], renames.get(a["tree"], {})
        for label in [a["subtopic"], *a["secondary"]]:
            shown = now.get(label, label)
            if moved.get(shown, shown) != label:
                updated.setdefault(then, {})[label] = moved.get(shown, shown)
    RENAMES_PATH.write_text(json.dumps(updated, indent=2, ensure_ascii=False), encoding="utf-8")
    payload_gz = gzip.compress(json.dumps(build_payload()).encode())  # the map's topic labels follow the new names
    sync_tool_topics()
    return {"file": tree_file_version(), "changed": True, "message": f"Saved {len(topics)} topics. Rerun step 3c to reassign the papers."}


@app.post("/api/save")
def save():
    record = request.get_json()
    if record.get("facet") not in FACETS:
        abort(400)
    # One file per open group, e.g. method_drill_main-goal-2-3.2.json; a flat cut of all papers is method.json.
    name = record["facet"]
    parent = re.sub(r"[^A-Za-z0-9.]+", "-", record.get("parent") or "all").strip("-").lower()[:120]
    if record.get("mode") == "drill":
        name += f"_drill_{parent}"
    elif parent != "all":
        name += f"_flat_{parent}"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{name}.json"
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    n = len(set(record["clusters"].values()) - {-1})
    return {"message": f"Saved {n} clusters to {path}"}


def main() -> None:
    global payload_gz, goal_distance
    Thread(target=load_encoder, daemon=True).start()
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    library.update(papers)
    payload_gz = gzip.compress(json.dumps(build_payload()).encode())
    paper_parent.update({i: p.get("zotero_key", i) for i, p in papers.items()})
    acronyms.update(build_acronyms(
        [facet_text(p, f) for p in papers.values() for f in FACETS],
        json.loads(VOCAB_PATH.read_text(encoding="utf-8"))["entries"] if VOCAB_PATH.exists() else [],
    ))
    for facet in FACETS:
        path = EMBED_DIR / f"{facet}.npz"
        if path.exists():
            npz = np.load(path)
            embeddings[facet] = npz["embedding"]
            row_of[facet] = {i: r for r, i in enumerate(npz["ids"].tolist())}
    mcp_server.load()
    sync_tool_topics()
    goal_distance = squareform(cophenet(np.load(EMBED_DIR / "goal.npz")["consensus_linkage"])).astype(np.float32)
    print(f"Serving {len(payload_gz) / 1e6:.1f} MB of clustering data on http://{HOST}:{PORT}")
    app.run(host=HOST, port=PORT)


if __name__ == "__main__":
    main()
