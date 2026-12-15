"""The bundle the app reads (core's bundle.py), built from the pipeline's outputs, and the bundles on this machine.

Every machine keeps its bundles alike: data/bundles/<UTC time>/, and data/bundle a link to the one in use. A new bundle
(`lw bundle`, or one `lw pull` fetched) is written in full under its own time first, then the link moves (a rename,
atomic), so the app never reads half a bundle; it reloads when the manifest changes. Files that did not change are
hard links to the previous bundle, so a bundle costs only what changed. The newest bundles.keep stay, for going back.
"""

from datetime import datetime, timezone
import filecmp
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

from libwalk_core import bundle
from libwalk_core.components import components_hash, load_components
from libwalk_core.config import (BUNDLE_DIR, BUNDLES_DIR, COMPONENT_DIR, CONTRIBUTION_EMBED_PATH, EMBED_DIR, PAPERS_PATH,
                                 ROOT, TOPIC_DIR, VOCAB_PATH, cfg)
from libwalk_core.library import FACETS, read_labels
from libwalk_core.topic_tree import load_tree, tree_hash

from .status import pipeline_status

STAMP = "%Y%m%dT%H%M%SZ"  # a bundle's directory name: when it was built, in UTC; sorts by time


def new_stamp() -> str:
    stamp = datetime.now(timezone.utc).strftime(STAMP)
    while (BUNDLES_DIR / stamp).exists():  # two bundles within a second
        time.sleep(1)
        stamp = datetime.now(timezone.utc).strftime(STAMP)
    return stamp


def stamp_of(manifest: dict) -> str:
    """The stamp a bundle built at manifest['created'] has."""
    created = datetime.fromisoformat(manifest["created"]).astimezone(timezone.utc)
    return created.strftime(STAMP)


def current() -> str:
    """The stamp of the bundle in use, '' if there is none."""
    adopt()
    return os.readlink(BUNDLE_DIR).removeprefix("bundles/") if BUNDLE_DIR.is_symlink() else ""


def adopt() -> None:
    """A bundle directory from before data/bundles/ (a plain data/bundle) becomes a bundle under its build time."""
    if BUNDLE_DIR.is_dir() and not BUNDLE_DIR.is_symlink():
        manifest = bundle.read_json(bundle.MANIFEST, at=BUNDLE_DIR)
        stamp = stamp_of(manifest) if manifest else new_stamp()
        BUNDLES_DIR.mkdir(parents=True, exist_ok=True)
        BUNDLE_DIR.rename(BUNDLES_DIR / stamp)
        switch(stamp)


def switch(stamp: str) -> None:
    """Points data/bundle at bundles/<stamp>, in one rename, and drops the bundles beyond bundles.keep."""
    tmp = BUNDLE_DIR.with_name(BUNDLE_DIR.name + ".new")
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(f"bundles/{stamp}")
    os.replace(tmp, BUNDLE_DIR)
    for old in prunable(sorted(p.name for p in BUNDLES_DIR.iterdir() if p.is_dir()), stamp):
        shutil.rmtree(BUNDLES_DIR / old)


def prunable(stamps: list[str], in_use: str) -> list[str]:
    """The bundles to delete: all but the newest bundles.keep, never the one in use. Unfinished ones (.tmp) go too."""
    keep = max(1, int(cfg.bundles.keep))
    done = sorted(s for s in stamps if not s.endswith(".tmp"))
    return [s for s in stamps if s.endswith(".tmp") and s != in_use] + [s for s in done[:-keep] if s != in_use]


def link_unchanged(new: Path, previous: Path) -> None:
    """Replaces every file of `new` that is identical to the same file of `previous` by a hard link to it."""
    for f in new.rglob("*"):
        old = previous / f.relative_to(new)
        if f.is_file() and old.is_file() and filecmp.cmp(f, old, shallow=False):
            f.unlink()
            os.link(old, f)


def new_papers(papers: dict, previous: Path | None) -> list[str]:
    """The papers the app marks as new: those the previous bundle lacks, or, if this one adds none (a duplicate removed,
    labels redone), those it marked already. None without a previous bundle."""
    before = bundle.read_json(bundle.PAPERS, at=previous) if previous else None
    if before is None:
        return []
    added = [i for i in papers if i not in before]
    return added or [i for i in bundle.read_json(bundle.NEW, [], previous) if i in papers]


def build() -> None:
    """The bundle from the pipeline's outputs, as a new bundle in use."""
    if not PAPERS_PATH.exists():
        raise SystemExit(f"No {PAPERS_PATH}: run step 4 first.")
    previous = current()
    stamp = new_stamp()
    tmp = BUNDLES_DIR / f"{stamp}.tmp"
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
    papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    new = new_papers(papers, BUNDLES_DIR / previous if previous else None)
    (tmp / bundle.NEW).write_text(json.dumps(new), encoding="utf-8")
    tree, comps = load_tree(), load_components()
    manifest = {
        "created": datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc).isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "commit": _git("rev-parse", "--short", "HEAD"),
        "papers": len(papers),
        "topic_tree": tree_hash(tree) if tree else None,
        "components": components_hash(comps) if comps else None,
    }
    (tmp / bundle.MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if previous:
        link_unchanged(tmp, BUNDLES_DIR / previous)
    tmp.rename(BUNDLES_DIR / stamp)
    switch(stamp)
    size = sum(p.stat().st_size for p in tmp.with_name(stamp).rglob("*") if p.is_file())
    print(f"Bundle of {manifest['papers']} papers, {len(new)} of them marked as new ({size / 1e6:.0f} MB), in {BUNDLES_DIR / stamp}, now in use")


def listing() -> list[str]:
    """This machine's bundles, newest first, the one in use marked."""
    in_use = current()
    stamps = sorted((p.name for p in BUNDLES_DIR.iterdir() if p.is_dir()), reverse=True) if BUNDLES_DIR.exists() else []
    return [f"{s}{'  (in use)' if s == in_use else ''}" for s in stamps]


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""
