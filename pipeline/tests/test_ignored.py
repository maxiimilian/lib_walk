import json

import pytest

from libwalk_pipeline import ignored as ig
from libwalk_pipeline import step_1_pdf_to_md as step1
from libwalk_pipeline import step_6_zotero_collections as step6


@pytest.fixture
def ignore(tmp_path, monkeypatch):
    path = tmp_path / "ignore.txt"
    monkeypatch.setattr(ig, "IGNORE_PATH", path)
    return path


def test_ids_comments_and_blank_lines(ignore):
    assert ig.ignored() == set()  # no file
    ignore.write_text("# a heading\n\nAAAA2222  # only references\n  2345E678\nBBBB3333#no space\n")
    assert ig.ignored() == {"AAAA2222", "2345E678", "BBBB3333"}


@pytest.mark.parametrize("line", ["AAAA2222 only references", "aaaa2222", "AAAA2222, BBBB3333", "paper.pdf"])
def test_a_line_that_is_not_one_key_stops(ignore, line):
    ignore.write_text(f"# x\n{line}\n")
    with pytest.raises(SystemExit, match="line 2"):
        ig.ignored()


def test_steps_leave_ignored_papers_out(ignore, tmp_path, monkeypatch):
    ignore.write_text("AAAA2222\n")
    texts = tmp_path / "texts"
    texts.mkdir()
    for key in ("AAAA2222", "BBBB3333"):
        (texts / f"{key}.json").write_text("{}")
        (tmp_path / "storage" / key).mkdir(parents=True)
        (tmp_path / "storage" / key / "x.pdf").write_bytes(b"%PDF")
    assert [p.stem for p in ig.papers_in(texts)] == ["BBBB3333"]  # steps 2-4
    monkeypatch.setattr(step1, "pdf_files", lambda: sorted((tmp_path / "storage").glob("*/*.pdf")))
    monkeypatch.setattr(step1, "TEXT_DIR", tmp_path / "none")
    monkeypatch.setattr(step1, "OUTPUT_DIR", tmp_path / "none")
    assert [key for key, _, _ in step1.pending_jobs(None)] == ["BBBB3333"]

    papers = tmp_path / "papers.json"
    papers.write_text(json.dumps({k: {"zotero_key": f"P{k}", "item_type": "book"} for k in ("AAAA2222", "BBBB3333")}))
    monkeypatch.setattr(step6, "PAPERS_PATH", papers)
    monkeypatch.setattr(step6, "read_labels", lambda d: {})
    monkeypatch.setattr(step6, "current_topics",
                        lambda a: {k: {"subtopic": "A › B › C", "tags": []} for k in ("AAAA2222", "BBBB3333")})
    assert set(step6.mirrors()[0].wanted) == {"PBBBB3333"}
