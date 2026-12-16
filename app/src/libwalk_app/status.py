"""The library's status, for the app's status page (/api/status): the pipeline's progress as of the bundle
(status.json, from the pipeline's status.py) and papers that are probably in the library twice.

Duplicates are found among the papers on the map, from four signals, each checked by hand on this library:
- the same DOI on two items;
- the same title on two items (letters and digits only, so case and punctuation do not matter): preprints and their
  journal versions, papers added twice; also editions of a book or yearly versions of a report, which
  data/curated/not_duplicates.yaml (the page's "Dismiss") keeps off the list;
- similar titles (SIMILAR_TITLE) with similar goal summaries (SIMILAR_GOAL): a preprint renamed on publication
  ('Learning skillful medium-range global weather forecasting' and 'GraphCast: Learning skillful ...', 0.92 and 0.95)
  or a title written in LaTeX ('{\\Pi}-ML'); look-alike titles of different papers stay below one of the two ('Deep
  Learning with Python' and '... PyTorch': 0.90 and 0.70);
- two PDFs of one item with near-identical goal summaries (SAME_ITEM_GOAL): the preprint and the published PDF
  attached to the same item. Book chapters and supplements, the other items with several PDFs, stay below 0.87.
Summaries alone are no signal: written twice for the same paper they still differ (goal cosine 0.92-0.96).
"""

from collections import defaultdict
from difflib import SequenceMatcher
import re
import time
import unicodedata

import numpy as np

from libwalk_core import bundle
from libwalk_core.config import NOT_DUPLICATES_PATH
from libwalk_core.yaml_io import dump_list, load_list

SIMILAR_TITLE = 0.9     # difflib ratio of the normalized titles
SIMILAR_GOAL = 0.85     # cosine of the goal summaries' embeddings
SAME_ITEM_GOAL = 0.9
TITLE_OVERLAP = 0.4     # word overlap (Jaccard) a pair of titles needs before the slower ratio is computed
NOT_DUPLICATES_HEADER = """\
# Groups of papers the app's status page found as possible duplicates and you dismissed ("Dismiss"), as all of them
# should stay: e.g. two editions of a book, or a preprint and its journal article. A group stays off the list while its
# papers are all within one entry here. Papers by attachment key, with their titles for reading."""


def norm_title(title: str) -> str:
    t = unicodedata.normalize("NFKD", title or "").lower()
    t = re.sub(r"\\[a-z]+|[{}]", " ", t)  # LaTeX commands and braces
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


# ---------- duplicates ----------
def _not_duplicates() -> list[set[str]]:
    if not NOT_DUPLICATES_PATH.exists():
        return []
    return [set(map(str, e.get("ids") or [])) for e in load_list(NOT_DUPLICATES_PATH.read_text(encoding="utf-8"),
                                                                    NOT_DUPLICATES_PATH.name)]


def mark_not_duplicates(ids: list[str], titles: list[str]) -> None:
    entries = load_list(NOT_DUPLICATES_PATH.read_text(encoding="utf-8"), NOT_DUPLICATES_PATH.name) \
        if NOT_DUPLICATES_PATH.exists() else []
    entries.append({"ids": ids, "titles": titles})
    NOT_DUPLICATES_PATH.write_text(dump_list(entries, NOT_DUPLICATES_HEADER), encoding="utf-8")


_KEEP_RANK = {"journalArticle": 0, "book": 0, "bookSection": 0, "conferencePaper": 1, "report": 2, "thesis": 2,
              "preprint": 3, "manuscript": 3}


def duplicates(papers: dict[str, dict], goal: np.ndarray | None, row: dict[str, int]) -> list[dict]:
    """Groups of papers (attachment keys) that are probably the same work, each with the signals that tie it together
    and its papers in the order worth keeping (published before preprint, then the newer, then the one with a DOI)."""
    ids = list(papers)

    def cos(a, b):
        return float(goal[row[a]] @ goal[row[b]]) if goal is not None and a in row and b in row else None

    reasons: dict[tuple[str, str], str] = {}
    by_title, by_doi, words = defaultdict(list), defaultdict(list), {}
    for i in ids:
        p = papers[i]
        by_title[norm_title(p["title"])].append(i)
        if p.get("doi"):
            by_doi[p["doi"].strip().lower()].append(i)
        words[i] = set(norm_title(p["title"]).split())

    def tie(a, b, why):
        reasons.setdefault(tuple(sorted((a, b))), why)

    for group, why in [(by_doi, "same DOI"), (by_title, "same title")]:
        for members in group.values():
            for x in range(len(members)):
                for y in range(x + 1, len(members)):
                    a, b = members[x], members[y]
                    if papers[a]["zotero_key"] != papers[b]["zotero_key"]:  # chapters of a book share title and DOI
                        tie(a, b, why)
    for x in range(len(ids)):
        a = ids[x]
        for b in ids[x + 1:]:
            pa, pb = papers[a], papers[b]
            if pa["zotero_key"] == pb["zotero_key"]:
                c = cos(a, b)
                if c is not None and c >= SAME_ITEM_GOAL:
                    tie(a, b, f"two PDFs of one item, goal summaries {c:.2f} alike")
                continue
            wa, wb = words[a], words[b]
            if not wa or not wb or len(wa & wb) / len(wa | wb) < TITLE_OVERLAP:
                continue
            r = SequenceMatcher(None, norm_title(pa["title"]), norm_title(pb["title"])).ratio()
            c = cos(a, b)
            if r >= SIMILAR_TITLE and r < 1 and c is not None and c >= SIMILAR_GOAL:
                tie(a, b, f"similar titles ({r:.2f}) and goal summaries ({c:.2f})")

    parent = {i: i for i in ids}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in reasons:
        parent[find(a)] = find(b)
    groups = defaultdict(list)
    for i in {i for pair in reasons for i in pair}:
        groups[find(i)].append(i)
    dismissed = _not_duplicates()
    out = []
    for members in groups.values():
        if any(set(members) <= d for d in dismissed):
            continue
        members.sort(key=lambda i: (_KEEP_RANK.get(papers[i].get("item_type"), 2), -(papers[i].get("year") or 0),
                                    not papers[i].get("doi"), i))
        why = sorted({w for (a, b), w in reasons.items() if a in members})
        out.append({"ids": members, "why": why})
    return sorted(out, key=lambda g: papers[g["ids"][0]]["title"].lower())


_cache: dict = {"at": 0.0, "papers": None, "value": None}


def status(papers: dict[str, dict], goal: np.ndarray | None, row: dict[str, int], fresh: bool = False) -> dict:
    """The status page's data, recomputed at most every 30 seconds unless `fresh` or for another library."""
    if fresh or _cache["papers"] is not papers or time.time() - _cache["at"] > 30:
        pipeline = bundle.read_json(bundle.STATUS) or {
            "available": False, "reason": "The bundle has no pipeline status: build one with lw bundle (or lw push one here)."}
        _cache.update(at=time.time(), papers=papers, value={**pipeline, "duplicates": duplicates(papers, goal, row)})
    return _cache["value"]
