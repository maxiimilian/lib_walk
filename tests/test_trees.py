from components import parse_components
from topic_tree import format_tree, parse_tree, tree_problems

TREE = [{"name": "Optics", "definition": "Light in turbulence.",
         "subtopics": [{"name": "Cn2", "definition": "Profiles."}, {"name": "Links", "definition": "FSO."}]}]


def test_tree_round_trip():
    assert parse_tree(format_tree(TREE)) == TREE
    assert tree_problems(TREE) == []


def test_tree_problems():
    bad = [{"name": "Optics", "definition": "", "subtopics": [{"name": "a: b", "definition": ""}, {"name": "a: b", "definition": ""}]}]
    assert len(tree_problems(bad)) >= 2


def test_components():
    comps = parse_components("# comment\n- Radiation: Shortwave and\n  longwave schemes.\n- Convection: Cumulus.\n")
    assert comps == [{"name": "Radiation", "definition": "Shortwave and longwave schemes."},
                     {"name": "Convection", "definition": "Cumulus."}]
