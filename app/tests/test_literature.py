"""The literature search (literature.py) against a small fake OpenAlex: counting, the library filter, the suggestions."""

import json

import pytest

from libwalk_app import literature as lit, mcp_server
from libwalk_core import bundle


def work(n: int, title: str, doi: str = "", refs=(), year: int = 2020, citations: int = 0, **more) -> dict:
    return {"id": f"https://openalex.org/W{n}", "title": title, "doi": f"https://doi.org/{doi}" if doi else None,
            "publication_year": year, "cited_by_count": citations, "authorships": [],
            "referenced_works": [f"https://openalex.org/W{r}" for r in refs], **more}


WORKS = {w["id"].rsplit("/", 1)[1]: w for w in [
    work(10001, "Seed one", "10.1000/a", [20001, 20002, 20003, 20004]),
    work(10002, "Seed two", "10.1000/B", [20001, 20002, 20003, 10001]),
    work(10003, "A seed that only has its long title", "", [20001]),
    work(20001, "A classic that nobody here has read yet", "10.1000/classic", citations=5),
    work(20002, "A paper the library has under another DOI", "10.1000/journal", citations=900),
    work(20003, "Retracted work on the same subject", "10.1000/r", is_retracted=True),
    work(20004, "Cited once", "10.1000/once", citations=99),
    work(30001, "Newer work citing both", "10.1000/new", [10001, 10002], 2025),
    work(30002, "Newer work citing one", "10.1000/new1", [10001], 2025),
]}


def fake_get(**params):
    out = list(WORKS.values())
    for f in filter(None, params.get("filter", "").split(",")):
        kind, value = f.split(":", 1)
        values = value.split("|")
        if kind == "doi":
            out = [w for w in out if lit.doi_key(w["doi"] or "") in values]
        elif kind == "ids.openalex":
            out = [w for w in out if lit.short_id(w["id"]) in values]
        elif kind == "cites":
            out = [w for w in out if {lit.short_id(r) for r in w["referenced_works"]} & set(values)]
        elif kind == "title.search":
            out = [w for w in out if value in lit.norm_title(w["title"])]
    return {"meta": {"count": len(out)}, "results": out}


@pytest.fixture(autouse=True)
def library(monkeypatch):
    papers = {"P1": {"title": "Seed one", "doi": "https://doi.org/10.1000/A", "year": 2020},
              "P2": {"title": "Seed two", "doi": "10.1000/b", "year": 2020},
              "P3": {"title": "A Seed That Only Has Its Long Title", "doi": None, "year": 2020},
              "P4": {"title": "A paper the library has under another DOI", "doi": "10.48550/arXiv.1", "year": 2018},
              "P5": {"title": "Unknown to OpenAlex", "doi": None, "year": 1990}}
    monkeypatch.setattr(mcp_server, "papers", papers)
    monkeypatch.setattr(bundle, "read_json", lambda name, default=None, at=None: default)
    monkeypatch.setattr(lit, "_seeds", {})
    monkeypatch.setattr(lit, "_get", fake_get)


def run(s, name, **args):
    out, error, shown = s.run(name, args)
    return out if error else json.loads(out) if shown is None else (out, shown)


def test_cited_counts_and_leaves_out_what_the_library_has():
    r = run(lit.Session(), "related_literature", paper_ids=["P1", "P2", "P3", "P5"], direction="cited")
    # most links first, not most citations; no owned paper (by title), retracted work, or seed
    assert [(w["id"], w["links"]) for w in r["works"]] == [("W20001", "3 of 3"), ("W20004", "1 of 3")]
    assert r["already_in_library"] == 1 and r["papers_not_found_in_openalex"] == ["P5"]


def test_citing_needs_two_links_unless_there_is_one_paper():
    r = run(lit.Session(), "related_literature", paper_ids=["P1", "P2"], direction="citing")
    assert [(w["id"], w["links"]) for w in r["works"]] == [("W30001", "2 of 2")]
    r = run(lit.Session(), "related_literature", paper_ids=["P1"], direction="citing")
    assert {w["id"] for w in r["works"]} == {"W30001", "W30002"}  # the seed P2 cites P1, but the library has it


def test_suggestions_come_from_openalex_records():
    s = lit.Session()
    run(s, "related_literature", paper_ids=["P1", "P2"], direction="cited")
    text, shown = run(s, "suggest_papers", title="Gaps", works=[
        {"id": "https://openalex.org/W20001", "reason": "Often cited"}, {"id": "W20002", "reason": "owned"},
        {"id": "W99999999", "reason": "invented"}, {"id": "nonsense", "reason": ""}])
    assert [(w["title"], w["url"], w["reason"], w["links"]) for w in shown["works"]] == [
        ("A classic that nobody here has read yet", "https://doi.org/10.1000/classic", "Often cited", {"cited": "2 of 2"})]
    assert "W20002" in text and "W99999999" in text and "NONSENSE" in text


def test_bad_calls_return_a_message():
    s = lit.Session()
    for name, args in [("related_literature", {"paper_ids": ["P1"], "direction": "up"}),
                       ("related_literature", {"paper_ids": ["NOPE"], "direction": "cited"}),
                       ("search_literature", {"query": " "}), ("search_literature", {"query": "a", "limit": "many"}),
                       ("suggest_papers", {"works": ["W20001"]})]:
        out, error, shown = s.run(name, args)
        assert error and out and shown is None


def test_items_without_a_pdf_count_as_owned(monkeypatch):
    status = {"no_pdf": [{"title": "Cited once", "doi": "10.1000/ONCE", "year": 2020}]}
    monkeypatch.setattr(bundle, "read_json", lambda name, default=None, at=None: status)
    r = run(lit.Session(), "related_literature", paper_ids=["P1", "P2"], direction="cited")
    assert [w["id"] for w in r["works"]] == ["W20001"]


def test_dois_titles_and_abstracts():
    assert lit.doi_key("https://arxiv.org/abs/2206.00888v2") == lit.doi_key("10.48550/arXiv.2206.00888")
    assert lit.doi_key("https://doi.org/10.1/x") == "" and lit.doi_key(None) == ""
    titles = {"introduction": {2001}}
    assert lit.same_title("introduction", 2002, titles) and not lit.same_title("introduction", 2015, titles)
    assert lit.abstract({"world": [1], "Hello": [0, 2]}) == "Hello world Hello"


def test_the_key_is_in_no_error(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("OPENALEX_API_KEY", "a-test-value")
    seen = {}

    def get(url, params, timeout, headers):
        seen.update(headers)
        raise lit.httpx.ConnectError(f"failed for {url} {params}")
    monkeypatch.setattr(lit.httpx, "get", get)
    with pytest.raises(lit.LiteratureError) as e:
        lit._get(search="x")
    assert seen["Authorization"] == "Bearer a-test-value" and "a-test-value" not in str(e.value)
