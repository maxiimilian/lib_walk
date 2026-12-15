"""lw: the ingestion pipeline. Runs the steps on new papers (0: the Zotero metadata, 1-4, then 6: the topic tree and
model components as Zotero collections), each in its own process, builds the bundle for the app and, with a hub in
the config, shares the work with the server (publish.py). Every step skips the work it has already done, so a run
without new papers only checks.

  lw run                    # pull from the hub, all steps, bundle, publish (0 and 6 skipped without a Zotero API key)
  lw run --from 3           # steps 3, 3b, 3c, 3d, 4 and 6, then the same
  lw run --only 3c 3d       # just these
  lw run --local            # without the hub: the steps and the bundle only
  lw step 3 --limit 20      # one step with its own options (lw step 3 --help); no hub, no bundle
  lw bundle                 # build the bundle from what the steps have written
  lw pull | lw publish      # each half of a run's exchange with the hub, on its own
  lw hub                    # the hub's bundles and lock; lw unlock clears a lock a broken run left

Steps 2-3d need the LLM of the config (llm.steps) and stop early if it does not answer; step 1 needs docling-serve
unless docling.mode is "local".
"""

import argparse
import subprocess
import sys
import time

from libwalk_core.config import ROOT, cfg

from . import publish

STEPS = {
    "0": "step_0_zotero_sync",
    "1": "step_1_pdf_to_md",
    "2": "step_2_build_vocab",
    "3": "step_3_summarize",
    "3b": "step_3b_contribution",
    "3c": "step_3c_topics",
    "3d": "step_3d_components",
    "4": "step_4_embed",
    "6": "step_6_zotero_collections",
}
LLM_STEPS = {"2", "3", "3b", "3c", "3d"}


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


def run(steps: list[str], local: bool, force: bool) -> int:
    if local or not cfg.hub.host:
        if (code := run_steps(steps)) == 0:
            publish.build()
        return code
    with publish.lock(force):
        publish.pull()
        code = run_steps(steps)
        if code == 0:
            publish.build()
            publish.publish()
        else:  # keep what the steps did, but leave the app on the bundle it has
            publish.push_work()
    return code


def main() -> None:
    parser = argparse.ArgumentParser(prog="lw", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="pull, run the steps, build the bundle, publish")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--from", dest="start", choices=STEPS, help="start at this step")
    group.add_argument("--only", nargs="+", choices=STEPS, help="run only these steps, in pipeline order")
    p.add_argument("--local", action="store_true", help="leave the hub alone")
    p.add_argument("--force", action="store_true", help="take the hub's lock even if another run holds it")
    p = sub.add_parser("step", help="run one step; options after the step go to it", add_help=False)
    p.add_argument("step", choices=STEPS)
    for name, text in [("bundle", "build the bundle for the app"), ("pull", "the hand-kept lists and working state "
                       "from the hub"), ("publish", "the working state and the bundle to the hub"),
                       ("hub", "the hub's bundles and lock"), ("unlock", "clear the hub's lock")]:
        sub.add_parser(name, help=text)
    args, rest = parser.parse_known_args()
    if rest and args.command != "step":
        parser.error(f"unrecognized arguments: {' '.join(rest)}")

    if args.command == "run":
        order = list(STEPS)
        chosen = [s for s in order if s in args.only] if args.only else order[order.index(args.start or "0"):]
        sys.exit(run(chosen, args.local, args.force))
    if args.command == "step":
        sys.exit(run_step(args.step, rest))
    if args.command == "bundle":
        publish.build()
    elif args.command == "pull":
        with publish.lock():
            publish.pull()
    elif args.command == "publish":
        with publish.lock():
            publish.publish()
    elif args.command == "hub":
        publish.hub_status()
    elif args.command == "unlock":
        publish.unlock()


if __name__ == "__main__":
    main()
