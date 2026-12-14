from libwalk_pipeline.vocabulary import entry_lookup, spelling_key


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
