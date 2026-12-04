"""Step 3: Summarize each DoclingDocument JSON into facet-separated fields using vocabulary.json."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
from typing import Annotated

from docling_core.types.doc import DoclingDocument
from openai import OpenAI
from pydantic import BaseModel, Field, StringConstraints
from tqdm import tqdm
from transformers import AutoTokenizer

from step_2_build_vocab import CACHE_PATH, VOCAB_PATH, norm

INPUT_DIR = Path("data/2_lib_json")
OUTPUT_DIR = Path("data/4_summaries")

LLM_URL = "http://localhost:8001/v1"  # start_vllm_qwen.sh
MODEL = "qwen3.8-27b"
TOKENIZER = "Qwen/Qwen3.8-27B-FP8"
SAVE_REASONING = False  # Set True if you want to inspect the scratchpad later

# Must fit --max-model-len in start_vllm_qwen.sh together with the system prompt and the answer.
MAX_PAPER_TOKENS = 24_000
HEAD_FRACTION = 0.75  # Of a truncated paper, keep this share from the start and the rest from the end
MAX_TOKENS = 3072     # Per summary
MAX_DATASETS = 8      # Caps the list so constrained decoding cannot run on forever
MAX_DATASET_CHARS = 80  # Per dataset name; keeps the model from writing its deliberation into the list
LLM_CONCURRENCY = 32  # Requests in flight; vLLM batches them on the GPUs

client = OpenAI(base_url=LLM_URL, api_key="not-needed", max_retries=3, timeout=1200)
tokenizer = AutoTokenizer.from_pretrained(TOKENIZER)

REF_HEADING_RE = re.compile(
    r"(?im)^#{1,3}\s+(?:[\dA-Z]+(?:\.\d+)*\.?\s+)?"
    r"(references?(?: and notes)?|bibliography|works cited|literature cited)\s*:?\s*$"
)
FACET_LABELS = {"goals": "goal", "methods": "method", "data_regimes": "data/regime"}


class PaperSummary(BaseModel):
    reasoning: str = Field(
        description=(
            "Brief scratchpad before writing summaries:\n"
            "1. Vocab mapping: paper terms that are listed aliases -> their canonical terms.\n"
            "2. Core problem/target (no method).\n"
            "3. Core technical mechanism (no domain/dataset names).\n"
            "4. Data sources, scales, and test regimes.\n"
            "5. Quantitative outcomes, baseline comparisons, and limitations."
        )
    )
    goal: str = Field(
        description=(
            "1-2 sentences on the target quantity, phenomenon, or knowledge gap. Lead with the target "
            "itself, e.g. 'Sensible heat fluxes from different scintillometer types disagree by unknown "
            "amounts, which limits km-scale flux estimates.' or 'Why extended self-similarity breaks down "
            "in boundary-layer turbulence.' "
            "Do NOT mention the proposed algorithm, model architecture, or final results."
        )
    )
    method: str = Field(
        description=(
            "2-3 sentences describing the mathematical, algorithmic, or modeling approach "
            "(architecture, solver, optimization, or physics coupling). Make the technique the "
            "grammatical subject, e.g. 'A mass-flux scheme derives entrainment and detrainment from ...'. "
            "Keep it domain-agnostic: do NOT mention specific geographic sites, dataset names, or "
            "performance metrics."
        )
    )
    datasets: list[Annotated[str, StringConstraints(max_length=MAX_DATASET_CHARS)]] = Field(
        max_length=MAX_DATASETS,
        description=(
            "Datasets, field campaigns, benchmarks, reanalyses, observation networks, or reference "
            "simulation cases that the text names explicitly and uses, a few words each, e.g. "
            "'ERA5 reanalysis', 'CASES-99 field campaign', 'GABLS1 intercomparison case', "
            "'WeatherBench 2'. Most important first; use an empty list if none is named. Do NOT list "
            "generic descriptions ('sonic anemometer measurements', 'LES output'), earlier studies "
            "cited by author ('Smith et al. (1970) data'), instruments, computers, software, "
            "standards, or funding programmes."
        ),
    )
    data_and_regime: str = Field(
        description=(
            "2-3 sentences characterizing the kind of data, the experimental/simulation setup, "
            "spatial/temporal scales, and physical or operational regimes evaluated. Lead with the data "
            "or setup, e.g. 'Scintillometer measurements over 635 m transects above irrigated cropland, "
            "in unstable daytime conditions.' "
            "Do NOT name specific datasets or campaigns (they go in `datasets`), and do NOT describe "
            "the model architecture or accuracy results."
        )
    )
    findings: str = Field(
        description=(
            "2-3 sentences reporting main quantitative outcomes, performance relative to baselines, "
            "discovered relationships, and failure modes or trade-offs. Lead with the result, e.g. "
            "'Boundary-layer scintillometers agree within 3%, while the large-aperture scintillometer "
            "reads over 20% higher.' "
            "Do NOT restate the problem setup or explain how the method works."
        )
    )


# vLLM enforces the JSON schema while decoding but does not show it to the model,
# so the field instructions have to be in the prompt.
FIELD_BLOCK = "\n\n".join(f"`{name}`: {f.description}" for name, f in PaperSummary.model_fields.items())

SYSTEM_TEMPLATE = """\
You are a scientific information extractor producing facet-separated summaries for semantic clustering.

