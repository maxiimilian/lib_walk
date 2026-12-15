"""The library's topic tree: topics and their subtopics, kept by hand in data/curated/topic_tree.yaml.

Format: a YAML list of topics, each with a name, an optional definition and its subtopics, each a name and a
definition (see TREE_HEADER). Step 3c assigns papers to subtopics; labels are named 'Topic › Subtopic'. Topics and
subtopics can have a `short` name for the app's tags; it is display only: labels, the LLM, Zotero and the hash use the
full names.
"""

import hashlib

from .config import TOPIC_TREE_PATH as TREE_PATH
from .yaml_io import dump_list, load_list, text as _text
SEP = " › "
TREE_HEADER = """\
# Topic tree for step 3c: research subjects, what a paper studies (not how, nor what it contributes).
# A list of topics, each with a name, a definition and its subtopics (each a name and a definition):
#
# - name: Optical Turbulence
#   definition: >-
#     The characterization, modeling, and forecasting of ...
#   subtopics:
#   - name: Cn2 Profiling and Forecasting
#     definition: >-
#       Methods and models for estimating ...
#
# '>-' folds the indented lines below it into one text. The definitions are shown to the model, so say what belongs
# where. Every edit makes step 3c reassign all papers on its next run.
#
# Optional `short: ABL` after a name: shown on the app's tags (the full name on hover). Display only: it does not
# reach the LLM, Zotero or the labels, and changing it reassigns nothing."""


def parse_tree(text: str) -> list[dict]:
    """[{name, short, definition, subtopics: [{name, short, definition}]}] from the YAML file ('' for no short name)."""
    topics = []
    for t in load_list(text, TREE_PATH.name):
        subs = t.get("subtopics") or []
        if not isinstance(subs, list) or not all(isinstance(x, dict) for x in subs):
            raise ValueError(f"The subtopics of '{_text(t.get('name'))}' in {TREE_PATH.name} must be a list of names "
                             "and definitions")
        topics.append({**_node(t), "subtopics": [_node(x) for x in subs]})
    for t in topics:
        if not t["subtopics"]:
            raise ValueError(f"Topic '{t['name']}' in {TREE_PATH.name} has no subtopics")
    return topics


def format_tree(topics: list[dict], header: str = "") -> str:
    """The YAML file: one block per topic, separated by blank lines."""
    return dump_list([{**_entry(t), "subtopics": [_entry(x) for x in t["subtopics"]]} for t in topics], header)


def _node(x: dict) -> dict:
    return {"name": _text(x.get("name")), "short": _text(x.get("short")), "definition": _text(x.get("definition"))}


def _entry(x: dict) -> dict:
    """A topic's or subtopic's lines in the file: the short name only if it has one."""
    return {"name": x["name"], **({"short": x["short"]} if x.get("short") else {}), "definition": x["definition"]}


def _hash_text(topics: list[dict]) -> str:
    """The tree as the hash has always read it (the outline of the former topic_tree.md), so moving to YAML kept every
    assignment current."""
    lines = []
    for t in topics:
        lines += ["", f"## {t['name']}"] + ([t["definition"]] if t["definition"] else [])
        lines += [f"- {s['name']}: {s['definition']}" for s in t["subtopics"]]
    return "\n".join(lines).strip() + "\n"


def load_tree() -> list[dict] | None:
    return parse_tree(TREE_PATH.read_text(encoding="utf-8")) if TREE_PATH.exists() else None


def labels(topics: list[dict]) -> list[str]:
    """'Topic › Subtopic' for every subtopic, in tree order."""
    return [t["name"] + SEP + s["name"] for t in topics for s in t["subtopics"]]


def tree_hash(topics: list[dict]) -> str:
    """Changes whenever a name or definition changes (not a short name), so step 3c knows which assignments are stale."""
    return hashlib.sha256(_hash_text(topics).encode()).hexdigest()[:12]
