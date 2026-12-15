"""Papers the library lacks, from OpenAlex, for the app's assistant (chat.py).

Three tools: search_literature (words), related_literature (what given papers cite, or what cites them, counted over
all of them), and suggest_papers (the works an answer recommends, which the app shows as a list). The counting and the
filter for what the library already has are done here, not by the LLM, and the list is built from OpenAlex's records:
the LLM only picks ids and gives reasons. DOIs, titles, and search words go to OpenAlex, nothing else.

A Session belongs to one exchange of the chat and remembers the counts for its suggestions.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import re

import httpx

from libwalk_core import bundle
from libwalk_core.config import cfg, secret
from . import mcp_server
from .status import norm_title

MAX_SEEDS = 40             # papers one related_literature call starts from
MAX_TITLE_LOOKUPS = 15     # seeds without a DOI found by title; each costs as much as a search
MAX_RESULTS = 40
PER_FILTER = 50            # ids or DOIs in one request
PAGE = 200                 # OpenAlex's largest page
ABSTRACT_CHARS = 350
LONG_TITLE = 25            # a normalized title this long names one paper; shorter ones need the year to agree too
FIELDS = "id,doi,title,publication_year,type,authorships,primary_location,cited_by_count,is_retracted"

_seeds: dict[str, str] = {}  # paper id -> its OpenAlex id, as found so far

TOOLS = [
    {
        "name": "search_literature",
        "description": "Search OpenAlex, a database of the world's research papers, by words in titles and abstracts. "
                       "Returns works the user's library does NOT have, best match first. Use short queries of 2-6 "
                       "specific words, and several with different wording rather than one long one.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "2-6 words, e.g. 'optical turbulence neural network'"},
                "year_min": {"type": "integer", "description": "Only works from this year on"},
                "year_max": {"type": "integer", "description": "Only works up to this year"},
                "limit": {"type": "integer", "description": f"How many works, at most {MAX_RESULTS}; default 15"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "related_literature",
        "description": "Follow citations from papers of the library, in OpenAlex: 'cited' finds works these papers cite "
                       "(often the classics of the subject), 'citing' finds works that cite them (often newer). "
                       "Returns works the library does NOT have, those linked to the most of the given papers first, "
                       "with `links`: how many of the papers found in OpenAlex they are linked to.",
        "parameters": {
            "type": "object",
            "properties": {
                "paper_ids": {"type": "array", "items": {"type": "string"},
                              "description": f"Library paper ids (or OpenAlex ids, W...), at most {MAX_SEEDS}"},
                "direction": {"type": "string", "enum": ["cited", "citing"]},
                "year_min": {"type": "integer", "description": "Only works from this year on"},
                "limit": {"type": "integer", "description": f"How many works, at most {MAX_RESULTS}; default 20"},
            },
            "required": ["paper_ids", "direction"],
        },
    },
    {
        "name": "suggest_papers",
        "description": "Show the user works missing from the library as a list with links, from OpenAlex's records. Call "
                       "it once per answer that recommends works, with the ones worth adding, the most important first.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "A heading for the list"},
                "works": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string", "description": "OpenAlex id from a tool result, e.g. W2194775991"},
                            "reason": {"type": "string", "description": "Why it matters to this user, in one short sentence"},
                        },
                        "required": ["id", "reason"],
                    },
                },
            },
            "required": ["title", "works"],
        },
    },
]
NAMES = {t["name"] for t in TOOLS}


class LiteratureError(ValueError):
    """A message for the LLM (and the user, who sees the tool's result)."""


# ---------- OpenAlex ----------
def _get(**params) -> dict:
    """One page of works. The key goes in a header, so it is in no URL that an error could repeat."""
    key = secret(cfg.literature.api_key_env)
    try:
        r = httpx.get(cfg.literature.base_url.rstrip("/") + "/works", params=params, timeout=30,
                      headers={"Authorization": f"Bearer {key}"} if key else {})
    except httpx.HTTPError as e:
        raise LiteratureError(f"OpenAlex does not answer ({type(e).__name__}).") from None
    if r.status_code == 429:
        raise LiteratureError("OpenAlex's free daily budget is used up, or requests came too fast."
                              + ("" if key else f" A free key in {cfg.literature.api_key_env} raises the budget tenfold."))
    if r.status_code in (401, 403):
        raise LiteratureError(f"OpenAlex refused the key in {cfg.literature.api_key_env}. A new key works only after "
                              "its email address is confirmed.")
    if r.status_code >= 400:
        raise LiteratureError(f"OpenAlex answered with status {r.status_code}.")
    return r.json()


def _batches(values: list[str]) -> list[list[str]]:
    return [values[i:i + PER_FILTER] for i in range(0, len(values), PER_FILTER)]


def short_id(url: str) -> str:
    return str(url or "").rsplit("/", 1)[-1]


def doi_key(doi: str) -> str:
    """A DOI as it is compared: bare and lowercase; arXiv links as arXiv's DOIs. '' if it is neither."""
    d = (doi or "").strip().lower()
    if m := re.search(r"arxiv\.org/(?:abs|pdf)/([^\sv?#]+)", d):
        return f"10.48550/arxiv.{m[1].removesuffix('.pdf')}"
    m = re.search(r"10\.\d{4,9}/\S+", d)
    return m[0] if m else ""


def abstract(index: dict | None) -> str:
    """The start of an abstract, which OpenAlex stores as {word: [positions]}."""
    words = sorted((at, w) for w, places in (index or {}).items() for at in places)
    text = " ".join(w for _, w in words)
    return text if len(text) <= ABSTRACT_CHARS else text[:ABSTRACT_CHARS].rsplit(" ", 1)[0] + " ..."


def record(w: dict) -> dict:
    """A work as the tools and the app's list give it."""
    names = [(a.get("author") or {}).get("display_name") or "" for a in w.get("authorships") or []]
    place = (w.get("primary_location") or {})
    doi = doi_key(w.get("doi") or "")
    out = {"id": short_id(w["id"]), "title": re.sub(r"<[^>]+>", "", w.get("title") or "Untitled"),
           "authors": ", ".join(names[:3]) + (" et al." if len(names) > 3 else ""),
           "year": w.get("publication_year"), "venue": (place.get("source") or {}).get("display_name") or "",
           "type": w.get("type") or "", "citations": w.get("cited_by_count") or 0, "doi": doi,
           "url": f"https://doi.org/{doi}" if doi else w["id"]}
    if text := abstract(w.get("abstract_inverted_index")):
        out["abstract"] = text
    return out


# ---------- what the library has ----------
class Owned:
    """Every paper of the library, on the map or not (Zotero items without a PDF, PDFs the pipeline has yet to read)."""

    def __init__(self):
        status = bundle.read_json(bundle.STATUS, {}) or {}
        rest = [*(status.get("no_pdf") or []), *(p for s in status.get("stages") or [] for p in s.get("papers") or [])]
        self.dois, self.titles = set(), {}
        for p in [*mcp_server.papers.values(), *rest]:
            if d := doi_key(p.get("doi") or ""):
                self.dois.add(d)
            if t := norm_title(p.get("title") or ""):
                self.titles.setdefault(t, set()).add(p.get("year"))

    def has(self, w: dict) -> bool:
        if doi_key(w.get("doi") or "") in self.dois:
            return True
        return same_title(norm_title(w.get("title") or ""), w.get("publication_year"), self.titles)


def same_title(title: str, year: int | None, titles: dict[str, set]) -> bool:
    """Whether one of the titles is this one: a preprint and its article have different DOIs."""
    if not title or title not in titles:
        return False
    return len(title) >= LONG_TITLE or any(y and year and abs(y - year) <= 1 for y in titles[title])


# ---------- one exchange ----------
class Session:
    def __init__(self):
        self.links: dict[str, dict] = {}  # work id -> {direction: "n of m"}, for its suggestion

    def run(self, name: str, args: dict) -> tuple[str, bool, dict | None]:
        """A tool's result as text, whether it failed, and for suggest_papers the list for the app."""
        try:
            if name == "suggest_papers":
                return self._suggest(args)
            out = self._search(args) if name == "search_literature" else self._related(args)
            return json.dumps(out, ensure_ascii=False), False, None
        except LiteratureError as e:
            return str(e), True, None
        except (TypeError, ValueError, AttributeError) as e:  # arguments of the wrong type: the LLM may correct them
            return f"The call failed: {e}", True, None

    def _search(self, args: dict) -> dict:
        query = " ".join(str(args.get("query") or "").split())
        if not query:
            raise LiteratureError("query must not be empty.")
        limit = _limit(args, 15)
        params = {"search": query, "per-page": min(PAGE, limit * 3), "select": FIELDS + ",abstract_inverted_index"}
        if years := _years(args):
            params["filter"] = ",".join(years)
        found = _get(**params).get("results", [])
        new, had = _missing(found)
        return {"works": [record(w) for w in new[:limit]], "already_in_library": had}

    def _related(self, args: dict) -> dict:
        ids, direction = args.get("paper_ids"), args.get("direction")
        if not isinstance(ids, list) or not ids:
            raise LiteratureError("paper_ids must be a list of paper ids.")
        if direction not in ("cited", "citing"):
            raise LiteratureError("direction must be 'cited' or 'citing'.")
        limit, years = _limit(args, 20), _years(args)
        ids = list(dict.fromkeys(map(str, ids)))
        seeds, lost = find_seeds(ids[:MAX_SEEDS])
        if not seeds:
            raise LiteratureError("OpenAlex has none of these papers.")
        counts = _cited(seeds) if direction == "cited" else _citing(seeds, years)
        for s in seeds:
            counts.pop(s, None)
        # Details only for the top of the list, with room for those the library has
        top = [w for w, _ in counts.most_common(limit * 4 + len(seeds))]
        works = _by_ids(top, years, abstracts=True)
        works.sort(key=lambda w: (-counts[short_id(w["id"])], -(w.get("cited_by_count") or 0)))
        new, had = _missing(works)
        out = []
        for w in new[:limit]:
            r = record(w)
            r["links"] = f"{counts[r['id']]} of {len(seeds)}"
            self.links.setdefault(r["id"], {})[direction] = r["links"]
            out.append(r)
        result = {"direction": direction, "papers_found_in_openalex": len(seeds), "works": out, "already_in_library": had}
        if lost:
            result["papers_not_found_in_openalex"] = lost
        if len(ids) > MAX_SEEDS:
            result["note"] = f"Only the first {MAX_SEEDS} of {len(ids)} papers were used."
        return result

    def _suggest(self, args: dict) -> tuple[str, bool, dict | None]:
        asked = args.get("works")
        if not isinstance(asked, list) or not asked:
            raise LiteratureError("works must be a list of {id, reason}.")
        reasons = {short_id(str(w.get("id"))).upper(): str(w.get("reason") or "") for w in asked if isinstance(w, dict)}
        valid = [i for i in reasons if re.fullmatch(r"W\d{5,}", i)][:MAX_RESULTS]
        found = {short_id(w["id"]): w for w in _by_ids(valid)} if valid else {}
        new, _ = _missing([found[i] for i in valid if i in found])
        works = []
        for w in new:
            r = record(w)
            works.append({**r, "reason": reasons[r["id"]], "links": self.links.get(r["id"], {})})
        shown = {w["id"] for w in works}
        text = f"Showed {len(works)} works to the user."
        if left := [i for i in reasons if i not in shown]:
            text += f" Left out, as OpenAlex has no such work or the library has it already: {', '.join(left)}"
        return text, not works, {"title": str(args.get("title") or ""), "works": works} if works else None


def _limit(args: dict, default: int) -> int:
    return max(1, min(MAX_RESULTS, int(args.get("limit") or default)))


def _years(args: dict) -> list[str]:
    out = []
    if args.get("year_min"):
        out.append(f"from_publication_date:{int(args['year_min'])}-01-01")
    if args.get("year_max"):
        out.append(f"to_publication_date:{int(args['year_max'])}-12-31")
    return out


def _missing(works: list[dict]) -> tuple[list[dict], int]:
    """The works the library lacks, each title once, and how many it has. Retracted works are left out."""
    owned, seen, out, had = Owned(), {}, [], 0
    for w in works:
        if w.get("is_retracted") or not w.get("title"):
            continue
        title, year = norm_title(w["title"]), w.get("publication_year")
        if owned.has(w):
            had += 1
        elif not same_title(title, year, seen):
            seen.setdefault(title, set()).add(year)
            out.append(w)
    return out, had


def _by_ids(ids: list[str], years: list[str] = (), abstracts: bool = False) -> list[dict]:
    select = FIELDS + (",abstract_inverted_index" if abstracts else "")
    return [w for b in _batches(ids)
            for w in _get(**{"filter": ",".join(["ids.openalex:" + "|".join(b), *years]), "per-page": PAGE,
                             "select": select}).get("results", [])]


def find_seeds(ids: list[str]) -> tuple[list[str], list[str]]:
    """The OpenAlex ids of library papers (by DOI, else by title and year), and the papers it does not have."""
    direct = [i for i in ids if re.fullmatch(r"W\d{5,}", i)]
    own = []
    for i in ids:
        if i not in direct:
            try:
                own.append(mcp_server.resolve(i))
            except Exception:
                raise LiteratureError(f"No single library paper with id {i}.") from None
    todo = [i for i in dict.fromkeys(own) if i not in _seeds]
    by_doi = {}
    for i in todo:
        d = doi_key(mcp_server.papers[i].get("doi") or "")
        if d and not re.search(r"[,|]", d):  # both separate values in a filter
            by_doi.setdefault(d, []).append(i)
    for b in _batches(list(by_doi)):
        for w in _get(**{"filter": "doi:" + "|".join(b), "per-page": PAGE, "select": "id,doi"}).get("results", []):
            for i in by_doi.get(doi_key(w.get("doi") or ""), []):
                _seeds.setdefault(i, short_id(w["id"]))
    for i in [i for i in todo if i not in _seeds][:MAX_TITLE_LOOKUPS]:
        p = mcp_server.papers[i]
        title = norm_title(p["title"])
        if not title:
            continue
        for w in _get(**{"filter": f"title.search:{title}", "per-page": 5,
                         "select": "id,title,publication_year"}).get("results", []):
            if same_title(norm_title(w.get("title") or ""), w.get("publication_year"), {title: {p.get("year")}}):
                _seeds[i] = short_id(w["id"])
                break
    found = [_seeds[i] for i in own if i in _seeds]
    return list(dict.fromkeys([*direct, *found])), [i for i in dict.fromkeys(own) if i not in _seeds]


def _cited(seeds: list[str]) -> Counter:
    """How many of the seeds cite each work."""
    counts = Counter()
    for b in _batches(seeds):
        for w in _get(**{"filter": "ids.openalex:" + "|".join(b), "per-page": PAGE,
                         "select": "id,referenced_works"}).get("results", []):
            counts.update({short_id(r) for r in w.get("referenced_works") or []})
    return counts


def _citing(seeds: list[str], years: list[str]) -> Counter:
    """How many of the seeds each work cites, for the works that cite at least two (with one seed, or if there are
    none: at least one). One request per seed finds the works that cite it and any later one, the most cited; where
    they do not fit a page, a second one finds the newest."""
    wanted = set(seeds)

    def pages(filters: list[str]) -> dict[str, int]:
        params = {"filter": ",".join([*filters, *years]), "per-page": PAGE, "select": "id,referenced_works"}
        first = _get(**params, sort="cited_by_count:desc")
        works = first.get("results", [])
        if (first.get("meta") or {}).get("count", 0) > PAGE:
            works = works + _get(**params, sort="publication_date:desc").get("results", [])
        least = len(filters)  # a reference to a record OpenAlex merged into the seed has its old id
        return {short_id(w["id"]): max(least, len(wanted & {short_id(r) for r in w.get("referenced_works") or []}))
                for w in works}

    each = [[f"cites:{s}", "cites:" + "|".join(seeds[i + 1:])] for i, s in enumerate(seeds[:-1])]
    counts: dict[str, int] = {}
    with ThreadPoolExecutor(4) as pool:
        for found in pool.map(pages, each):
            counts.update(found)
    return Counter(counts or pages(["cites:" + "|".join(seeds)]))
