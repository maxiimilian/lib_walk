from libwalk_core import components, library, topic_tree
from libwalk_core.library import contribution_text


def test_contribution_text():
    # The new method, then other methods the paper proposes or modifies, without repeating names the new method has.
    c = {"new_method": "MYNN-EDMF scheme with a new mixing length", "method_is_main": True, "knowledge": "methods",
         "methods": [{"name": "MYNN-EDMF", "role": "proposed"}, {"name": "mass-flux plumes", "role": "proposed"},
                     {"name": "WRF", "role": "used"}, {"name": "surface layer", "role": "modified"}]}
    assert contribution_text({"contribution": c}) == ("MYNN-EDMF scheme with a new mixing length. Proposes mass-flux plumes. "
                                                      "Modifies surface layer")
    assert contribution_text({"contribution": {**c, "new_method": ""}}).startswith("Proposes MYNN-EDMF, mass-flux plumes")
    assert contribution_text({"contribution": None}) == ""


def test_current_topics_and_components(monkeypatch, tmp_path):
    # Labels as the steps stored them, under the current names: renames applied, stale ones dropped
    tree = tmp_path / "topic_tree.yaml"
    tree.write_text("- name: Fog\n  subtopics:\n  - name: Radiation fog\n    definition: x\n  - name: Sea fog\n    definition: y\n")
    comps = tmp_path / "components.yaml"
    comps.write_text("- name: Microphysics\n  definition: z\n")
    renames = tmp_path / "renames.json"
    renames.write_text('{"old": {"Fog › Coastal fog": "Fog › Sea fog"}}')
    monkeypatch.setattr(topic_tree, "TREE_PATH", tree)
    monkeypatch.setattr(components, "COMPONENTS_PATH", comps)
    monkeypatch.setattr(library, "RENAMES_PATH", renames)
    a = {"subject": "s", "fit": "good", "secondary": []}
    topics = library.current_topics({
        "A": {**a, "tree": "old", "subtopic": "Fog › Coastal fog", "secondary": ["Fog › Radiation fog", "Fog › Gone"]},
        "B": {**a, "tree": "old", "subtopic": "Fog › Gone"},
    })
    assert topics == {"A": {"topic": "Fog", "subject": "s", "subtopic": "Fog › Sea fog", "fit": "good",
                            "secondary": ["Fog › Radiation fog"]}}
    version = components.components_hash(components.load_components())
    labels = {"A": {"version": version, "main": "Microphysics", "secondary": [], "about": "x"},
              "B": {"version": "older", "main": "Microphysics", "secondary": [], "about": "x"}}
    assert list(components.current_components(labels)) == ["A"]
