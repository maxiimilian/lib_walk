"""Item metadata from a Zotero database (zotero.sqlite), keyed by attachment key.

The attachment key names each file in Zotero's storage (data/1_lib/<key>.zip), so it is the
paper id throughout the pipeline. Point ZOTERO_DB at the live library's zotero.sqlite in production.
"""

import os
from pathlib import Path
import sqlite3

ZOTERO_DB = Path(os.environ.get("ZOTERO_DB", "data/zotero.sqlite"))

FIELD_QUERY = """
    SELECT v.value FROM itemData d
    JOIN fields f USING (fieldID) JOIN itemDataValues v USING (valueID)
    WHERE d.itemID = p.itemID AND f.fieldName = '{}'
"""
ITEM_QUERY = f"""
    SELECT a.key, p.key, p.itemID, t.typeName,
        ({FIELD_QUERY.format("title")}), ({FIELD_QUERY.format("date")}),
        ({FIELD_QUERY.format("publicationTitle")}), ({FIELD_QUERY.format("DOI")})
    FROM items a
    JOIN itemAttachments ia ON ia.itemID = a.itemID
    JOIN items p ON p.itemID = ia.parentItemID
    JOIN itemTypes t ON t.itemTypeID = p.itemTypeID
"""
CREATOR_QUERY = """
    SELECT ic.itemID, c.lastName FROM itemCreators ic JOIN creators c USING (creatorID)
    ORDER BY ic.itemID, ic.orderIndex
"""


def load_metadata(db_path: Path = ZOTERO_DB) -> dict[str, dict]:
    """Metadata of each attachment's parent item: title, authors, year, venue, DOI, item type."""
    # immutable=1 reads without taking a lock, so it works while Zotero has the database open.
    db = sqlite3.connect(f"file:{db_path}?mode=ro&immutable=1", uri=True)
    try:
        authors: dict[int, list[str]] = {}
        for item_id, last_name in db.execute(CREATOR_QUERY):
            authors.setdefault(item_id, []).append(last_name)
        meta = {}
        for key, parent_key, item_id, item_type, title, date, venue, doi in db.execute(ITEM_QUERY):
            meta[key] = {
                "zotero_key": parent_key,
                "item_type": item_type,
                "title": title,
                "authors": authors.get(item_id, []),
                # Zotero stores dates as 'YYYY-MM-DD originalText'; unknown parts are 00.
                "year": int(date[:4]) if date and date[:4].isdigit() and date[:4] != "0000" else None,
                "venue": venue,
                "doi": doi,
            }
        return meta
    finally:
        db.close()
