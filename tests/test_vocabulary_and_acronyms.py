from acronyms import build_acronyms, expand
from vocabulary import entry_lookup, spelling_key


def test_spelling_variants_match():
    assert spelling_key("Large-Eddy Simulations (LES)") == spelling_key("large eddy simulation")


def test_entry_lookup_exact_and_spelling():
    entries = [{"facet": "methods", "canonical": "large-eddy simulation (LES)", "aliases": ["LES"]}]
    look = entry_lookup(entries)
    assert look("methods", "LES") is entries[0]
    assert look("methods", "Large eddy simulations") is entries[0]
    assert look("goals", "LES") is None


def test_ambiguous_spelling_is_left_out():
    entries = [{"facet": "goals", "canonical": "wind speed", "aliases": []},
               {"facet": "goals", "canonical": "wind speeds (WS)", "aliases": []}]
    look = entry_lookup(entries)
    assert look("goals", "Wind-Speed") is None  # a spelling variant of both
    assert look("goals", "wind speed") is entries[0]  # exact matches still work


def test_acronyms_are_mined_and_expanded():
    texts = ["A large-eddy simulation (LES) of the stable boundary layer.", "We ran large-eddy simulation (LES) twice."]
    acr = build_acronyms(texts, [])
    assert acr["LES"] == "large-eddy simulation"
    assert expand("LES of fog", acr) == "large-eddy simulation (LES) of fog"
    assert expand("large-eddy simulation (LES)", acr) == "large-eddy simulation (LES)"
