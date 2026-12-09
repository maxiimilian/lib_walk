"""The library's status, for the app's status page (/api/status): what the pipeline has done for each PDF in Zotero,
items without a PDF, files no longer in Zotero, and papers that are probably in the library twice.

Every PDF attachment of a Zotero item (step 0's copy of the library) is listed under the first step it still lacks:
its file (paths.pdfs), the converted document (step 1), enough text, the vocabulary terms (step 2), the summary (step 3),
the contribution (3b), the topic (3c, for the current tree), the model component (3d, for the current list), and a
place on the map (step 4).

Duplicates are found among the papers on the map, from four signals, each checked by hand on this library:
- the same DOI on two items;
- the same title on two items (letters and digits only, so case and punctuation do not matter): preprints and their
  journal versions, papers added twice; also editions of a book or yearly versions of a report, which
  data/not_duplicates.yaml (the page's "Not duplicates") keeps off the list;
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
import json
import re
import time
import unicodedata

import numpy as np

from components import components_hash, load_components
from config import (COMPONENT_DIR, CONTRIBUTION_DIR, DATA_DIR, DOCLING_DIR, PAPERS_PATH, SUMMARY_DIR, TERMS_PATH,
                    ZOTERO_CACHE_PATH, paper_key, pdf_files)
from library import current_topics
from yaml_io import dump_list, load_list

NOT_DUPLICATES_PATH = DATA_DIR / "not_duplicates.yaml"
SIMILAR_TITLE = 0.9     # difflib ratio of the normalized titles
SIMILAR_GOAL = 0.85     # cosine of the goal summaries' embeddings
SAME_ITEM_GOAL = 0.9
TITLE_OVERLAP = 0.4     # word overlap (Jaccard) a pair of titles needs before the slower ratio is computed
# Item types that seldom come with a PDF; listed apart among the items without one
NO_PDF_EXPECTED = {"webpage", "computerProgram", "dataset", "presentation", "blogPost", "standard", "document"}
NOT_DUPLICATES_HEADER = """\
# Groups of papers the app's status page found as possible duplicates and you marked as not duplicates ("Not
# duplicates"), e.g. two editions of a book. A group stays off the list while its papers are all within one entry
# here. Papers by attachment key, with their titles for reading."""

STAGES = [  # (key, what is missing, what to do)
    ("file", "No file", "The PDF is in Zotero but not among the files paths.pdfs matches: sync the storage, or check the glob."),
    ("converted", "Not converted", "Step 1 (step_1_pdf_to_md.py). PDFs the VLM pipeline fails on: --pipeline standard."),
    ("text", "Too little text", "The document has almost no text or is only a reference list (e.g. a scan without OCR); "
             "nothing to summarize. docling.ocr = true and step 1 again may help."),
    ("terms", "No vocabulary terms", "Step 2 (step_2_build_vocab.py)."),
    ("summary", "No summary", "Step 3 (step_3_summarize.py)."),
    ("contribution", "No contribution label", "Step 3b (step_3b_contribution.py)."),
    ("topic", "No topic", "Step 3c (step_3c_topics.py): no assignment yet, or one under a subtopic the tree no longer has."),
    ("component", "No model component label", "Step 3d (step_3d_components.py): none yet, or from an older component list."),
    ("map", "Not on the map", "Step 4 (step_4_embed.py), then restart the app."),
]

_text_checks: dict[str, tuple[float, str]] = {}  # docling file -> (mtime, why it has too little text, or "")


def _too_little_text(key: str) -> str:
    path = DOCLING_DIR / f"{key}.json"
    mtime = path.stat().st_mtime
    if _text_checks.get(key, (None,))[0] != mtime:
        from paper_text import MIN_CHARS, is_reference_list, markdown, without_references
        md = markdown(path)
        n = len(without_references(md).strip())
        why = "only a reference list" if is_reference_list(md) else f"only {n} characters of text" if n < MIN_CHARS else ""
        _text_checks[key] = (mtime, why)
    return _text_checks[key][1]


def _keys(directory) -> set[str]:
    return {p.stem for p in directory.glob("*.json")} if directory.exists() else set()


def _norm(title: str) -> str:
    t = unicodedata.normalize("NFKD", title or "").lower()
    t = re.sub(r"\\[a-z]+|[{}]", " ", t)  # LaTeX commands and braces
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _item(key: str, it: dict, items: dict) -> dict:
    """An item's bibliographic data for the page."""
    authors = [n for kind, n in it.get("creators", []) if kind == "author"] or [n for _, n in it.get("creators", [])]
    date = it.get("date") or ""
    return {"zotero_key": key, "title": it.get("title") or "(no title)", "item_type": it["type"], "venue": it.get("venue"),
            "doi": it.get("doi"), "year": int(date[:4]) if date[:4].isdigit() and date[:4] != "0000" else None,
            "byline": ", ".join(authors[:2]) + (" et al." if len(authors) > 2 else "")}


