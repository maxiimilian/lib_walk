"""Step 2 (1000+ papers): Extract terms, pre-cluster per facet, and build vocabulary.json.

Once vocabulary.json exists, the vocabulary is frozen: new papers only get their terms extracted, and
step 3 maps those onto the existing entries. Rebuilding (--rebuild) changes most entries and takes
~1.5 h on one GPU, so do it only when new papers' coverage drops well below the library's.
"""

import argparse
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import re

from docling_core.types.doc import DoclingDocument
from openai import OpenAI
from pydantic import BaseModel, Field
from sentence_transformers import SentenceTransformer
from sklearn.cluster import AgglomerativeClustering
from tqdm import tqdm

INPUT_DIR = Path("data/2_lib_json")
OUTPUT_DIR = Path("data/3_vocab")
CACHE_PATH = OUTPUT_DIR / "raw_terms_cache.json"
CANON_CACHE_PATH = OUTPUT_DIR / "canonical_cache.json"
VOCAB_PATH = OUTPUT_DIR / "vocabulary.json"

LLM_URL = "http://localhost:8001/v1"  # start_vllm_qwen.sh
MODEL = "qwen3.8-27b"
EMBED_MODEL = "BAAI/bge-m3"

MAX_CHARS = 12_000
MAX_TERMS_PER_FACET = 15  # Caps each list so constrained decoding cannot run on forever
MAX_TOKENS = 4096         # Per extraction call
MAX_CANON_TOKENS = 8192   # Per canonicalization call; split groups make long answers
LLM_CONCURRENCY = 48      # Requests in flight; vLLM batches them on the GPUs
MIN_FREQ = 2              # Min. number of papers per synonym cluster; set to 1 to keep everything
DIST_THRESHOLD = 0.25     # Cosine distance (1 - sim) for pre-clustering synonyms
CLUSTER_BATCH_SIZE = 25   # Candidate clusters per LLM call
CHECK_BATCH_SIZE = 20     # Vocabulary entries per alias check call

FACETS = ("goals", "methods", "data_regimes")
client = OpenAI(base_url=LLM_URL, api_key="not-needed", max_retries=3, timeout=600)


class PaperTerms(BaseModel):
    goals: list[str] = Field(
        max_length=MAX_TERMS_PER_FACET,
        description="Target quantities, research problems, or physical phenomena.",
    )
    methods: list[str] = Field(
        max_length=MAX_TERMS_PER_FACET,
        description="Algorithms, model architectures, solvers, or mathematical frameworks.",
    )
    data_regimes: list[str] = Field(
        max_length=MAX_TERMS_PER_FACET,
        description="Datasets, benchmarks, simulation types, or physical regimes.",
    )


class VocabEntry(BaseModel):
    canonical: str = Field(description="Preferred standard term.")
    aliases: list[str] = Field(description="Synonyms, abbreviations, or variant spellings.")
    definition: str = Field(description="One-line domain definition.")


class FacetBatch(BaseModel):
    entries: list[VocabEntry]
    dropped: list[str] = Field(description="Input terms deliberately dropped as overly generic.")


class AliasCheck(BaseModel):
    rejected: list[str] = Field(description="Aliases that do not name exactly the same concept as their canonical term.")


def norm(term: str) -> str:
    """Key for counting and matching terms: case and whitespace insensitive."""
    return " ".join(term.split()).casefold()


