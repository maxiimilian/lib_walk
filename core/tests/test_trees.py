from libwalk_core.components import flat, format_groups, parse_groups
from libwalk_core.topic_tree import format_tree, labels, nodes, parse_tree, tree_hash


def node(name, definition="", short=""):
    return {"name": name, "short": short, "definition": definition}


TREE = [{**node("Atmosphere", "Air."), "topics": [
            {**node("Optical Turbulence", "Light in turbulence."), "subtopics": [node("Cn2", "Profiles."), node("Sites", "Seeing.")]}]},
        {**node("Optics", "Light."), "topics": [{**node("Links", "Communication."), "subtopics": [node("FSO", "Free space.")]}]}]


def test_tree_round_trip():
    assert parse_tree(format_tree(TREE)) == TREE


def test_paths():
    assert labels(TREE) == ["Atmosphere › Optical Turbulence › Cn2", "Atmosphere › Optical Turbulence › Sites",
                            "Optics › Links › FSO"]
    assert nodes(TREE) == ["Atmosphere", "Atmosphere › Optical Turbulence", "Atmosphere › Optical Turbulence › Cn2",
                           "Atmosphere › Optical Turbulence › Sites", "Optics", "Optics › Links", "Optics › Links › FSO"]


def test_tree_yaml_is_safe_to_edit():
    # Colons, quotes, '#', and leading dashes in names and definitions need no escaping.
    tree = [{**node("Optics: light", 'Cn2: "profiles" # not a comment'), "topics": [
        {**node("Links", "- starts with a dash: fine"), "subtopics": [node("FSO", "x")]}]}]
    text = format_tree(tree, "# header")
    assert text.startswith("# header\n\n- name:")
    assert parse_tree(text) == tree


def test_short_names_are_display_only():
    # Written after the name only where set; the hash (step 3c's assignments) ignores them.
    tree = [{**TREE[0], "short": "Atm"}, TREE[1]]
    text = format_tree(tree)
    assert "- name: Atmosphere\n  short: Atm\n" in text and text.count("short:") == 1
    assert parse_tree(text) == tree
    assert tree_hash(tree) == tree_hash(TREE)
    assert tree_hash([{**TREE[0], "definition": "Other."}, TREE[1]]) != tree_hash(TREE)


def test_tree_errors():
    import pytest
    with pytest.raises(ValueError, match="needs topics"):
        parse_tree("- name: Atmosphere\n")
    with pytest.raises(ValueError, match="unique across domains"):
        parse_tree(format_tree([TREE[0], {**TREE[1], "topics": TREE[0]["topics"]}]))


def test_components_grouped_by_domain():
    groups = parse_groups("# comment\n- name: Atmosphere\n  components:\n  - name: Radiation\n    definition: >-\n"
                          "      Shortwave and\n      longwave schemes.\n  - name: Convection\n    definition: Cumulus.\n"
                          "- name: Optics\n")
    assert groups == [{"domain": "Atmosphere", "components": [
                          {"name": "Radiation", "definition": "Shortwave and longwave schemes."},
                          {"name": "Convection", "definition": "Cumulus."}]},
                      {"domain": "Optics", "components": []}]
    assert flat(groups)[1] == {"name": "Convection", "definition": "Cumulus.", "domain": "Atmosphere"}
    assert parse_groups(format_groups(groups)) == groups
