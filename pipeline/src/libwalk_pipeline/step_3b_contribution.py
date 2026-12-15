"""Step 3b: Label what each paper contributes: a new method or not, and the kind of knowledge it adds.

The facet summaries cannot carry this: they describe a method the same way whether the paper
proposes it or only uses it, and bge-m3 scores "we propose a parameterization of X" and "we use a
parameterization of X" closer than two proposals on different topics. So Qwen labels it separately,
from the start and the end of the paper (abstract, introduction, conclusions), where authors state
their contribution. Checked by hand on 50 papers: the new-method answer matched on 17 of 18
typical papers and 39 of 45 including hard ones; classic papers that present a new scheme as a
test against data are still missed sometimes.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Annotated, Literal

from libwalk_core.config import CONTRIBUTION_DIR as OUTPUT_DIR, TEXT_DIR as INPUT_DIR
from pydantic import BaseModel, Field, StringConstraints
from tqdm import tqdm

from libwalk_core import llm
from .paper_text import TooLittleText, cut_tokens, paper_body

# Of the (already truncated) paper, keep this many tokens from the start and from the end. The full
# text gave the same labels on 96 of 100 papers, at four times the cost.
EXCERPT_HEAD = 4500
EXCERPT_TAIL = 1500
MAX_TOKENS = 2048
LLM_CONCURRENCY = 32

# 'case' (findings about one site or event) is merged into 'understanding' in step 4; asking for it
# separately kept evaluation papers out of 'understanding'.
Knowledge = Literal["methods", "understanding", "case", "data", "review", "documentation", "other"]


class MethodRole(BaseModel):
    name: Annotated[str, StringConstraints(max_length=80)]
    role: Literal["proposed", "modified", "evaluated", "used"]


class Contribution(BaseModel):
    evidence: Annotated[str, StringConstraints(max_length=400)] = Field(description=(
        "The sentence(s) where the text states its aim or contribution, quoted verbatim, at most two "
        "sentences. Empty if none."))
    new_method: Annotated[str, StringConstraints(max_length=200)] = Field(description=(
        "What new or substantially modified method the work contributes for others to reuse, in a few "
        "words (e.g. 'nonlocal PBL diffusion scheme for the MRF model', 'stability functions for "
        "momentum and heat in the surface layer', 'shear-based coefficients for the dissipation rate'). "
        "Empty if it contributes none."))
    method_is_main: bool = Field(description=(
        "True if that new method is the work's main contribution; false if the work is mainly about "
        "something else (or contributes no method)."))
    knowledge: Knowledge = Field(description="The main kind of knowledge the work adds (see the definitions).")
    methods: list[MethodRole] = Field(max_length=5, description=(
        "The main methods, models, parameterizations, schemes, instruments or algorithms, a few words "
        "each, with the work's role for each: 'proposed' (new in this work), 'modified' (an existing "
        "one substantially changed or extended here), 'evaluated' (an existing one assessed or "
        "compared), 'used' (an existing one used as a tool). Consistent with new_method."))


SYSTEM_PROMPT = """\
You characterize the contribution of a scientific work in atmospheric science, turbulence, optical \
propagation or weather/climate machine learning. The input is the start and end of the work's text.

1. Does the work contribute a new or substantially modified method that others can reuse? Methods \
include parameterizations, closures, schemes, formulas, similarity or stability functions, fitted \
coefficients and empirical relationships meant for reuse, models, codes, algorithms, retrievals, \
instruments and measurement or data-processing techniques.
- Judge by what the work delivers to the field, not by how it describes itself. Papers often \
present a new scheme as "testing", "evaluating" or "a simulation of" a data set, or derive new \
coefficients or functional forms in what they call an analysis. These contribute a method.
- If you recognize the work and know what it introduced (for example a scheme or relationship that \
was later named after it or became standard), use that knowledge.
- Using an existing method, tuning it for one case, or comparing existing methods is not \
contributing one.

2. What kind of knowledge does the work mainly add (for a work whose main contribution is a new \
method, the kind its results add besides the method)?
- methods: how well existing methods, models, parameterizations or instruments work (evaluation, \
comparison, validation, sensitivity, error analysis).
- understanding: general understanding the field builds on: physical relationships, mechanisms, \
scaling, principles or theory that hold beyond one site, event or setup.
- case: findings about a specific site, region, event, period, climate or application.
- data: a new dataset, field campaign or measurement record and its description.
- review: a review, textbook, tutorial, lecture notes or perspective.
- documentation: a manual, user or software guide, or technical documentation of an instrument or code.
- other: anything else, e.g. work outside these fields.

Fill the fields in this order:

""" + "\n\n".join(f"`{name}`: {f.description}" for name, f in Contribution.model_fields.items()) + "\n\n" + llm.STYLE


def excerpt(text_path: Path) -> str:
    return cut_tokens(paper_body(text_path), EXCERPT_HEAD + EXCERPT_TAIL,
                      EXCERPT_HEAD / (EXCERPT_HEAD + EXCERPT_TAIL))


def label_paper(text_path: Path) -> Contribution:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": excerpt(text_path)}]
    return llm.parse(messages, Contribution, MAX_TOKENS)


def main(limit: int | None = None) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pending = [p for p in sorted(INPUT_DIR.glob("*.json")) if not (OUTPUT_DIR / f"{p.stem}.json").exists()]
    pending = pending[:limit]
    if not pending:
        print("No new papers to label.")
        return

    with ThreadPoolExecutor(llm.workers(LLM_CONCURRENCY)) as pool:
        futures = {pool.submit(label_paper, p): p for p in pending}
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Labelling contributions", unit="paper"):
            text_path = futures[fut]
            try:
                label = fut.result()
            except TooLittleText as exc:
                tqdm.write(f"SKIPPED {text_path.name}: {exc}")
                continue
            except Exception as exc:
                tqdm.write(f"FAILED {text_path.name}: {exc}")
                continue
            (OUTPUT_DIR / f"{text_path.stem}.json").write_text(label.model_dump_json(indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="label at most this many pending papers")
    main(parser.parse_args().limit)
