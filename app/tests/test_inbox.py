"""The live Zotero inbox (inbox.py) against a fake web API."""

import httpx
import pytest

from libwalk_app import inbox, zotero_live


@pytest.fixture
def api(monkeypatch):
    """A fake Zotero: {collection key: (version, item keys)}; `asked` records each request's headers."""
    fake = {"data": {"K1": ("5", ["A", "B"])}, "asked": [], "colls": [{"key": "K1", "data": {"name": "_INBOX", "parentCollection": False}}]}

    def get(url, params, headers, timeout):
        fake["asked"].append(headers)
        key, req = url.split("/collections/")[1].split("/")[0], httpx.Request("GET", url)
        if fake.get("down"):
            raise httpx.ConnectError("down", request=req)
        if key not in fake["data"]:
            return httpx.Response(404, request=req)
        version, items = fake["data"][key]
        if headers.get("If-Modified-Since-Version") == version:
            return httpx.Response(304, request=req)
        return httpx.Response(200, text="\n".join(items), headers={"Last-Modified-Version": version}, request=req)
    monkeypatch.setattr(zotero_live.httpx, "get", get)
    monkeypatch.setattr(zotero_live.zotero_api, "library_id", lambda: "1")
    monkeypatch.setattr(zotero_live.zotero_api, "api_key", lambda: "test")
    monkeypatch.setattr(zotero_live.zotero_api, "collections", lambda: fake["colls"])
    monkeypatch.setattr(zotero_live, "_collections", {"at": 0.0, "list": []})
    monkeypatch.setattr(zotero_live.cfg.zotero, "inbox_collection", "_INBOX")
    monkeypatch.setattr(inbox, "FRESH", 0)
    monkeypatch.setattr(inbox, "_state", {"at": 0.0, "collection": "", "version": "", "items": []})
    fake["read"] = inbox.item_keys
    return fake


def test_follows_the_collection(api):
    assert api["read"]() == ["A", "B"]
    assert api["read"]() == ["A", "B"] and api["asked"][-1]["If-Modified-Since-Version"] == "5"  # 304: as before
    api["data"]["K1"] = ("6", ["B"])
    assert api["read"]() == ["B"]
    api["data"]["K1"] = ("7", [])
    assert api["read"]() == []


def test_one_answer_serves_every_page_for_a_while(api, monkeypatch):
    monkeypatch.setattr(inbox, "FRESH", 60)
    api["read"](), api["read"]()
    assert len(api["asked"]) == 1


def test_a_replaced_collection_is_found_again(api):
    api["read"]()
    api["data"] = {"K2": ("9", ["C"])}
    api["colls"] = [{"key": "K2", "data": {"name": "_INBOX", "parentCollection": False}}]
    assert api["read"]() == ["C"]
    api["data"], api["colls"] = {}, []
    for _ in range(2):
        with pytest.raises(zotero_live.NoCollection):
            api["read"]()


def test_an_outage_is_no_empty_inbox(api):
    api["read"]()
    api["down"] = True
    with pytest.raises(httpx.ConnectError):
        api["read"]()
    api["down"] = False
    assert api["read"]() == ["A", "B"]


def test_without_a_collection_or_key(api, monkeypatch):
    monkeypatch.setattr(zotero_live.zotero_api, "api_key", lambda: "")
    with pytest.raises(zotero_live.NoCollection):
        api["read"]()
    monkeypatch.setattr(zotero_live.cfg.zotero, "inbox_collection", "")
    with pytest.raises(zotero_live.NoCollection):
        api["read"]()
