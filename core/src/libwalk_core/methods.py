"""Methods under one name each (step 3e): the method list, and each paper's methods aligned to it.

Step 3b names up to five methods per paper as the paper words them: one says 'MYNN PBL scheme', another 'MYNN turbulence
closure'. Step 3e splits each wording into the specific methods it names ('WRF with YSU and MRF schemes': WRF, YSU,
MRF), keeping a variant apart ('level 2.5'), and data/curated/methods.yaml, kept by hand, gives each method one name
and lists the other names papers use for it. Names stay as specific as the papers' (Businger-Dyer stability functions,
GraphCast), never a family ('similarity relationships'). A method no entry lists keeps the paper's own name.

Step 3e also searches each paper's text for the list's names and asks the LLM what the paper does with a method its
step 3b labels lack: uses, evaluates, modifies, proposes, or explains it (a textbook, a review), or only mentions it.

Each paper's record (data/work/3e_methods/<id>.json), as stored:
  split: [{wording (step 3b's), role, name, variant, established}]  one per method a wording names
  of:    a hash of the step 3b methods it was split from
  text:  {entry name: {role, mentions, passage, sig}}  the methods found in the text, sig the entry's when checked
  list:  the list's hash when the text was last searched

Labels are aligned at load time (align()), so an edit of the list shows without a pipeline run; step 3e redoes the
text search for the entries an edit changed.
"""

import hashlib
import json
import re

from .config import METHODS_PATH
from .yaml_io import load_list, text

KINDS = (
    "turbulence closure or boundary-layer scheme", "similarity theory or stability function",
    "other model parameterization", "optical turbulence model", "optical propagation model or theory",
    "weather or climate model", "machine learning weather or climate model",
    "machine learning architecture or algorithm", "turbulence simulation technique or code", "numerical method",
    "instrument", "measurement or retrieval technique", "dataset, reanalysis, or campaign",
    "statistical or data analysis method", "data assimilation or ensemble method", "physical theory or concept",
    "software or hardware", "not a method",
)
NOT_A_METHOD = "not a method"  # in the list so that its wordings align, but not searched in the text

# What a paper does with a method, strongest first. Step 3b gives the first four; the text search adds 'explained'
# (a textbook or review teaches it) and two that are stored but not shown: 'mentioned' and 'other meaning'.
ROLES = ("proposed", "modified", "evaluated", "used", "explained")
TEXT_ROLES = (*ROLES, "mentioned", "other meaning")
RANK = {r: i for i, r in enumerate(TEXT_ROLES)}
KIND_ACRONYMS = {"PBL", "ABL", "SBL", "CBL", "SGS", "TKE", "LSM", "NWP"}  # say what kind a method is, not which variant


def key(name: str) -> str:
    """What two spellings of one name share: case, hyphens, slashes, plurals, and an acronym in parentheses aside."""
    t = re.sub(r"[-–_/]", " ", name).casefold()
    words = re.sub(r"\s*\([^)]*\)", "", t).split()
    return " ".join(w if len(w) < 4 or w.endswith("ss") else w.removesuffix("s") for w in words) or name.casefold()


def parse_methods(source: str) -> list[dict]:
    """[{name, kind, also, search}] from the YAML file; ValueError when two entries share a name."""
    out = []
    for e in load_list(source, METHODS_PATH.name):
        also = e.get("also") or []
        if not isinstance(also, list):
            raise ValueError(f"{METHODS_PATH.name}: 'also' of '{text(e.get('name'))}' must be a list of names")
        kind = text(e.get("kind"))
        if kind and kind not in KINDS:
            raise ValueError(f"{METHODS_PATH.name}: '{text(e.get('name'))}' has the kind '{kind}', which is not one of: "
                             + ", ".join(KINDS))
        out.append({"name": text(e.get("name")), "kind": kind, "also": [text(a) for a in also if text(a)],
                     "search": e.get("search", True) is not False})
    owner: dict[str, str] = {}
    for e in out:
        if not e["name"]:
            raise ValueError(f"{METHODS_PATH.name}: every entry needs a name")
        for form in dict.fromkeys(key(f) for f in (e["name"], *e["also"])):
            if owner.setdefault(form, e["name"]) != e["name"]:
                raise ValueError(f"{METHODS_PATH.name}: '{form}' is a name of both '{owner[form]}' and '{e['name']}'")
    return out


