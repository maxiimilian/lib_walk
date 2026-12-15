"""The app's server: the interactive clustering UI. Pick a facet, explore and tune the clustering, and save the clusters.

Papers are clustered by step 4's consensus tree (over 8 UMAP 15-D runs) and drawn on its 2-D UMAP.
This server is the API: it sends the cluster trees and paper data once (/api/data), and the browser app
in web/ (React, built with `npm run build`) cuts them, draws and zooms, so every control updates
instantly. Two modes: a flat cut of the tree at one distance, or drill-down, which splits the papers
level by level (by topic and contribution labels, another facet's clusters, then this facet's own tree).
It reads the bundle the pipeline published and the hand-kept lists in data/curated/ (the topic tree is edited by hand
there); a new bundle or an edit is picked up within seconds (mcp_server.watch), and the next page load shows it.
Run it (`uv run libwalk-server` in app/), then open http://localhost:8050 (host and port: [server] in the config; from
another machine ssh -L 8050:localhost:8050 <host>, or a profile with the Tailscale address).

Semantic search compares a query's bge-m3 embedding with each paper's embedding of the facet
on screen. It runs on CPU (~0.1 s per query), so the UI needs no GPU. Acronyms in the query can be
written out the way the summaries write them ('LES' -> 'large-eddy simulation (LES)').

The app's assistant (chat.py, /api/chat) talks to the LLMs of the config (the local server, OpenRouter) from here and
runs the MCP server's tools (mcp_server.py) in this process, so API keys stay on the server and the MCP server need
not be reachable from the browser.
"""

import base64
import gzip
import hmac
import json
import os
from pathlib import Path
import re
from threading import Lock, Thread
import time

# config first: it picks the GPUs before torch is imported
from libwalk_core.config import STATE_DIR as OUTPUT_DIR, cfg, secret
from flask import Flask, Response, abort, request, send_from_directory
import numpy as np

from libwalk_core import bundle, llm
from libwalk_core.components import load_components
from libwalk_core.library import FACET_NAMES, FACETS, byline, facet_terms, facet_text
from libwalk_core.topic_tree import load_tree

from . import chat, cluster_labels, inbox, mcp_server
from . import status as library_status
from .acronyms import expand

# The UI, built with `npm run build` in app/web/ (LIBWALK_WEB: elsewhere)
WEB_DIST = Path(os.environ.get("LIBWALK_WEB") or Path(__file__).resolve().parents[2] / "web" / "dist")
# What makes the UI installable (app/web/public/), next to index.html
PUBLIC_FILES = {"manifest.webmanifest": "application/manifest+json", "sw.js": "text/javascript", "icon.svg": "image/svg+xml",
                **{f"icon-{n}.png": "image/png" for n in ("180", "192", "512", "maskable-512")}}
BRIDGE_NEIGHBORS = 10  # Unexpected neighbours: candidate pairs per paper, its nearest in the facet on screen
BRIDGE_PAIRS = 100


def build_payload() -> dict:
    papers, at = library, bundle.root()
    facets = {}
    for facet in FACETS:
        path = bundle.embedding_path(facet, at)
        if not path.exists():  # step 4 skips facets that too few papers have
            continue
        npz = np.load(path)
        ids = npz["ids"].tolist()
        facets[facet] = {
            "ids": ids,
            "xy": np.round(npz["plot_space"].astype(float), 4).tolist(),
            # Rows [cluster a, cluster b, distance, size] in scipy's format; the browser cuts them.
            "linkage": np.round(npz["consensus_linkage"], 6).tolist(),
            "terms": [sorted(set(facet_terms(papers[i], facet))) for i in ids],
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
                "topic": p["topic"],                    # step 3c, under the current tree's names
                "component": p["component"],            # step 3d: {main (None: no component), secondary, about}
                "datasets": p.get("datasets") or [],
            }
            for i, p in papers.items()
        },
        # for the keyword search: other names of the papers' vocabulary terms, and acronyms' long forms
        "aliases": term_aliases(papers),
        "acronyms": mcp_server.acronyms,
    }


def term_aliases(papers: dict[str, dict]) -> dict[str, list[str]]:
    """Each vocabulary term the papers use -> its aliases (step 2), so a keyword finds a paper by any of its names."""
    used = {t for p in papers.values() for vf in ("goals", "methods", "data_regimes") for t in p["terms"][vf]}
    out: dict[str, set[str]] = {}
    for e in mcp_server.vocabulary:
        if e["canonical"] in used and e["aliases"]:
            out.setdefault(e["canonical"], set()).update(e["aliases"])
    return {t: sorted(a) for t, a in out.items()}


