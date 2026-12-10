from library import contribution_text


def test_contribution_text():
    # The new method, then other methods the paper proposes or modifies, without repeating names the new method has.
    c = {"new_method": "MYNN-EDMF scheme with a new mixing length", "method_is_main": True, "knowledge": "methods",
         "methods": [{"name": "MYNN-EDMF", "role": "proposed"}, {"name": "mass-flux plumes", "role": "proposed"},
                     {"name": "WRF", "role": "used"}, {"name": "surface layer", "role": "modified"}]}
    assert contribution_text({"contribution": c}) == ("MYNN-EDMF scheme with a new mixing length. Proposes mass-flux plumes. "
                                                      "Modifies surface layer")
    assert contribution_text({"contribution": {**c, "new_method": ""}}).startswith("Proposes MYNN-EDMF, mass-flux plumes")
    assert contribution_text({"contribution": None}) == ""
