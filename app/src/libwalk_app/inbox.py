"""The Zotero collection whose papers the app marks as new (zotero.inbox_collection), read live through the web API.

The app asks every few seconds while it is on screen, so this is one light request: only the items' keys, and only if
the collection changed since the last answer. It does not go through zotero_api's shared client, which keeps state
between calls. Subcollections do not count.
"""

from collections.abc import Callable
from threading import Lock
import time

import httpx

from libwalk_core import zotero_api
from libwalk_core.config import cfg

API = "https://api.zotero.org"
FRESH = 10  # seconds an answer serves every open page

_lock = Lock()
_state = {"at": 0.0, "collection": "", "version": "", "items": []}


class NoInbox(LookupError):
    """There is nothing to read, and asking again will not help: the reason, for the user."""


def item_keys(collections: Callable[[], list[dict]]) -> list[str]:
    """Zotero item keys in the collection now. `collections` lists the library's, to find it by name."""
    if not cfg.zotero.inbox_collection:
        raise NoInbox("No zotero.inbox_collection in the config.")
    if not zotero_api.api_key():
        raise NoInbox(f"The server has no Zotero API key ({cfg.zotero.api_key_env}).")
    with _lock:
        if _state["collection"] and time.time() - _state["at"] < FRESH:
            return _state["items"]
        known = bool(_state["collection"])
        if not known:
            _find(collections())
        r = _ask()
        if r.status_code == 404 and known:  # deleted since; there may be a new one of that name
            _find(collections())
            r = _ask()
        if r.status_code != 304:
            r.raise_for_status()
            _state.update(version=r.headers.get("Last-Modified-Version", ""), items=r.text.split())
        _state["at"] = time.time()
        return _state["items"]


def _find(colls: list[dict]) -> None:
    c = zotero_api.find_collection(colls, cfg.zotero.inbox_collection)
    _state.update(collection=c["key"] if c else "", version="", items=[])
    if not c:
        raise NoInbox(f"No collection '{cfg.zotero.inbox_collection}' in the library.")


def _ask() -> httpx.Response:
    headers = {"Zotero-API-Version": "3", "Zotero-API-Key": zotero_api.api_key()}
    if _state["version"]:
        headers["If-Modified-Since-Version"] = _state["version"]
    return httpx.get(f"{API}/{cfg.zotero.library_type}s/{zotero_api.library_id()}/collections/{_state['collection']}"
                     "/items/top", params={"format": "keys"}, headers=headers, timeout=15)
