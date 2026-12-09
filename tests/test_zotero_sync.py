from step_6_zotero_collections import plan

TREE = [{"name": "Optics", "definition": "", "subtopics": [{"name": "Cn2", "definition": ""}, {"name": "Links", "definition": ""}]},
        {"name": "ABL", "definition": "", "subtopics": [{"name": "SBL", "definition": ""}]}]
NAME = "Topic tree (auto)"


def coll(key, name, parent=""):
    return {"key": key, "version": 1, "data": {"name": name, "parentCollection": parent or False}}


def item(key, *cols):
    return {"key": key, "version": 1, "data": {"collections": list(cols)}}


def test_first_run_creates_everything_and_keeps_other_collections():
    p = plan(TREE, {"A": {"Optics › Cn2"}}, [coll("MINE", "My reading list")], [item("A", "MINE"), item("B")], NAME)
    assert p.root is None and ("", "") in p.create
    assert {path for path, _ in p.create} == {"", "Optics", "ABL", "Optics › Cn2", "Optics › Links", "ABL › SBL"}
    assert p.changes == [(item("A", "MINE"), ["MINE", "Optics › Cn2"])]  # path until the collection exists
    assert not p.delete


def test_second_run_moves_renames_and_leaves_the_rest():
    colls = [coll("R", NAME), coll("O", "Optics", "R"), coll("C", "Cn2", "O"), coll("L", "Old links", "O"),
             coll("X", "Gone topic", "R"), coll("Y", "Sub", "X"), coll("MINE", "My reading list")]
    items = [item("A", "MINE", "C"),        # stays in Cn2
             item("B", "L"),                # Old links was renamed to Links
             item("C1", "C", "MINE"),       # no longer assigned: leaves Cn2 only
             item("D", "Y")]                # its topic is gone; now under SBL
    wanted = {"A": {"Optics › Cn2"}, "B": {"Optics › Links"}, "D": {"ABL › SBL"}, "Z": {"ABL › SBL"}}
    p = plan(TREE, wanted, colls, items, NAME)
    assert p.root == "R"
    assert {c["key"] for c in p.delete} == {"L", "X"}           # Y goes with X
    assert {path for path, _ in p.create} == {"ABL", "ABL › SBL", "Optics › Links"}
    changes = {it["key"]: cols for it, cols in p.changes}
    assert changes == {"B": ["Optics › Links"], "C1": ["MINE"], "D": ["ABL › SBL"]}
    assert p.missing == ["Z"]


def test_unknown_labels_are_ignored_and_duplicates_removed():
    colls = [coll("R", NAME), coll("R2", NAME), coll("O", "Optics", "R"), coll("O2", "Optics", "R")]
    p = plan(TREE, {"A": {"Nowhere › Else"}}, colls, [item("A")], NAME)
    assert {c["key"] for c in p.delete} == {"R2", "O2"} and not p.changes
