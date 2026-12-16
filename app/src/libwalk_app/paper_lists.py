"""Your own lists of papers in Zotero, live through its web API: paper projects and bookmark lists.

Each kind is the collections directly under one collection of the config (zotero.projects_root, zotero.bookmarks_root).
The app highlights one list of each kind and adds papers to it; a new bookmark list can be made from the app. Papers
are only ever added: taking one out, renaming, and deleting lists happen in Zotero.
"""

from threading import RLock
import time

from libwalk_core import zotero_api
from libwalk_core.config import cfg

ROOTS = {"project": "projects_root", "bookmark": "bookmarks_root"}  # kind: its setting under zotero
CREATABLE = {"bookmark"}
FRESH = 60  # seconds the library's list of collections is kept; lists made in Zotero show up after it

# pyzotero's shared client keeps state between the pages of one answer, and the app asks for several things at once.
_zotero = RLock()
_collections = {"at": 0.0, "list": []}


class NoList(LookupError):
    """There is no such list, or none can be read: the reason, for the user."""


def collections() -> list[dict]:
    """Every collection of the Zotero library."""
    with _zotero:
        if time.time() - _collections["at"] > FRESH:
            _collections.update(list=zotero_api.collections(), at=time.time())
        return _collections["list"]


def root_name(kind: str) -> str:
    return getattr(cfg.zotero, ROOTS[kind])


def _root(kind: str) -> dict:
    name = root_name(kind)
    if not name:
        raise NoList(f"No zotero.{ROOTS[kind]} in the config.")
    if not zotero_api.api_key():
        raise NoList(f"The server has no Zotero API key ({cfg.zotero.api_key_env}).")
    root = zotero_api.find_collection(collections(), name)
    if not root:
        raise NoList(f"No collection '{name}' in the library.")
    return root


def lists(kind: str) -> list[dict]:
    """The kind's lists, {key, name}, by name."""
    root = _root(kind)["key"]
    return sorted(({"key": c["key"], "name": c["data"]["name"]} for c in collections()
                   if c["data"]["parentCollection"] == root), key=lambda x: x["name"].casefold())


def _check(kind: str, key: str) -> None:
    if key not in {x["key"] for x in lists(kind)}:
        raise NoList(f"No {kind} {key}.")


def item_keys(kind: str, key: str) -> list[str]:
    """Zotero item keys of a list's papers, its subcollections included."""
    _check(kind, key)
    kids: dict[str, list[str]] = {}
    for c in collections():
        kids.setdefault(c["data"]["parentCollection"] or "", []).append(c["key"])
    todo, found = [key], set()
    with _zotero:
        while todo:
            k = todo.pop()
            found.update(zotero_api.collection_item_keys(k))
            todo += kids.get(k, [])
    return sorted(found)


def add(kind: str, key: str, items: list[str]) -> list[str]:
    """Put Zotero items into a list; their other collections stay. Returns those that are in it now: the API refuses
    items that changed meanwhile, and trashed ones are not found."""
    _check(kind, key)
    with _zotero:
        found = zotero_api.items(items)
        new = [it for it in found if key not in it["data"]["collections"]]
        refused = zotero_api.set_item_collections([(it, [*it["data"]["collections"], key]) for it in new]) if new else []
    return sorted({it["key"] for it in found} - set(refused))


def create(kind: str, name: str) -> dict:
    """A new list, {key, name}; the existing one if there is one of that name already."""
    if kind not in CREATABLE:
        raise NoList(f"A {kind} is made in Zotero.")
    name = " ".join(name.split())
    if not name:
        raise ValueError("A list needs a name.")
    with _zotero:
        _collections["at"] = 0.0  # one of that name may have been made in Zotero just now
        root = _root(kind)["key"]
        if same := next((x for x in lists(kind) if x["name"].casefold() == name.casefold()), None):
            return same
        key = zotero_api.create_collections([{"name": name, "parentCollection": root}])[0]
        # Listed here rather than read again: the API may take a moment to show it
        _collections["list"] = [*_collections["list"], {"key": key, "data": {"name": name, "parentCollection": root}}]
    return {"key": key, "name": name}