def pipeline_status() -> dict:
    """The library and the pipeline's progress: counts, papers per missing step, items without a PDF, orphan files."""
    if not ZOTERO_CACHE_PATH.exists():
        return {"available": False, "reason": "No copy of the Zotero library yet: run step 0 (step_0_zotero_sync.py) "
                                              "with ZOTERO_API_KEY set."}
    items = json.loads(ZOTERO_CACHE_PATH.read_text(encoding="utf-8"))["items"]
    parents = {k: v for k, v in items.items() if v["type"] not in ("attachment", "note") and not v["trashed"]}
    pdfs = {k: v for k, v in items.items() if v["type"] == "attachment" and not v["trashed"] and v.get("parent") in parents
            and (v.get("content_type") == "application/pdf" or (v.get("file") or "").lower().endswith(".pdf"))}
    files = {}
    for path in pdf_files():
        files.setdefault(paper_key(path), path)

    done = {"converted": _keys(DOCLING_DIR), "summary": _keys(SUMMARY_DIR), "contribution": _keys(CONTRIBUTION_DIR)}
    done["terms"] = set(json.loads(TERMS_PATH.read_text(encoding="utf-8"))) if TERMS_PATH.exists() else set()
    done["topic"] = set(current_topics())
    comps, version = load_components(), None
    if comps:
        version = components_hash(comps)
    done["component"] = {p.stem for p in COMPONENT_DIR.glob("*.json")
                         if json.loads(p.read_text(encoding="utf-8")).get("version") == version} if version else set()
    done["map"] = set(json.loads(PAPERS_PATH.read_text(encoding="utf-8"))) if PAPERS_PATH.exists() else set()

    stuck: dict[str, list[dict]] = defaultdict(list)
    reached = defaultdict(int)
    for key, a in pdfs.items():
        entry = {"id": key, **_item(a["parent"], parents[a["parent"]], items), "file": a.get("file")}
        for stage, _, _ in STAGES:
            if stage == "file":  # converted already: the file may be on another machine
                ok = key in files or key in done["converted"]
            elif stage == "text":
                why = "" if key in done["summary"] else _too_little_text(key)
                ok = not why
                if why:
                    entry["why"] = why
            else:
                ok = key in done[stage]
            if not ok:
                stuck[stage].append(entry)
                break
            reached[stage] += 1

    with_pdf = {a["parent"] for a in pdfs.values()}
    no_pdf = [{**_item(k, v, items), "other": sorted({(items[a].get("content_type") or "file").split("/")[-1]
                                                       for a in items if items[a].get("parent") == k
                                                       and items[a]["type"] == "attachment" and not items[a]["trashed"]})}
              for k, v in parents.items() if k not in with_pdf]
    def gone(k: str) -> str:
        """Why a file's attachment is no longer in the library, or '' if it is (a PDF, or e.g. a web snapshot)."""
        a = items.get(k)
        if a is None:
            return "deleted in Zotero"
        if a["type"] == "attachment" and (a["trashed"] or a.get("parent") not in parents):
            return "in Zotero's trash"
        return ""

    orphans = [{"id": k, "file": p.name, "why": why} for k, p in sorted(files.items()) if (why := gone(k))]
    return {
        "available": True,
        "synced": ZOTERO_CACHE_PATH.stat().st_mtime,
        "counts": {"items": len(parents), "with_pdf": len(with_pdf), "pdfs": len(pdfs), "files": reached["file"],
                   "on_map": reached["map"]},
        "stages": [{"key": k, "label": label, "hint": hint, "papers": sorted(stuck[k], key=lambda e: e["title"].lower())}
                   for k, label, hint in STAGES],
        "no_pdf": sorted(no_pdf, key=lambda e: (e["item_type"] in NO_PDF_EXPECTED, e["title"].lower())),
        "no_pdf_expected": sorted(NO_PDF_EXPECTED),
        "orphans": orphans,
    }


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
        by_title[_norm(p["title"])].append(i)
        if p.get("doi"):
            by_doi[p["doi"].strip().lower()].append(i)
        words[i] = set(_norm(p["title"]).split())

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
            r = SequenceMatcher(None, _norm(pa["title"]), _norm(pb["title"])).ratio()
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


_cache: dict = {"at": 0.0, "value": None}


def status(papers: dict[str, dict], goal: np.ndarray | None, row: dict[str, int], fresh: bool = False) -> dict:
    """The status page's data, recomputed at most every 30 seconds unless `fresh`."""
    if fresh or not _cache["value"] or time.time() - _cache["at"] > 30:
        _cache.update(at=time.time(), value={**pipeline_status(), "duplicates": duplicates(papers, goal, row)})
    return _cache["value"]
