"""Model components: which part of a model a paper works on (a turbulence scheme, microphysics, radiation, ...).

A second, hand-kept axis next to the topic tree: a paper studies one subject but often touches several
components, and the same component (e.g. turbulence schemes) appears under several topics. Kept in
data/curated/components.yaml, grouped by the tree's domains: a YAML list of domains, each with a name and its
components, each a name and a definition (see the file's header). A domain may have none yet. Step 3d labels every
paper with a main component (or none) and up to two more; it sees the whole list, grouped.
"""

import hashlib
import json

from .config import COMPONENTS_PATH
from .yaml_io import dump_list, load_list, text

HEADER = """\
# Model components for step 3d: which part of a model a work develops, modifies, evaluates, or compares. Not the subject
# (the topic tree) nor what the work contributes (step 3b). Grouped by the topic tree's domains; a domain may have none:
#
# - name: Atmosphere
#   components:
#   - name: Radiation
#     definition: >-
#       Shortwave and longwave radiative transfer schemes ...
#
# '>-' folds the indented lines below it into one text. The definitions are shown to the model, so say what belongs
# where. Every edit makes step 3d relabel all papers on its next run. Component names are unique across domains.
#
# Style: 'and', never '&', and the Oxford comma (a, b, and c)."""


def parse_groups(source: str) -> list[dict]:
    """[{domain, components: [{name, definition}]}] from the YAML file."""
    groups = []
    for g in load_list(source, COMPONENTS_PATH.name):
        items = g.get("components") or []
        if not isinstance(items, list) or not all(isinstance(c, dict) for c in items):
            raise ValueError(f"{COMPONENTS_PATH.name}: the components of '{text(g.get('name'))}' must be a list of names "
                             "and definitions")
        groups.append({"domain": text(g.get("name")),
                       "components": [{"name": text(c.get("name")), "definition": text(c.get("definition"))}
                                      for c in items]})
    names = [c["name"] for g in groups for c in g["components"]]
    if len(set(names)) < len(names) or "" in names or any(not g["domain"] for g in groups):
        raise ValueError(f"{COMPONENTS_PATH.name}: domain and component names must be unique and not empty")
    return groups


def flat(groups: list[dict]) -> list[dict]:
    """[{name, definition, domain}] in file order."""
    return [{**c, "domain": g["domain"]} for g in groups for c in g["components"]]


def format_groups(groups: list[dict], header: str = HEADER) -> str:
    return dump_list([{"name": g["domain"], "components": g["components"]} for g in groups], header)


def load_groups() -> list[dict] | None:
    return parse_groups(COMPONENTS_PATH.read_text(encoding="utf-8")) if COMPONENTS_PATH.exists() else None


def load_components() -> list[dict] | None:
    """Every component, [{name, definition, domain}], or None without a file."""
    groups = load_groups()
    return None if groups is None else flat(groups)


def components_hash(components: list[dict]) -> str:
    """Changes whenever a name, definition, or domain changes, so step 3d knows which labels are stale."""
    return hashlib.sha256(json.dumps(components).encode()).hexdigest()[:12]


def current_components(stored: dict[str, dict]) -> dict[str, dict]:
    """Each paper's step 3d labels (as stored, by paper id) that are for the current list: {id: {main (None: no
    component), secondary, about}}."""
    components = load_components()
    if not components:
        return {}
    version = components_hash(components)
    return {i: {"main": a["main"], "secondary": a["secondary"], "about": a["about"]}
            for i, a in stored.items() if a.get("version") == version}
