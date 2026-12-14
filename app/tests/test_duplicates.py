"""Duplicate detection (library_status.duplicates) on made-up papers with made-up goal embeddings."""

import numpy as np

from libwalk_app import status as library_status


def paper(item, title, kind="journalArticle", year=2024, doi=None):
    return {"zotero_key": item, "title": title, "item_type": kind, "year": year, "doi": doi}


def unit(*v):
    v = np.array(v, dtype=float)
    return v / np.linalg.norm(v)


def test_duplicates(monkeypatch, tmp_path):
    monkeypatch.setattr(library_status, "NOT_DUPLICATES_PATH", tmp_path / "not_duplicates.yaml")
    papers = {
        "J": paper("I1", "Neural general circulation models for weather and climate", year=2024, doi="10.1/x"),
        "P": paper("I2", "Neural General Circulation Models for Weather and Climate", kind="preprint", year=2024),
        "G1": paper("I3", "GraphCast: Learning skillful medium-range global weather forecasting"),
        "G2": paper("I4", "Learning skillful medium-range global weather forecasting", kind="preprint", year=2023),
        "D1": paper("I5", "Deep Learning with Python"),            # look-alike titles, other subjects
        "D2": paper("I6", "Deep Learning with PyTorch"),
        "B1": paper("I7", "A book", kind="book"),                  # chapters: one item, unlike summaries
        "B2": paper("I7", "A book", kind="book"),
        "T1": paper("I8", "Paper", doi="10.2/y"),                  # one item, the same PDF twice
        "T2": paper("I8", "Paper", doi="10.2/y"),
        "X": paper("I9", "Other", doi="10.1/X"),                   # same DOI as J (case differs)
    }
    row = {k: i for i, k in enumerate(papers)}
    goal = np.array([unit(1, 0, 0), unit(1, .1, 0), unit(0, 1, 0), unit(0, 1, .2), unit(0, 0, 1), unit(1, 0, 1),
                     unit(1, 1, 0), unit(1, -1, 0), unit(0, 1, 1), unit(0, 1, .95), unit(.3, .3, 1)])
    groups = {tuple(g["ids"]): g["why"] for g in library_status.duplicates(papers, goal, row)}
    assert set(groups) == {("J", "X", "P"), ("G1", "G2"), ("T1", "T2")}
    assert groups[("G1", "G2")][0].startswith("similar titles")
    assert any(w.startswith("two PDFs of one item") for w in groups[("T1", "T2")])
    # Marked as not duplicates: off the list while its papers are all within the marked group
    library_status.mark_not_duplicates(["G1", "G2"], ["a", "b"])
    assert ("G1", "G2") not in {tuple(g["ids"]) for g in library_status.duplicates(papers, goal, row)}
