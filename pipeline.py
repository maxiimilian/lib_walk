"""Run the pipeline on new papers: step 0 (the Zotero metadata), steps 1 to 4, then 6 (the topic tree and model
components as Zotero collections), each in its own process. Every step skips the work it has already done, so a run
without new papers only checks, and a cron job can call this regularly.

  uv run python pipeline.py               # all steps (0 and 6 are skipped without a Zotero API key)
  uv run python pipeline.py --from 3      # steps 3, 3b, 3c, 3d, 4 and 6
  uv run python pipeline.py --only 3c 3d  # just these

Steps 2-3d need the LLM of the config ([llm]) and stop early if it does not answer; step 1 needs docling-serve
unless docling.mode is "local". Restart the UI and MCP servers afterwards, so they read the new data.
"""

import argparse
import subprocess
import sys
import time

from config import ROOT, cfg

STEPS = {
    "0": "step_0_zotero_sync.py",
    "1": "step_1_pdf_to_md.py",
    "2": "step_2_build_vocab.py",
    "3": "step_3_summarize.py",
    "3b": "step_3b_contribution.py",
    "3c": "step_3c_topics.py",
    "3d": "step_3d_components.py",
    "4": "step_4_embed.py",
    "6": "step_6_zotero_collections.py",
}
LLM_STEPS = {"2", "3", "3b", "3c", "3d"}


def llm_answers() -> bool:
    import llm
    try:
        llm.client().with_options(timeout=10, max_retries=0).models.list()
        return True
    except (Exception, SystemExit) as exc:
        where = getattr(getattr(cfg.llm, cfg.llm.steps, None), "base_url", "")
        print(f"The LLM of the steps (llm.steps = {cfg.llm.steps!r}, {where}) does not answer: {exc}", file=sys.stderr)
        return False


def main(steps: list[str]) -> int:
    if LLM_STEPS & set(steps) and not llm_answers():
        return 1
    for step in steps:
        print(f"\n=== step {step}: {STEPS[step]}", flush=True)
        t = time.time()
        if subprocess.run([sys.executable, str(ROOT / STEPS[step])], cwd=ROOT).returncode:
            print(f"Step {step} failed; later steps not run.", file=sys.stderr)
            return 1
        print(f"=== step {step} done in {time.time() - t:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--from", dest="start", choices=STEPS, help="start at this step")
    group.add_argument("--only", nargs="+", choices=STEPS, help="run only these steps, in pipeline order")
    args = parser.parse_args()
    order = list(STEPS)
    chosen = [s for s in order if s in args.only] if args.only else order[order.index(args.start or "0"):]
    sys.exit(main(chosen))
