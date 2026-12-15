"""What machines share, between this checkout and another one (a remote), in the direction asked for.

A remote is a checkout of this repository on another machine, reached over SSH: `remotes.<name>` in the config, with
`host` (an ssh destination) and `dir` (the checkout there, relative to the home directory or absolute; its data in
<dir>/data). `lw pull <remote>` fetches from it, `lw push <remote>` sends to it, each any of three parts (all by
default):

- curated: the hand-kept lists (data/curated/, in git on both sides: commit them where they changed);
- work: the pipeline's state (data/work/: the Zotero metadata, the papers' text, vocabulary, summaries, labels,
  embeddings with their cache; ~260 MB);
- bundle: the bundle in use, if newer than the receiver's, written beside the receiver's bundles and then put in use
  (bundles.py); files that did not change are hard links to the receiver's current bundle.

curated and work go with rsync --update: per file the newer copy wins and nothing is deleted, so the work of two
machines merges. There is no lock: do not run the pipeline on two machines at once on the same papers. PDFs and
converted documents (data/local/) never travel: each machine reads its own copy of the Zotero storage.

The commands run on the remote are plain POSIX sh plus perl's rename (on macOS and on Linux alike), and rsync must be
installed on both sides (on a Mac, Homebrew's: the system's openrsync lacks options used here).
"""

import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

from libwalk_core import bundle
from libwalk_core.config import BUNDLES_DIR, CURATED_DIR, SETTINGS, WORK_DIR

from . import bundles

PARTS = ("curated", "work", "bundle")


