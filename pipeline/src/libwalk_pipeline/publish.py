"""The bundle for the app, and the hub that pipeline machines share.

`lw bundle` builds the bundle (core's bundle.py: the files the app reads) from the pipeline's outputs into
paths.bundle_dir. With a hub ([hub] in the config: the server that runs the app, reached over SSH), a pipeline run
works like this, from the laptop or the workstation alike:

- `lw pull` copies the hand-kept lists (curated/, edited on the server) and the pipeline's working state (WORK: the
  Zotero metadata, the papers' text, vocabulary, summaries and labels, embeddings) from the hub;
- the steps run here;
- `lw publish` copies the working state back, sends the bundle to a new directory on the server and then points
  data/bundle there, so the app never sees half a bundle; it reloads when the manifest changes. The last
  hub.keep bundles stay, for going back.

The working state goes both ways with rsync --update: the newer copy wins and nothing is deleted, so two machines' work
merges as long as they do not run at the same time. The hand-kept lists only come from the hub, whose copy always wins. A lock on the hub (data/lock) keeps them apart for a whole run.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import shlex
import shutil
import socket
import subprocess
import sys

from libwalk_core import bundle
from libwalk_core.components import components_hash, load_components
from libwalk_core.config import (BUNDLE_DIR, COMPONENT_DIR, CONTRIBUTION_EMBED_PATH, CURATED_DIR, DATA_DIR, EMBED_DIR,
                                 PAPERS_PATH, ROOT, TOPIC_DIR, VOCAB_PATH, cfg)
from libwalk_core.library import FACETS, read_labels
from libwalk_core.topic_tree import load_tree, tree_hash

from .status import pipeline_status

# The pipeline's working state, relative to paths.data_dir: what another machine needs to go on where this one stopped.
# Not the PDFs (each machine has its own copy of the Zotero storage) nor the converted documents (2_lib_json, ~2.7 GB):
# later steps read the papers' text files (2_text) instead.
WORK = ["zotero_metadata.json", "2_text/", "3_vocab/", "4_summaries/", "4_contributions/", "4_topics/", "4_components/",
        "5_embeddings/"]


def build() -> None:
    """The bundle from the pipeline's outputs, written next to paths.bundle_dir and then moved there."""
    if not PAPERS_PATH.exists():
        raise SystemExit(f"No {PAPERS_PATH}: run step 4 first.")
    tmp = BUNDLE_DIR.with_name(BUNDLE_DIR.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / bundle.EMBEDDINGS).mkdir(parents=True)
    shutil.copy2(PAPERS_PATH, tmp / bundle.PAPERS)
    if VOCAB_PATH.exists():
        shutil.copy2(VOCAB_PATH, tmp / bundle.VOCABULARY)
    for name, value in [(bundle.TOPICS, read_labels(TOPIC_DIR)), (bundle.COMPONENTS, read_labels(COMPONENT_DIR)),
                        (bundle.STATUS, pipeline_status())]:
        (tmp / name).write_text(json.dumps(value), encoding="utf-8")
    for target in (*FACETS, "contribution"):
        src = CONTRIBUTION_EMBED_PATH if target == "contribution" else EMBED_DIR / f"{target}.npz"
        if src.exists():
            shutil.copy2(src, bundle.embedding_path(target, tmp))
    tree, comps = load_tree(), load_components()
    manifest = {
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "commit": _git("rev-parse", "--short", "HEAD"),
        "papers": len(json.loads(PAPERS_PATH.read_text(encoding="utf-8"))),
        "topic_tree": tree_hash(tree) if tree else None,
        "components": components_hash(comps) if comps else None,
    }
    (tmp / bundle.MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if BUNDLE_DIR.is_symlink():
        BUNDLE_DIR.unlink()
    shutil.rmtree(BUNDLE_DIR, ignore_errors=True)
    tmp.rename(BUNDLE_DIR)
    size = sum(p.stat().st_size for p in BUNDLE_DIR.rglob("*") if p.is_file())
    print(f"Bundle of {manifest['papers']} papers ({size / 1e6:.0f} MB) in {BUNDLE_DIR}")


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


# ---------- the hub ----------
def hub() -> str:
    if not cfg.hub.host:
        raise SystemExit("No hub in the config ([hub] host).")
    return cfg.hub.host


def _remote(path: str) -> str:
    """A path on the hub, under hub.dir (relative to the home directory unless absolute)."""
    return f"{cfg.hub.dir.rstrip('/')}/{path}"


def _ssh(script: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", hub(), script], check=check, capture_output=True, text=True)


def _rsync(*args: str) -> None:
    subprocess.run(["rsync", "-a", *args], check=True)


@contextmanager
def lock(force: bool = False):
    """The hub's lock for a pipeline run, a directory that only one machine can create."""
    path = shlex.quote(_remote("data/lock"))
    who = f"{socket.gethostname()} since {datetime.now().isoformat(timespec='minutes')}"
    if force:
        _ssh(f"rm -rf {path}")
    r = _ssh(f"mkdir -p {shlex.quote(_remote('data'))} && mkdir {path} && echo {shlex.quote(who)} > {path}/by",
             check=False)
    if r.returncode:
        held = _ssh(f"cat {path}/by", check=False).stdout.strip() or "another run"
        raise SystemExit(f"The hub is locked by {held}. If that run is over: lw unlock.")
    try:
        yield
    finally:
        _ssh(f"rm -rf {path}")


def unlock() -> None:
    _ssh(f"rm -rf {shlex.quote(_remote('data/lock'))}")
    print("Unlocked.")


def pull() -> None:
    """The hand-kept lists and the working state from the hub."""
    before = {p.name: p.read_bytes() for p in CURATED_DIR.glob("*")}
    CURATED_DIR.mkdir(exist_ok=True)
    _rsync("--checksum", f"{hub()}:{_remote('curated/')}", f"{CURATED_DIR}/")  # the hub's copy wins
    changed = [p.name for p in sorted(CURATED_DIR.glob("*")) if before.get(p.name) != p.read_bytes()]
    print("Hand-kept lists from the hub" + (f", changed: {', '.join(changed)}" if changed else ": unchanged"))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    existing = _ssh(f"cd {shlex.quote(_remote('data/work'))} 2>/dev/null && ls -A", check=False).stdout.split()
    paths = [w for w in WORK if w.rstrip("/") in existing]
    if paths:
        _rsync("--update", "--relative", *[f"{hub()}:{_remote('data/work')}/./{w}" for w in paths], f"{DATA_DIR}/")
    print(f"Working state from the hub: {', '.join(paths) or 'none yet'}")


def push_work() -> None:
    paths = [w for w in WORK if (DATA_DIR / w).exists()]
    _ssh(f"mkdir -p {shlex.quote(_remote('data/work'))}")
    _rsync("--update", "--relative", *[f"{DATA_DIR}/./{w}" for w in paths], f"{hub()}:{_remote('data/work')}/")
    print(f"Working state to the hub: {', '.join(paths)}")


def publish() -> None:
    """The working state and the bundle to the hub; the app switches to the bundle once it is complete."""
    if not (BUNDLE_DIR / bundle.MANIFEST).exists():
        raise SystemExit(f"No bundle in {BUNDLE_DIR}: lw bundle first.")
    push_work()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bundles, link = _remote("data/bundles"), _remote("data/bundle")
    _ssh(f"mkdir -p {shlex.quote(bundles)}")
    # Files unchanged since the bundle in use are hard links to it, so a bundle costs only what changed
    last = _last_bundle()
    _rsync("--checksum", *([f"--link-dest=../{last}"] if last else []), f"{BUNDLE_DIR}/", f"{hub()}:{bundles}/{stamp}/")
    keep = int(cfg.hub.keep)
    _ssh(f"cd {shlex.quote(_remote('data'))} && ln -sfn bundles/{stamp} bundle.new && mv -T bundle.new bundle"
         f" && ls -1d bundles/*/ | sort | head -n -{keep} | xargs -r rm -rf")
    print(f"Published the bundle as {link} -> bundles/{stamp}; the app picks it up on its next request.")


def _last_bundle() -> str:
    r = _ssh(f"readlink {shlex.quote(_remote('data/bundle'))}", check=False)
    return r.stdout.strip().removeprefix("bundles/") if r.returncode == 0 else ""


def hub_status() -> None:
    r = _ssh(f"cd {shlex.quote(_remote('data'))} && echo bundle: $(readlink bundle) && ls -1 bundles 2>/dev/null"
             f" && (cat lock/by 2>/dev/null | sed 's/^/locked by /' || true)", check=False)
    print(r.stdout.strip() or r.stderr.strip(), file=sys.stdout if r.returncode == 0 else sys.stderr)
