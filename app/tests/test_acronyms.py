from libwalk_app.acronyms import build_acronyms, expand


def test_acronyms_are_mined_and_expanded():
    texts = ["A large-eddy simulation (LES) of the stable boundary layer.", "We ran large-eddy simulation (LES) twice."]
    acr = build_acronyms(texts, [])
    assert acr["LES"] == "large-eddy simulation"
    assert expand("LES of fog", acr) == "large-eddy simulation (LES) of fog"
    assert expand("large-eddy simulation (LES)", acr) == "large-eddy simulation (LES)"
