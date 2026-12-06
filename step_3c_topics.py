"""Step 3c: Assign each paper to a subtopic of the library's topic tree (topic_tree.md).

The tree gives the clustering named, stable top levels: two levels of research subjects (what a paper
studies), kept by hand. `--draft` asks Qwen for a first version from step 4's goal clusters (their
distinctive terms and sample titles); edit it, then run without `--draft` to assign every paper.
Assignment reads the title and the goal, method and data/regime summaries: unlike what a paper
contributes (step 3b), its subject is what the summaries are about. Editing the tree makes all
assignments stale, so the next run redoes them (~6 min on one GPU).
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

from step_3_summarize import MODEL, OUTPUT_DIR as SUMMARY_DIR, client
from step_4_embed import DOCLING_DIR, OUTPUT_DIR as EMBED_DIR, PAPERS_PATH, guess_title
from topic_tree import SEP, TREE_PATH, format_tree, labels, load_tree, tree_hash
from zotero_db import load_metadata

OUTPUT_DIR = Path("data/4_topics")

DRAFT_CLUSTERS = 40   # Goal clusters shown to Qwen when drafting the tree
DRAFT_TITLES = 10     # Sample titles per cluster
DRAFT_TERMS = 12      # Distinctive goal terms per cluster
MAX_TOKENS = 512
LLM_CONCURRENCY = 32

TREE_HEADER = """\
# Topic tree for step 3c: research subjects, what a paper studies (not how, nor what it contributes).
# '## Topic', an optional line defining it, then '- Subtopic: definition' per subtopic. The
# definitions are shown to the model, so say what belongs where. Every edit makes step 3c reassign
# all papers on its next run."""
OTHER = {"name": "Other", "definition": "", "subtopics": [{"name": "Outside these fields", "definition": (
    "Work outside atmospheric science, turbulence, optical propagation and weather or climate machine "
    "learning, e.g. policy, general computing or unrelated physics.")}]}


class Subtopic(BaseModel):
    name: Annotated[str, StringConstraints(max_length=60)]
    definition: Annotated[str, StringConstraints(max_length=300)]


class Topic(BaseModel):
    name: Annotated[str, StringConstraints(max_length=60)]
    definition: Annotated[str, StringConstraints(max_length=300)]
    subtopics: list[Subtopic] = Field(min_length=2, max_length=8)


class Tree(BaseModel):
    topics: list[Topic] = Field(min_length=5, max_length=12)


