"""Short LLM names for the clusters of a flat cut: what a cluster's papers have in common in one facet.

Asked of llm.py's model ([llm] in the config: the local Qwen on the workstation; OpenRouter would work the same
way), only on request (the UI's "Name groups" button), while that server answers, and if server.cluster_names
is on. Each cluster is named from the facet summaries of
its papers closest to its centre. Names are cached on disk by facet and members; a cluster that differs from a named
one by a few papers (Jaccard >= REUSE_JACCARD) keeps that name, so moving the threshold renames only the clusters
that really changed.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import threading
import time
from typing import Annotated

import numpy as np
from pydantic import BaseModel, Field, StringConstraints

from config import CLUSTER_DIR, cfg
import llm

CACHE_PATH = CLUSTER_DIR / "llm_labels.json"
# Reading the prompts dominates (~0.8 s per cluster of 19 on one A6000 at these sizes); more summaries gave no better names.
SAMPLE = 10            # summaries shown per cluster: the ones closest to its centre
MAX_CHARS = 350        # per summary
REUSE_JACCARD = 0.8    # a cached cluster this similar in members lends its name
PROBE_TTL = 20         # seconds an answer to "is the LLM up?" is kept
MAX_TOKENS = 60
WORKERS = 32           # requests in flight (capped by llm.concurrency); vLLM batches them
TERMS = 10             # typical vocabulary terms shown per cluster


# Only the label: a sentence on what the papers share first made the names no better and took 5 times as long
# (27 s instead of 5 s for 19 clusters on one A6000), since decoding dominates.
class ClusterName(BaseModel):
    label: Annotated[str, StringConstraints(max_length=60)] = Field(description=(
        "A label of 2 to 5 words naming that, specific enough to tell this group from its neighbours, e.g. "
        "'Cn2 from mesoscale model output' or 'Errors of bulk flux formulas' rather than 'Optical turbulence' or "
        "'Turbulence research'. Name the subject; leave out filler such as 'quantitative', 'performance', 'analysis', "
        "'papers on' or 'studies of' unless it is the point."))


SYSTEM = (
    "You name a group of scientific papers that a clustering put together because their summaries of one aspect "
    "(the facet) are similar. The library is about atmospheric turbulence, boundary-layer meteorology, optical "
    "propagation and machine learning for weather and climate, so a name like 'atmospheric turbulence' says nothing. "
    "Name what the group shares in that facet only: for 'goal' what they study, for 'method' how, for 'findings' what "
    "they found, for 'datasets' which data, for 'data and regime' the kind of data and conditions. The terms typical "
    "of the group (frequent in it, rare in the rest of the library) show what sets it apart; neighbouring groups of "
    "the same facet get their own names, so a name that would fit most groups is useless.\n\n"
    + "\n\n".join(f"`{name}`: {f.description}" for name, f in ClusterName.model_fields.items()))
VERSION = hashlib.sha256(f"{SYSTEM}|{SAMPLE}|{MAX_CHARS}|{TERMS}".encode()).hexdigest()[:12]

_lock = threading.Lock()
_cache: dict[str, dict] | None = None   # key -> {facet, ids, label}
_probe = {"at": 0.0, "up": False}


def _key(facet: str, ids: list[str]) -> str:
    return facet + ":" + hashlib.sha1("\n".join(sorted(ids)).encode()).hexdigest()


def _load() -> dict[str, dict]:
    global _cache
    if _cache is None:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
        _cache = data.get("labels", {}) if data.get("version") == VERSION else {}
    return _cache


def _save() -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": VERSION, "labels": _cache}), encoding="utf-8")
    tmp.replace(CACHE_PATH)


def status() -> dict:
    """Whether the LLM answers now (asked at most every PROBE_TTL seconds) and which model it is."""
    if not cfg.server.cluster_names:
        return {"available": False, "model": ""}
    if time.time() - _probe["at"] > PROBE_TTL:
        try:
            llm.client().with_options(timeout=2, max_retries=0).models.list()
            up = True
        except (Exception, SystemExit):  # SystemExit: llm.py's settings are incomplete
            up = False
        _probe.update(at=time.time(), up=up)
    return {"available": _probe["up"], "model": llm.MODEL}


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


def typical_terms(ids: list[str], terms: dict[str, list[str]], df: dict[str, int], n: int) -> list[str]:
    """Terms frequent in the cluster and rare in the facet (tf-idf), at least in two papers."""
    tf = Counter(t for i in ids for t in set(terms.get(i, [])))
    return sorted((t for t in tf if tf[t] >= 2), key=lambda t: tf[t] * math.log(n / df[t]), reverse=True)[:TERMS]


def _ask(facet_name: str, ids: list[str], texts: dict[str, str], emb: np.ndarray, row: dict[str, int],
         typical: list[str]) -> str:
    rows = [row[i] for i in ids if i in row]
    centre = emb[rows].mean(axis=0)
    near = [ids[j] for j in np.argsort(-(emb[rows] @ centre))[:SAMPLE]] if rows else ids[:SAMPLE]
    body = "\n\n".join(f"- {texts[i][:MAX_CHARS]}" for i in near if texts.get(i))
    user = (f"Facet: {facet_name}\nTypical terms: {'; '.join(typical) or 'none'}\n"
            f"Group of {len(ids)} papers; summaries of the {len(near)} most typical:\n\n{body}")
    r = llm.parse([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], ClusterName, MAX_TOKENS)
    return r.label.strip().rstrip(".")


def cached_names(facet: str, clusters: list[list[str]]) -> list[str | None]:
    """Names from the cache alone (exact or near matches), None for the rest; no LLM."""
    with _lock:
        return [_cached(facet, ids) for ids in clusters]


def name_clusters(facet: str, facet_name: str, clusters: list[list[str]], texts: dict[str, str],
                  emb: np.ndarray, row: dict[str, int], terms: dict[str, list[str]]) -> list[str | None]:
    """A name per cluster, from the cache where possible; None where the LLM failed. `terms`: each paper's
    vocabulary terms of the facet, over the facet's papers (for the typical terms)."""
    with _lock:
        out = [_cached(facet, ids) for ids in clusters]
    todo = [j for j, name in enumerate(out) if name is None]
    if todo:
        df = Counter(t for ts in terms.values() for t in set(ts))
        with ThreadPoolExecutor(llm.workers(WORKERS)) as pool:
            futures = {j: pool.submit(_ask, facet_name, clusters[j], texts, emb, row,
                                      typical_terms(clusters[j], terms, df, len(terms))) for j in todo}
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
