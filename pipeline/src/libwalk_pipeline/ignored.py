"""PDFs to leave out of the pipeline, kept by hand in data/curated/ignore.txt: one attachment key per line, comments
after '#'. Every step lists its papers through papers_in() or checks ignored(), so an ignored PDF is neither converted
nor sent to the LLM, and it drops off the map, the status page, and the Zotero collections. What the steps already wrote
for it stays in data/work/ and counts again once its line is removed."""

from pathlib import Path
import re

from libwalk_core.config import IGNORE_PATH


def read_ignored(path: Path) -> set[str]:
    out = set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines() if path.exists() else [], 1):
        key = line.split("#", 1)[0].strip()
        if not key:
            continue
        if not re.fullmatch(r"[A-Z0-9]{8}", key):
            raise SystemExit(f"{path.name}, line {n}: {key!r} is not one attachment key (8 capital letters and digits); "
                             "comments go after a '#'")
        out.add(key)
    return out


def ignored() -> set[str]:
    return read_ignored(IGNORE_PATH)


def papers_in(directory: Path) -> list[Path]:
    """A step's files, <key>.json per paper, without the ignored ones."""
    skip = ignored()
    return [p for p in sorted(directory.glob("*.json")) if p.stem not in skip]
