"""Model components: which part of a model a paper works on (a turbulence scheme, microphysics, radiation, ...).

A second, hand-kept axis next to the topic tree: a paper studies one subject but often touches several
components, and the same component (e.g. turbulence schemes) appears under several topics. Kept in
data/components.yaml, a YAML list of components, each a name and a definition (see the file's header); step 3d labels
every paper with a main component (or none) and up to two more.
"""

import hashlib
import json

from config import COMPONENT_DIR as OUTPUT_DIR, COMPONENTS_PATH
from yaml_io import dump_list, load_list, text


def parse_components(source: str) -> list[dict]:
    """[{name, definition}] from the YAML list."""
    out = [{"name": text(c.get("name")), "definition": text(c.get("definition"))}
           for c in load_list(source, COMPONENTS_PATH.name)]
    names = [c["name"] for c in out]
    if len(set(names)) < len(names) or "" in names:
        raise ValueError(f"{COMPONENTS_PATH.name}: component names must be unique and not empty")
    return out


def format_components(components: list[dict], header: str = "") -> str:
    return dump_list([{"name": c["name"], "definition": c["definition"]} for c in components], header)


def load_components() -> list[dict] | None:
    return parse_components(COMPONENTS_PATH.read_text(encoding="utf-8")) if COMPONENTS_PATH.exists() else None


def components_hash(components: list[dict]) -> str:
    """Changes whenever a name or definition changes, so step 3d knows which labels are stale."""
    return hashlib.sha256(json.dumps(components).encode()).hexdigest()[:12]


def current_components() -> dict[str, dict]:
    """Each paper's step 3d labels for the current list: {id: {main (None: no component), secondary, about}}."""
    components = load_components()
    if not components or not OUTPUT_DIR.exists():
        return {}
    version, out = components_hash(components), {}
    for p in OUTPUT_DIR.glob("*.json"):
        a = json.loads(p.read_text(encoding="utf-8"))
        if a.get("version") == version:
            out[p.stem] = {"main": a["main"], "secondary": a["secondary"], "about": a["about"]}
    return out
