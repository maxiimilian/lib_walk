"""Step 3c: Place each paper in the library's topic tree (topic_tree.yaml): one primary subtopic and up to three tags.

The tree has three levels of research subjects, what a paper studies, kept by hand: domains (Atmosphere, Optics, Space,
Methods, Other), their topics, and the topics' subtopics. Like Zotero collections, a paper can be in several places:
its primary subtopic is what it advances (a new Cn2 parameterization advances knowledge of the atmosphere, with optics
the application), and its tags (a domain, topic, or subtopic each) are other places it substantially concerns, often
the application's. Before the primary, the LLM decides whether the work's own model advances time ('forecast') or
maps inputs at the same time ('estimation', including quantities computed from a weather model's run), which keeps
forecasting and estimation subtopics apart whatever words a paper uses.

Assignment reads the title and item type, the goal, method, and data/regime summaries, and what step 3b says the paper
contributes (its new method and kind of knowledge). `--draft` asks the LLM for a first tree from step 4's goal clusters
(their distinctive terms and sample titles). Editing the tree makes all assignments stale, so the next run redoes them
(~8 min on three A6000s, ~20 min on one).
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
from pathlib import Path
import random
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, Field, StringConstraints
from scipy.cluster.hierarchy import fcluster
from tqdm import tqdm

from libwalk_core.config import CONTRIBUTION_DIR, EMBED_DIR, PAPERS_PATH, SUMMARY_DIR, TEXT_DIR, TOPIC_DIR as OUTPUT_DIR
from libwalk_core import llm
from .paper_text import guess_title
from libwalk_core.topic_tree import SEP, TREE_HEADER, TREE_PATH, format_tree, labels, load_tree, nodes, tree_hash
from .zotero_db import load_metadata

DRAFT_CLUSTERS = 40   # Goal clusters shown to the LLM when drafting the tree
DRAFT_TITLES = 10     # Sample titles per cluster
DRAFT_TERMS = 12      # Distinctive goal terms per cluster
MAX_TOKENS = 768
LLM_CONCURRENCY = 96  # vLLM batches them; capped by the LLM's own concurrency (llm.workers)
MAX_TAGS = 3

OTHER = {"name": "Other", "short": "", "definition": "Work outside all domains above.", "topics": [
    {"name": "Other", "short": "", "definition": "Work outside the other domains.", "subtopics": [
        {"name": "Outside these fields", "short": "", "definition": (
            "For example policy and economics, chemistry, research ethics, or unrelated physics or engineering.")}]}]}

RULES = """\
Rules:
- The primary subtopic is what the work advances, not where it is applied. A new Cn2 parameterization for the \
atmosphere advances knowledge of atmospheric turbulence: primary under Atmosphere, with Optics as a tag. Optical \
propagation theory that names the atmosphere only as the medium or an application: primary under Optics, with \
Atmosphere as a tag if the atmosphere matters to it.
- Methods is for work whose subject is a method itself, in general or for applications outside the other domains. \
Machine learning or statistics applied to the atmosphere, optics, or space goes to that domain (e.g. a deep-learning \
weather model: Atmosphere › Machine Learning for Weather and Climate); a Methods tag only if the work also develops \
the method substantially.
- Forecasting versus estimation: forecasting means a model that itself advances time, predicting values ahead of its \
inputs. Mapping inputs to a quantity at the same time is estimation (regression), whatever the work calls it \
("we predict Cn2 from temperature and wind" is estimation). Deriving a quantity by post-processing the output of a \
numerical weather or climate simulation is estimation, not forecasting, even when that simulation was a forecast.
- Books, lecture notes, and reviews go where their subject is (a textbook on orbital mechanics: Space).
- Use `time` for the primary: under Optical Turbulence, 'forecast' goes to Cn2 Forecasting and 'estimation' to \
Cn2 Profile Estimation or Near-Surface Cn2 Estimation; under machine learning for weather and climate, 'forecast' goes \
to ML Weather Forecasting or ML Subseasonal and Climate Prediction, 'estimation' to ML Emulation and Downscaling.
- Other only when no domain fits at all."""


def assignment_model(domains: list[dict]) -> type[BaseModel]:
    Primary, Node = Literal[tuple(labels(domains))], Literal[tuple(nodes(domains))]

    class TopicAssignment(BaseModel):
        subject: Annotated[str, StringConstraints(max_length=150)] = Field(description=(
            "What the work studies, in a few words."))
        advances: Annotated[str, StringConstraints(max_length=200)] = Field(description=(
            "What the work advances: the knowledge, method, or system it adds, as distinct from where that is "
            "applied, in a few words."))
        time: Literal["forecast", "estimation", "neither"] = Field(description=(
            "Whether the work's own model predicts something ahead in time: 'forecast' if that model itself advances "
            "time (an autoregressive, time-series, or machine-learning forecast from past values, or a weather model "
            "developed as such); 'estimation' if it maps inputs to a quantity at the same time (regression, "
            "parameterizations, retrievals, downscaling, and quantities computed from the fields of a weather or "
            "climate model run, even an operational forecast run); 'neither' if the work predicts no quantity. Decide "
            "by what the model does, not by the words the work uses."))
        primary: Primary = Field(description=(
            "The one subtopic for what the work advances (see the rules), as its full 'Domain › Topic › Subtopic' "
            "name."))
        tags: list[Node] = Field(max_length=MAX_TAGS, description=(
            "Up to three other places in the tree the work also substantially concerns: a subtopic, a topic, or a "
            "whole domain, by its full name. Include the domain or topic of the application when it differs from "
            "the primary's. Not what is only mentioned in passing; often one or none."))
        fit: Literal["good", "partial", "poor"] = Field(description=(
            "How well `primary` fits: 'good', 'partial' (covers part of the subject, or only roughly), or 'poor' "
            "(none fits; the nearest one was picked)."))
        missing: Annotated[str, StringConstraints(max_length=80)] = Field(description=(
            "Only if `fit` is not 'good': a short name for the subtopic that would fit the work. Otherwise empty."))

    return TopicAssignment


def system_prompt(domains: list[dict], model: type[BaseModel]) -> str:
    lines = []
    for d in domains:
        lines.append(f"{d['name']}: {d['definition']}")
        for t in d["topics"]:
            lines.append(f"  {d['name']}{SEP}{t['name']}: {t['definition']}")
            lines += [f"    - {d['name']}{SEP}{t['name']}{SEP}{s['name']}: {s['definition']}" for s in t["subtopics"]]
    return (
        "You place a scientific work in the topic tree of a personal research library. Its owner works on atmospheric "
        "turbulence, the boundary layer and optical turbulence (Cn2), optical propagation, machine learning for "
        "weather and climate, and space; the library also holds general methods. The tree has domains, topics, and "
        "subtopics; they are research subjects: what a work studies, not how or what kind of work it is.\n\n"
        "Tree:\n" + "\n".join(lines) + f"\n\n{RULES}\n\nThe input is the work's title and type, summaries of its "
        "goal, method, and data, and what it contributes.\n\nFill the fields in this order:\n\n"
        + "\n\n".join(f"`{name}`: {f.description}" for name, f in model.model_fields.items())
        + "\n\n" + llm.STYLE)


def paper_text(paper_id: str, summary: dict, metadata: dict, item_types: dict[str, str]) -> str:
    title = metadata.get(paper_id, {}).get("title") or guess_title(TEXT_DIR / f"{paper_id}.json")
    text = (f"Title: {title}\nType: {item_types.get(paper_id) or 'unknown'}\n\nGoal: {summary.get('goal', '')}\n\n"
            f"Method: {summary.get('method', '')}\n\nData and regime: {summary.get('data_and_regime', '')}")
    path = CONTRIBUTION_DIR / f"{paper_id}.json"
    if path.exists():
        c = json.loads(path.read_text(encoding="utf-8"))
        if c["new_method"]:
            text += (f"\n\nNew method: {c['new_method']} "
                     f"({'the main contribution' if c['method_is_main'] else 'besides the main contribution'})")
        text += f"\n\nKind of knowledge: {c['knowledge']}"
    return text


def assign_paper(text: str, system: str, model: type[BaseModel]) -> BaseModel:
    return llm.parse([{"role": "system", "content": system}, {"role": "user", "content": text}], model, MAX_TOKENS)


def is_current(path: Path, version: str) -> bool:
    return path.exists() and json.loads(path.read_text(encoding="utf-8")).get("tree") == version


# ---------- a first tree ----------
class Subtopic(BaseModel):
    name: Annotated[str, StringConstraints(max_length=60)]
    definition: Annotated[str, StringConstraints(max_length=300)]


class Topic(BaseModel):
    name: Annotated[str, StringConstraints(max_length=60)]
    definition: Annotated[str, StringConstraints(max_length=300)]
    subtopics: list[Subtopic] = Field(min_length=2, max_length=8)


class Domain(BaseModel):
    name: Annotated[str, StringConstraints(max_length=40)]
    definition: Annotated[str, StringConstraints(max_length=300)]
    topics: list[Topic] = Field(min_length=1, max_length=8)


class Tree(BaseModel):
    domains: list[Domain] = Field(min_length=2, max_length=6)


DRAFT_PROMPT = """\
You design the topic tree of a personal research library on atmospheric turbulence, boundary-layer \
meteorology, optical turbulence and propagation, machine learning for weather and climate, and space, with \
general methods besides. The library's owner will browse it domain by domain, then topic by topic, then subtopic \
by subtopic.