Rules:
1. Ground every statement strictly in the provided text.
2. Where the text uses a term listed as an alias in the Controlled Vocabulary below, write its canonical term instead. Never replace a term with a broader, narrower, or merely related entry: if no entry names exactly the same concept, keep the paper's own, most specific term.
3. Write out acronyms with the acronym in parentheses, e.g. 'large-eddy simulation (LES)', never a bare 'LES'. Do the same for symbols that name a quantity, e.g. 'refractive index structure parameter (Cn2)'.
4. Write in direct, declarative prose about the subject matter. Never refer to the paper, its authors, or the work itself: no openers such as "The research", "The study", "The paper", "This work", "The authors", "The objective", "The approach", or "The method", and no "In this study". Every field must open with a content word.
5. Enforce strict facet separation: do not leak information across fields. Follow each field's exclusion rules strictly.
6. If the text has nothing for a field (e.g. it is only front matter, a table of contents, or an index), leave that field empty instead of saying so.
7. Complete `reasoning` first, then write the summary fields.

Fields:
{field_block}

Controlled Vocabulary:
{vocab_block}
"""


def load_paper_vocab() -> dict[str, list[dict]]:
    """Vocabulary entries per paper, found through the terms step 2 extracted from it.

    The whole vocabulary is far too long for one prompt, so each paper only sees the
    entries for its own terms.
    """
    entries = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))["entries"]
    entry_of = {(e["facet"], norm(t)): e for e in entries for t in (e["canonical"], *e["aliases"])}
    paper_vocab = {}
    for paper_id, terms in json.loads(CACHE_PATH.read_text(encoding="utf-8")).items():
        found = {}
        for facet, facet_terms in terms.items():
            for t in facet_terms:
                if e := entry_of.get((facet, norm(t))):
                    found[(facet, e["canonical"])] = e
        paper_vocab[paper_id] = list(found.values())
    return paper_vocab


def vocab_block(entries: list[dict]) -> str:
    lines = []
    for e in entries:
        aliases = f" (aliases: {', '.join(e['aliases'])})" if e["aliases"] else ""
        lines.append(f"- [{FACET_LABELS[e['facet']]}] {e['canonical']}{aliases}: {e['definition']}")
    return "\n".join(lines) or "(no entries for this paper)"


def load_clean_markdown(doc_path: Path) -> str:
    doc = DoclingDocument.load_from_json(doc_path)
    # export_to_markdown() excludes page headers/footers (furniture layer) by default
    md = doc.export_to_markdown()
    matches = list(REF_HEADING_RE.finditer(md))
    if matches:
        md = md[: matches[-1].start()].rstrip()
    return truncate(md)


def truncate(md: str) -> str:
    """Cut long texts (mostly books) to the token budget, keeping the start and the conclusions."""
    ids = tokenizer.encode(md, add_special_tokens=False)
    if len(ids) <= MAX_PAPER_TOKENS:
        return md
    head = int(MAX_PAPER_TOKENS * HEAD_FRACTION)
    tail = MAX_PAPER_TOKENS - head
    return tokenizer.decode(ids[:head]) + "\n\n[...]\n\n" + tokenizer.decode(ids[-tail:])


def summarize_paper(doc_path: Path, vocab: list[dict]) -> PaperSummary:
    system_prompt = SYSTEM_TEMPLATE.format(field_block=FIELD_BLOCK, vocab_block=vocab_block(vocab))
    resp = client.chat.completions.parse(
        model=MODEL,
        temperature=0.1,
        max_tokens=MAX_TOKENS,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": load_clean_markdown(doc_path)},
        ],
        response_format=PaperSummary,
        # Qwen3 thinks by default; with thinking on, the answer comes back empty.
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise ValueError(f"no parsable response (refusal: {resp.choices[0].message.refusal})")
    return parsed


def main(limit: int | None = None) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    paper_vocab = load_paper_vocab()

    pending = []
    for p in sorted(INPUT_DIR.glob("*.json")):
        if (OUTPUT_DIR / f"{p.stem}.json").exists():
            continue
        if p.stem not in paper_vocab:
            tqdm.write(f"SKIPPED {p.name}: no terms from step 2, run it first")
            continue
        pending.append(p)
    pending = pending[:limit]
    if not pending:
        print("No new papers to summarize.")
        return

    exclude = set() if SAVE_REASONING else {"reasoning"}
    with ThreadPoolExecutor(LLM_CONCURRENCY) as pool:
        futures = {pool.submit(summarize_paper, p, paper_vocab[p.stem]): p for p in pending}
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Summarizing papers", unit="paper"):
            doc_path = futures[fut]
            try:
                summary = fut.result()
            except Exception as exc:
                tqdm.write(f"FAILED {doc_path.name}: {exc}")
                continue
            record = {
                **summary.model_dump(exclude=exclude),
                # Canonical terms per facet, for labeling clusters later.
                "terms": {
                    facet: [e["canonical"] for e in paper_vocab[doc_path.stem] if e["facet"] == facet]
                    for facet in FACET_LABELS
                },
            }
            (OUTPUT_DIR / f"{doc_path.stem}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="summarize at most this many pending papers")
    main(parser.parse_args().limit)