app = Flask(__name__)
# Taken over from mcp_server whenever it (re)loads the library (sync())
payload_gz = b""
embeddings: dict[str, np.ndarray] = {}    # facet -> normalized bge-m3 embeddings, rows in payload order
row_of: dict[str, dict[str, int]] = {}    # facet -> paper id -> row
acronyms: dict[str, str] = {}               # short form -> long form, from the summaries and vocabulary
paper_parent: dict[str, str] = {}           # paper id -> Zotero item key (chapters share their book's)
library: dict[str, dict] = {}               # library.load_library(), shared with the assistant's tools
synced = None                               # mcp_server.version of the above
_sync_lock = Lock()
encoder = None                              # SentenceTransformer, loaded in the background at startup


def load_encoder() -> None:
    global encoder
    from sentence_transformers import SentenceTransformer  # slow to import; the page is served meanwhile
    encoder = SentenceTransformer(cfg.embed.model, device=cfg.embed.search_device)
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
    if route in PUBLIC_FILES:  # no-cache with an ETag, so a browser sees a new sw.js at once
        return send_from_directory(WEB_DIST, route, mimetype=PUBLIC_FILES[route])
    return page()


@app.get("/assets/<path:name>")
def assets(name: str):
    return send_from_directory(WEB_DIST / "assets", name, max_age=31536000)  # file names carry a content hash


@app.get("/api/data")
def data():
    return Response(payload_gz, mimetype="application/json", headers={"Content-Encoding": "gzip"})


@app.get("/api/search")
def search():
    """How close each paper is to a text query (q) or, within a facet, to one paper (paper).

    `facet` is a facet, "contribution" (what papers contribute) or "all" (each paper by its best one; mcp_server's
    target_scores). Replies with the papers' ids, the scores to rank by, their cosine and, for "all", the target each
    matched. With expand=1, acronyms in q are written out first; the reply's `query` is what was searched.
    """
    target = request.args.get("facet")
    if target not in mcp_server.emb and target != "all":
        abort(400)
    if paper := request.args.get("paper"):
        if target not in embeddings or paper not in row_of[target]:
            abort(404)
        query, reply = embeddings[target][row_of[target][paper]], {}
    else:
        q = request.args.get("q", "").strip()
        if not q:
            abort(400)
        if encoder is None:
            abort(503)  # still loading
        if request.args.get("expand") == "1":
            q = expand(q, acronyms)
        query, reply = encoder.encode(q, normalize_embeddings=True), {"query": q}
    ids, rank, cos, best = mcp_server.target_scores(target, query)
    return {**reply, "ids": ids, "scores": np.round(rank.astype(float), 4).tolist(),
            "cosine": np.round(cos.astype(float), 4).tolist(), **({"matched": best} if best else {})}


@app.post("/api/cluster-labels")
def cluster_labels_names():
    """Names for groups of papers, {facet, clusters: [[paper id, ...], ...], cached_only, backend, model} -> {labels: [name
    or null]}. cached_only answers from the cache alone; otherwise the LLM `backend` (the assistant's choice: a name under
    llms in the config, with `model` for an OpenRouter one) names the rest."""
    body = request.get_json(silent=True) or {}
    facet, clusters = body.get("facet"), body.get("clusters")
    if facet not in embeddings or not isinstance(clusters, list) or len(clusters) > 200:
        abort(400)
    clusters = [[i for i in c if i in library] for c in clusters]
    if body.get("cached_only"):
        return {"labels": cluster_labels.cached_names(facet, clusters)}
    backend = body.get("backend") or cfg.llm.chat
    if backend not in llm.names() or not llm.available(backend):
        abort(503)
    texts = {i: facet_text(library[i], facet) for c in clusters for i in c}
    terms = {i: facet_terms(library[i], facet) for i in row_of[facet]}
    model = str(body.get("model") or "") if llm.backend(backend).provider == "openrouter" else ""
    return {"labels": cluster_labels.name_clusters(facet, FACET_NAMES[facet], clusters, texts, embeddings[facet],
                                                   row_of[facet], terms, backend, model)}


@app.delete("/api/cluster-labels")
def cluster_labels_clear():
    """Forget every cached group name ("Redo all")."""
    return {"cleared": cluster_labels.clear()}


# ---------- paper projects: collections under zotero.projects_root, live through the Zotero web API ----------
_collections = {"at": 0.0, "list": []}
_collections_lock = Lock()


