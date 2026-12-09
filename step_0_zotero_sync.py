"""Step 0: Keep a copy of the library's metadata from the Zotero web API (data/zotero_metadata.json).

zotero_db.load_metadata() reads it (zotero.metadata = "api"), so the steps get titles, authors and years of the live
library instead of a copied zotero.sqlite that falls behind. Each run asks only for what changed since the library
version stored with the copy: items and attachments edited, added, trashed or deleted. The first run fetches the
top-level items and attachments (~1 min for ~3000); later runs take seconds. Notes and annotations are not kept.

  uv run python step_0_zotero_sync.py          # update the copy
  uv run python step_0_zotero_sync.py --full   # fetch everything again
"""

import argparse
import json
import time

from config import ZOTERO_CACHE_PATH, cfg


def compact(it: dict) -> dict:
    """What the pipeline needs of an API item: parents' bibliographic fields, attachments' parent and file type."""
    d = it["data"]
    out = {"type": d["itemType"], "trashed": bool(d.get("deleted"))}
    if d["itemType"] == "attachment":
        return {**out, "parent": d.get("parentItem"), "content_type": d.get("contentType"), "file": d.get("filename")}
    return {**out, "title": d.get("title") or "",
            "creators": [[c["creatorType"], c.get("lastName") or c.get("name") or ""] for c in d.get("creators", [])],
            "date": it.get("meta", {}).get("parsedDate", ""),
            "venue": d.get("publicationTitle") or d.get("proceedingsTitle") or d.get("bookTitle") or None,
            "doi": d.get("DOI") or None}


def load_cache() -> dict:
    if ZOTERO_CACHE_PATH.exists():
        return json.loads(ZOTERO_CACHE_PATH.read_text(encoding="utf-8"))
    return {"version": 0, "items": {}}


def main(full: bool = False) -> None:
    import zotero_api as z

    if not z.api_key():
        print(f"Skipping: no Zotero API key in {cfg.zotero.api_key_env}; keeping {ZOTERO_CACHE_PATH.name} as it is.")
        return
    cache = {"version": 0, "items": {}} if full else load_cache()
    since = cache["version"]
    t = time.time()
    version = z.library_version()  # before reading: anything changed meanwhile comes again next time
    if version == since:
        print(f"Zotero metadata up to date (library version {version}, {len(cache['items'])} items).")
        return
    changed = z.changed_items(since)
    gone = z.deleted_keys(since) if since else []
    for it in changed:
        cache["items"][it["key"]] = compact(it)
    for key in gone:
        cache["items"].pop(key, None)
    cache["version"] = version
    ZOTERO_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = ZOTERO_CACHE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ZOTERO_CACHE_PATH)
    print(f"Zotero metadata: {len(changed)} items changed, {len(gone)} deleted since version {since}; "
          f"now {len(cache['items'])} items at version {version} ({time.time() - t:.0f} s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true", help="fetch all items again instead of the changes")
    main(parser.parse_args().full)
