import hashlib

from libwalk_core.components import parse_components
from libwalk_core.topic_tree import format_tree, parse_tree, tree_hash

TREE = [{"name": "Optics", "short": "", "definition": "Light in turbulence.",
         "subtopics": [{"name": "Cn2", "short": "", "definition": "Profiles."}, {"name": "Links", "short": "", "definition": "FSO."}]}]


def test_tree_round_trip():
    assert parse_tree(format_tree(TREE)) == TREE


def test_tree_yaml_is_safe_to_edit():
    # Colons, quotes, '#' and leading dashes in names and definitions need no escaping.
    tree = [{"name": "Optics: light", "short": "", "definition": 'Cn2: "profiles" # not a comment', "subtopics": [
        {"name": "Links", "short": "", "definition": "- starts with a dash: fine"}]}]
    text = format_tree(tree, "# header")
    assert text.startswith("# header\n\n- name:")
    assert parse_tree(text) == tree


def test_tree_hash_unchanged_by_format():
    # The hash reads the former Markdown outline, so moving the file to YAML kept step 3c's assignments current.
    outline = "## Optics\nLight in turbulence.\n- Cn2: Profiles.\n- Links: FSO.\n"
    assert tree_hash(TREE) == hashlib.sha256(outline.encode()).hexdigest()[:12]


def test_short_names():
    # Optional, written after the name only where set, and display only: the hash (step 3c's assignments) ignores them.
    tree = [{**TREE[0], "short": "Opt", "subtopics": [{**TREE[0]["subtopics"][0], "short": "Cn2 prof."}, TREE[0]["subtopics"][1]]}]
    text = format_tree(tree)
    assert "- name: Optics\n  short: Opt\n" in text and text.count("short:") == 2
    assert parse_tree(text) == tree
    assert tree_hash(tree) == tree_hash(TREE)


def test_components():
    comps = parse_components("# comment\n- name: Radiation\n  definition: >-\n    Shortwave and\n    longwave schemes.\n"
                             "- name: Convection\n  definition: Cumulus.\n")
    assert comps == [{"name": "Radiation", "definition": "Shortwave and longwave schemes."},
                     {"name": "Convection", "definition": "Cumulus."}]
