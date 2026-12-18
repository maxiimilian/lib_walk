from libwalk_pipeline.step_3e_methods import Matcher, Names, expansion, forms, junk, norm, pattern, spelled_out


def entry(name, *also, kind="method"):
    return {"name": name, "kind": kind, "also": list(also), "search": True}


def test_forms_drop_kind_words_only_where_still_specific():
    assert {"MYNN", "MYNN PBL scheme"} <= forms(entry("MYNN", "MYNN PBL scheme"))
    f = forms(entry("Businger-Dyer stability functions"))
    assert "Businger-Dyer" in f
    # a bare acronym left of 'TKE closure' would find turbulent kinetic energy everywhere
    assert "TKE" not in forms(entry("TKE closure"))
    assert "YSU" in forms(entry("Yonsei University (YSU)"))
    # a year is no acronym, and authors alone would find every citation of them
    assert forms(entry("Businger et al. (1971) stability functions")) == {"Businger et al. stability functions"}


def test_patterns():
    assert pattern("LES") is None  # a word-like or vague acronym
    assert pattern("WRF") == r"\bWRF\b"
    assert pattern("fog") is None  # too short to search as a word
    assert pattern("eddy-covariance").startswith("(?i:")


def test_matcher_finds_spellings():
    m = Matcher(entry("eddy covariance", "eddy correlation"))
    text = norm("Fluxes from eddy-covariance and from eddy\ncorrelation systems. Eddy covariances again.")
    assert len(m.positions(text, text.lower())) == 3


def test_acronym_spelled_out_as_something_else():
    m = Matcher(entry("Exclusive Feature Bundling (EFB)"))
    other = norm("We use the energy and flux budget (EFB) closure. The EFB theory gives ... EFB again.")
    assert m.redefined(other, other.lower())
    ours = norm("LightGBM uses exclusive feature bundling (EFB). EFB speeds up training.")
    assert not m.redefined(ours, ours.lower())
    unknown = Matcher(entry("IFS"))  # no spelled-out name known: never dropped
    text = norm("the Integrated Forecasting System (IFS) and IFS runs")
    assert not unknown.redefined(text, text.lower())
    assert unknown.definition(text).endswith("Integrated Forecasting System (IFS)")


def test_spelled_out_names():
    assert expansion("runs of the Weather Research and Forecasting".split(), "WRF") == "Weather Research and Forecasting"
    assert expansion("Yonsei University".split(), "YSU") == ""  # only initials count
    assert expansion("the energy and flux budget".split(), "EFB") == "energy and flux budget"
    assert expansion("something else".split(), "YSU") == ""
    assert spelled_out(["ECMWF Integrated Forecasting System (IFS)"], {"IFS"}) == {"Integrated Forecasting System"}


def test_junk():
    assert junk("The model was run with the YSU scheme over the domain.") < 0.08
    assert junk("YSU 12, 45, 67 | 89 | 101 .... 233") > 0.08


def test_names_keep_lists_apart():
    records = {"p1": {"split": [
        {"wording": "RMSE and bias", "role": "used", "name": "RMSE", "variant": "", "established": True},
        {"wording": "RMSE and bias", "role": "used", "name": "bias", "variant": "", "established": True}]},
        "p2": {"split": [{"wording": "RMSE", "role": "used", "name": "RMSE", "variant": "", "established": True}]}}
    names = Names(records)
    assert names.apart(["rmse"], ["bia"]) and not names.apart(["rmse"], ["rmse"])
    assert names.papers["rmse"] == {"p1", "p2"}


def test_search_asks_only_about_what_changed(monkeypatch):
    from libwalk_core.methods import entry_sig
    from libwalk_pipeline import step_3e_methods as step
    methods = [entry("eddy covariance", "eddy correlation", kind="measurement or retrieval technique"),
               entry("MYNN", "MYNN PBL scheme"), entry("ERA5")]
    text = "We ran WRF with the MYNN PBL scheme. Fluxes came from eddy covariance; eddy-covariance data were gap-filled. ERA5"
    monkeypatch.setattr(step, "body", lambda pid: norm(text))
    asked = []
    monkeypatch.setattr(step, "ask_roles", lambda title, year, items: asked.extend(e["name"] for e, *_ in items)
                        or ["used"] * len(items))
    record = {"split": [{"wording": "MYNN", "role": "used", "name": "MYNN", "variant": "", "established": True}]}
    matchers = [Matcher(e) for e in methods]
    out = step.search_paper("p", record, methods, matchers, "A title", 2020)
    # MYNN is labelled already, ERA5 named once: only eddy covariance is asked about
    assert asked == ["eddy covariance"] and list(out["text"]) == ["eddy covariance"]
    assert out["text"]["eddy covariance"]["mentions"] == 2 and "eddy covariance" in out["text"]["eddy covariance"]["passage"]
    asked.clear()
    again = step.search_paper("p", out, methods, matchers, "A title", 2020)
    assert asked == [] and again["text"] == out["text"]  # the entry is unchanged: its answer stays
    methods[0]["also"].append("EC flux")
    step.search_paper("p", out, methods, [Matcher(e) for e in methods], "A title", 2020)
    assert asked == ["eddy covariance"] and entry_sig(methods[0]) != out["text"]["eddy covariance"]["sig"]
