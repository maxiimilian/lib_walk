"""The library as step 4 and the servers see it: the summary facets, a paper's text per facet, and its labels.

load_library() is papers.json (step 4) with each paper's topic under the current tree's names (renames made in the
tree editor since step 3c ran are applied) and its model components (step 3d, current list only). The UI server and
the MCP server both read it, so they show the same topics.
"""

import json
import re

from components import current_components
from config import PAPERS_PATH, RENAMES_PATH, TOPIC_DIR
from topic_tree import SEP, labels, load_tree

# `datasets` is a list of names and empty when a paper names none; those papers are left out of it.
FACETS = ("goal", "method", "datasets", "data_and_regime", "findings")
FACET_NAMES = {"goal": "Goal", "method": "Method", "datasets": "Datasets", "data_and_regime": "Data & regime",
               "findings": "Findings"}
# Vocabulary facets from step 2 that describe each summary facet (cluster terms).
FACET_TERMS = {
    "goal": ("goals",),
    "method": ("methods",),
    "datasets": ("data_regimes",),
    "data_and_regime": ("data_regimes",),
    "findings": ("goals", "methods", "data_regimes"),
}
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


def facet_text(paper: dict, facet: str) -> str:
    value = paper.get(facet, "")
    return "; ".join(value) if isinstance(value, list) else value


def contribution_text(paper: dict) -> str:
    """What a paper contributes, from step 3b: its new method and the other methods it proposes or modifies ('' for
    none). Embedded for search apart from the facets: bge-m3 hardly tells proposing a method from using it, so a
    method summary matches papers that use a method as well as those that propose it."""
    c = paper.get("contribution")
    if not c:
        return ""
    named = c["new_method"].lower()
    roles = {r: [m["name"] for m in c["methods"] if m["role"] == r and m["name"].lower() not in named]
             for r in ("proposed", "modified")}
    return ". ".join([c["new_method"]] * bool(c["new_method"])
                     + [f"{verb} {', '.join(roles[r])}" for r, verb in (("proposed", "Proposes"), ("modified", "Modifies"))
                        if roles[r]])


def in_facet(paper: dict, facet: str) -> bool:
    if facet == "findings" and paper.get("item_type") in NO_FINDINGS_TYPES:
        return False
    text = facet_text(paper, facet)
    return bool(text) and not (len(text) < PLACEHOLDER_MAX_CHARS and PLACEHOLDER_RE.search(text))


def facet_terms(paper: dict, facet: str) -> list[str]:
    """The paper's vocabulary terms that describe this facet."""
    return [t for vf in FACET_TERMS[facet] for t in paper["terms"][vf]]


def byline(p: dict) -> str:
    """'Smith, Jones et al. (2021)' from the Zotero metadata."""
    authors = p.get("authors") or []
    names = ", ".join(authors[:2]) + (" et al." if len(authors) > 2 else "")
    year = f" ({p['year']})" if p.get("year") else ""
    return (names + year).strip()


# ---------- topics under the current tree's names ----------
def read_assignments(ids=None) -> dict[str, dict]:
    """Step 3c's assignments as stored, with the labels of the tree each was made with."""
    if not TOPIC_DIR.exists():
        return {}
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(TOPIC_DIR.glob("*.json"))
            if path.name != RENAMES_PATH.name and (ids is None or path.stem in ids)}


def load_renames() -> dict[str, dict[str, str]]:
    """{assignment tree version: {label then: label now}}, written by the tree editor."""
    return json.loads(RENAMES_PATH.read_text(encoding="utf-8")) if RENAMES_PATH.exists() else {}


def current_topics(ids=None) -> dict[str, dict]:
    """Each paper's step 3c assignment under the names of the current tree: renames made in the tree editor since
    step 3c ran are applied, and subtopics the tree no longer has are dropped."""
    valid, renames, out = set(labels(load_tree() or [])), load_renames(), {}
    for i, a in read_assignments(ids).items():
        now = renames.get(a["tree"], {})
        sub = now.get(a["subtopic"], a["subtopic"])
        if sub in valid:
            out[i] = {"topic": sub.split(SEP)[0], "subject": a["subject"], "subtopic": sub, "fit": a["fit"],
                      "secondary": [x for x in (now.get(t, t) for t in a["secondary"]) if x in valid]}
    return out


def load_library() -> dict[str, dict]:
    """papers.json with current topics and model components; restart a server after rerunning step 3c, 3d or 4."""
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    topics, components = current_topics(papers), current_components()
    for i, p in papers.items():
        p["topic"] = topics.get(i)
        p["component"] = components.get(i)
    return papers
