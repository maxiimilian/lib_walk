"""The library as step 4 and the servers see it: the summary facets, a paper's text per facet, and its labels.

load_library() is papers.json (step 4) with each paper's topic under the current tree's names (subtopic renames since
step 3c ran are applied), its model components (step 3d, current list only), and its methods (step 3e, under the
current method list's names). The UI server and the MCP server both read it from the bundle, the pipeline from its own
directories, so all show the same topics.
"""

import json
import re

from pathlib import Path

from .components import current_components
from .config import RENAMES_PATH
from .methods import current_methods
from .topic_tree import SEP, labels, load_tree, nodes

# `datasets` is a list of names and empty when a paper names none; those papers are left out of it.
FACETS = ("goal", "method", "datasets", "data_and_regime", "findings")
FACET_NAMES = {"goal": "Goal", "method": "Method", "datasets": "Datasets", "data_and_regime": "Data and regime",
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
    """What a paper contributes: step 3b's new method and the other methods it proposes or modifies, by their aligned
    names (step 3e, `methods`; step 3b's own wordings while a paper has none), '' for none. Embedded for search apart
    from the facets: bge-m3 hardly tells proposing a method from using it, so a method summary matches papers that use
    a method as well as those that propose it."""
    c = paper.get("contribution")
    if not c:
        return ""
    named = c["new_method"].lower()
    methods = paper.get("methods") or [{"name": m["name"], "variant": "", "role": m["role"]} for m in c["methods"]]
    roles = {r: [m["name"] + (f" ({m['variant']})" if m["variant"] else "") for m in methods
                 if m["role"] == r and m["name"].lower() not in named]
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
def read_labels(directory: Path) -> dict[str, dict]:
    """A step's labels as stored, one JSON file per paper (steps 3c and 3d), by paper id."""
    if not directory.exists():
        return {}
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*.json"))}


def load_renames() -> dict[str, dict[str, str]]:
    """{assignment tree version: {label then: label now}}, kept by hand in data/curated/renames.json."""
    return json.loads(RENAMES_PATH.read_text(encoding="utf-8")) if RENAMES_PATH.exists() else {}


def current_topics(assignments: dict[str, dict]) -> dict[str, dict]:
    """Each paper's step 3c assignment under the names of the current tree: {domain, topic ('Domain › Topic'), subtopic
    (its primary, 'Domain › Topic › Subtopic'), tags (nodes at any level), subject, time, fit}. Renames since step 3c ran
    are applied (renames.json, by assignment tree version, {path then: path now}); a primary the tree no longer has
    drops the paper (not assigned), a tag it no longer has drops the tag. Assignments from before the tree had domains
    (no `primary`) are not assigned."""
    tree = load_tree() or []
    primaries, valid, renames, out = set(labels(tree)), set(nodes(tree)), load_renames(), {}
    for i, a in assignments.items():
        if "primary" not in a:
            continue
        now = renames.get(a["tree"], {})
        primary = now.get(a["primary"], a["primary"])
        if primary not in primaries:
            continue
        domain, topic, _ = primary.split(SEP)
        tags = [x for x in dict.fromkeys(now.get(t, t) for t in a["tags"]) if x in valid and x != primary]
        out[i] = {"domain": domain, "topic": domain + SEP + topic, "subtopic": primary, "tags": tags,
                  "subject": a["subject"], "time": a.get("time", ""), "fit": a["fit"]}
    return out


def load_library(papers: dict[str, dict], assignments: dict[str, dict], component_labels: dict[str, dict],
                 method_records: dict[str, dict] | None = None) -> dict:
    """papers.json with current topics (step 3c's assignments), model components (step 3d's labels), and methods
    (step 3e's records, aligned to the current method list)."""
    topics, components = current_topics(assignments), current_components(component_labels)
    methods = current_methods(method_records or {})
    for i, p in papers.items():
        p["topic"] = topics.get(i)
        p["component"] = components.get(i)
        p["methods"] = methods.get(i, [])
    return papers
