"""How the server answers when Zotero has no such collection, fails, or is not set up (server.asks_zotero)."""

import pytest

from libwalk_app import server
from libwalk_app.zotero_live import NoCollection


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(server, "synced", server.mcp_server.version)  # no library needed
    return server.app.test_client()


def fails(with_):
    def f(*args, **kwargs):
        raise with_
    return f


def test_a_reason_instead_of_a_crash(client, monkeypatch):
    for error, status, text in ((NoCollection("No collection 'X' in the library."), 404, "No collection 'X'"),
                                (ConnectionError("down"), 502, "down"),
                                (SystemExit("Set zotero.library_id in the config"), 502, "library_id")):
        monkeypatch.setattr(server.paper_lists, "lists", fails(error))
        r = client.get("/api/lists/project")
        assert r.status_code == status and text in r.json["error"]


def test_the_inbox_tells_none_from_an_outage(client, monkeypatch):
    monkeypatch.setattr(server.inbox, "item_keys", fails(NoCollection("No zotero.inbox_collection in the config.")))
    r = client.get("/api/inbox")
    assert r.status_code == 200 and r.json["items"] == [] and "inbox_collection" in r.json["reason"]
    monkeypatch.setattr(server.inbox, "item_keys", fails(ConnectionError("down")))
    assert client.get("/api/inbox").status_code == 502


def test_bad_requests(client):
    assert client.post("/api/lists/bookmark", json={"name": " "}).status_code == 400
    assert client.post("/api/lists/bookmark/K/add", json={}).status_code == 400
    for body in ({}, {"items": []}, {"items": [1]}, {"items": "I1"}):
        assert client.post("/api/lists/bookmark/K/undo", json=body).status_code == 400
    assert client.get("/api/lists/other").status_code == 404
