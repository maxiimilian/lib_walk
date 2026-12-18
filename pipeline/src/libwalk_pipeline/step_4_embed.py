"""Step 4: Embed each summary facet and reduce it with UMAP for clustering and plotting.

Papers are clustered by a consensus tree over several UMAP 15-D runs with different seeds, which
is more stable than any single run. PCA 50-D was tried and dropped: its clusters were far less
stable, as ward splits the near-continuum of the raw embeddings arbitrarily.
"""

import hashlib
import json
import os

# config first: it picks the GPUs before torch is imported
from libwalk_core.config import (CONTRIBUTION_DIR, CONTRIBUTION_EMBED_PATH, EMBED_CACHE_PATH, EMBED_DIR as OUTPUT_DIR,
                                 METHOD_DIR, PAPERS_PATH, SUMMARY_DIR as INPUT_DIR, TEXT_DIR, TOPIC_DIR, cfg)
from joblib import Parallel, delayed
import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from umap import UMAP

from libwalk_core.library import FACETS, contribution_text, current_topics, facet_text, in_facet, read_labels
from libwalk_core.methods import current_methods
from .ignored import papers_in
from .paper_text import guess_title
from libwalk_core.topic_tree import load_tree
from .zotero_db import load_metadata, uses_api_copy

# Step 3b asks for 'case' (findings about one site or event) separately, which keeps evaluation
# papers out of 'understanding', but in hand checks the two were not told apart, so they are merged.
KNOWLEDGE_ALIASES = {"case": "understanding"}

N_NEIGHBORS = 15      # Local neighborhood size; larger values favor global structure
CLUSTER_DIMS = 15     # UMAP target dimensions for clustering
CLUSTER_MIN_DIST = 0.0  # Packs neighbors tightly, which helps clustering
PLOT_MIN_DIST = 0.1     # Spreads points a little for a readable 2D plot
SEED = 42
CONSENSUS_SEEDS = 8                    # UMAP runs whose clusterings are combined
CONSENSUS_CUTS = (10, 15, 20, 30, 40)  # Cluster counts per run that vote on which papers belong together


def load_contribution(paper_id: str) -> dict | None:
    path = CONTRIBUTION_DIR / f"{paper_id}.json"
    if not path.exists():
        return None
    c = json.loads(path.read_text(encoding="utf-8"))
    c["knowledge"] = KNOWLEDGE_ALIASES.get(c["knowledge"], c["knowledge"])
    return c


def reduce(emb: np.ndarray, dims: int, min_dist: float, seed: int = SEED) -> np.ndarray:
    umap = UMAP(
        n_neighbors=min(N_NEIGHBORS, len(emb) - 1),
        n_components=dims,
        min_dist=min_dist,
        metric="cosine",
        random_state=seed,
        # Both are what UMAP does anyway, set to silence its warnings: a seed needs one thread (the seeds run in
        # parallel), and the 0.5 layout keeps the map; False (0.6's new default later) would move every paper.
        n_jobs=1,
        compatibility_layout=True,
    )
    return umap.fit_transform(emb).astype(np.float32)


def consensus_linkage(emb: np.ndarray) -> np.ndarray:
    """Average-linkage tree over how often two papers share a ward cluster across UMAP seeds.

    In tests this kept 80-84% of the clustering between two sets of seeds, against 71-76% for a
    single UMAP run.
    """
    jobs = cfg.embed.umap_jobs
    jobs = (os.cpu_count() or 1) if jobs == "auto" else int(jobs)
    spaces = Parallel(n_jobs=min(CONSENSUS_SEEDS, jobs))(
        delayed(reduce)(emb, CLUSTER_DIMS, CLUSTER_MIN_DIST, seed) for seed in range(CONSENSUS_SEEDS)
    )
    together = np.zeros((len(emb), len(emb)), dtype=np.float32)
    for X in spaces:
        Z = linkage(X, "ward")
        for k in CONSENSUS_CUTS:
            labels = fcluster(Z, k, "maxclust")
            together += labels[:, None] == labels[None, :]
    dist = 1 - together / (CONSENSUS_SEEDS * len(CONSENSUS_CUTS))
    np.fill_diagonal(dist, 0)
    return linkage(squareform(dist, checks=False), "average")



