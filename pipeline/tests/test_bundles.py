import os

from libwalk_pipeline import bundles


def test_prunable_keeps_the_newest_and_the_one_in_use(monkeypatch):
    monkeypatch.setattr(bundles.cfg.bundles, "keep", 2)
    stamps = ["20261201T000000Z", "20261202T000000Z", "20261203T000000Z", "20261204T000000Z", "20261205T000000Z.tmp"]
    assert bundles.prunable(stamps, "20261204T000000Z") == ["20261205T000000Z.tmp", "20261201T000000Z",
                                                             "20261202T000000Z"]
    # going back to an old bundle keeps it
    assert bundles.prunable(stamps, "20261201T000000Z") == ["20261205T000000Z.tmp", "20261202T000000Z"]


def test_stamp_of_a_manifest():
    assert bundles.stamp_of({"created": "2026-12-14T21:30:20+00:00"}) == "20261214T213020Z"
    assert bundles.stamp_of({"created": "2026-12-14T22:30:20+01:00"}) == "20261214T213020Z"


def test_switch_and_adopt(monkeypatch, tmp_path):
    monkeypatch.setattr(bundles, "BUNDLES_DIR", tmp_path / "bundles")
    monkeypatch.setattr(bundles, "BUNDLE_DIR", tmp_path / "bundle")
    monkeypatch.setattr(bundles.cfg.bundles, "keep", 2)
    (tmp_path / "bundle").mkdir()  # a bundle from before data/bundles/
    (tmp_path / "bundle" / "manifest.json").write_text('{"created": "2026-12-14T21:30:20+00:00"}')
    assert bundles.current() == "20261214T213020Z"
    assert os.readlink(tmp_path / "bundle") == "bundles/20261214T213020Z"
    for stamp in ("20261215T000000Z", "20261216T000000Z"):
        (tmp_path / "bundles" / stamp).mkdir()
        bundles.switch(stamp)
    assert bundles.current() == "20261216T000000Z"
    assert sorted(p.name for p in (tmp_path / "bundles").iterdir()) == ["20261215T000000Z", "20261216T000000Z"]
    assert (tmp_path / "bundle" / ".").resolve() == (tmp_path / "bundles" / "20261216T000000Z").resolve()


def test_link_unchanged(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    for d, text in ((old, "a"), (new, "a")):
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "same.json").write_text(text)
    (old / "changed.json").write_text("1")
    (new / "changed.json").write_text("2")
    bundles.link_unchanged(new, old)
    assert os.path.samefile(new / "sub" / "same.json", old / "sub" / "same.json")
    assert not os.path.samefile(new / "changed.json", old / "changed.json")


def test_new_papers(tmp_path):
    (tmp_path / "papers.json").write_text('{"A": {}, "B": {}}')
    assert bundles.new_papers({"B": {}, "C": {}}, tmp_path) == ["C"]
    assert bundles.new_papers({"A": {}}, tmp_path) == []      # nothing added, nothing marked before
    (tmp_path / "new.json").write_text('["A", "B"]')
    assert bundles.new_papers({"A": {}}, tmp_path) == ["A"]   # nothing added: the marks stay, without removed papers
    assert bundles.new_papers({"A": {}, "C": {}}, tmp_path) == ["C"]  # a paper added: they start over
    assert bundles.new_papers({"A": {}}, None) == []          # the first bundle marks nothing
    assert bundles.new_papers({"A": {}}, tmp_path / "gone") == []