def zotero_collections() -> list[dict]:
    """Every collection of the Zotero library."""
    from libwalk_core import zotero_api
    with _collections_lock:  # the page asks for the projects and the inbox at once
        if time.time() - _collections["at"] > 60:  # a minute is fresh enough; new projects show up after it
            _collections.update(list=zotero_api.collections(), at=time.time())
        return _collections["list"]


def project_tree() -> tuple[dict | None, list[dict], dict[str, list[str]]]:
    """The root collection, its child collections (the projects) and each project's descendants (itself included)."""
    from libwalk_core import zotero_api
    colls = zotero_collections()
    root = zotero_api.find_collection(colls, cfg.zotero.projects_root)
    if not root:
        return None, [], {}
    kids = {}
    for c in colls:
        kids.setdefault(c["data"]["parentCollection"] or "", []).append(c)
    projects, below = sorted(kids.get(root["key"], []), key=lambda c: c["data"]["name"].casefold()), {}
    for p in projects:
        todo, below[p["key"]] = [p["key"]], []
        while todo:
            k = todo.pop()
            below[p["key"]].append(k)
            todo += [c["key"] for c in kids.get(k, [])]
    return root, projects, below


def projects_unavailable() -> str:
    from libwalk_core import zotero_api
    if not cfg.zotero.projects_root:
        return "No zotero.projects_root in the config."
    if not zotero_api.api_key():
        return f"The server has no Zotero API key ({cfg.zotero.api_key_env})."
    return ""


@app.get("/api/projects")
def projects():
    """The paper projects: the collections under zotero.projects_root."""
    if reason := projects_unavailable():
        return {"available": False, "reason": reason, "projects": []}
    try:
        root, ps, _ = project_tree()
    except Exception as e:
        return {"available": False, "reason": f"Zotero did not answer: {e}", "projects": []}
    if not root:
        return {"available": False, "reason": f"No collection '{cfg.zotero.projects_root}' in the library.", "projects": []}
    return {"available": True, "root": cfg.zotero.projects_root,
            "projects": [{"key": p["key"], "name": p["data"]["name"]} for p in ps]}


@app.get("/api/projects/<key>")
def project_items(key: str):
    """Zotero item keys of a project's papers, its subcollections included."""
    from libwalk_core import zotero_api
    if projects_unavailable():
        abort(503)
    _, ps, below = project_tree()
    if key not in below:
        abort(404)
    items = sorted({k for c in below[key] for k in zotero_api.collection_item_keys(c)})
    return {"key": key, "items": items}


@app.post("/api/projects/<key>/add")
def project_add(key: str):
    """Add a paper (its Zotero item) to a project's collection; its other collections stay."""
    from libwalk_core import zotero_api
    if projects_unavailable():
        abort(503)
    paper = (request.get_json(silent=True) or {}).get("paper")
    _, ps, below = project_tree()
    if key not in below or paper not in library or not library[paper].get("item_type"):
        abort(400)
    name = next(p["data"]["name"] for p in ps if p["key"] == key)
    try:
        added = zotero_api.add_to_collection(key, library[paper]["zotero_key"])
    except Exception as e:
        return {"error": f"Zotero refused: {e}"}, 502
    return {"item": library[paper]["zotero_key"], "added": added,
            "message": f"Added to {name}." if added else f"Already in {name}."}


@app.get("/api/inbox")
def inbox_items():
    """Zotero item keys in zotero.inbox_collection now, whose papers the app marks as new."""
    name = cfg.zotero.inbox_collection
    try:
        return {"available": True, "name": name, "items": inbox.item_keys(zotero_collections)}
    except inbox.NoInbox as e:
        return {"available": False, "name": name, "reason": str(e), "items": []}
    except Exception as e:  # the app keeps the marks it has
        return {"error": f"Zotero did not answer: {type(e).__name__}"}, 502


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


@app.get("/api/status")
def status():
    """The status page: the pipeline's progress per Zotero PDF, items without a PDF, orphan files, likely duplicates."""
    return library_status.status(library, embeddings.get("goal"), row_of.get("goal", {}),
                                 fresh=request.args.get("fresh") == "1")


@app.post("/api/status/not-duplicates")
def not_duplicates():
    """Keep a group of papers off the duplicates list (data/curated/not_duplicates.yaml), {ids: [paper id, ...]}."""
    ids = [i for i in (request.get_json(silent=True) or {}).get("ids") or [] if i in library]
    if len(ids) < 2:
        abort(400)
    library_status.mark_not_duplicates(ids, [library[i]["title"] for i in ids])
    return library_status.status(library, embeddings.get("goal"), row_of.get("goal", {}), fresh=True)