DRAFT_PROMPT = """\
You design the topic tree of a personal research library on atmospheric turbulence, boundary-layer \
meteorology, optical propagation through the atmosphere and machine learning for weather and climate. \
The library's owner will browse it topic by topic, then subtopic by subtopic.

The input lists groups of papers that a clustering of their research goals found, each with its size, \
distinctive terms and sample titles. Propose 6-10 topics with 3-7 subtopics each that cover the whole \
library:
- Topics and subtopics are research subjects: what the work studies (a phenomenon, quantity, \
process, region of the atmosphere or application). Not how it is studied (measurement, simulation, \
machine learning) or what kind of work it is (review, new method); both are labelled separately. \
Where a technique is itself the subject of a body of work (e.g. weather forecasting with machine \
learning), it can be one.
- Names of 1-4 words, as researchers in the field would say them.
- Each definition is one sentence that says what belongs there and where it ends against its \
neighbours, so that someone can assign a paper to exactly one subtopic.
- Subtopics of a topic do not overlap, and are of roughly comparable size where the library allows.
- The groups are only a guide: they mix subjects and split some, so a subtopic may draw on several \
groups or a part of one. Do not add a catch-all topic for work outside these fields; one is added \
separately."""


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
    resp = client.chat.completions.parse(
        model=MODEL,
        temperature=0.3,
        max_tokens=4096,
        messages=[{"role": "system", "content": DRAFT_PROMPT}, {"role": "user", "content": "\n\n".join(blocks)}],
        response_format=Tree,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    tree = resp.choices[0].message.parsed
    if tree is None:
        raise ValueError(f"no parsable tree (refusal: {resp.choices[0].message.refusal})")
    return [t.model_dump() for t in tree.topics] + [OTHER]


def assignment_model(topics: list[dict]) -> type[BaseModel]:
    Label = Literal[tuple(labels(topics))]

    class TopicAssignment(BaseModel):
        subject: Annotated[str, StringConstraints(max_length=150)] = Field(description=(
            "What the work studies, in a few words."))
        subtopic: Label = Field(description="The one subtopic that best describes what the work studies.")
        secondary: list[Label] = Field(max_length=2, description=(
            "Up to two other subtopics the work also substantially studies; usually none."))
        fit: Literal["good", "partial", "poor"] = Field(description=(
            "How well `subtopic` fits: 'good', 'partial' (covers part of the subject, or only roughly), "
            "or 'poor' (none fits; the nearest one was picked)."))

    return TopicAssignment


def system_prompt(topics: list[dict], model: type[BaseModel]) -> str:
    tree = "\n".join(
        f"{t['name']}" + (f": {t['definition']}" if t["definition"] else "") + "\n"
        + "\n".join(f"  - {t['name']}{SEP}{s['name']}: {s['definition']}" for s in t["subtopics"])
        for t in topics)
    return (
        "You assign a scientific work to the topic tree of a research library on atmospheric turbulence, "
        "boundary-layer meteorology, optical propagation and machine learning for weather and climate. "
        "Topics are research subjects: what a work studies, not how it studies it or what kind of work "
        "it is. The input is the work's title and summaries of its goal, method and data.\n\n"
        f"Topic tree (answer with the full 'Topic › Subtopic' name):\n{tree}\n\nFill the fields in this order:\n\n"
        + "\n\n".join(f"`{name}`: {f.description}" for name, f in model.model_fields.items()))


def paper_text(paper_id: str, summary: dict, metadata: dict) -> str:
    title = metadata.get(paper_id, {}).get("title") or guess_title(DOCLING_DIR / f"{paper_id}.json")
    return (f"Title: {title}\n\nGoal: {summary.get('goal', '')}\n\nMethod: {summary.get('method', '')}\n\n"
            f"Data and regime: {summary.get('data_and_regime', '')}")


def assign_paper(text: str, system: str, model: type[BaseModel]) -> BaseModel:
    resp = client.chat.completions.parse(
        model=MODEL,
        temperature=0.1,
        max_tokens=MAX_TOKENS,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": text}],
        response_format=model,
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise ValueError(f"no parsable response (refusal: {resp.choices[0].message.refusal})")
    return parsed


def is_current(path: Path, version: str) -> bool:
    return path.exists() and json.loads(path.read_text(encoding="utf-8")).get("tree") == version


def main(draft: bool, limit: int | None = None) -> None:
    if draft:
        if TREE_PATH.exists():
            print(f"{TREE_PATH.name} exists; delete it to draft a new one.")
            return
        TREE_PATH.write_text(format_tree(draft_tree(), TREE_HEADER), encoding="utf-8")
        print(f"Wrote a draft to {TREE_PATH}. Edit it, then run without --draft.")
        return

    topics = load_tree()
    if topics is None:
        print(f"No {TREE_PATH.name}; run with --draft first.")
        return
    version, model = tree_hash(topics), assignment_model(topics)
    system = system_prompt(topics, model)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pending = [p for p in sorted(SUMMARY_DIR.glob("*.json")) if not is_current(OUTPUT_DIR / p.name, version)]
    pending = pending[:limit]
    if not pending:
        print("All papers are assigned to the current tree.")
        return

    metadata = load_metadata()
    with ThreadPoolExecutor(LLM_CONCURRENCY) as pool:
        futures = {
            pool.submit(assign_paper, paper_text(p.stem, json.loads(p.read_text(encoding="utf-8")), metadata), system, model): p
            for p in pending
        }
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Assigning topics", unit="paper"):
            path = futures[fut]
            try:
                result = fut.result().model_dump()
            except Exception as exc:
                tqdm.write(f"FAILED {path.name}: {exc}")
                continue
            result["secondary"] = [s for s in result["secondary"] if s != result["subtopic"]]
            (OUTPUT_DIR / path.name).write_text(json.dumps({"tree": version, **result}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", action="store_true", help=f"draft {TREE_PATH.name} from step 4's goal clusters")
    parser.add_argument("--limit", type=int, help="assign at most this many pending papers")
    args = parser.parse_args()
    main(args.draft, args.limit)