def embed(texts: list[str]) -> np.ndarray:
    """bge-m3 embeddings (normalized), from the cache where the same text was embedded before.

    The cache is keyed by model and text, so a run with a few new papers embeds only theirs: on a 2-core
    server embedding the library takes ~30 min, the UMAP runs ~6.
    """
    keys = [hashlib.sha1(f"{cfg.embed.model}\n{t}".encode()).hexdigest() for t in texts]
    cached: dict[str, np.ndarray] = {}
    if EMBED_CACHE_PATH.exists():
        npz = np.load(EMBED_CACHE_PATH)
        cached = dict(zip(npz["keys"].tolist(), npz["vectors"]))
    todo = sorted({k: t for k, t in zip(keys, texts) if k not in cached}.items())
    if todo:
        from sentence_transformers import SentenceTransformer  # slow to import; only when something is new
        encoder = SentenceTransformer(cfg.embed.model, device=None if cfg.embed.device == "auto" else cfg.embed.device)
        vectors = encoder.encode([t for _, t in todo], normalize_embeddings=True, batch_size=cfg.embed.batch_size,
                                 show_progress_bar=len(todo) > 50)
        cached.update(zip((k for k, _ in todo), vectors))
        EMBED_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        np.savez(EMBED_CACHE_PATH, keys=np.array(list(cached)), vectors=np.stack(list(cached.values())))
    return np.stack([cached[k] for k in keys]).astype(np.float32)


def inputs_hash(ids: list[str], emb: np.ndarray) -> str:
    """What a facet's layout and tree depend on; unchanged, the facet is not recomputed."""
    settings = (N_NEIGHBORS, CLUSTER_DIMS, CLUSTER_MIN_DIST, PLOT_MIN_DIST, SEED, CONSENSUS_SEEDS, CONSENSUS_CUTS)
    return hashlib.sha1(json.dumps([ids, repr(settings)]).encode() + emb.tobytes()).hexdigest()


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    summary_paths = papers_in(INPUT_DIR)
    if len(summary_paths) <= CLUSTER_DIMS + 1:
        print(f"Only {len(summary_paths)} summaries, too few for UMAP. Run step 3 first.")
        return

    metadata = load_metadata()
    if uses_api_copy():  # the copy of the live library: a paper missing from it was deleted or trashed in Zotero
        gone = [p.stem for p in summary_paths if p.stem not in metadata]
        summary_paths = [p for p in summary_paths if p.stem in metadata]
        if gone:
            print(f"Leaving out {len(gone)} papers no longer in the Zotero library: {gone[:8]}")
    tree = load_tree()
    topics = current_topics(read_labels(TOPIC_DIR)) if tree else {}  # step 3c's, for the current tree (as the app reads)
    papers = {}
    for p in summary_paths:
        meta = metadata.get(p.stem, {"zotero_key": p.stem})
        papers[p.stem] = {
            **meta,
            "title": meta.get("title") or guess_title(TEXT_DIR / p.name),
            **json.loads(p.read_text(encoding="utf-8")),
            "contribution": load_contribution(p.stem),
            "topic": topics.get(p.stem),
        }
    PAPERS_PATH.write_text(json.dumps(papers, indent=2), encoding="utf-8")
    if tree:
        n = sum(p["topic"] is not None for p in papers.values())
        print(f"{n} of {len(papers)} papers are assigned to the current topic tree" + ("" if n == len(papers) else "; run step 3c"))

    for facet in FACETS:
        path = OUTPUT_DIR / f"{facet}.npz"
        ids = [i for i in papers if in_facet(papers[i], facet)]
        if len(ids) <= CLUSTER_DIMS + 1:
            print(f"Skipping {facet}: only {len(ids)} papers have it")
            path.unlink(missing_ok=True)
            continue
        emb = embed([facet_text(papers[i], facet) for i in ids])
        key = inputs_hash(ids, emb)
        if path.exists() and str(np.load(path).get("inputs", "")) == key:
            print(f"{facet}: unchanged")
            continue
        print(f"Reducing {facet} ({len(ids)} papers) ...")
        np.savez(path, ids=np.array(ids), embedding=emb, plot_space=reduce(emb, 2, PLOT_MIN_DIST),
                 consensus_linkage=consensus_linkage(emb), inputs=np.array(key))
    embed_contributions(papers)
    print(f"Saved embeddings of {len(papers)} papers to {OUTPUT_DIR}")


def embed_contributions(papers: dict[str, dict]) -> None:
    """The contribution index: an embedding of what each paper contributes (library.contribution_text), searched in
    the app and by the MCP server; no layout or clusters."""
    methods = current_methods(read_labels(METHOD_DIR))  # step 3e's names, as the app aligns them
    papers = {i: {**p, "methods": methods.get(i)} for i, p in papers.items()}
    ids = [i for i in papers if contribution_text(papers[i])]
    np.savez(CONTRIBUTION_EMBED_PATH, ids=np.array(ids), embedding=embed([contribution_text(papers[i]) for i in ids]))
    print(f"contribution: {len(ids)} papers")


if __name__ == "__main__":
    main()
