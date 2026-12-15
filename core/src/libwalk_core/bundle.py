"""The bundle: everything the app (the UI and the MCP server) reads of the pipeline's results, in one directory. The
pipeline builds it (`lw bundle`) and sends it to other machines (`lw push`, `lw pull`); the app reads nothing else of
the pipeline's data. Next to it the app reads the hand-kept lists in data/curated/ and writes its own state
(config.STATE_DIR).

On every machine config.BUNDLE_DIR is a link to the bundle in use, data/bundles/<UTC time>/ (pipeline's bundles.py); it
moves only once a new bundle is complete, and the app reloads when the manifest changes.
"""

import hashlib
import json
from pathlib import Path

from .config import BUNDLE_DIR

MANIFEST = "manifest.json"      # when, where and from what it was built
PAPERS = "papers.json"          # step 4: the papers on the map, with metadata, summaries, terms and contribution
TOPICS = "topics.json"          # step 3c's assignments as stored, by paper id (library.current_topics names them)
COMPONENTS = "components.json"  # step 3d's labels as stored, by paper id (components.current_components)
VOCABULARY = "vocabulary.json"  # step 2's entries: other names of terms, acronyms
STATUS = "status.json"          # the pipeline's progress per Zotero PDF, for the status page
NEW = "new.json"                # ids of the papers marked as new: those the last bundle that added any added
EMBEDDINGS = "embeddings"       # <facet>.npz (step 4: embeddings, 2-D layout, consensus tree) and contribution.npz


def root() -> Path:
    """The bundle's directory, resolved once per load so that a publish meanwhile cannot mix two bundles."""
    return BUNDLE_DIR.resolve()


def read_json(name: str, default=None, at: Path | None = None):
    path = (at or root()) / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def embedding_path(target: str, at: Path | None = None) -> Path:
    """A facet's npz, or that of 'contribution'."""
    return (at or root()) / EMBEDDINGS / f"{target}.npz"


def version() -> str:
    """Changes with every bundle (its manifest), '' while there is none."""
    path = BUNDLE_DIR / MANIFEST
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.exists() else ""
