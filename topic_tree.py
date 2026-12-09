"""The library's topic tree: topics and their subtopics, kept by hand in data/topic_tree.yaml.

Format: a YAML list of topics, each with a name, an optional definition and its subtopics, each a name and a
definition (see TREE_HEADER). Step 3c assigns papers to subtopics; labels are named 'Topic › Subtopic'. The app's /tree
page edits it as well.
"""

import hashlib

from config import TOPIC_TREE_PATH as TREE_PATH
from yaml_io import dump_list, load_list, text as _text
SEP = " › "
TREE_HEADER = """\
# Topic tree for step 3c: research subjects, what a paper studies (not how, nor what it contributes).
# A list of topics, each with a name, a definition and its subtopics (each a name and a definition):
#
# - name: Optical Turbulence
#   definition: >-
#     The characterization, modeling, and forecasting of ...
#   subtopics:
#   - name: Cn2 Profiling & Forecasting
#     definition: >-
#       Methods and models for estimating ...
#
# '>-' folds the indented lines below it into one text. The definitions are shown to the model, so say what belongs
# where. Every edit makes step 3c reassign all papers on its next run."""


def parse_tree(text: str) -> list[dict]:
    """[{name, definition, subtopics: [{name, definition}]}] from the YAML file."""
    topics = []
    for t in load_list(text, TREE_PATH.name):
        subs = t.get("subtopics") or []
        if not isinstance(subs, list) or not all(isinstance(x, dict) for x in subs):
            raise ValueError(f"The subtopics of '{_text(t.get('name'))}' in {TREE_PATH.name} must be a list of names "
                             "and definitions")
        topics.append({"name": _text(t.get("name")), "definition": _text(t.get("definition")),
                       "subtopics": [{"name": _text(x.get("name")), "definition": _text(x.get("definition"))} for x in subs]})
    for t in topics:
        if not t["subtopics"]:
            raise ValueError(f"Topic '{t['name']}' in {TREE_PATH.name} has no subtopics")
    return topics


def format_tree(topics: list[dict], header: str = "") -> str:
    """The YAML file: one block per topic, separated by blank lines."""
    return dump_list([{"name": t["name"], "definition": t["definition"],
                       "subtopics": [{"name": x["name"], "definition": x["definition"]} for x in t["subtopics"]]}
                      for t in topics], header)


def _hash_text(topics: list[dict]) -> str:
    """The tree as the hash has always read it (the outline of the former topic_tree.md), so moving to YAML kept every
    assignment current."""
    lines = []
    for t in topics:
        lines += ["", f"## {t['name']}"] + ([t["definition"]] if t["definition"] else [])
        lines += [f"- {s['name']}: {s['definition']}" for s in t["subtopics"]]
    return "\n".join(lines).strip() + "\n"


def tree_problems(topics: list[dict]) -> list[str]:
    """Why these topics cannot be written to the tree file and read back unchanged; empty if they can."""
    problems = []
    if len({t["name"] for t in topics}) < len(topics):
        problems.append("Two topics have the same name.")
    for t in topics:
        subs = [s["name"] for s in t["subtopics"]]
        if not t["name"]:
            problems.append("A topic has no name.")
        if not subs:
            problems.append(f"'{t['name']}' has no subtopics.")
        if "" in subs:
            problems.append(f"A subtopic of {repr(t['name']) if t['name'] else 'an unnamed topic'} has no name.")
        if len(set(subs)) < len(subs):
            problems.append(f"Two subtopics of '{t['name']}' have the same name.")
        problems += [f"'{n}' contains '{SEP.strip()}'." for n in [t["name"], *subs] if SEP.strip() in n]
    if not problems and parse_tree(format_tree(topics)) != topics:
        problems.append("The tree would not read back the same from the file.")
    return problems


def load_tree() -> list[dict] | None:
    return parse_tree(TREE_PATH.read_text(encoding="utf-8")) if TREE_PATH.exists() else None


def labels(topics: list[dict]) -> list[str]:
    """'Topic › Subtopic' for every subtopic, in tree order."""
    return [t["name"] + SEP + s["name"] for t in topics for s in t["subtopics"]]


def tree_hash(topics: list[dict]) -> str:
    """Changes whenever a name or definition changes, so step 3c knows which assignments are stale."""
    return hashlib.sha256(_hash_text(topics).encode()).hexdigest()[:12]
