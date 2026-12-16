"""Paper projects and bookmark lists (paper_lists.py) against a fake Zotero."""

import pytest

from libwalk_app import paper_lists, zotero_live


def coll(key, name, parent=False):
    return {"key": key, "data": {"name": name, "parentCollection": parent}}


@pytest.fixture
def zotero(monkeypatch):
    """A fake library: collections, and each item's collections; `refuse` holds items the API will not change."""
    fake = {"colls": [coll("P", "PROJECTS"), coll("P1", "Thesis", "P"), coll("P2", "Draft", "P1"), coll("B", "BOOKMARKS"),
                      coll("B2", "to read", "B"), coll("B1", "Methods", "B"), coll("X", "Else")],
            "items": {"I1": ["X"], "I2": ["P1"], "I3": ["P2"]}, "refuse": set(), "writes": 0}

    def set_item_collections(changes):
        fake["writes"] += 1
        for it, cols in changes:
            if it["key"] not in fake["refuse"]:
                fake["items"][it["key"]] = cols
        return [it["key"] for it, _ in changes if it["key"] in fake["refuse"]]

    def create_collections(specs):
        fake["colls"] = [*fake["colls"], coll("NEW", specs[0]["name"], specs[0]["parentCollection"])]
        return ["NEW"]
    api = paper_lists.zotero_api
    monkeypatch.setattr(api, "api_key", lambda: "test")
    monkeypatch.setattr(api, "collections", lambda: fake["colls"])
    monkeypatch.setattr(zotero_live, "item_keys", lambda k: ([i for i, cs in fake["items"].items() if k in cs], "1"))
    monkeypatch.setattr(api, "items", lambda keys: [{"key": k, "version": 1, "data": {"collections": fake["items"][k]}}
                                                    for k in keys if k in fake["items"]])
    monkeypatch.setattr(api, "set_item_collections", set_item_collections)
    monkeypatch.setattr(api, "create_collections", create_collections)
    monkeypatch.setattr(zotero_live.cfg.zotero, "projects_root", "PROJECTS")
    monkeypatch.setattr(zotero_live.cfg.zotero, "bookmarks_root", "BOOKMARKS")
    monkeypatch.setattr(zotero_live, "_collections", {"at": 0.0, "list": []})
    return fake


def test_lists_of_each_kind(zotero):
    assert [x["name"] for x in paper_lists.lists("project")] == ["Thesis"]
    assert paper_lists.lists("bookmark") == [{"key": "B1", "name": "Methods"}, {"key": "B2", "name": "to read"}]


def test_items_include_subcollections(zotero):
    assert paper_lists.item_keys("project", "P1") == ["I2", "I3"]


def test_a_list_must_be_of_its_kind(zotero):
    for kind, key in (("bookmark", "P1"), ("project", "B1"), ("bookmark", "X"), ("bookmark", "B")):
        with pytest.raises(paper_lists.NoCollection):
            paper_lists.add(kind, key, ["I1"])
    assert zotero["items"]["I1"] == ["X"]


def test_adding_keeps_other_collections(zotero):
    zotero["refuse"] = {"I3"}
    assert paper_lists.add("bookmark", "B1", ["I1", "I2", "I3", "GONE"]) == (["I1", "I2"], ["I1", "I2"])
    assert zotero["items"] == {"I1": ["X", "B1"], "I2": ["P1", "B1"], "I3": ["P2"]}
    assert paper_lists.add("bookmark", "B1", ["I1"]) == (["I1"], []) and zotero["writes"] == 1  # there already: nothing written


def test_undo_takes_out_only_what_the_add_put_in(zotero):
    zotero["items"]["I2"] = ["P1", "B1"]  # in the list before
    _, added = paper_lists.add("bookmark", "B1", ["I1", "I2", "I3"])
    assert added == ["I1", "I3"]
    zotero["refuse"] = {"I3"}
    assert paper_lists.undo_add("bookmark", "B1", added) == ["I3"]
    assert zotero["items"] == {"I1": ["X"], "I2": ["P1", "B1"], "I3": ["P2", "B1"]}
    zotero["refuse"], writes = set(), zotero["writes"]
    assert paper_lists.undo_add("bookmark", "B1", ["I3"]) == []
    assert paper_lists.undo_add("bookmark", "B1", ["I3", "GONE"]) == [] and zotero["writes"] == writes + 1  # out already
    with pytest.raises(paper_lists.NoCollection):
        paper_lists.undo_add("bookmark", "X", ["I1"])
    assert zotero["items"]["I1"] == ["X"]


def test_new_bookmark_list(zotero):
    assert paper_lists.create("bookmark", "  Closure  ideas ") == {"key": "NEW", "name": "Closure ideas"}
    assert "Closure ideas" in [x["name"] for x in paper_lists.lists("bookmark")]
    assert paper_lists.create("bookmark", "METHODS")["key"] == "B1"  # the one there is
    with pytest.raises(ValueError):
        paper_lists.create("bookmark", " ")
    with pytest.raises(paper_lists.NoCollection):
        paper_lists.create("project", "Book")


def test_reasons_when_there_are_none(zotero, monkeypatch):
    monkeypatch.setattr(zotero_live.cfg.zotero, "bookmarks_root", "NOWHERE")
    with pytest.raises(paper_lists.NoCollection, match="NOWHERE"):
        paper_lists.lists("bookmark")
    monkeypatch.setattr(zotero_live.cfg.zotero, "bookmarks_root", "")
    with pytest.raises(paper_lists.NoCollection, match="bookmarks_root"):
        paper_lists.lists("bookmark")


def test_reload_sees_a_list_made_in_zotero(zotero):
    assert len(paper_lists.lists("bookmark")) == 2
    zotero["colls"] = [*zotero["colls"], coll("B3", "Anisotropy", "B")]
    assert len(paper_lists.lists("bookmark")) == 2  # the list of collections is kept for a while
    assert len(paper_lists.lists("bookmark", max_age=0)) == 3
