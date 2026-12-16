"""The Zotero collection whose papers the app marks as new (zotero.inbox_collection), read live.

The app asks every few seconds while it is on screen, so this is one light request at most every FRESH seconds, and
only answered in full if the collection changed. Subcollections do not count.
"""

from threading import Lock
import time

import httpx

from . import zotero_live

FRESH = 10  # seconds an answer serves every open page

_lock = Lock()
_state = {"at": 0.0, "collection": "", "version": "", "items": []}


def item_keys() -> list[str]:
    """Zotero item keys in the collection now."""
    with _lock:
        if _state["collection"] and time.time() - _state["at"] < FRESH:
            return _state["items"]
        known = bool(_state["collection"])
        if not known:
            _find()
        try:
            answer = _ask()
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 404 or not known:
                raise
            _find(max_age=0)  # deleted since; there may be a new one of that name
            answer = _ask()
        if answer is not None:
            _state["items"], _state["version"] = answer
        _state["at"] = time.time()
        return _state["items"]


def _find(**age) -> None:
    _state.update(collection="", version="", items=[])
    _state["collection"] = zotero_live.named("inbox_collection", **age)["key"]


def _ask() -> tuple[list[str], str] | None:
    return zotero_live.item_keys(_state["collection"], _state["version"])
