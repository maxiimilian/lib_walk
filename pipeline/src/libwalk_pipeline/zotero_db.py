"""Item metadata of the Zotero library, keyed by attachment key.

The attachment key names each file in Zotero's storage (<key>.zip in WebDAV storage, storage/<key>/ in a local
Zotero), so it is the paper id throughout the pipeline. Two sources, chosen by zotero.metadata in the config:
- "api": the copy step 0 keeps of the live library (data/zotero_metadata.json, through the web API);
- "sqlite": a zotero.sqlite (paths.zotero_db), e.g. the live one of Zotero on this machine (read without a lock,
  so Zotero may keep it open). Also the fallback while there is no API copy yet.
"""

import json
from pathlib import Path
import sqlite3
import sys

from libwalk_core.config import ZOTERO_CACHE_PATH, ZOTERO_DB, cfg

FIELD_QUERY = """
    SELECT v.value FROM itemData d
    JOIN fields f USING (fieldID) JOIN itemDataValues v USING (valueID)
    WHERE d.itemID = p.itemID AND f.fieldName = '{}'
"""
# Items in Zotero's trash are left out, even while their files are still in the storage.
ITEM_QUERY = f"""
    SELECT a.key, p.key, p.itemID, t.typeName,
        ({FIELD_QUERY.format("title")}), ({FIELD_QUERY.format("date")}),
        ({FIELD_QUERY.format("publicationTitle")}), ({FIELD_QUERY.format("DOI")})
    FROM items a
    JOIN itemAttachments ia ON ia.itemID = a.itemID
    JOIN items p ON p.itemID = ia.parentItemID
    JOIN itemTypes t ON t.itemTypeID = p.itemTypeID
    WHERE a.itemID NOT IN (SELECT itemID FROM deletedItems) AND p.itemID NOT IN (SELECT itemID FROM deletedItems)
"""
CREATOR_QUERY = """
    SELECT ic.itemID, ct.creatorType, c.lastName FROM itemCreators ic
    JOIN creators c USING (creatorID) JOIN creatorTypes ct USING (creatorTypeID)
    ORDER BY ic.itemID, ic.orderIndex
"""


def uses_api_copy() -> bool:
    """Whether the metadata comes from step 0's copy of the live library; then an attachment missing from it was
    deleted or trashed in Zotero."""
    return cfg.zotero.metadata == "api" and ZOTERO_CACHE_PATH.exists()


def load_metadata() -> dict[str, dict]:
    """Metadata of each attachment's parent item: title, authors, year, venue, DOI, item type.

    Authors are the item's authors; editors or other creators only when it has none (e.g. an edited
    volume). Items in the trash are left out. Without any source (e.g. a fresh machine) it returns nothing,
    and step 4 guesses titles.
    """
    if uses_api_copy():
        return from_api_copy()
    if cfg.zotero.metadata == "api":
        print(f"No copy of the Zotero metadata yet ({ZOTERO_CACHE_PATH.name}): run step 0. Reading {ZOTERO_DB.name}.",
              file=sys.stderr)
    return from_sqlite()


def from_api_copy() -> dict[str, dict]:
    items = json.loads(ZOTERO_CACHE_PATH.read_text(encoding="utf-8"))["items"]
    meta = {}
    for key, a in items.items():
        parent = items.get(a.get("parent") or "")
        if a["type"] != "attachment" or a["trashed"] or not parent or parent["trashed"]:
            continue
        by_kind: dict[str, list[str]] = {}
        for kind, name in parent["creators"]:
            by_kind.setdefault(kind, []).append(name)
        date = parent["date"] or ""
        meta[key] = {
            "zotero_key": a["parent"],
            "item_type": parent["type"],
            "title": parent["title"],
            "authors": by_kind.get("author") or next(iter(by_kind.values()), []),
            "year": int(date[:4]) if date[:4].isdigit() and date[:4] != "0000" else None,
            "venue": parent["venue"],
            "doi": parent["doi"],
        }
    return meta


def from_sqlite(db_path: Path = ZOTERO_DB) -> dict[str, dict]:
    if not db_path.exists():
        print(f"No Zotero database at {db_path} (paths.zotero_db); titles are guessed from the documents.",
              file=sys.stderr)
        return {}
    # immutable=1 reads without taking a lock, so it works while Zotero has the database open.
    db = sqlite3.connect(f"file:{db_path}?mode=ro&immutable=1", uri=True)
    try:
        creators: dict[int, dict[str, list[str]]] = {}
        for item_id, kind, last_name in db.execute(CREATOR_QUERY):
            creators.setdefault(item_id, {}).setdefault(kind, []).append(last_name)
        meta = {}
        for key, parent_key, item_id, item_type, title, date, venue, doi in db.execute(ITEM_QUERY):
            by_kind = creators.get(item_id, {})
            authors = by_kind.get("author") or next(iter(by_kind.values()), [])
            meta[key] = {
                "zotero_key": parent_key,
                "item_type": item_type,
                "title": title,
                "authors": authors,
                # Zotero stores dates as 'YYYY-MM-DD originalText'; unknown parts are 00.
                "year": int(date[:4]) if date and date[:4].isdigit() and date[:4] != "0000" else None,
                "venue": venue,
                "doi": doi,
            }
        return meta
    finally:
        db.close()