@app.get("/api/chat")
def chat_options():
    """The LLMs the assistant may use: {backends: [{id, name, model, available}], default}."""
    return chat.options()


@app.get("/api/chat/models")
def chat_models():
    """OpenRouter's models with tool calling, for the assistant's model menu."""
    try:
        return {"models": chat.openrouter_models()}
    except Exception as e:
        return {"models": [], "error": str(e)}


@app.post("/api/chat")
def chat_send():
    """One exchange with the assistant, {messages, text, view, context, backend, model, effort}, answered with
    newline-delimited JSON events as they happen (see chat.run)."""
    body = request.get_json(silent=True) or {}
    history, text = body.get("messages") or [], str(body.get("text") or "").strip()
    backend = body.get("backend") or cfg.llm.chat
    if not text or not isinstance(history, list) or backend not in llm.names():
        abort(400)
    context = body.get("context") if isinstance(body.get("context"), dict) else {}
    args = (history, text, str(body.get("view") or ""), context, backend, str(body.get("model") or ""),
            str(body.get("effort") or ""))

    def events():
        try:
            for ev in chat.run(*args):
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        except GeneratorExit:  # the browser stopped reading (Stop, or the page closed)
            raise
        except BaseException as e:  # SystemExit: the LLM's settings are incomplete
            yield json.dumps({"type": "error", "text": chat_error(e)}) + "\n"

    return Response(events(), mimetype="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def chat_error(e: BaseException) -> str:
    status = getattr(e, "status_code", None)
    detail = getattr(e, "message", None) or str(e)
    if status == 401:
        return f"The LLM's API key was refused: {detail}"
    if status == 402 or status == 429:
        return f"Rate limited or out of credit: {detail}"
    if "tool choice requires" in detail:  # vLLM without its tool-call parser
        return ("The local LLM server was started without tool calls. Restart it with start_vllm_qwen.sh, which passes "
                "--enable-auto-tool-choice --tool-call-parser qwen3_coder.")
    if type(e).__name__ == "APIConnectionError":
        return f"The LLM does not answer ({detail}). Is the server running?"
    return f"Error: {detail}"


@app.post("/api/save")
def save():
    record = request.get_json(silent=True)
    if not isinstance(record, dict) or record.get("facet") not in FACETS or not isinstance(record.get("clusters"), dict):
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


@app.before_request
def sync() -> None:
    """Take over the library after mcp_server (re)loaded it: a new bundle, or an edited hand-kept list."""
    global payload_gz, library, synced
    if synced == mcp_server.version:
        return
    with _sync_lock:
        if synced == mcp_server.version:
            return
        version, library = mcp_server.version, mcp_server.papers
        payload_gz = gzip.compress(json.dumps(build_payload()).encode())
        paper_parent.clear()
        paper_parent.update({i: p.get("zotero_key", i) for i, p in library.items()})
        acronyms.clear()
        acronyms.update(mcp_server.acronyms)
        embeddings.clear()
        row_of.clear()
        for facet in FACETS:
            if facet in mcp_server.emb:
                embeddings[facet] = mcp_server.emb[facet]
                row_of[facet] = mcp_server.row[facet]
        synced = version


@app.before_request
def check_password():
    """HTTP basic auth when the variable server.password_env names is set (e.g. on a public server)."""
    password = secret(cfg.server.password_env)
    if not password:
        return None
    auth = request.headers.get("Authorization", "")
    try:
        user, _, given = base64.b64decode(auth.removeprefix("Basic ")).decode().partition(":")
    except ValueError:
        user, given = "", ""
    if auth.startswith("Basic ") and hmac.compare_digest(given, password) and hmac.compare_digest(user, cfg.server.user):
        return None
    return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="LibWalk"'})


def main() -> None:
    Thread(target=load_encoder, daemon=True).start()
    mcp_server.load()
    Thread(target=mcp_server.watch, daemon=True).start()
    sync()
    lock = " (password required)" if secret(cfg.server.password_env) else ""
    print(f"Serving {len(payload_gz) / 1e6:.1f} MB of clustering data on http://{cfg.server.host}:{cfg.server.port}{lock}")
    app.run(host=cfg.server.host, port=cfg.server.port, threaded=True)


if __name__ == "__main__":
    main()
