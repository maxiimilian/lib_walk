"""Step 3d: Label which model components each paper works on (components.yaml): a main one, or none, and up to two more.

The topic tree says what a paper studies; this says which part of a model it develops, modifies, evaluates or
compares, e.g. a turbulence scheme, cloud microphysics or the dynamical core. The two are separate axes: half
of the NWP model development papers touch two or more components, and turbulence schemes also appear under
the boundary-layer and turbulence topics. Reads the title, the goal and method summaries and the methods with their
roles (step 3b's, under step 3e's aligned names). The list is grouped by the topic tree's domains (a domain may have
none yet), and the LLM sees it grouped; it also names a component the list lacks, if the work develops one
(`missing`, kept for curating the list). Editing components.yaml makes all labels stale, so the next run redoes them.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from tqdm import tqdm

from libwalk_core.components import COMPONENTS_PATH, components_hash, flat, load_groups
from libwalk_core.config import COMPONENT_DIR as OUTPUT_DIR, CONTRIBUTION_DIR, METHOD_DIR, SUMMARY_DIR, TEXT_DIR
from libwalk_core import llm
from libwalk_core.methods import align, load_methods
from .ignored import papers_in
from .paper_text import guess_title


def read_record(paper_id: str) -> dict | None:
    path = METHOD_DIR / f"{paper_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
from .zotero_db import load_metadata

NONE = "None"
MAX_TOKENS = 384
LLM_CONCURRENCY = 96  # capped by the LLM's own concurrency (llm.workers)
ROLES = {"proposed": "new here", "modified": "modified here", "evaluated": "evaluated", "used": "used as a tool"}


def label_model(components: list[dict]) -> type[BaseModel]:
    names = [c["name"] for c in components]
    Name = Literal[tuple(names)] if names else str

    class ComponentLabels(BaseModel):
        about: llm.short(150) = Field(description=(
            "Which part of a model the work develops, modifies, evaluates or compares, in a few words; "
            "'none' if it works on no model component."))
        main: Literal[(NONE, *names)] = Field(description=(
            f"The component the work is mainly about, or '{NONE}' if it works on no model component."))
        secondary: list[Name] = Field(max_length=2, description=(
            "Up to two other components the work also substantially develops, modifies or evaluates; usually none. "
            "Empty if `main` is 'None'."))
        missing: llm.short(80) = Field(description=(
            "If the work develops, modifies, or evaluates a part of a model that no component above covers, a short "
            "name for that component; otherwise empty."))

    return ComponentLabels


def system_prompt(groups: list[dict], model: type[BaseModel]) -> str:
    listing = "\n".join(f"{g['domain']}:\n" + ("\n".join(f"- {c['name']}: {c['definition']}" for c in g["components"])
                                                or "  (none yet)") for g in groups)
    return (
        "You label a scientific work from a research library on the atmosphere (boundary layer, turbulence, optical "
        "turbulence, weather, and climate), optics, and space with the model components it works on.\n\n"
        "A model component is a part of a model: a parameterization or scheme, a submodel, or the model's numerics, "
        "in a weather, climate, or atmospheric model or another model of the domains below. A work is about a "
        "component when it develops, modifies, evaluates, compares, or tunes that part of a model, including work "
        "that derives a formula meant for models from observations (e.g. new stability functions). A work that "
        "studies a physical process without a model's representation of it (e.g. measurements of boundary-layer "
        "turbulence, theory, or a large-eddy simulation used only to study the physics), measures a quantity with "
        "instruments, or designs or analyses an engineering system with standard formulas is about no component: "
        f"answer '{NONE}'. A machine-learned parameterization belongs to the component it replaces.\n\n"
        f"Components, grouped by domain:\n{listing}\n\nThe input is the work's title, summaries of its goal and "
        "method, and the methods it names with their role in the work.\n\nFill the fields in this order:\n\n"
        + "\n\n".join(f"`{name}`: {f.description}" for name, f in model.model_fields.items())
        + "\n\n" + llm.STYLE)


def paper_text(paper_id: str, summary: dict, metadata: dict, methods: list[dict] | None) -> str:
    """The title, goal and method summaries, step 3b's new method, and the paper's methods: aligned (step 3e, those
    of step 3b's labels; not those found in the text, which are fewer for older papers) or else as step 3b wrote them."""
    title = metadata.get(paper_id, {}).get("title") or guess_title(TEXT_DIR / f"{paper_id}.json")
    text = f"Title: {title}\n\nGoal: {summary.get('goal', '')}\n\nMethod: {summary.get('method', '')}"
    path = CONTRIBUTION_DIR / f"{paper_id}.json"
    if path.exists():
        c = json.loads(path.read_text(encoding="utf-8"))
        if c["new_method"]:
            text += f"\n\nNew method: {c['new_method']}"
        named = [{"name": m["name"] + (f" ({m['variant']})" if m["variant"] else ""), "role": m["role"]}
                 for m in methods or [] if m["source"] == "3b"] or c["methods"]
        if named:
            text += "\n\nMethods: " + "; ".join(f"{m['name']} ({ROLES[m['role']]})" for m in named)
    return text


def label_paper(text: str, system: str, model: type[BaseModel]) -> BaseModel:
    return llm.parse([{"role": "system", "content": system}, {"role": "user", "content": text}], model, MAX_TOKENS)


def is_current(path: Path, version: str) -> bool:
    return path.exists() and json.loads(path.read_text(encoding="utf-8")).get("version") == version


def main(limit: int | None = None, redo: bool = False) -> None:
    groups = load_groups()
    if not groups:
        print(f"No {COMPONENTS_PATH.name}; write one first.")
        return
    components = flat(groups)
    version, model = components_hash(components), label_model(components)
    system = system_prompt(groups, model)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pending = [p for p in papers_in(SUMMARY_DIR) if redo or not is_current(OUTPUT_DIR / p.name, version)]
    pending = pending[:limit]
    if not pending:
        print("All papers are labelled with the current components.")
        return

    metadata = load_metadata()
    methods = load_methods()
    with ThreadPoolExecutor(llm.workers(LLM_CONCURRENCY)) as pool:
        futures = {
            pool.submit(label_paper, paper_text(p.stem, json.loads(p.read_text(encoding="utf-8")), metadata,
                                                align(read_record(p.stem), methods) if methods else None),
                        system, model): p
            for p in pending
        }
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Labelling components", unit="paper"):
            path = futures[fut]
            try:
                r = fut.result().model_dump()
            except Exception as exc:
                tqdm.write(f"FAILED {path.name}: {exc}")
                continue
            main_ = None if r["main"] == NONE else r["main"]
            secondary = [s for s in dict.fromkeys(r["secondary"]) if s != main_] if main_ else []
            record = {"version": version, "about": r["about"], "main": main_, "secondary": secondary}
            (OUTPUT_DIR / path.name).write_text(json.dumps(record, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="label at most this many pending papers")
    parser.add_argument("--redo", action="store_true", help="label every paper again, also those with current labels")
    args = parser.parse_args()
    main(args.limit, args.redo)
