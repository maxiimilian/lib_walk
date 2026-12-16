"""Reading Zotero collections live through its web API: what your lists (paper_lists.py) and the inbox (inbox.py) share.

The library's list of collections comes through zotero_api's shared pyzotero client, which keeps state between calls:
hold `client_lock` around every use of it. The items of a collection are asked for directly, by key alone: one light
request however many there are.
"""

from threading import RLock
import time

import httpx

from libwalk_core import zotero_api
from libwalk_core.config import cfg

API = "https://api.zotero.org"
FRESH = 60  # seconds the list of collections is kept; one made in Zotero shows up after it, or with Reload

client_lock = RLock()
_collections = {"at": 0.0, "list": []}


class NoCollection(LookupError):
    """There is nothing to read, and asking again will not help: the reason, for the user."""


def collections(max_age: float = FRESH) -> list[dict]:
    """Every collection of the library, as read at most max_age seconds ago."""
    with client_lock:
        if time.time() - _collections["at"] > max_age:
            _collections.update(list=zotero_api.collections(), at=time.time())
        return _collections["list"]


def add_collection(key: str, name: str, parent: str) -> None:
    """Know a collection just made without reading the list again: the API may take a moment to show it."""
    with client_lock:
        _collections["list"] = [*_collections["list"], {"key": key, "data": {"name": name, "parentCollection": parent}}]


def named(setting: str, max_age: float = FRESH) -> dict:
    """The collection that zotero.<setting> in the config names."""
    name = getattr(cfg.zotero, setting)
    if not name:
        raise NoCollection(f"No zotero.{setting} in the config.")
    if not zotero_api.api_key():
        raise NoCollection(f"The server has no Zotero API key ({cfg.zotero.api_key_env}).")
    found = zotero_api.find_collection(collections(max_age), name)
    if not found:
        raise NoCollection(f"No collection '{name}' in the library.")
    return found


def item_keys(key: str, since: str = "") -> tuple[list[str], str] | None:
    """Keys of a collection's top-level items, without its subcollections', and the library version they are from; None
    if they have not changed since version `since`."""
    headers = {"Zotero-API-Version": "3", "Zotero-API-Key": zotero_api.api_key()}
    if since:
        headers["If-Modified-Since-Version"] = since
    r = httpx.get(f"{API}/{cfg.zotero.library_type}s/{zotero_api.library_id()}/collections/{key}/items/top",
                  params={"format": "keys"}, headers=headers, timeout=15)
    if r.status_code == 304:
        return None
    r.raise_for_status()
    return r.text.split(), r.headers.get("Last-Modified-Version", "")