def load_methods() -> list[dict] | None:
    return parse_methods(METHODS_PATH.read_text(encoding="utf-8")) if METHODS_PATH.exists() else None


def entry_sig(entry: dict) -> str:
    """Changes when what the text search looks for changes."""
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:12]


def list_hash(methods: list[dict]) -> str:
    return hashlib.sha256(json.dumps(methods, sort_keys=True).encode()).hexdigest()[:12]


def index(methods: list[dict]) -> dict[str, dict]:
    """key() of every name and other name -> its entry."""
    return {key(f): e for e in methods for f in (e["name"], *e["also"])}


def name_variant(name: str, entry_name: str) -> str:
    """What a name adds to its entry's name when that is a variant: a level or version, a number, or an acronym
    ('Mellor-Yamada level 2.5' under 'Mellor-Yamada': 'level 2.5'; 'WRF-ARW' under 'WRF': 'ARW'). '' when it adds
    nothing, or only words ('planar fit algorithm' under 'planar fit', 'MYNN PBL scheme' under 'MYNN')."""
    words, base = re.split(r"[\s\-–_/]+", name.strip()), key(entry_name).split()
    if key(name) == key(entry_name) or not key(name).startswith(" ".join(base) + " "):
        return ""
    rest = words[len(base):]
    acronym = len(rest) == 1 and re.fullmatch(r"[A-Z]{2,}", rest[0]) and rest[0] not in KIND_ACRONYMS
    return " ".join(rest) if acronym or any(re.search(r"\d", w) for w in rest) else ""


def align(record: dict | None, methods: list[dict] | None) -> list[dict]:
    """A paper's methods under the list's names, strongest role first: [{name, variant, role, kind, listed, source,
    wordings (step 3b's, source '3b') or passage (source 'text')}]. Two wordings of one method become one label with
    the stronger role; text answers count only for entries still in the list and roles shown (ROLES). A level or
    version in the paper's name of an entry ('Mellor-Yamada level 2.5' under 'Mellor-Yamada') goes to the variant."""
    if not record:
        return []
    idx = index(methods or [])
    by_name = {e["name"]: e for e in methods or []}
    out: dict[str, dict] = {}
    for s in record.get("split", []):
        e = idx.get(key(s["name"]))
        name = e["name"] if e else s["name"]
        m = out.setdefault(name, {"name": name, "variant": "", "role": s["role"], "kind": e["kind"] if e else "",
                                   "listed": bool(e), "source": "3b", "wordings": []})
        if RANK[s["role"]] < RANK[m["role"]]:
            m["role"] = s["role"]
        for v in (name_variant(s["name"], name) if e else "", s["variant"]):
            if v and v not in m["variant"].split("; "):
                m["variant"] = "; ".join(filter(None, [m["variant"], v]))
        if s["wording"] not in m["wordings"]:
            m["wordings"].append(s["wording"])
    for name, a in (record.get("text") or {}).items():
        e = by_name.get(name)
        if e and e["kind"] != NOT_A_METHOD and a["role"] in ROLES and name not in out:
            out[name] = {"name": name, "variant": "", "role": a["role"], "kind": e["kind"], "listed": True,
                         "source": "text", "passage": a["passage"]}
    return sorted(out.values(), key=lambda m: (RANK[m["role"]], m["name"].casefold()))


def current_methods(records: dict[str, dict]) -> dict[str, list[dict]]:
    """Each paper's aligned methods (align()) by paper id, under the current list."""
    methods = load_methods()
    return {i: align(r, methods) for i, r in records.items()}
