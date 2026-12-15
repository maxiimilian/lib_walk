from libwalk_pipeline.step_6_zotero_collections import Mirror, plan

TOPICS = [{"name": "Optics", "children": [{"name": "Cn2", "children": []}, {"name": "Links", "children": []}]},
          {"name": "ABL", "children": [{"name": "SBL", "children": []}]}]
T = "Topic tree (auto)"


def coll(key, name, parent=""):
    return {"key": key, "version": 1, "data": {"name": name, "parentCollection": parent or False}}


def item(key, *cols):
    return {"key": key, "version": 1, "data": {"collections": list(cols)}}


def test_first_run_creates_everything_and_keeps_other_collections():
    p = plan([Mirror(T, TOPICS, {"A": {"Optics › Cn2"}})], [coll("MINE", "My reading list")], [item("A", "MINE"), item("B")])
    assert {path for path, _ in p.create} == {T, f"{T} › Optics", f"{T} › ABL", f"{T} › Optics › Cn2",
                                              f"{T} › Optics › Links", f"{T} › ABL › SBL"}
    assert p.changes == [(item("A", "MINE"), ["MINE", f"{T} › Optics › Cn2"])]  # a path until the collection exists
    assert not p.delete


def test_second_run_moves_renames_and_leaves_the_rest():
    colls = [coll("R", T), coll("O", "Optics", "R"), coll("C", "Cn2", "O"), coll("L", "Old links", "O"),
             coll("X", "Gone topic", "R"), coll("Y", "Sub", "X"), coll("MINE", "My reading list")]
    items = [item("A", "MINE", "C"),        # stays in Cn2
             item("B", "L"),                # Old links was renamed to Links
             item("C1", "C", "MINE"),       # no longer assigned: leaves Cn2 only
             item("D", "Y")]                # its topic is gone; now under SBL
    wanted = {"A": {"Optics › Cn2"}, "B": {"Optics › Links"}, "D": {"ABL › SBL"}, "Z": {"ABL › SBL"}}
    p = plan([Mirror(T, TOPICS, wanted)], colls, items)
    assert {c["key"] for c in p.delete} == {"L", "X"}           # Y goes with X
    assert {path for path, _ in p.create} == {f"{T} › ABL", f"{T} › ABL › SBL", f"{T} › Optics › Links"}
    changes = {it["key"]: cols for it, cols in p.changes}
    assert changes == {"B": [f"{T} › Optics › Links"], "C1": ["MINE"], "D": [f"{T} › ABL › SBL"]}
    assert p.missing == ["Z"]


def test_two_mirrors_in_one_pass():
    comps = [{"name": "Radiation", "children": []}, {"name": "Convection", "children": []}]
    colls = [coll("R", T), coll("O", "Optics", "R"), coll("C", "Cn2", "O"), coll("M", "Model components (auto)"),
             coll("RAD", "Radiation", "M"), coll("OLD", "Old component", "M"), coll("Q", "Sub", "RAD")]
    items = [item("A", "C", "OLD"), item("B", "RAD")]
    p = plan([Mirror(T, TOPICS, {"A": {"Optics › Cn2"}}),
              Mirror("Model components (auto)", comps, {"A": {"Radiation", "Convection"}, "B": {"Radiation"}})], colls, items)
    assert {c["key"] for c in p.delete} == {"OLD", "Q"}  # components hold no subcollections
    changes = {it["key"]: cols for it, cols in p.changes}
    assert changes == {"A": sorted(["C", "RAD", "Model components (auto) › Convection"])}  # one update per item


def test_unknown_labels_are_ignored_and_duplicates_removed():
    colls = [coll("R", T), coll("R2", T), coll("O", "Optics", "R"), coll("O2", "Optics", "R")]
    p = plan([Mirror(T, TOPICS, {"A": {"Nowhere › Else"}})], colls, [item("A")])
    assert {c["key"] for c in p.delete} == {"R2", "O2"} and not p.changes


def test_items_can_go_in_inner_collections():
    # A tag on a domain or topic files the item in that collection itself, next to its primary subtopic.
    colls = [coll("R", T), coll("O", "Optics", "R"), coll("C", "Cn2", "O"), coll("L", "Links", "O"), coll("A", "ABL", "R"),
             coll("S", "SBL", "A")]
    p = plan([Mirror(T, TOPICS, {"X": {"ABL › SBL", "Optics"}})], colls, [item("X", "S")])
    assert {it["key"]: cols for it, cols in p.changes} == {"X": ["O", "S"]}
    assert not p.create and not p.delete
