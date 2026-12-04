"""Step 5: Interactive clustering UI. Pick a facet, tune the clustering live, and save the clusters.

Papers are clustered hierarchically in step 4's 15-D UMAP space and drawn on its 2-D UMAP.
This server computes the cluster trees once; cluster_ui.html cuts them, draws and zooms in the
browser, so every slider updates instantly. Two modes: a flat cut of the tree at one distance, or
drill-down, which splits the tree into a few large clusters and opens each into its sub-clusters.
Run it, then open http://localhost:8050 (from another machine: ssh -L 8050:localhost:8050 <host>,
or set CLUSTER_UI_HOST to the Tailscale address).

Semantic search compares a query's bge-m3 embedding with each paper's embedding of the facet
on screen. It runs on CPU (~0.1 s per query), so the UI needs no GPU. Acronyms in the query can be
written out the way the summaries write them ('LES' -> 'large-eddy simulation (LES)').
"""

import gzip
import json
import os
import re
from pathlib import Path
from threading import Thread

from flask import Flask, Response, abort, request, send_file
import numpy as np
from scipy.cluster.hierarchy import linkage
from sentence_transformers import SentenceTransformer

from acronyms import build_acronyms, expand
from step_2_build_vocab import VOCAB_PATH
from step_4_embed import EMBED_MODEL, FACETS, OUTPUT_DIR as EMBED_DIR, PAPERS_PATH, facet_text

OUTPUT_DIR = Path("data/6_clusters")
PAGE = Path(__file__).with_name("cluster_ui.html")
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
LINKAGES = ("ward", "average", "complete", "single")


def byline(p: dict) -> str:
    """'Smith, Jones et al. (2021)' from the Zotero metadata."""
    authors = p.get("authors") or []
    names = ", ".join(authors[:2]) + (" et al." if len(authors) > 2 else "")
    year = f" ({p['year']})" if p.get("year") else ""
    return (names + year).strip()


def build_payload() -> dict:
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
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
            "linkages": {m: np.round(linkage(npz["cluster_space"], method=m), 6).tolist() for m in LINKAGES},
            "terms": [sorted({t for vf in FACET_TERMS[facet] for t in papers[i]["terms"][vf]}) for i in ids],
        }
    return {
        "facet_order": list(FACETS),
        "facet_names": FACET_NAMES,
        "linkages": list(LINKAGES),
        "facets": facets,
        "papers": {
            i: {
                "title": p["title"], "byline": byline(p), "authors": p.get("authors") or [],
                "venue": p.get("venue"), "item_type": p.get("item_type"),
                "zotero_key": p.get("zotero_key", i), "doi": p.get("doi"),
                "facets": {f: facet_text(p, f) for f in FACETS},
                "terms": [t for vf in ("goals", "methods", "data_regimes") for t in p["terms"][vf]],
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


def load_encoder() -> None:
    global encoder
    encoder = SentenceTransformer(EMBED_MODEL, device=SEARCH_DEVICE)


@app.get("/")
def page():
    return send_file(PAGE)


@app.get("/data")
def data():
    return Response(payload_gz, mimetype="application/json", headers={"Content-Encoding": "gzip"})


@app.get("/search")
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


@app.post("/save")
def save():
    record = request.get_json()
    if record.get("facet") not in FACETS:
        abort(400)
    name = record["facet"]
    if record.get("mode") == "drill":  # one file per opened cluster, e.g. method_drill_3.2.json
        parent = record.get("parent") or "all"
        if not re.fullmatch(r"all|\d+(\.\d+)*", parent):
            abort(400)
        name += f"_drill_{parent}"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{name}.json"
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    n = len(set(record["clusters"].values()) - {-1})
    return {"message": f"Saved {n} clusters to {path}"}


def main() -> None:
    global payload_gz
    Thread(target=load_encoder, daemon=True).start()
    payload_gz = gzip.compress(json.dumps(build_payload()).encode())
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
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
    print(f"Serving {len(payload_gz) / 1e6:.1f} MB of clustering data on http://{HOST}:{PORT}")
    app.run(host=HOST, port=PORT)


if __name__ == "__main__":
    main()
