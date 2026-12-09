import hashlib

from components import parse_components
from topic_tree import format_tree, parse_tree, tree_hash, tree_problems

TREE = [{"name": "Optics", "definition": "Light in turbulence.",
         "subtopics": [{"name": "Cn2", "definition": "Profiles."}, {"name": "Links", "definition": "FSO."}]}]


def test_tree_round_trip():
    assert parse_tree(format_tree(TREE)) == TREE
    assert tree_problems(TREE) == []


def test_tree_problems():
    bad = [{"name": "Optics", "definition": "", "subtopics": [{"name": "a › b", "definition": ""}, {"name": "a › b", "definition": ""}]}]
    assert len(tree_problems(bad)) >= 2


def test_tree_yaml_is_safe_to_edit():
    # Colons, quotes, '#' and leading dashes in names and definitions need no escaping by hand or by the editor.
    tree = [{"name": "Optics: light", "definition": 'Cn2: "profiles" # not a comment', "subtopics": [
        {"name": "Links", "definition": "- starts with a dash: fine"}]}]
    text = format_tree(tree, "# header")
    assert text.startswith("# header\n\n- name:")
    assert parse_tree(text) == tree


def test_tree_hash_unchanged_by_format():
    # The hash reads the former Markdown outline, so moving the file to YAML kept step 3c's assignments current.
    outline = "## Optics\nLight in turbulence.\n- Cn2: Profiles.\n- Links: FSO.\n"
    assert tree_hash(TREE) == hashlib.sha256(outline.encode()).hexdigest()[:12]


def test_components():
    comps = parse_components("# comment\n- name: Radiation\n  definition: >-\n    Shortwave and\n    longwave schemes.\n"
                             "- name: Convection\n  definition: Cumulus.\n")
    assert comps == [{"name": "Radiation", "definition": "Shortwave and longwave schemes."},
                     {"name": "Convection", "definition": "Cumulus."}]
