"""The pipeline's progress for the app's status page: what it has done for each PDF in Zotero, items without a PDF, and
files no longer in Zotero. Computed where the pipeline runs (it needs the converted documents) and published in the
bundle (status.json); the app adds the duplicates.

Every PDF attachment of a Zotero item (step 0's copy of the library) is listed under the first step it still lacks:
its file (paths.pdfs), the converted document (step 1), enough text, the vocabulary terms (step 2), the summary (step 3),
the contribution (3b), the aligned methods (3e, for the current method list), the topic (3c, for the current tree), the
model component (3d, for the current list), and a place on the map (step 4). PDFs in data/curated/ignore.txt are left out.
"""

from collections import defaultdict
import json
import time

from libwalk_core.components import current_components
from libwalk_core.config import (COMPONENT_DIR, CONTRIBUTION_DIR, METHOD_DIR, PAPERS_PATH, SUMMARY_DIR, TERMS_PATH,
                                 TEXT_DIR, TOPIC_DIR, ZOTERO_CACHE_PATH, paper_key, pdf_files)
from libwalk_core.library import current_topics, read_labels
from libwalk_core.methods import index, key, list_hash, load_methods

from .ignored import ignored
from .paper_text import MIN_CHARS, is_reference_list, markdown, without_references

# Item types that seldom come with a PDF; listed apart among the items without one
NO_PDF_EXPECTED = {"webpage", "computerProgram", "dataset", "presentation", "blogPost", "standard", "document"}

STAGES = [  # (key, what is missing, what to do)
    ("file", "No file", "The PDF is in Zotero but not among the files paths.pdfs matches: sync the storage, or check the glob."),
    ("converted", "Not converted", "Step 1 (lw step 1). PDFs the VLM pipeline fails on: --pipeline standard."),
    ("text", "Too little text", "The document has almost no text or is only a reference list (e.g. a scan without OCR); "
             "nothing to summarize. docling.ocr = true and step 1 again may help."),
    ("terms", "No vocabulary terms", "Step 2 (lw step 2)."),
    ("summary", "No summary", "Step 3 (lw step 3)."),
    ("contribution", "No contribution label", "Step 3b (lw step 3b)."),
    ("methods", "Methods not aligned", "Step 3e (lw step 3e): its methods are not split into single methods yet, or its "
                "text is not searched for the current method list (data/curated/methods.yaml)."),
    ("topic", "No topic", "Step 3c (lw step 3c): no assignment yet, or one under a subtopic the tree no longer has."),
    ("component", "No model component label", "Step 3d (lw step 3d): none yet, or from an older component list."),
    ("map", "Not on the map", "Step 4 (lw step 4), then lw bundle."),
]

_text_checks: dict[str, tuple[float, str]] = {}  # text file -> (mtime, why it has too little text, or "")


def _too_little_text(key: str) -> str:
    path = TEXT_DIR / f"{key}.json"
    mtime = path.stat().st_mtime
    if _text_checks.get(key, (None,))[0] != mtime:
        md = markdown(path)
        n = len(without_references(md).strip())
        why = "only a reference list" if is_reference_list(md) else f"only {n} characters of text" if n < MIN_CHARS else ""
        _text_checks[key] = (mtime, why)
    return _text_checks[key][1]


def _keys(directory) -> set[str]:
    return {p.stem for p in directory.glob("*.json")} if directory.exists() else set()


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
        return {"available": False, "reason": "No copy of the Zotero library yet: run step 0 (lw step 0) "
                                              "with ZOTERO_API_KEY set."}
    items = json.loads(ZOTERO_CACHE_PATH.read_text(encoding="utf-8"))["items"]
    parents = {k: v for k, v in items.items() if v["type"] not in ("attachment", "note") and not v["trashed"]}
    pdfs = {k: v for k, v in items.items() if v["type"] == "attachment" and not v["trashed"] and v.get("parent") in parents
            and (v.get("content_type") == "application/pdf" or (v.get("file") or "").lower().endswith(".pdf"))}
    with_pdf = {a["parent"] for a in pdfs.values()}  # also items whose PDF is ignored
    skip = ignored()
    pdfs = {k: v for k, v in pdfs.items() if k not in skip}
    files = {}
    for path in pdf_files():
        files.setdefault(paper_key(path), path)

    done = {"converted": _keys(TEXT_DIR), "summary": _keys(SUMMARY_DIR), "contribution": _keys(CONTRIBUTION_DIR)}
    done["terms"] = set(json.loads(TERMS_PATH.read_text(encoding="utf-8"))) if TERMS_PATH.exists() else set()
    done["topic"] = set(current_topics(read_labels(TOPIC_DIR)))
    done["component"] = set(current_components(read_labels(COMPONENT_DIR)))
    records, methods = read_labels(METHOD_DIR), load_methods()
    version = list_hash(methods) if methods else None
    done["methods"] = {k for k, r in records.items() if "split" in r and r.get("list") == version}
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

    orphans = [{"id": k, "file": p.name, "why": why} for k, p in sorted(files.items())
               if k not in skip and (why := gone(k))]
    return {
        "available": True,
        "synced": ZOTERO_CACHE_PATH.stat().st_mtime,
        "checked": time.time(),
        "counts": {"items": len(parents), "with_pdf": len(with_pdf), "pdfs": len(pdfs), "files": reached["file"],
                   "on_map": reached["map"]},
        "stages": [{"key": k, "label": label, "hint": hint, "papers": sorted(stuck[k], key=lambda e: e["title"].lower())}
                   for k, label, hint in STAGES],
        "no_pdf": sorted(no_pdf, key=lambda e: (e["item_type"] in NO_PDF_EXPECTED, e["title"].lower())),
        "no_pdf_expected": sorted(NO_PDF_EXPECTED),
        "orphans": orphans,
        "unlisted_methods": unlisted_methods(records, methods or []),
    }


def unlisted_methods(records: dict[str, dict], methods: list[dict], min_papers: int = 2) -> list[dict]:
    """Method names (step 3e's split, established ones) in min_papers or more papers that no entry of the method list
    has: candidates for data/curated/methods.yaml. [{name, papers: [ids]}], most papers first."""
    idx, papers, shown = index(methods), defaultdict(set), defaultdict(lambda: defaultdict(int))
    for pid, r in records.items():
        for s in r.get("split", []):
            if s["established"] and key(s["name"]) not in idx:
                papers[key(s["name"])].add(pid)
                shown[key(s["name"])][s["name"]] += 1
    return sorted(({"name": max(shown[k], key=shown[k].get), "papers": sorted(p)} for k, p in papers.items()
                   if len(p) >= min_papers), key=lambda x: (-len(x["papers"]), x["name"].casefold()))


