"""Short LLM names for the clusters of a flat cut: what a cluster's papers have in common in one facet.

Asked of the LLM the app's assistant has chosen (the local server or an OpenRouter model, sent with the request), only on
request ("Name N groups" below the app's cluster list; "Redo all" clears the cache first). Each cluster is named from the
facet summaries of papers spread over it and the terms more common in it than in the library. Names are cached on disk by facet and members; a cluster that differs from a named
one by a few papers (Jaccard >= REUSE_JACCARD) keeps that name, so moving the threshold renames only the clusters
that really changed.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import threading
from typing import Annotated

import numpy as np
from pydantic import BaseModel, Field, StringConstraints
from sklearn.cluster import KMeans

from libwalk_core.config import STATE_DIR
from libwalk_core import llm

CACHE_PATH = STATE_DIR / "llm_labels.json"
# Reading the prompts dominates (~0.8 s per cluster of 19 on one A6000 at these sizes); more summaries gave no better names.
SAMPLE = 10            # summaries shown per cluster, of papers spread over it (representatives)
MAX_CHARS = 350        # per summary
REUSE_JACCARD = 0.8    # a cached cluster this similar in members lends its name
MAX_TOKENS = 60
WORKERS = 32           # requests in flight (capped by the LLM's concurrency); vLLM batches them
TERMS = 10             # vocabulary terms shown per cluster, with how many of its papers use them
MIN_LIFT = 1.5         # a term must be this much more common in the cluster than in the facet, else it says nothing


# Only the label: a sentence on what the papers share first made the names no better and took 5 times as long
# (27 s instead of 5 s for 19 clusters on one A6000), since decoding dominates.
class ClusterName(BaseModel):
    label: Annotated[str, StringConstraints(max_length=60)] = Field(description=(
        "A label of 2 to 5 words for what most of the group shares, e.g. 'Deep learning weather forecasting', "
        "'Cn2 from mesoscale model output' or 'Errors of bulk flux formulas'. Not 'Optical turbulence' or "
        "'Turbulence research' (true of the whole library), and not one subgroup's speciality (true of a few). "
        "Leave out filler such as 'quantitative', 'performance', 'analysis', 'papers on' or 'studies of'."))


SYSTEM = (
    "You name a group of scientific papers that a clustering put together because their summaries of one aspect "
    "(the facet) are similar. The library is about atmospheric turbulence, boundary-layer meteorology, optical "
    "propagation and machine learning for weather and climate, so a name like 'atmospheric turbulence' says nothing. "
    "Name what the group shares in that facet only: for 'goal' what they study, for 'method' how, for 'findings' what "
    "they found, for 'datasets' which data, for 'data and regime' the kind of data and conditions. The input shows "
    "summaries of papers spread over the group, each with how many papers it stands for, and the vocabulary terms "
    "more common in the group than in the library with how many of its papers use them. The name must fit at least "
    "about half of the papers. A term or approach that fewer use (one model architecture among several, the largest "
    "of a few subgroups) is a subgroup, not the group: if no specific approach covers half, name the broader family "
    "that does, e.g. 'Machine learning for physical models' for a mix of diffusion models, neural PDE solvers and "
    "physics-informed networks. Within that, be as specific as the whole group allows.\n\n"
    + "\n\n".join(f"`{name}`: {f.description}" for name, f in ClusterName.model_fields.items()))
VERSION = hashlib.sha256(f"{SYSTEM}|{SAMPLE}|{MAX_CHARS}|{TERMS}|{MIN_LIFT}|spread".encode()).hexdigest()[:12]

_lock = threading.Lock()
_cache: dict[str, dict] | None = None   # key -> {facet, ids, label}


def _key(facet: str, ids: list[str]) -> str:
    return facet + ":" + hashlib.sha1("\n".join(sorted(ids)).encode()).hexdigest()


def _load() -> dict[str, dict]:
    global _cache
    if _cache is None:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
        _cache = data.get("labels", {}) if data.get("version") == VERSION else {}
        for e in _cache.values():  # names cached before the rule
            e["label"] = no_ampersand(e["label"])
    return _cache


def _save() -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": VERSION, "labels": _cache}), encoding="utf-8")
    tmp.replace(CACHE_PATH)


def clear() -> int:
    """Forget every cached name ("Redo all"); returns how many there were."""
    global _cache
    with _lock:
        n = len(_load())
        _cache = {}
        _save()
    return n


def _cached(facet: str, ids: list[str]) -> str | None:
    """An exact match, or the name of the most similar cached cluster of the facet if it is similar enough."""
    cache = _load()
    if (hit := cache.get(_key(facet, ids))) is not None:
        return hit["label"]
    members, best, best_j = set(ids), None, REUSE_JACCARD
    for e in cache.values():
        if e["facet"] != facet:
            continue
        other = set(e["ids"])
        j = len(members & other) / len(members | other)
        if j >= best_j:
            best, best_j = e["label"], j
    return best


def typical_terms(ids: list[str], terms: dict[str, list[str]], df: dict[str, int], n: int) -> list[tuple[str, int]]:
    """The terms most of the cluster's papers use, among those at least MIN_LIFT times as common in it as in the
    facet, with their counts. Ranking by tf-idf instead put rare terms first: a method cluster of deep-learning
    forecasting (25 papers with CNNs, 31 with transformers) led with 'graph neural network' (17), and was named after it."""
    tf = Counter(t for i in ids for t in set(terms.get(i, [])))
    lift = lambda t: (tf[t] / len(ids)) / (df[t] / n)
    return sorted(((t, c) for t, c in tf.items() if c >= 2 and lift(t) >= MIN_LIFT), key=lambda x: -x[1])[:TERMS]


def representatives(ids: list[str], emb: np.ndarray, row: dict[str, int]) -> list[tuple[str, int]]:
    """SAMPLE papers spread over the cluster, each with how many papers it stands for: the member nearest the centre
    of each of SAMPLE k-means groups. The papers nearest the cluster's own centre were a dense subgroup: in that
    deep-learning cluster 7 of the 10 were GNN papers, against 17% of the cluster."""
    inside = [i for i in ids if i in row]
    if len(inside) <= SAMPLE:
        return [(i, 1) for i in inside] or [(i, 1) for i in ids[:SAMPLE]]
    X = emb[[row[i] for i in inside]]
    km = KMeans(n_clusters=SAMPLE, n_init=3, random_state=0).fit(X)
    out = []
    for g in range(SAMPLE):
        members = np.where(km.labels_ == g)[0]
        best = members[np.argmin(((X[members] - km.cluster_centers_[g]) ** 2).sum(1))]
        out.append((inside[best], len(members)))
    return sorted(out, key=lambda x: -x[1])


def _ask(facet_name: str, ids: list[str], texts: dict[str, str], emb: np.ndarray, row: dict[str, int],
         typical: list[tuple[str, int]], name: str, model: str) -> str:
    reps = representatives(ids, emb, row)
    pct = lambda n: f"{100 * n / len(ids):.0f}%"
    body = "\n\n".join(f"- (stands for {pct(n)} of the group) {texts[i][:MAX_CHARS]}" for i, n in reps if texts.get(i))
    terms = "; ".join(f"{t} ({pct(c)})" for t, c in typical) or "none"
    user = (f"Facet: {facet_name}\nGroup of {len(ids)} papers.\nTerms more common in the group than in the library: "
            f"{terms}\nSummaries of {len(reps)} papers spread over the group:\n\n{body}")
    r = llm.parse([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], ClusterName, MAX_TOKENS,
                  name=name, model=model)
    return no_ampersand(r.label.strip().rstrip("."))


def no_ampersand(label: str) -> str:
    """Names say 'and', never '&' (CLAUDE.md)."""
    return re.sub(r"\s*&\s*", " and ", label)


def cached_names(facet: str, clusters: list[list[str]]) -> list[str | None]:
    """Names from the cache alone (exact or near matches), None for the rest; no LLM."""
    with _lock:
        return [_cached(facet, ids) for ids in clusters]


def name_clusters(facet: str, facet_name: str, clusters: list[list[str]], texts: dict[str, str],
                  emb: np.ndarray, row: dict[str, int], terms: dict[str, list[str]], name: str,
                  model: str = "") -> list[str | None]:
    """A name per cluster, from the cache where possible; None where the LLM failed. `terms`: each paper's
    vocabulary terms of the facet, over the facet's papers (for the typical terms). `name`: the LLM (a name under
    llms in the config), `model`: its model if not the configured one (OpenRouter only)."""
    with _lock:
        out = [_cached(facet, ids) for ids in clusters]
    todo = [j for j, name in enumerate(out) if name is None]
    if todo:
        df = Counter(t for ts in terms.values() for t in set(ts))
        with ThreadPoolExecutor(llm.workers(WORKERS, name)) as pool:
            futures = {j: pool.submit(_ask, facet_name, clusters[j], texts, emb, row,
                                      typical_terms(clusters[j], terms, df, len(terms)), name, model) for j in todo}
        for j, fut in futures.items():
            try:
                out[j] = fut.result()
            except Exception:
                out[j] = None
    with _lock:  # also store near matches under their own members, so the next lookup is exact
        cache = _load()
        new = False
        for ids, name in zip(clusters, out):
            if name is not None and _key(facet, ids) not in cache:
                cache[_key(facet, ids)] = {"facet": facet, "ids": sorted(ids), "label": name}
                new = True
        if new:
            _save()
    return out
