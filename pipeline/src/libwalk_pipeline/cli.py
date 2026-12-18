"""lw: the ingestion pipeline. Runs the steps on new papers (0: the Zotero metadata, 1-4, then 6: the topic tree and
model components as Zotero collections), each in its own process, and builds the bundle for the app. Every step skips
the work it has already done, so a run without new papers only checks. Data moves between machines only when asked
(sync.py): `lw pull <remote>` and `lw push <remote>`, with the remotes the config names.

  lw run                        # all steps, then the bundle (0 and 6 skipped without a Zotero API key)
  lw run --from 3               # steps 3, 3b, 3e, 3c, 3d, 4 and 6, then the same
  lw run --only 3c 3d           # just these
  lw run --pull ws --push vps   # pull from the remote ws first; push to vps after (the bundle only if all went well)
  lw step 3 --limit 20          # one step with its own options (lw step 3 --help); no bundle
  lw bundle                     # build the bundle from what the steps have written, and use it
  lw pull ws [curated work bundle]   # from a remote: the hand-kept lists, the working state, its bundle (all by default)
  lw push vps [curated work bundle]  # the same to a remote
  lw bundles [vps]              # the bundles here (or there), the one in use marked

Steps 2-3e need the LLM of the config (llm.steps) and stop early if it does not answer; step 1 needs docling-serve
unless docling.mode is "local".
"""

import argparse
import subprocess
import sys
import time

from libwalk_core.config import ROOT, cfg

from . import bundles, sync

STEPS = {
    "0": "step_0_zotero_sync",
    "1": "step_1_pdf_to_md",
    "2": "step_2_build_vocab",
    "3": "step_3_summarize",
    "3b": "step_3b_contribution",
    "3e": "step_3e_methods",  # before 3c and 3d: step 3d reads its names
    "3c": "step_3c_topics",
    "3d": "step_3d_components",
    "4": "step_4_embed",
    "6": "step_6_zotero_collections",
}
LLM_STEPS = {"2", "3", "3b", "3e", "3c", "3d"}


def llm_answers() -> bool:
    from libwalk_core import llm
    try:
        llm.client().with_options(timeout=10, max_retries=0).models.list()
        return True
    except (Exception, SystemExit) as exc:
        try:
            where = f", {llm.backend(cfg.llm.steps).base_url}"
        except SystemExit:
            where = ""
        print(f"The LLM of the steps (llm.steps = {cfg.llm.steps!r}{where}) does not answer: {exc}", file=sys.stderr)
        return False


def run_step(step: str, args: list[str] = ()) -> int:
    return subprocess.run([sys.executable, "-m", f"libwalk_pipeline.{STEPS[step]}", *args], cwd=ROOT).returncode


def run_steps(steps: list[str]) -> int:
    if LLM_STEPS & set(steps) and not llm_answers():
        return 1
    for step in steps:
        print(f"\n=== step {step}: {STEPS[step]}", flush=True)
        t = time.time()
        if run_step(step):
            print(f"Step {step} failed; later steps not run.", file=sys.stderr)
            return 1
        print(f"=== step {step} done in {time.time() - t:.0f} s", flush=True)
    return 0


def run(steps: list[str], pull_from: str = "", push_to: str = "") -> int:
    if pull_from:
        sync.pull(pull_from)
    code = run_steps(steps)
    if code == 0:
        bundles.build()
    if push_to:  # what the steps did goes either way; a bundle only from a run that went through
        sync.push(push_to, sync.PARTS if code == 0 else ("curated", "work"))
    return code


def main() -> None:
    parser = argparse.ArgumentParser(prog="lw", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="run the steps and build the bundle, with a pull before and a push after if asked")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--from", dest="start", choices=STEPS, help="start at this step")
    group.add_argument("--only", nargs="+", choices=STEPS, help="run only these steps, in pipeline order")
    p.add_argument("--pull", metavar="REMOTE", default="", help="pull everything from this remote first")
    p.add_argument("--push", metavar="REMOTE", default="", help="push to this remote after")
    p = sub.add_parser("step", help="run one step; options after the step go to it", add_help=False)
    p.add_argument("step", choices=STEPS)
    sub.add_parser("bundle", help="build the bundle for the app and use it")
    for name, text in [("pull", "fetch from a remote"), ("push", "send to a remote")]:
        p = sub.add_parser(name, help=f"{text}: the hand-kept lists, the working state, the bundle")
        p.add_argument("remote", help="a name under remotes in the config")
        p.add_argument("parts", nargs="*", choices=sync.PARTS, metavar="part",
                       help=f"any of {', '.join(sync.PARTS)} (default: all)")
    p = sub.add_parser("bundles", help="the bundles here, or on a remote")
    p.add_argument("remote", nargs="?", default="")
    args, rest = parser.parse_known_args()
    if rest and args.command != "step":
        parser.error(f"unrecognized arguments: {' '.join(rest)}")

    if args.command == "run":
        order = list(STEPS)
        chosen = [s for s in order if s in args.only] if args.only else order[order.index(args.start or "0"):]
        sys.exit(run(chosen, args.pull, args.push))
    if args.command == "step":
        sys.exit(run_step(args.step, rest))
    if args.command == "bundle":
        bundles.build()
    elif args.command == "pull":
        sync.pull(args.remote, args.parts or sync.PARTS)
    elif args.command == "push":
        sync.push(args.remote, args.parts or sync.PARTS)
    elif args.command == "bundles":
        sync.listing(args.remote)


if __name__ == "__main__":
    main()