def parse(messages: list[dict], response_format: type[BaseModel], max_tokens: int = MAX_TOKENS) -> BaseModel:
    resp = client.chat.completions.parse(
        model=MODEL,
        temperature=0.0,
        max_tokens=max_tokens,
        messages=messages,
        response_format=response_format,
        # Qwen3 thinks by default; with thinking on, the answer comes back empty.
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise ValueError(f"no parsable response (refusal: {resp.choices[0].message.refusal})")
    return parsed


def extract_terms(doc_path: Path) -> dict[str, list[str]]:
    doc = DoclingDocument.load_from_json(doc_path)
    text = doc.export_to_markdown()[:MAX_CHARS]
    parsed = parse(
        [
            {
                "role": "system",
                "content": (
                    "Extract the key technical concepts of this scientific paper for a controlled vocabulary "
                    "shared across many papers.\n"
                    "- goals: research problems, target quantities, or phenomena the paper studies.\n"
                    "- methods: named algorithms, models, numerical schemes, parameterizations, instruments, "
                    "or mathematical frameworks it uses or develops.\n"
                    "- data_regimes: datasets, field campaigns, benchmark or simulation cases, and "
                    "physical or flow regimes it works with.\n"
                    "Rules:\n"
                    "- Use short, reusable noun phrases (1-5 words) that other papers on the topic would also "
                    "use, not sentences or paper-specific descriptions.\n"
                    "- Skip generic terms (e.g. 'mathematical model', 'numerical method', 'computer program'), "
                    "individual variables, physical constants, and coordinates.\n"
                    "- Write lowercase except acronyms and proper names. If the paper uses an acronym, give the "
                    "expanded form with the acronym in parentheses, e.g. 'large-eddy simulation (LES)'.\n"
                    f"- List at most {MAX_TERMS_PER_FACET} terms per category, most important first; "
                    "fewer is fine."
                ),
            },
            {"role": "user", "content": text},
        ],
        PaperTerms,
    )
    return parsed.model_dump()


def cluster_terms(terms: list[str], encoder: SentenceTransformer) -> list[list[str]]:
    if len(terms) <= 1:
        return [terms] if terms else []

    embs = encoder.encode(terms, normalize_embeddings=True, show_progress_bar=False)
    clustering = AgglomerativeClustering(
        n_clusters=None,
        metric="cosine",
        linkage="average",
        distance_threshold=DIST_THRESHOLD,
    )
    labels = clustering.fit_predict(embs)

    groups: dict[int, list[str]] = defaultdict(list)
    for term, label in zip(terms, labels):
        groups[int(label)].append(term)
    return list(groups.values())


# The vocabulary only unifies names of the same concept. Merging related concepts would erase the
# distinctions the clustering should find, so the prompt forbids it explicitly.
CANON_PROMPT = """\
You are building a controlled vocabulary for the '{facet}' facet of a scientific corpus. Its only \
purpose is to give each concept one name, so that papers using different wording for the SAME \
concept can be matched.

Each input item is a group of terms that an embedding model found similar. Many groups mix identical \
concepts with related but distinct ones; split those into separate entries.

Merge terms into one entry ONLY if they name exactly the same concept:
- spelling, hyphenation, capitalization, or singular/plural variants (large eddy simulations / large-eddy simulation)
- an abbreviation and its expansion (LES / large-eddy simulation)
- established synonyms (refractive index structure constant / refractive index structure parameter)

NEVER merge:
- broader and narrower terms (machine learning / deep learning; boundary layer / marine boundary layer)
- siblings or opposites (stable / unstable stratification; sea ice thickness / sea ice concentration; ERA5 / ERA-Interim)
- a concept and an aspect, task, or property of it (optical turbulence / optical turbulence forecasting)
When in doubt, keep terms as separate entries. Entries without aliases are fine.

For each entry, pick the clearest standard name as `canonical`, adding the acronym in parentheses \
if one is common (e.g. 'large-eddy simulation (LES)'). List the exact variants in `aliases` and \
write a one-sentence definition of at most 20 words. List overly generic input terms (e.g. \
'analysis', 'data', 'numerical model') in `dropped`. Every input term must appear exactly once, \
either as a canonical, an alias, or in `dropped`.\
"""


# Judging whole synonym groups at once, the model still lets narrower or related terms through.
# A second pass that looks at one canonical-alias pair at a time catches most of them.
CHECK_PROMPT = """\
You are checking a controlled vocabulary for the '{facet}' facet of a scientific corpus. Each entry \
has a canonical term and aliases that will be replaced by the canonical term in paper summaries.

Check every alias against its own canonical term. An alias is valid ONLY if it names exactly the \
same concept: a spelling, hyphenation, capitalization, or singular/plural variant, an abbreviation \
or its expansion, or an established synonym.

Reject an alias if it is:
- narrower: it adds a qualifier such as a region, regime strength, setting, or application \
(very stable boundary layer / stable boundary layer; Arctic sea ice / sea ice; forecast uncertainty / \
uncertainty quantification)
- broader, a sibling, or an opposite (Kolmogorov-von Karman spectrum / Kolmogorov spectrum; \
gust-front winds / wind gusts)
- a different version, dataset, or product (ERA-15 / ERA5 reanalysis)
- merely related (cross-entropy coding / cross-entropy optimization)

List the rejected aliases exactly as written, and nothing else. When in doubt, reject.\
"""


def check_aliases(facet: str, batch: list[VocabEntry]) -> AliasCheck:
    messages = [
        {"role": "system", "content": CHECK_PROMPT.format(facet=facet)},
        {"role": "user", "content": json.dumps([{"canonical": e.canonical, "aliases": e.aliases} for e in batch])},
    ]
    return parse(messages, AliasCheck)


def remove_rejected_aliases(facet: str, entries: list[VocabEntry], canon_cache: dict[str, dict]) -> list[VocabEntry]:
    """Second pass over the merged entries: drop aliases that are not the same concept.

    Dropped aliases leave the vocabulary, so papers using them keep their own wording.
    """
    with_aliases = [e for e in entries if e.aliases]
    batches = [with_aliases[i : i + CHECK_BATCH_SIZE] for i in range(0, len(with_aliases), CHECK_BATCH_SIZE)]
    batch_keys = [
        hashlib.sha256(json.dumps([facet, [[e.canonical, e.aliases] for e in b], CHECK_PROMPT]).encode()).hexdigest()
        for b in batches
    ]
    todo = [(k, b) for k, b in zip(batch_keys, batches) if k not in canon_cache]
    with ThreadPoolExecutor(LLM_CONCURRENCY) as pool:
        futures = {pool.submit(check_aliases, facet, b): k for k, b in todo}
        for fut in tqdm(as_completed(futures), total=len(futures), desc=f"Checking {facet} aliases", unit="batch"):
            try:
                canon_cache[futures[fut]] = fut.result().model_dump()
            except Exception as exc:
                tqdm.write(f"FAILED {facet} alias check: {exc}")
                continue
            CANON_CACHE_PATH.write_text(json.dumps(canon_cache, indent=2), encoding="utf-8")

    removed = []
    for k, b in zip(batch_keys, batches):
        if k not in canon_cache:
            continue
        rejected = {norm(t) for t in canon_cache[k]["rejected"]}
        for e in b:
            removed += [(a, e.canonical) for a in e.aliases if norm(a) in rejected]
            e.aliases = [a for a in e.aliases if norm(a) not in rejected]
    n_aliases = sum(len(e.aliases) for e in entries) + len(removed)
    tqdm.write(f"{facet}: alias check removed {len(removed)} of {n_aliases} aliases, e.g. {removed[:8]}")
    return entries


def canonicalize_batch(facet: str, batch: list[list[str]]) -> FacetBatch:
    messages = [
        {"role": "system", "content": CANON_PROMPT.format(facet=facet)},
        {"role": "user", "content": json.dumps(batch)},
    ]
    for _ in range(2):  # One retry if the model loses terms
        result = parse(messages, FacetBatch, max_tokens=MAX_CANON_TOKENS)
        _, missing = recover_lost_terms(batch, result)
        if not missing:
            break
    if missing:
        tqdm.write(f"WARNING {facet}: {len(missing)} terms lost in canonicalization: {sorted(missing)[:10]}")
    return result


def spelling_key(term: str) -> str:
    """Key under which spelling variants coincide: no acronym in parentheses, hyphens, or plural s."""
    words = re.sub(r"\s*\([^)]*\)", "", term).replace("-", " ").casefold().split()
    return " ".join(w.removesuffix("s") for w in words)


def recover_lost_terms(batch: list[list[str]], result: FacetBatch) -> tuple[list[VocabEntry], set[str]]:
    """Attach input terms the model left out (often by rewording them) back onto an entry.

    Only spelling variants of an entry's terms are attached. Anything else stays out of the
    vocabulary, where papers simply keep their own wording. Returns the entries and the terms
    still lost.
    """
    entries = [e.model_copy(deep=True) for e in result.entries]
    entry_of = {norm(t): e for e in entries for t in (e.canonical, *e.aliases)}
    entry_of_spelling = {spelling_key(t): e for e in entries for t in (e.canonical, *e.aliases)}
    dropped = {norm(t) for t in result.dropped}
    lost = set()
    for group in batch:
        for term in group:
            key = norm(term)
            if key in entry_of or key in dropped:
                continue
            target = entry_of_spelling.get(spelling_key(term))
            if target is None:
                lost.add(key)
                continue
            target.aliases.append(term)
            entry_of[key] = target
    return entries, lost


def entry_lookup(entries: list[dict]) -> Callable[[str, str], dict | None]:
    """Find the vocabulary entry for a (facet, term): exact match, else a spelling variant.

    Spelling variants that would match more than one entry are left out.
    """
    exact = {(e["facet"], norm(t)): e for e in entries for t in (e["canonical"], *e["aliases"])}
    by_spelling: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in entries:
        for t in (e["canonical"], *e["aliases"]):
            if e not in by_spelling[(e["facet"], spelling_key(t))]:
                by_spelling[(e["facet"], spelling_key(t))].append(e)
    spelling = {k: es[0] for k, es in by_spelling.items() if len(es) == 1}
    return lambda facet, term: exact.get((facet, norm(term))) or spelling.get((facet, spelling_key(term)))


def coverage(papers: list[dict[str, list[str]]], lookup: Callable[[str, str], dict | None]) -> float:
    """Share of the papers' extracted terms that have a vocabulary entry."""
    found = [lookup(f, t) is not None for p in papers for f in FACETS for t in p[f]]
    return sum(found) / max(len(found), 1)


def merge_entries(entries: list[VocabEntry]) -> list[VocabEntry]:
    """Merge entries from different batches that ended up with the same canonical name."""
    merged: dict[str, VocabEntry] = {}
    for e in entries:
        key = norm(e.canonical)
        if key not in merged:
            merged[key] = e.model_copy(update={"aliases": []})
        target = merged[key]
        for alias in (e.canonical, *e.aliases):
            if norm(alias) != key and norm(alias) not in {norm(a) for a in target.aliases}:
                target.aliases.append(alias)
    return list(merged.values())


def canonicalize_facet(
    facet: str,
    cache: dict[str, dict[str, list[str]]],
    canon_cache: dict[str, dict],
    encoder: SentenceTransformer,
) -> list[dict]:
    # Count papers per normalized term and keep the most common spelling for display.
    papers_per_term: dict[str, set[str]] = defaultdict(set)
    spellings: dict[str, Counter] = defaultdict(Counter)
    for paper_id, paper in cache.items():
        for t in paper[facet]:
            if key := norm(t):
                papers_per_term[key].add(paper_id)
                spellings[key][" ".join(t.split())] += 1
    if not papers_per_term:
        return []

    # Filter on cluster frequency, not term frequency, so rare spellings of a common concept survive.
    keys = sorted(papers_per_term)
    clusters = []
    for group in cluster_terms(keys, encoder):
        if len(set().union(*(papers_per_term[k] for k in group))) >= MIN_FREQ:
            group.sort(key=lambda k: -len(papers_per_term[k]))
            clusters.append([spellings[k].most_common(1)[0][0] for k in group])

    batches = [clusters[i : i + CLUSTER_BATCH_SIZE] for i in range(0, len(clusters), CLUSTER_BATCH_SIZE)]
    # The prompt is part of the key, so editing it invalidates the cached answers.
    batch_keys = [hashlib.sha256(json.dumps([facet, b, CANON_PROMPT]).encode()).hexdigest() for b in batches]
    todo = [(k, b) for k, b in zip(batch_keys, batches) if k not in canon_cache]

    with ThreadPoolExecutor(LLM_CONCURRENCY) as pool:
        futures = {pool.submit(canonicalize_batch, facet, b): k for k, b in todo}
        for fut in tqdm(as_completed(futures), total=len(futures), desc=f"Canonicalizing {facet}", unit="batch"):
            try:
                canon_cache[futures[fut]] = fut.result().model_dump()
            except Exception as exc:
                tqdm.write(f"FAILED {facet} batch: {exc}")
                continue
            CANON_CACHE_PATH.write_text(json.dumps(canon_cache, indent=2), encoding="utf-8")

    entries = []
    lost: set[str] = set()
    for k, b in zip(batch_keys, batches):
        if k in canon_cache:
            batch_entries, batch_lost = recover_lost_terms(b, FacetBatch.model_validate(canon_cache[k]))
            entries.extend(batch_entries)
            lost |= batch_lost
    if lost:
        tqdm.write(f"WARNING {facet}: {len(lost)} terms not in the vocabulary: {sorted(lost)[:20]}")
    out = []
    for e in remove_rejected_aliases(facet, merge_entries(entries), canon_cache):
        papers = set().union(*(papers_per_term.get(norm(t), set()) for t in (e.canonical, *e.aliases)))
        # Splitting a mixed cluster can leave fragments that fall below MIN_FREQ again.
        if len(papers) >= MIN_FREQ:
            out.append({"facet": facet, **e.model_dump(), "n_papers": len(papers)})
    return sorted(out, key=lambda e: -e["n_papers"])


def main(rebuild: bool = False) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    cache: dict[str, dict[str, list[str]]] = (
        json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    )
    canon_cache: dict[str, dict] = (
        json.loads(CANON_CACHE_PATH.read_text(encoding="utf-8")) if CANON_CACHE_PATH.exists() else {}
    )

    pending = [p for p in sorted(INPUT_DIR.glob("*.json")) if p.stem not in cache]
    new = []
    if pending:
        with ThreadPoolExecutor(LLM_CONCURRENCY) as pool:
            futures = {pool.submit(extract_terms, p): p for p in pending}
            for fut in tqdm(as_completed(futures), total=len(futures), desc="Extracting terms", unit="paper"):
                doc_path = futures[fut]
                try:
                    cache[doc_path.stem] = fut.result()
                    new.append(doc_path.stem)
                except Exception as exc:
                    tqdm.write(f"FAILED {doc_path.name}: {exc}")
                    continue
                CACHE_PATH.write_text(json.dumps(cache, indent=2), encoding="utf-8")

    if VOCAB_PATH.exists() and not rebuild:
        lookup = entry_lookup(json.loads(VOCAB_PATH.read_text(encoding="utf-8"))["entries"])
        library = coverage(list(cache.values()), lookup)
        print(f"Vocabulary frozen: kept {VOCAB_PATH}. Terms with an entry: {library:.0%} in the library", end="")
        print(f", {coverage([cache[i] for i in new], lookup):.0%} in the {len(new)} new papers." if new else ".")
        print("Run with --rebuild to recompute the vocabulary from all papers.")
        return

    encoder = SentenceTransformer(EMBED_MODEL)
    all_entries: list[dict] = []
    for facet in FACETS:
        all_entries.extend(canonicalize_facet(facet, cache, canon_cache, encoder))

    VOCAB_PATH.write_text(json.dumps({"entries": all_entries}, indent=2), encoding="utf-8")
    print(f"Saved {len(all_entries)} canonical entries to {VOCAB_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="recompute vocabulary.json from all papers' terms")
    main(parser.parse_args().rebuild)
