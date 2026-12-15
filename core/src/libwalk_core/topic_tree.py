"""The library's topic tree, kept by hand in data/curated/topic_tree.yaml: domains, their topics, and the topics'
subtopics.

Format: a YAML list of domains, each with a name, a definition, and its topics; each topic with a name, a definition,
and its subtopics; each subtopic with a name and a definition (see TREE_HEADER). Every node can have a `short` name for
the app's tags; it is display only: labels, the LLM, Zotero, and the hash use the full names.

Step 3c gives each paper one primary subtopic and up to three tags, each a node at any level (a domain, a topic, or a
subtopic), like Zotero collections. Nodes are named by their path: 'Domain', 'Domain › Topic', and
'Domain › Topic › Subtopic'. The domain and topic of a paper follow from its primary subtopic. Topic names are unique
across domains, subtopic names within their topic.
"""

import hashlib
import json

from .config import TOPIC_TREE_PATH as TREE_PATH
from .yaml_io import dump_list, load_list, text as _text

SEP = " › "
TREE_HEADER = """\
# Topic tree for step 3c: research subjects, what a paper studies (not how, nor what it contributes), in three levels.
# A list of domains, each with a name, a definition, and its topics; each topic with a name, a definition, and its
# subtopics (each a name and a definition):
#
# - name: Atmosphere
#   definition: >-
#     The atmosphere as the object of study ...
#   topics:
#   - name: Optical Turbulence
#     definition: >-
#       Atmospheric turbulence as it affects light ...
#     subtopics:
#     - name: Cn2 Profile Estimation
#       definition: >-
#         Vertical profiles of Cn2 ...
#
# '>-' folds the indented lines below it into one text. The definitions are shown to the model, so say what belongs
# where. Every edit makes step 3c reassign all papers on its next run.
#
# Optional `short: ABL` after a name: shown on the app's tags (the full name on hover). Display only: it does not
# reach the LLM, Zotero, or the labels, and changing it reassigns nothing.
#
# Style: 'and', never '&', and the Oxford comma (a, b, and c)."""


def parse_tree(source: str) -> list[dict]:
    """[{name, short, definition, topics: [{name, short, definition, subtopics: [{name, short, definition}]}]}] from the
    YAML file ('' for no short name)."""
    domains = []
    for d in load_list(source, TREE_PATH.name):
        topics = []
        for t in _children(d, "topics", "domain"):
            topics.append({**_node(t), "subtopics": [_node(s) for s in _children(t, "subtopics", "topic")]})
        domains.append({**_node(d), "topics": topics})
    topic_names = [t["name"] for d in domains for t in d["topics"]]
    if len(set(topic_names)) < len(topic_names):
        raise ValueError(f"Topic names in {TREE_PATH.name} must be unique across domains")
    for d in domains:
        for t in d["topics"]:
            names = [s["name"] for s in t["subtopics"]]
            if len(set(names)) < len(names):
                raise ValueError(f"Subtopic names under '{t['name']}' in {TREE_PATH.name} must be unique")
    return domains


def _children(x: dict, key: str, kind: str) -> list[dict]:
    items = x.get(key) or []
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        raise ValueError(f"The {kind} '{_text(x.get('name'))}' in {TREE_PATH.name} needs {key}: a list of names and "
                         "definitions")
    return items


def format_tree(domains: list[dict], header: str = "") -> str:
    """The YAML file: one block per domain, separated by blank lines."""
    return dump_list([{**_entry(d), "topics": [{**_entry(t), "subtopics": [_entry(s) for s in t["subtopics"]]}
                                               for t in d["topics"]]} for d in domains], header)


def _node(x: dict) -> dict:
    return {"name": _text(x.get("name")), "short": _text(x.get("short")), "definition": _text(x.get("definition"))}


def _entry(x: dict) -> dict:
    """A node's lines in the file: the short name only if it has one."""
    return {"name": x["name"], **({"short": x["short"]} if x.get("short") else {}), "definition": x["definition"]}


def load_tree() -> list[dict] | None:
    return parse_tree(TREE_PATH.read_text(encoding="utf-8")) if TREE_PATH.exists() else None


def labels(domains: list[dict]) -> list[str]:
    """'Domain › Topic › Subtopic' for every subtopic, in tree order: what a primary can be."""
    return [SEP.join((d["name"], t["name"], s["name"])) for d in domains for t in d["topics"] for s in t["subtopics"]]


def nodes(domains: list[dict]) -> list[str]:
    """Every node's path, domains, topics, and subtopics, in tree order: what a tag can be."""
    out = []
    for d in domains:
        out.append(d["name"])
        for t in d["topics"]:
            out.append(d["name"] + SEP + t["name"])
            out += [SEP.join((d["name"], t["name"], s["name"])) for s in t["subtopics"]]
    return out


def tree_hash(domains: list[dict]) -> str:
    """Changes whenever a name or definition changes (not a short name), so step 3c knows which assignments are stale."""
    plain = [[d["name"], d["definition"], [[t["name"], t["definition"], [[s["name"], s["definition"]]
                                                                          for s in t["subtopics"]]]
                                           for t in d["topics"]]] for d in domains]
    return hashlib.sha256(json.dumps(plain).encode()).hexdigest()[:12]
