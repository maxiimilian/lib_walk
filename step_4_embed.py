"""Step 4: Embed each summary facet and reduce it with UMAP for clustering and plotting.

Three spaces to cluster in, chosen in the UI: UMAP 15-D (one seed), a consensus tree over several
UMAP seeds (more stable, same character), and PCA 50-D (deterministic, but its clusters are less
stable: the raw embeddings form a near-continuum that ward splits arbitrarily).
"""

import json
from pathlib import Path
import re

from joblib import Parallel, delayed
import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from sentence_transformers import SentenceTransformer
from sklearn.decomposition import PCA
from umap import UMAP

from zotero_db import load_metadata

INPUT_DIR = Path("data/4_summaries")
DOCLING_DIR = Path("data/2_lib_json")
OUTPUT_DIR = Path("data/5_embeddings")
PAPERS_PATH = OUTPUT_DIR / "papers.json"

EMBED_MODEL = "BAAI/bge-m3"
# `datasets` is a list of names and empty when a paper names none; those papers are left out of it.
FACETS = ("goal", "method", "datasets", "data_and_regime", "findings")
# Zotero item types without research findings (textbooks, manuals, software); left out of `findings`.
NO_FINDINGS_TYPES = {"book", "computerProgram", "document", "standard", "webpage"}

# Summaries of front matter or an index say a field is missing ('No method is described in the
# provided text.'). Such placeholders all embed alike and would form one artificial cluster.
PLACEHOLDER_MAX_CHARS = 250
PLACEHOLDER_RE = re.compile(
    r"\bno\b[^.]{0,100}\b(is|are) (described|specified|reported|provided|given|stated|presented|mentioned)\b"
    r"|\b(does|do) not (describe|specify|provide|contain|report|present|include|mention|detail|state|characterize)\b"
    r"|\bcontains? no\b",
    re.I,
)

N_NEIGHBORS = 15      # Local neighborhood size; larger values favor global structure
CLUSTER_DIMS = 15     # UMAP target dimensions for clustering
CLUSTER_MIN_DIST = 0.0  # Packs neighbors tightly, which helps clustering
PLOT_MIN_DIST = 0.1     # Spreads points a little for a readable 2D plot
SEED = 42
PCA_DIMS = 50
CONSENSUS_SEEDS = 8                    # UMAP runs whose clusterings are combined
CONSENSUS_CUTS = (10, 15, 20, 30, 40)  # Cluster counts per run that vote on which papers belong together


def guess_title(doc_path: Path) -> str:
    """First section header on the opening pages that looks like a title.

    Headers with fewer than 4 words are usually journal names or 'Abstract'.
    """
    texts = json.loads(doc_path.read_text(encoding="utf-8"))["texts"]
    headers = [t["text"] for t in texts if t["label"] in ("title", "section_header")][:3]
    return next((h for h in headers if len(h.split()) >= 4), headers[0] if headers else doc_path.stem)


def facet_text(paper: dict, facet: str) -> str:
    value = paper.get(facet, "")
    return "; ".join(value) if isinstance(value, list) else value


def in_facet(paper: dict, facet: str) -> bool:
    if facet == "findings" and paper.get("item_type") in NO_FINDINGS_TYPES:
        return False
    text = facet_text(paper, facet)
    return bool(text) and not (len(text) < PLACEHOLDER_MAX_CHARS and PLACEHOLDER_RE.search(text))


def reduce(emb: np.ndarray, dims: int, min_dist: float, seed: int = SEED) -> np.ndarray:
    umap = UMAP(
        n_neighbors=min(N_NEIGHBORS, len(emb) - 1),
        n_components=dims,
        min_dist=min_dist,
        metric="cosine",
        random_state=seed,
    )
    return umap.fit_transform(emb).astype(np.float32)


def consensus_linkage(emb: np.ndarray) -> np.ndarray:
    """Average-linkage tree over how often two papers share a ward cluster across UMAP seeds.

    In tests this kept 80-84% of the clustering between two sets of seeds, against 71-76% for a
    single UMAP run.
    """
    spaces = Parallel(n_jobs=CONSENSUS_SEEDS)(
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


def extra_spaces(emb: np.ndarray) -> dict[str, np.ndarray]:
    return {
        "pca_space": PCA(PCA_DIMS, random_state=SEED).fit_transform(emb).astype(np.float32),
        "consensus_linkage": consensus_linkage(emb),
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    summary_paths = sorted(INPUT_DIR.glob("*.json"))
    if len(summary_paths) <= CLUSTER_DIMS + 1:
        print(f"Only {len(summary_paths)} summaries, too few for UMAP. Run step 3 first.")
        return

    metadata = load_metadata()
    papers = {}
    for p in summary_paths:
        meta = metadata.get(p.stem, {"zotero_key": p.stem})
        papers[p.stem] = {
            **meta,
            "title": meta.get("title") or guess_title(DOCLING_DIR / p.name),
            **json.loads(p.read_text(encoding="utf-8")),
        }
    PAPERS_PATH.write_text(json.dumps(papers, indent=2), encoding="utf-8")

    encoder = SentenceTransformer(EMBED_MODEL)
    for facet in FACETS:
        ids = [i for i in papers if in_facet(papers[i], facet)]
        if len(ids) <= CLUSTER_DIMS + 1:
            print(f"Skipping {facet}: only {len(ids)} papers have it")
            (OUTPUT_DIR / f"{facet}.npz").unlink(missing_ok=True)
            continue
        print(f"Embedding and reducing {facet} ({len(ids)} papers) ...")
        emb = encoder.encode(
            [facet_text(papers[i], facet) for i in ids], normalize_embeddings=True, batch_size=32,
            show_progress_bar=True,
        )
        np.savez(
            OUTPUT_DIR / f"{facet}.npz",
            ids=np.array(ids),
            embedding=emb,
            cluster_space=reduce(emb, CLUSTER_DIMS, CLUSTER_MIN_DIST),
            plot_space=reduce(emb, 2, PLOT_MIN_DIST),
            **extra_spaces(emb),
        )
    print(f"Saved embeddings of {len(papers)} papers to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