The input lists groups of papers that a clustering of their research goals found, each with its size, \
distinctive terms, and sample titles. Propose 3-6 domains (broad fields, e.g. Atmosphere, Optics, Space, Methods), \
each with 1-8 topics of 3-7 subtopics, that cover the whole library:
- Domains, topics, and subtopics are research subjects: what the work studies (a phenomenon, quantity, \
process, region of the atmosphere, or application). Not how it is studied (measurement, simulation, \
machine learning) or what kind of work it is (review, new method); both are labelled separately. \
Where a technique is itself the subject of a body of work (e.g. weather forecasting with machine \
learning), it can be one; a Methods domain holds work whose subject is a method in general.
- Names of 1-4 words, as researchers in the field would say them, with 'and' written out (never '&').
- Each definition is one sentence that says what belongs there and where it ends against its \
neighbours, so that someone can assign a paper to exactly one subtopic.
- Keep forecasting (a model that advances time) and estimation (a mapping at the same time) apart.
- Subtopics of a topic do not overlap, and are of roughly comparable size where the library allows.
- The groups are only a guide: they mix subjects and split some, so a subtopic may draw on several \
groups or a part of one. Do not add a catch-all domain for work outside these fields; one is added \
separately.

""" + llm.STYLE


def draft_tree() -> list[dict]:
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    npz = np.load(EMBED_DIR / "goal.npz")
    ids = npz["ids"].tolist()
    groups: dict[int, list[str]] = {}
    for i, k in zip(ids, fcluster(npz["consensus_linkage"], DRAFT_CLUSTERS, "maxclust")):
        groups.setdefault(int(k), []).append(i)
    df = Counter(t for i in ids for t in set(papers[i]["terms"]["goals"]))
    rng = random.Random(0)
    blocks = []
    for n, members in enumerate(sorted(groups.values(), key=len, reverse=True), 1):
        tf = Counter(t for i in members for t in set(papers[i]["terms"]["goals"]))
        terms = sorted(tf, key=lambda t: tf[t] * math.log(len(ids) / df[t]), reverse=True)[:DRAFT_TERMS]
        titles = [papers[i]["title"] for i in rng.sample(members, min(DRAFT_TITLES, len(members)))]
        blocks.append(f"Group {n} ({len(members)} papers)\nTerms: {'; '.join(terms)}\nTitles:\n"
                      + "\n".join(f"- {t}" for t in titles))
    messages = [{"role": "system", "content": DRAFT_PROMPT}, {"role": "user", "content": "\n\n".join(blocks)}]
    tree = llm.parse(messages, Tree, 8192, temperature=0.3)
    node = lambda x: {"name": x["name"], "short": "", "definition": x["definition"]}
    return [{**node(d), "topics": [{**node(t), "subtopics": [node(s) for s in t["subtopics"]]} for t in d["topics"]]}
            for d in tree.model_dump()["domains"]] + [OTHER]


def main(draft: bool, limit: int | None = None) -> None:
    if draft:
        if TREE_PATH.exists():
            print(f"{TREE_PATH.name} exists; move it aside to draft a new one.")
            return
        TREE_PATH.write_text(format_tree(draft_tree(), TREE_HEADER), encoding="utf-8")
        print(f"Wrote a draft to {TREE_PATH}. Edit it, then run without --draft.")
        return

    domains = load_tree()
    if domains is None:
        print(f"No {TREE_PATH.name}; run with --draft first.")
        return
    version, model = tree_hash(domains), assignment_model(domains)
    system = system_prompt(domains, model)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pending = [p for p in sorted(SUMMARY_DIR.glob("*.json")) if not is_current(OUTPUT_DIR / p.name, version)]
    pending = pending[:limit]
    if not pending:
        print("All papers are assigned to the current tree.")
        return

    metadata = load_metadata()
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8")) if PAPERS_PATH.exists() else {}
    item_types = {k: p.get("item_type", "") for k, p in papers.items()}
    with ThreadPoolExecutor(llm.workers(LLM_CONCURRENCY)) as pool:
        futures = {
            pool.submit(assign_paper, paper_text(p.stem, json.loads(p.read_text(encoding="utf-8")), metadata,
                                                 item_types), system, model): p
            for p in pending
        }
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Assigning topics", unit="paper"):
            path = futures[fut]
            try:
                result = fut.result().model_dump()
            except Exception as exc:
                tqdm.write(f"FAILED {path.name}: {exc}")
                continue
            result["tags"] = [t for t in dict.fromkeys(result["tags"]) if t != result["primary"]]
            (OUTPUT_DIR / path.name).write_text(json.dumps({"tree": version, **result}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", action="store_true", help=f"draft {TREE_PATH.name} from step 4's goal clusters")
    parser.add_argument("--limit", type=int, help="assign at most this many pending papers")
    args = parser.parse_args()
    main(args.draft, args.limit)
