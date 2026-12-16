"""Your own lists of papers in Zotero, live through its web API: paper projects and bookmark lists.

Each kind is the collections directly under one collection of the config (zotero.projects_root, zotero.bookmarks_root).
The app highlights one list of each kind and adds papers to it; a new bookmark list can be made from the app. Papers
are only added, and an add can be undone: taking out others, renaming, and deleting lists happen in Zotero.
"""

from libwalk_core import zotero_api

from . import zotero_live
from .zotero_live import NoCollection

ROOTS = {"project": "projects_root", "bookmark": "bookmarks_root"}  # kind: its setting under zotero
CREATABLE = {"bookmark"}


def lists(kind: str, **age) -> list[dict]:
    """The kind's lists, {key, name}, by name."""
    root = zotero_live.named(ROOTS[kind], **age)["key"]
    return sorted(({"key": c["key"], "name": c["data"]["name"]} for c in zotero_live.collections()
                   if c["data"]["parentCollection"] == root), key=lambda x: x["name"].casefold())


def _check(kind: str, key: str) -> None:
    if key not in {x["key"] for x in lists(kind)}:
        raise NoCollection(f"No {kind} {key}.")


def item_keys(kind: str, key: str) -> list[str]:
    """Zotero item keys of a list's papers, its subcollections included."""
    _check(kind, key)
    kids: dict[str, list[str]] = {}
    for c in zotero_live.collections():
        kids.setdefault(c["data"]["parentCollection"] or "", []).append(c["key"])
    todo, found = [key], set()
    while todo:
        k = todo.pop()
        found.update(zotero_live.item_keys(k)[0])
        todo += kids.get(k, [])
    return sorted(found)


def add(kind: str, key: str, items: list[str]) -> tuple[list[str], list[str]]:
    """Put Zotero items into a list; their other collections stay. Returns those that are in it now (the API refuses
    items that changed meanwhile, and trashed ones are not found), and of them the ones this call put there."""
    _check(kind, key)
    with zotero_live.client_lock:
        found = zotero_api.items(items)
        new = [it for it in found if key not in it["data"]["collections"]]
        refused = zotero_api.set_item_collections([(it, [*it["data"]["collections"], key]) for it in new]) if new else []
    return sorted({it["key"] for it in found} - set(refused)), sorted({it["key"] for it in new} - set(refused))


def undo_add(kind: str, key: str, items: list[str]) -> list[str]:
    """Take the items an add() put into a list out of it again; their other collections stay. Returns those still in it:
    the API refuses items that changed meanwhile."""
    _check(kind, key)
    with zotero_live.client_lock:
        there = [it for it in zotero_api.items(items) if key in it["data"]["collections"]]
        return sorted(zotero_api.set_item_collections([(it, [c for c in it["data"]["collections"] if c != key]) for it in there])) if there else []


def create(kind: str, name: str) -> dict:
    """A new list, {key, name}; the existing one if there is one of that name already."""
    if kind not in CREATABLE:
        raise NoCollection(f"A {kind} is made in Zotero.")
    name = " ".join(name.split())
    if not name:
        raise ValueError("A list needs a name.")
    with zotero_live.client_lock:
        root = zotero_live.named(ROOTS[kind], max_age=0)["key"]  # one of that name may have been made in Zotero just now
        if same := next((x for x in lists(kind) if x["name"].casefold() == name.casefold()), None):
            return same
        key = zotero_api.create_collections([{"name": name, "parentCollection": root}])[0]
        zotero_live.add_collection(key, name, root)
    return {"key": key, "name": name}
