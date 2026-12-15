"""Connector to the Zotero web API (pyzotero): reading and writing the library online.

Settings: [zotero] in the config. library_id is the numeric user (or group) id; empty reads the user id from the
local zotero.sqlite. The key comes from the variable api_key_env names (create one at
https://www.zotero.org/settings/keys; writing needs "Allow write access"). The local database (zotero_db.py) stays
the fast read-only source for metadata; this connector is for what has to go back into Zotero.
"""

from collections.abc import Iterable
import functools
import sqlite3

from pyzotero import zotero

from .config import ZOTERO_DB, cfg, secret

BATCH = 50  # objects per write or keyed read; the API's limit


def library_id() -> str:
    if cfg.zotero.library_id:
        return str(cfg.zotero.library_id)
    if cfg.zotero.library_type == "user" and ZOTERO_DB.exists():
        db = sqlite3.connect(f"file:{ZOTERO_DB}?mode=ro&immutable=1", uri=True)
        try:
            row = db.execute("SELECT value FROM settings WHERE setting = 'account' AND key = 'userID'").fetchone()
        finally:
            db.close()
        if row:
            return str(row[0])
    raise SystemExit("Set zotero.library_id in the config (the userID on https://www.zotero.org/settings/keys)")


def api_key() -> str:
    return secret(cfg.zotero.api_key_env)


@functools.cache
def client() -> zotero.Zotero:
    key = api_key()
    if not key:
        raise SystemExit(f"Set {cfg.zotero.api_key_env} in .env to a Zotero API key "
                         "(https://www.zotero.org/settings/keys)")
    return zotero.Zotero(library_id(), cfg.zotero.library_type, key)


def chunks(xs: list, n: int = BATCH) -> Iterable[list]:
    for i in range(0, len(xs), n):
        yield xs[i : i + n]


# ---------- reading ----------
def key_access() -> dict:
    """What the key may do: {"library": bool, "write": bool, ...} for this library."""
    info = client().key_info()
    access = info.get("access", {})
    return access.get("user", {}) if cfg.zotero.library_type == "user" else access.get("groups", {}).get(library_id(), {})


def collections() -> list[dict]:
    """Every collection of the library (API objects: key, version, data.name, data.parentCollection)."""
    zot = client()
    return zot.everything(zot.collections(limit=100))


def top_items() -> list[dict]:
    """Every top-level item (no attachments or notes), with data.collections."""
    zot = client()
    return zot.everything(zot.top(limit=100))


def library_version() -> int:
    return client().last_modified_version()


def changed_items(since: int) -> list[dict]:
    """Top-level items and attachments changed after library version `since` (0: all), trashed ones included (their
    data.deleted is set), without notes and annotations."""
    zot = client()
    top = zot.everything(zot.top(since=since, includeTrashed=1, limit=100))
    attachments = zot.everything(zot.items(itemType="attachment", since=since, includeTrashed=1, limit=100))
    return top + attachments


def deleted_keys(since: int) -> list[str]:
    """Items deleted for good (not just trashed) after library version `since`."""
    return client().deleted(since=since).get("items", [])


def items(keys: list[str]) -> list[dict]:
    zot = client()
    return [it for part in chunks(sorted(set(keys))) for it in zot.items(itemKey=",".join(part), limit=BATCH)]


def collection_paths(colls: list[dict]) -> dict[str, str]:
    """Each collection's path of names from the top ('Projects/2022_PhD/_Papers_Projects')."""
    by_key = {c["key"]: c for c in colls}

    def path(c: dict) -> str:
        parent = by_key.get(c["data"]["parentCollection"] or "")
        return (path(parent) + "/" if parent else "") + c["data"]["name"]
    return {c["key"]: path(c) for c in colls}


def find_collection(colls: list[dict], path: str) -> dict | None:
    """The collection at a path of names; case, spaces and underscores do not matter."""
    norm = lambda p: "/".join("".join(ch for ch in part.casefold() if ch.isalnum()) for part in p.strip("/").split("/"))
    paths = collection_paths(colls)
    return next((c for c in colls if norm(paths[c["key"]]) == norm(path)), None)


def collection_item_keys(key: str) -> list[str]:
    """Top-level items of a collection."""
    zot = client()
    return [it["key"] for it in zot.everything(zot.collection_items_top(key, limit=100))]


# ---------- writing ----------
def add_to_collection(collection: str, item_key: str) -> bool:
    """Put an item into a collection as well, keeping its other collections; False if it was there already."""
    zot = client()
    item = zot.item(item_key)
    if collection in item["data"]["collections"]:
        return False
    zot.addto_collection(collection, item)
    return True


def create_collections(specs: list[dict]) -> list[str]:
    """Create collections ({name, parentCollection}); returns their keys in the same order."""
    keys = []
    for part in chunks(specs):
        res = client().create_collections([dict(s) for s in part])
        if res.get("failed"):
            raise RuntimeError(f"Zotero refused to create collections: {res['failed']}")
        keys += [res["successful"][str(i)]["key"] for i in range(len(part))]
    return keys


def delete_collections(colls: list[dict]) -> None:
    """Delete collections (API objects with key and version). Their items stay in the library.

    One at a time: a multi-object delete needs the library's version as its precondition, and pyzotero sends the
    first object's, which fails as soon as anything else in the library changed."""
    for c in colls:
        client().delete_collection(c)


def set_item_collections(changes: list[tuple[dict, list[str]]]) -> list[str]:
    """Give each item (an API object) a new list of collections. Returns the keys of items the API refused, e.g.
    because they changed since they were read; those are left as they were."""
    zot, failed = client(), []
    for part in chunks(changes):
        zot.update_items([{"key": it["key"], "version": it["version"], "collections": cols} for it, cols in part])
        failed += [part[int(i)][0]["key"] for i in (zot.request.json().get("failed") or {})]
    return failed