class Remote:
    def __init__(self, name: str):
        remotes = SETTINGS.get("remotes") or {}
        if name not in remotes:
            raise SystemExit(f"No remote {name!r} in the config (remotes: {', '.join(remotes) or 'none'})")
        r = remotes[name] or {}
        if not r.get("host"):
            raise SystemExit(f"Set remotes.{name}.host in the config (an ssh destination)")
        self.name, self.host = name, r["host"]
        self.dir = str(r.get("dir") or ".").rstrip("/")

    def path(self, rel: str) -> str:
        """A path in the remote's checkout, quoted for its shell."""
        return shlex.quote(f"{self.dir}/{rel}")

    def url(self, rel: str) -> str:
        """The same path for rsync (host:path; rsync passes it to the remote shell as one word)."""
        return f"{self.host}:{self.dir}/{rel}"

    def sh(self, script: str, check: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run(["ssh", self.host, script], capture_output=True, text=True)
        if check and r.returncode:
            raise SystemExit(f"On {self.name}: {script}\n{r.stderr.strip()}")
        return r


def rsync(what: str, *args: str) -> list[str]:
    """Runs rsync -a; returns the files it sent or received. In a terminal rsync draws its progress there (one line for
    the whole transfer: size, share, speed, time, files left to check), so the files come from its log instead."""
    progress = []
    if sys.stdout.isatty():
        print(f"{what} ...", flush=True)
        # The whole file list first, so that the share is of everything
        progress = ["--human-readable", "--info=progress2", "--no-inc-recursive"]
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "log"
        log.touch()
        r = subprocess.run(["rsync", "-a", *progress, f"--log-file={log}", "--log-file-format=%i %n", *args])
        if r.returncode:  # rsync's own message is above
            raise SystemExit(f"rsync {' '.join(args)} failed ({r.returncode})")
        # '<date> <time> [<pid>] >f.st...... name' (received), '<f...' (sent); directories and links start otherwise
        return re.findall(r"^\S+ \S+ \[\d+\] [<>]f\S* (.*)$", log.read_text(errors="replace"), re.M)


def _report(what: str, files: list[str], name_them: bool = False) -> None:
    if not files:
        print(f"{what}: up to date")
    elif name_them:
        print(f"{what}: {', '.join(files)}")
    else:
        print(f"{what}: {len(files)} files")


# ---------- the remote's bundle ----------
def remote_bundle(r: Remote) -> str:
    """The stamp of the remote's bundle in use, '' if it has none. A plain data/bundle directory (from before
    data/bundles/) becomes a bundle under its build time first."""
    out = r.sh(f"cd {r.path('data')} 2>/dev/null || exit 0; readlink bundle || "
               f"{{ test -f bundle/{bundle.MANIFEST} && echo plain && cat bundle/{bundle.MANIFEST}; }} || true").stdout
    first, _, rest = out.strip().partition("\n")
    if first == "plain":
        stamp = bundles.stamp_of(json.loads(rest))
        r.sh(f"cd {r.path('data')} && mkdir -p bundles && mv bundle bundles/{stamp}")
        _switch_remote(r, stamp)
        return stamp
    return first.removeprefix("bundles/")


def _switch_remote(r: Remote, stamp: str) -> None:
    """Points the remote's data/bundle at bundles/<stamp> (rename(2) through perl: atomic, and unlike mv it replaces
    the link itself, also with BSD's mv) and drops its bundles beyond bundles.keep."""
    r.sh(f"cd {r.path('data')} && ln -sfn bundles/{stamp} bundle.new && "
         f"perl -e 'rename(\"bundle.new\", \"bundle\") or die \"rename: $!\\n\"'")
    stamps = r.sh(f"cd {r.path('data/bundles')} && ls -1").stdout.split()
    if old := bundles.prunable(stamps, stamp):
        r.sh(f"cd {r.path('data/bundles')} && rm -rf -- {' '.join(shlex.quote(s) for s in old)}")


# ---------- pull and push ----------
def pull(name: str, parts: list[str] | tuple[str, ...] = PARTS) -> None:
    r = Remote(name)
    if "curated" in parts:
        CURATED_DIR.mkdir(parents=True, exist_ok=True)
        if r.sh(f"test -d {r.path('data/curated')}", check=False).returncode == 0:
            what = f"Hand-kept lists from {name}"
            _report(what, rsync(what, "--update", r.url("data/curated/"), f"{CURATED_DIR}/"), True)
        else:
            print(f"Hand-kept lists from {name}: none there")
    if "work" in parts:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        if r.sh(f"test -d {r.path('data/work')}", check=False).returncode == 0:
            what = f"Working state from {name}"
            _report(what, rsync(what, "--update", r.url("data/work/"), f"{WORK_DIR}/"))
        else:
            print(f"Working state from {name}: none there")
    if "bundle" in parts:
        theirs, ours = remote_bundle(r), bundles.current()
        if not theirs:
            print(f"Bundle from {name}: none there")
        elif theirs <= ours:
            print(f"Bundle from {name}: {theirs}, not newer than this machine's ({ours})")
        else:
            BUNDLES_DIR.mkdir(parents=True, exist_ok=True)
            tmp = BUNDLES_DIR / f"{theirs}.tmp"
            rsync(f"Bundle from {name}", *([f"--link-dest=../{ours}"] if ours else []),
                  r.url(f"data/bundles/{theirs}/"), f"{tmp}/")
            tmp.rename(BUNDLES_DIR / theirs)
            bundles.switch(theirs)
            print(f"Bundle from {name}: {theirs}, now in use here")


def push(name: str, parts: list[str] | tuple[str, ...] = PARTS) -> None:
    r = Remote(name)
    if "curated" in parts:
        r.sh(f"mkdir -p {r.path('data/curated')}")
        what = f"Hand-kept lists to {name}"
        _report(what, rsync(what, "--update", f"{CURATED_DIR}/", r.url("data/curated/")), True)
    if "work" in parts:
        if WORK_DIR.exists():
            r.sh(f"mkdir -p {r.path('data/work')}")
            what = f"Working state to {name}"
            _report(what, rsync(what, "--update", f"{WORK_DIR}/", r.url("data/work/")))
        else:
            print(f"Working state to {name}: none here")
    if "bundle" in parts:
        ours, theirs = bundles.current(), remote_bundle(r)
        if not ours:
            print(f"Bundle to {name}: none here (lw bundle)")
        elif ours <= theirs:
            print(f"Bundle to {name}: {ours}, not newer than {name}'s ({theirs})")
        else:
            r.sh(f"mkdir -p {r.path('data/bundles')}")
            rsync(f"Bundle to {name}", *([f"--link-dest=../{theirs}"] if theirs else []), f"{BUNDLES_DIR / ours}/",
                  r.url(f"data/bundles/{ours}.tmp/"))
            r.sh(f"cd {r.path('data/bundles')} && mv {ours}.tmp {ours}")
            _switch_remote(r, ours)
            print(f"Bundle to {name}: {ours}, now in use there; its app picks it up within seconds")


def listing(name: str = "") -> None:
    """The bundles here, or on a remote, newest first."""
    if not name:
        print("\n".join(bundles.listing()) or "No bundles here.")
        return
    r = Remote(name)
    in_use = remote_bundle(r)
    out = r.sh(f"cd {r.path('data/bundles')} 2>/dev/null && ls -1", check=False).stdout.split()
    print("\n".join(f"{s}{'  (in use)' if s == in_use else ''}" for s in sorted(out, reverse=True))
          or f"No bundles on {name}.", file=sys.stdout)
