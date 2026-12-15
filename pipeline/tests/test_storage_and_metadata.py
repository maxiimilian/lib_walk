import json

from libwalk_core import config
from libwalk_pipeline import step_1_pdf_to_md as step1
from libwalk_pipeline import zotero_db


def test_pdf_glob_on_zotero_storage(tmp_path, monkeypatch):
    for key, name in [("ABCD1234", "Smith 2020 - Fog.pdf"), ("ABCD1234", "Smith 2020 - Fog (2).pdf"),
                      ("EFGH5678", "Jones.pdf"), ("DONE0000", "old.pdf")]:
        (tmp_path / "storage" / key).mkdir(parents=True, exist_ok=True)
        (tmp_path / "storage" / key / name).write_bytes(b"%PDF-1.4")
    (tmp_path / "storage" / "EFGH5678" / ".zotero-ft-cache").write_text("full text")
    out = tmp_path / "json"
    out.mkdir()
    (out / "DONE0000.json.zst").write_bytes(b"")  # converted already
    monkeypatch.setattr(config.cfg.paths, "pdfs", str(tmp_path / "storage" / "*" / "*.pdf"))
    monkeypatch.setattr(step1, "OUTPUT_DIR", out)
    jobs = step1.pending_jobs(None)
    assert [(k, p.name, m) for k, p, m in jobs] == [("ABCD1234", "Smith 2020 - Fog (2).pdf", None), ("EFGH5678", "Jones.pdf", None)]
    assert step1.read_pdf(jobs[1][1], None) == b"%PDF-1.4"


def test_recursive_glob_relative_to_home(tmp_path, monkeypatch):
    (tmp_path / "a" / "b" / "KEY00001").mkdir(parents=True)
    (tmp_path / "a" / "b" / "KEY00001" / "x.pdf").write_bytes(b"")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(config.cfg.paths, "pdfs", "~/a/**/*.pdf")
    assert [p.parent.name for p in config.pdf_files()] == ["KEY00001"]


def test_metadata_from_the_api_copy(tmp_path, monkeypatch):
    items = {
        "PARENT01": {"type": "journalArticle", "trashed": False, "title": "Fog", "date": "2019-03-01", "venue": "BLM",
                     "doi": None, "creators": [["editor", "Ed"], ["author", "Smith"], ["author", "Jones"]]},
        "ATTACH01": {"type": "attachment", "trashed": False, "parent": "PARENT01", "content_type": "application/pdf"},
        "ATTACH02": {"type": "attachment", "trashed": True, "parent": "PARENT01"},
        "ORPHAN01": {"type": "attachment", "trashed": False, "parent": "GONE0000"},
    }
    path = tmp_path / "zotero_metadata.json"
    path.write_text(json.dumps({"version": 7, "items": items}))
    monkeypatch.setattr(zotero_db, "ZOTERO_CACHE_PATH", path)
    meta = zotero_db.from_api_copy()
    assert list(meta) == ["ATTACH01"]
    assert meta["ATTACH01"] == {"zotero_key": "PARENT01", "item_type": "journalArticle", "title": "Fog",
                                "authors": ["Smith", "Jones"], "year": 2019, "venue": "BLM", "doi": None}


def test_dry_run_lists_pending_pdfs_and_writes_nothing(tmp_path, monkeypatch, capsys):
    for key in ("AAAA", "BBBB", "CCCC"):
        (tmp_path / "storage" / key).mkdir(parents=True)
        (tmp_path / "storage" / key / f"{key}.pdf").write_bytes(b"%PDF")
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "AAAA.json").write_text("{}")  # converted already
    monkeypatch.setattr(step1, "pdf_files", lambda: sorted((tmp_path / "storage").glob("*/*.pdf")))
    monkeypatch.setattr(step1, "TEXT_DIR", texts)
    monkeypatch.setattr(step1, "OUTPUT_DIR", tmp_path / "docs")
    monkeypatch.setattr(step1, "load_metadata", lambda: {"BBBB": {"title": "On Cn2", "authors": ["Li", "Wu"], "year": 2024}})
    step1.dry_run(None)
    out = capsys.readouterr().out
    assert "2 PDFs" in out and "AAAA" not in out
    assert "BBBB  Li et al. 2024: On Cn2" in out and "CCCC  [no Zotero item] CCCC.pdf" in out
    assert not (tmp_path / "docs").exists() and len(list(texts.iterdir())) == 1
