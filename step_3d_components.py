"""Step 3d: Label which model components each paper works on (components.md): a main one, or none, and up to two more.

The topic tree says what a paper studies; this says which part of a model it develops, modifies, evaluates or
compares, e.g. a turbulence scheme, cloud microphysics or the dynamical core. The two are separate axes: half
of the NWP model development papers touch two or more components, and turbulence schemes also appear under
the boundary-layer and turbulence topics. Reads the title, the goal and method summaries and step 3b's method
roles. Editing components.md makes all labels stale, so the next run redoes them.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints
from tqdm import tqdm

import llm
from components import COMPONENTS_PATH, OUTPUT_DIR, components_hash, load_components
from step_3_summarize import OUTPUT_DIR as SUMMARY_DIR
from step_3b_contribution import OUTPUT_DIR as CONTRIBUTION_DIR
from step_4_embed import DOCLING_DIR, guess_title
from zotero_db import load_metadata

NONE = "None"
MAX_TOKENS = 384
LLM_CONCURRENCY = 32
ROLES = {"proposed": "new here", "modified": "modified here", "evaluated": "evaluated", "used": "used as a tool"}


def label_model(components: list[dict]) -> type[BaseModel]:
    Name = Literal[tuple(c["name"] for c in components)]

    class ComponentLabels(BaseModel):
        about: Annotated[str, StringConstraints(max_length=150)] = Field(description=(
            "Which part of a model the work develops, modifies, evaluates or compares, in a few words; "
            "'none' if it works on no model component."))
        main: Literal[(NONE, *(c["name"] for c in components))] = Field(description=(
            f"The component the work is mainly about, or '{NONE}' if it works on no model component."))
        secondary: list[Name] = Field(max_length=2, description=(
            "Up to two other components the work also substantially develops, modifies or evaluates; usually none. "
            "Empty if `main` is 'None'."))

    return ComponentLabels


def system_prompt(components: list[dict], model: type[BaseModel]) -> str:
    listing = "\n".join(f"- {c['name']}: {c['definition']}" for c in components)
    return (
        "You label a scientific work from a research library on atmospheric turbulence, boundary-layer meteorology, "
        "optical propagation and weather and climate modelling with the model components it works on.\n\n"
        "A model component is a part of a weather, climate, atmospheric or optical-turbulence model: a "
        "parameterization or scheme, a submodel, or the model's numerics. A work is about a component when it "
        "develops, modifies, evaluates, compares or tunes that part of a model, including work that derives a "
        "formula meant for models from observations (e.g. new stability functions). A work that studies a physical "
        "process without a model's representation of it (e.g. measurements of boundary-layer turbulence, theory, "
        "a large-eddy simulation used only to study the physics), measures a quantity with instruments, or designs "
        "or analyses an engineering system with standard formulas is about no component: answer "
        f"'{NONE}'. A machine-learned parameterization belongs to the component it replaces.\n\n"
        f"Components:\n{listing}\n\nThe input is the work's title, summaries of its goal and method, and the "
        "methods it names with their role in the work.\n\nFill the fields in this order:\n\n"
        + "\n\n".join(f"`{name}`: {f.description}" for name, f in model.model_fields.items()))


def paper_text(paper_id: str, summary: dict, metadata: dict) -> str:
    title = metadata.get(paper_id, {}).get("title") or guess_title(DOCLING_DIR / f"{paper_id}.json")
    text = f"Title: {title}\n\nGoal: {summary.get('goal', '')}\n\nMethod: {summary.get('method', '')}"
    path = CONTRIBUTION_DIR / f"{paper_id}.json"
    if path.exists():
        c = json.loads(path.read_text(encoding="utf-8"))
        if c["new_method"]:
            text += f"\n\nNew method: {c['new_method']}"
        if c["methods"]:
            text += "\n\nMethods: " + "; ".join(f"{m['name']} ({ROLES[m['role']]})" for m in c["methods"])
    return text


def label_paper(text: str, system: str, model: type[BaseModel]) -> BaseModel:
    return llm.parse([{"role": "system", "content": system}, {"role": "user", "content": text}], model, MAX_TOKENS)


def is_current(path: Path, version: str) -> bool:
    return path.exists() and json.loads(path.read_text(encoding="utf-8")).get("version") == version


def main(limit: int | None = None) -> None:
    components = load_components()
    if not components:
        print(f"No {COMPONENTS_PATH.name}; write one first.")
        return
    version, model = components_hash(components), label_model(components)
    system = system_prompt(components, model)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pending = [p for p in sorted(SUMMARY_DIR.glob("*.json")) if not is_current(OUTPUT_DIR / p.name, version)]
    pending = pending[:limit]
    if not pending:
        print("All papers are labelled with the current components.")
        return

    metadata = load_metadata()
    with ThreadPoolExecutor(llm.workers(LLM_CONCURRENCY)) as pool:
        futures = {
            pool.submit(label_paper, paper_text(p.stem, json.loads(p.read_text(encoding="utf-8")), metadata), system, model): p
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
    main(parser.parse_args().limit)
