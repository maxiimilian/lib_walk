import pytest

from libwalk_core.library import contribution_text
from libwalk_core.methods import align, key, parse_methods

LIST = """
- name: MYNN
  kind: turbulence closure or boundary-layer scheme
  also: [Mellor-Yamada-Nakanishi-Niino, MYNN PBL scheme]
- name: eddy covariance
  kind: measurement or retrieval technique
  also: [eddy correlation]
- name: NWP
  kind: weather or climate model
  search: false
"""


def test_key_ignores_spelling():
    assert key("Mellor–Yamada-Nakanishi-Niino") == key("mellor yamada nakanishi niino")
    assert key("PBL schemes") == key("PBL scheme")
    assert key("Yonsei University (YSU)") == key("Yonsei University")
    assert key("gas") == "gas" and key("class") == "class"  # short words and -ss keep their s


def test_parse():
    methods = parse_methods(LIST)
    assert [m["name"] for m in methods] == ["MYNN", "eddy covariance", "NWP"]
    assert methods[2]["search"] is False and methods[0]["search"] is True
    with pytest.raises(ValueError, match="both"):
        parse_methods(LIST + "- name: MYNN closure\n  also: [mellor yamada nakanishi niino]\n")
    with pytest.raises(ValueError, match="kind"):
        parse_methods("- name: X\n  kind: gadget\n")


def test_align():
    methods = parse_methods(LIST)
    record = {
        "split": [
            {"wording": "MYNN PBL scheme", "role": "used", "name": "MYNN PBL scheme", "variant": "", "established": True},
            {"wording": "MYNN level 2.5 closure", "role": "modified", "name": "MYNN", "variant": "level 2.5",
             "established": True},
            {"wording": "a new flux footprint", "role": "proposed", "name": "flux footprint model", "variant": "",
             "established": False},
        ],
        "text": {"eddy covariance": {"role": "used", "mentions": 4, "passage": "we use eddy covariance", "sig": "x"},
                 "NWP": {"role": "mentioned", "mentions": 3, "passage": "", "sig": "y"},
                 "gone from the list": {"role": "used", "mentions": 2, "passage": "", "sig": "z"}},
    }
    got = align(record, methods)
    assert [(m["name"], m["role"], m["source"]) for m in got] == [
        ("flux footprint model", "proposed", "3b"), ("MYNN", "modified", "3b"), ("eddy covariance", "used", "text")]
    mynn = got[1]
    assert mynn["variant"] == "level 2.5" and mynn["listed"] and mynn["wordings"] == ["MYNN PBL scheme",
                                                                                      "MYNN level 2.5 closure"]
    assert not got[0]["listed"] and got[2]["passage"] == "we use eddy covariance"
    assert align(None, methods) == [] and align(record, None)[0]["name"] == "flux footprint model"


def test_level_in_a_name_becomes_the_variant():
    from libwalk_core.methods import name_variant
    assert name_variant("Mellor-Yamada level 2.5", "Mellor-Yamada") == "level 2.5"
    assert name_variant("WRF-ARW", "WRF") == "ARW"
    assert name_variant("planar fit algorithm", "planar fit") == ""
    assert name_variant("MYNN PBL scheme", "MYNN") == name_variant("MYNN PBL", "MYNN") == ""
    assert name_variant("Mellor-Yamada", "Mellor-Yamada") == "" and name_variant("MYJ", "Mellor-Yamada-Janjic") == ""
    methods = parse_methods("- name: Mellor-Yamada\n  also: [Mellor-Yamada level 2.5, Mellor-Yamada level 3]\n")
    record = {"split": [
        {"wording": "MY 2.5 closure", "role": "used", "name": "Mellor-Yamada level 2.5", "variant": "", "established": True},
        {"wording": "Improved MY3", "role": "modified", "name": "Mellor-Yamada level 3", "variant": "improved",
         "established": True}]}
    [m] = align(record, methods)
    assert (m["name"], m["role"], m["variant"]) == ("Mellor-Yamada", "modified", "level 2.5; level 3; improved")


def test_contribution_text_uses_aligned_names():
    c = {"new_method": "", "method_is_main": False, "knowledge": "methods",
         "methods": [{"name": "MYNN PBL scheme", "role": "modified"}]}
    aligned = [{"name": "MYNN", "variant": "level 2.5", "role": "modified"}]
    assert contribution_text({"contribution": c, "methods": aligned}) == "Modifies MYNN (level 2.5)"
    assert contribution_text({"contribution": c}) == "Modifies MYNN PBL scheme"
