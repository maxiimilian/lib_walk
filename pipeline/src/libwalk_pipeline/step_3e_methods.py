"""Step 3e: Give each method one name across papers (data/curated/methods.yaml), and find methods in the papers' text.

Step 3b names a paper's methods as the paper words them, so one method has many names ('MYNN PBL scheme', 'MYNN
turbulence closure', 'Mellor-Yamada-Nakanishi-Niino'), and a paper's five labels miss methods it also uses. Three parts:

1. Split (per paper, once): the LLM splits each step 3b wording into the specific methods it names, as specific as the
   paper's ('Businger-Dyer stability functions', not 'similarity functions'), a variant apart ('level 2.5'), and says
   whether other papers could name it too (established) or it is the paper's own description of what it built.
2. The list (`--draft-list`, once; then kept by hand): established names are grouped by bge-m3 and shared acronyms, the
   LLM splits each group into methods and checks every other name of an entry, then near-duplicate entries pair by
   pair, and gives each entry a kind. Two methods split from one wording in one paper are never merged (they are a list:
   'RMSE and bias'). Entries need two papers. New papers are matched against the list as it is; it does not change.
3. Text search (per paper, after list edits for the entries changed): each entry's names are searched in the paper's
   text (references cut off); where its step 3b labels lack a method named at least twice, the LLM reads up to three
   passages and says what the paper does with it: proposed, modified, used, evaluated, explained (a textbook or review
   teaches it), mentioned, or other meaning (an acronym that stands for something else here). A match that is only an
   acronym the paper spells out as something else ('energy and flux budget (EFB)') is dropped before asking; for other
   acronym-only matches the LLM sees the paper's definition.

Prototype (December 2026, data/drafts/methods/): of 22 new 'used' or 'evaluated' labels checked by hand, 19 were right;
all 10 'explained' were. Step 3b's records are not changed; core's methods.align() names the labels at load time.
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import re
import time
from typing import Literal

from pydantic import BaseModel, Field
from tqdm import tqdm

from libwalk_core import llm
from libwalk_core.config import CONTRIBUTION_DIR, METHOD_DIR as OUTPUT_DIR, METHODS_PATH, TEXT_DIR, cfg
from libwalk_core.methods import KINDS, NOT_A_METHOD, align, entry_sig, key, list_hash, load_methods, parse_methods
from libwalk_core.yaml_io import dump_list
from .ignored import papers_in
from .paper_text import guess_title, markdown, without_references
from .zotero_db import load_metadata

LLM_CONCURRENCY = 32
SPLIT_MAX_TOKENS = 1500
# The list's draft
GROUP_DISTANCE = 0.33      # bge-m3 cosine distance within which names are grouped for the LLM to split
GROUP_MAX = 30             # names per LLM call
NEAR_SIMILARITY = 0.68     # entries this close (among each one's NEAR_NEIGHBOURS nearest) are checked as a pair ...
NEAR_SINGLE = 0.8          # ... if one of them is in two papers, or else this close
NEAR_NEIGHBOURS = 4
MIN_PAPERS = 2             # an entry needs this many papers
COMMON_SHARE = 0.25        # entries named in more of the papers' texts are not searched (search: false)
# The text search
MIN_MENTIONS = 2           # a method named once is not asked about
PER_CALL = 12              # methods per LLM call
CONTEXT = 230              # characters on either side of a mention
JUNK = 0.08                # passages with more non-text (digits, table bars, dot leaders) are indexes or tables
PASSAGE = 160              # characters kept on either side of the passage shown in the app

HEADER = """\
# The methods papers name, one entry per specific method (step 3e). Kept by hand; `lw step 3e --draft-list` wrote the
# first version. Step 3e aligns step 3b's method labels to these entries and searches the papers' text for their names.
#
#   name:   the name shown, as specific as the papers' own (Businger-Dyer stability functions, not similarity functions)
#   kind:   one of the kinds in core's methods.KINDS; 'not a method' entries align but are not searched in the text
#   also:   the other names papers use for the very same method (spellings, acronym and full name, with or without a
#           word for its kind). Not a relative, successor, or family member: those are entries of their own. A name
#           that adds a level, version, or acronym to the entry's name gives it as the variant: 'Mellor-Yamada level
#           2.5' under 'Mellor-Yamada' shows as 'Mellor-Yamada · level 2.5'.
#   search: false to leave an entry out of the text search (names too common or too vague to search for)
#
# A name may belong to one entry only. Merge two entries by moving one's names into the other's `also`; split one by
# making a new entry. The next run searches the text again for the entries an edit changed.
"""

STOP = {"MOST", "MASS", "CLASS", "PR", "BW", "UW", "JAX", "ENS", "HRES", "AIM", "POD", "LIM", "RAMS", "ARW", "LES", "DNS",
        "SGS", "ML", "AI", "CNN", "RNN", "MLP", "RF", "SVM", "GNN"}  # acronyms that are words, or too vague to search
KIND_WORDS = (r"(?:schemes?|closures?|models?|parameteri[sz]ations?|methods?|techniques?|approach(?:es)?|theory|theories|"
              r"framework|systems?|stability functions?|similarity|profiles?|measurements?|analys[ie]s|algorithms?|code|"
              r"data|turbulence|PBL|ABL)")
GENERIC = set("model models method methods scheme schemes theory system systems analysis approach technique data network "
              "networks learning based using parameterization the and for of with from".split())
SMALL = {"and", "of", "the", "for", "in", "on", "a"}

Role = Literal["proposed", "modified", "used", "evaluated"]
TextRole = Literal["proposed", "modified", "used", "evaluated", "explained", "mentioned", "other meaning"]
Kind = Literal[KINDS]


# ---------- 1. split ----------
class SplitMethod(BaseModel):
    name: llm.short(80)
    variant: llm.short(60)
    established: bool


class SplitItem(BaseModel):
    index: int
    methods: list[SplitMethod] = Field(max_length=8)


class SplitAnswer(BaseModel):
    items: list[SplitItem] = Field(max_length=6)


SPLIT_PROMPT = """\
You align the names of methods across a library of papers on atmospheric turbulence, boundary-layer meteorology, \
optical propagation, and machine learning for weather and climate. One paper calls something 'MYNN turbulence closure', \
another 'MYNN PBL scheme': both must come out as the same name, 'MYNN'. Keep names as SPECIFIC as the paper's own: \
never replace a specific method by its family.

For each numbered method name of the paper, list the method(s) it names:
- name: the specific method, by the name specialists use for it, without words that only say what kind of thing it is \
(scheme, closure, model, parameterization, method, technique, approach, theory, network) unless the name is not \
understandable without them (keep 'large-eddy simulation', 'eddy covariance', 'random forest', 'Monin-Obukhov \
similarity theory'). Use the common acronym alone if specialists do (WRF, MYNN, YSU, ERA5, GraphCast), else the full \
name. A method known by its authors is named by them, with the year if the authors have several, plus what it gives \
('Businger-Dyer stability functions', 'Wyngaard 1971 Cn2 similarity', 'Hufnagel-Valley Cn2 profile').
- variant: what narrows it further, if given: version, order or level, configuration, implementation ('level 2.5', \
'v2', 'in WRF'). Empty if none. A variant with a name of its own that specialists treat as a different method \
(MYNN-EDMF, GenCast, WRF-LES) is a name, not a variant.
- established: true if other papers could name the same method (it has a common name); false if it is this paper's own \
description of what it did or built ('structure-function-based Cn2 estimation algorithm'). For false, give the \
description as the name, in at most 8 words.
- Never guess: an abbreviation or author code you cannot resolve from the name or the title stays as written ('HB16'). \
Do not turn a method into a better-known relative (Mellor-Yamada level 2.5 is not MYNN; a WSM6 scheme is not WRF).
A name that lists several methods, or a model with a scheme in it, gives one entry each ('WRF with YSU and MRF schemes': \
WRF, YSU, MRF). Do not add methods the name does not mention. Take the paper's title and the other names as context for \
ambiguous acronyms only. Write 'Cn2', never 'C2n' or 'C_n^2'."""


def methods_hash(contribution: dict) -> str:
    return hashlib.sha256(json.dumps(contribution["methods"], sort_keys=True).encode()).hexdigest()[:12]


def split_paper(title: str, year, methods: list[dict]) -> list[dict]:
    """[{wording, role, name, variant, established}] for step 3b's methods of one paper."""
    if not methods:
        return []
    user = (f"Title: {title} ({year or 'n.d.'})\nMethod names:\n"
            + "\n".join(f"{i + 1}. {m['name']} ({m['role']} here)" for i, m in enumerate(methods)))
    answer = llm.parse([{"role": "system", "content": SPLIT_PROMPT + "\n\n" + llm.STYLE},
                        {"role": "user", "content": user}], SplitAnswer, SPLIT_MAX_TOKENS, 0.0)
    return [{"wording": methods[it.index - 1]["name"], "role": methods[it.index - 1]["role"], **m.model_dump()}
            for it in answer.items if 1 <= it.index <= len(methods) for m in it.methods if m.name.strip()]


def run_split(ids: list[str], metadata: dict, limit: int | None) -> None:
    """Splits the step 3b methods of papers without a split for their current step 3b record."""
    todo = []
    for i in ids:
        c = json.loads((CONTRIBUTION_DIR / f"{i}.json").read_text(encoding="utf-8"))
        record = read_record(i)
        if record.get("of") != methods_hash(c):
            todo.append((i, c))
    todo = todo[:limit]
    if not todo:
        return
    with ThreadPoolExecutor(llm.workers(LLM_CONCURRENCY)) as pool:
        futures = {pool.submit(split_paper, title_of(i, metadata), metadata.get(i, {}).get("year"), c["methods"]): (i, c)
                   for i, c in todo}
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Splitting method names", unit="paper"):
            i, c = futures[fut]
            try:
                split = fut.result()
            except Exception as exc:
                tqdm.write(f"FAILED {i}: {exc}")
                continue
            # without the list's hash: the text is searched again, as the labels to leave out changed
            write_record(i, {**{k: v for k, v in read_record(i).items() if k != "list"}, "of": methods_hash(c),
                             "split": split})


# ---------- 2. the list's draft ----------
class GroupEntry(BaseModel):
    name: llm.short(80)
    members: list[int] = Field(max_length=40)


class GroupAnswer(BaseModel):
    entries: list[GroupEntry] = Field(max_length=40)


class PairAnswer(BaseModel):
    verdict: Literal["same", "narrower", "broader", "different"]


class KindAnswer(BaseModel):
    kinds: list[Kind] = Field(min_length=1, max_length=2)


GROUP_PROMPT = """\
You align the names of methods across a library of papers on atmospheric turbulence, boundary-layer meteorology, \
optical propagation, and machine learning for weather and climate. The input is a numbered list of names that look \
alike, each with the number of papers and wordings from them. Sort them into entries, one entry per specific method; \
every number goes into exactly one entry.

Same entry ONLY if a specialist would say the names mean the very same method:
- spelling, acronym and full name, with or without a word for its kind (MYNN / MYNN PBL scheme / MYNN turbulence closure)
- the instrument's name and the technique named after it alone (sonic anemometer / sonic anemometry; scintillometer / \
scintillometry)
- established synonyms (eddy covariance / eddy correlation)
Separate entries:
- a method and its successor or relative (Mellor-Yamada / MYNN / MYNN-EDMF; GraphCast / GenCast; Dyer and Hicks 1970 / \
Businger et al. 1971)
- a family and a member (Smagorinsky / dynamic Smagorinsky; scintillometer / large-aperture scintillometer; neural \
network / graph neural network)
- a theory and one formulation of it; an instrument and a technique that merely uses it (sonic anemometer / eddy \
covariance)
- different numbers, years, or letters in a product's name (ERA5 / ERA-Interim, Level 2 / Level 3)
When in doubt, separate.
name: the shortest name specialists use that is clear on its own; add the acronym's full name only if the acronym is \
ambiguous or little known. Never a broader name than the members'."""

PAIR_PROMPT = """\
Two entries of a list of methods (atmospheric science, optics, machine learning), each with the wordings papers use. Do \
both entries mean the very same method, so that they should be one? 'same': spelling variants, acronym or author code \
and full name, established synonyms, an instrument and the technique named after it alone, or the same method with \
another word for its kind (closure / PBL scheme; model / profile). 'narrower' or 'broader': the second is a special case \
or a family of the first. 'different': anything else, also a successor, a sibling, or another version. Judge by the \
wordings, not only the names. When in doubt, not 'same'."""

KIND_PROMPT = ("What kind of thing is this method? Give the one that fits best, and a second only if specialists file it "
               "under both. Kinds:\n- " + "\n- ".join(KINDS))


class Names:
    """The established names of all splits, by key(): papers, spellings, and step 3b wordings."""

    def __init__(self, records: dict[str, dict]):
        self.papers, self.forms, self.wordings = defaultdict(set), defaultdict(Counter), defaultdict(Counter)
        established = defaultdict(list)
        self.siblings = set()  # pairs of keys split from one wording of one paper: a list, never one method
        for pid, r in records.items():
            from_wording = defaultdict(set)
            for s in r.get("split", []):
                k = key(s["name"])
                self.papers[k].add(pid)
                self.forms[k][s["name"]] += 1
                self.wordings[k][s["wording"]] += 1
                established[k].append(s["established"])
                from_wording[s["wording"]].add(k)
            for ks in from_wording.values():
                self.siblings |= {(a, b) for a in ks for b in ks if a != b}
        self.keys = sorted(k for k in self.papers if 2 * sum(established[k]) >= len(established[k]))
        self.shown = {k: self.forms[k].most_common(1)[0][0] for k in self.papers}

    def describe(self, keys: list[str], name: str = "") -> str:
        n = len(set().union(*(self.papers[k] for k in keys)))
        wordings = Counter()
        for k in keys:
            wordings.update(self.wordings[k])
        return f"{name or self.shown[keys[0]]} ({n} papers; wordings: {'; '.join(w for w, _ in wordings.most_common(6))})"

    def apart(self, a: list[str], b: list[str]) -> bool:
        return any((x, y) in self.siblings for x in a for y in b)


def ask_pair(first: str, second: str) -> str:
    return llm.parse([{"role": "system", "content": PAIR_PROMPT},
                      {"role": "user", "content": f"First: {first}\nSecond: {second}"}], PairAnswer, 30, 0.0).verdict


def split_group(names: Names, group: list[str]) -> list[tuple[str, list[str]]]:
    """[(entry name, keys)] for one group of look-alike names; every key in one entry."""
    user = "\n".join(f"{i + 1}. {names.describe([k])}" for i, k in enumerate(group))
    answer = llm.parse([{"role": "system", "content": GROUP_PROMPT + "\n\n" + llm.STYLE},
                        {"role": "user", "content": user}], GroupAnswer, 3000, 0.0)
    seen, out = set(), []
    for e in answer.entries:
        members = [i for i in dict.fromkeys(e.members) if 1 <= i <= len(group) and i not in seen]
        seen |= set(members)
        if members:
            out.append((e.name, [group[i - 1] for i in members]))
    return out + [(names.shown[k], [k]) for i, k in enumerate(group, 1) if i not in seen]


def draft_list(records: dict[str, dict], bodies: dict[str, str]) -> list[dict]:
    """The first method list from all papers' splits: [{name, kind, also, search}] (see the module's docstring)."""
    from sentence_transformers import SentenceTransformer
    from sklearn.cluster import AgglomerativeClustering
    import numpy as np

    names = Names(records)
    keys = names.keys
    print(f"{len(names.papers)} distinct names, {len(keys)} established")
    encoder = SentenceTransformer(cfg.embed.model, device="cpu")
    vectors = encoder.encode([names.shown[k] for k in keys], normalize_embeddings=True, batch_size=64)
    labels = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                     distance_threshold=GROUP_DISTANCE).fit_predict(vectors)
    groups = UnionFind(range(len(keys)))
    first = {}
    for i, l in enumerate(labels):
        groups.join(first.setdefault(l, i), i)
    at = {k: i for i, k in enumerate(keys)}
    for k in keys:  # 'Yonsei University (YSU) PBL scheme' ties 'Yonsei University' and 'YSU'
        for w in names.wordings[k]:
            for a in re.findall(r"\(([A-Za-z][\w\-]{1,9})\)", w):
                if sum(c.isupper() for c in a) >= 2 and key(a) in at and key(a) != k:
                    groups.join(at[k], at[key(a)])
    to_split = [sorted(g, key=lambda k: -len(names.papers[k]))
                for g in groups.sets(lambda i: keys[i]) if len(g) > 1]
    to_split = [g[i:i + GROUP_MAX] for g in to_split for i in range(0, len(g), GROUP_MAX)]
    in_groups = {k for g in to_split for k in g}
    alone = [k for k in keys if k not in in_groups]
    print(f"{len(to_split)} groups of look-alike names to split")

    with ThreadPoolExecutor(llm.workers(LLM_CONCURRENCY)) as pool:
        entries = [e for r in tqdm(pool.map(lambda g: split_group(names, g), to_split), total=len(to_split),
                                   desc="Splitting groups") for e in r]
        checks = [(n, k) for n, ks in entries for k in ks if key(n) != k]
        verdicts = dict(zip(checks, tqdm(pool.map(lambda x: ask_pair(x[0], names.describe([x[1]])), checks),
                                         total=len(checks), desc="Checking other names")))
        merged: dict[str, list[str]] = defaultdict(list)  # key of the entry's name -> keys
        shown: dict[str, str] = {}
        for n, ks in entries:
            for k in ks:
                same = key(n) == k or verdicts[(n, k)] == "same"
                if same and names.apart(merged[key(n)], [k]):
                    same = False
                target = key(n) if same else k
                merged[target].append(k)
                shown.setdefault(target, n if same else names.shown[k])
        for k in alone:
            merged[k].append(k)
            shown.setdefault(k, names.shown[k])
        found = [{"name": shown[t], "keys": ks} for t, ks in merged.items()]

        # near-duplicate entries, pair by pair
        def papers_of(e):
            return set().union(*(names.papers[k] for k in e["keys"]))
        vectors = encoder.encode([e["name"] for e in found], normalize_embeddings=True, batch_size=64)
        sims = vectors @ vectors.T
        np.fill_diagonal(sims, 0)
        pairs = set()
        for i in range(len(found)):
            for j in np.argsort(-sims[i])[:NEAR_NEIGHBOURS]:
                if sims[i, j] > NEAR_SIMILARITY and (len(papers_of(found[i])) > 1 or len(papers_of(found[j])) > 1
                                                     or sims[i, j] > NEAR_SINGLE):
                    pairs.add((min(i, j), int(max(i, j))))
        by_wording = defaultdict(set)
        for i, e in enumerate(found):
            for k in e["keys"]:
                for w in names.wordings[k]:
                    by_wording[re.sub(r"\W+", " ", w).casefold()].add(i)
                    for code in re.findall(r"\b[A-Z]{1,5}\d{2}\b", w):  # author codes: W71, HB16
                        by_wording[code].add(i)
        for w, ix in by_wording.items():
            if not re.search(r",| and |/", w) and 1 < len(ix) < 8:
                pairs |= {(a, b) for a in ix for b in ix if a < b}
        pairs = sorted(pairs)
        verdicts = list(tqdm(pool.map(lambda p: ask_pair(names.describe(found[p[0]]["keys"], found[p[0]]["name"]),
                                                          names.describe(found[p[1]]["keys"], found[p[1]]["name"])), pairs),
                             total=len(pairs), desc="Checking near duplicates"))
        joined = UnionFind(range(len(found)))
        members = {i: list(found[i]["keys"]) for i in range(len(found))}
        blocked = 0
        for (a, b), v in zip(pairs, verdicts):
            ra, rb = joined.find(a), joined.find(b)
            if v != "same" or ra == rb:
                continue
            if names.apart(members[ra], members[rb]):
                blocked += 1
                continue
            root = joined.join(ra, rb)
            members[root] = members[ra] + members[rb] if root == ra else members[rb] + members[ra]
        print(f"{len(pairs)} near-duplicate pairs, {sum(v == 'same' for v in verdicts)} the same, {blocked} kept apart "
              "as they were split from one wording")
        out = []
        for g in joined.sets(lambda i: i):
            ks = [k for i in g for k in found[i]["keys"]]
            papers = set().union(*(names.papers[k] for k in ks))
            if len(papers) < MIN_PAPERS:
                continue
            name = found[max(g, key=lambda i: len(papers_of(found[i])))]["name"]
            written = {f for k in ks for f in names.forms[k]}
            written |= spelled_out([w for k in ks for w in names.wordings[k]], written)
            also = {}  # one spelling per key, the most common
            for f in sorted(written, key=lambda f: -sum(names.forms[k][f] for k in ks)):
                if key(f) != key(name):
                    also.setdefault(key(f), f)
            out.append({"name": name, "kind": "", "also": sorted(also.values(), key=str.casefold), "search": True,
                        "papers": len(papers), "about": names.describe(ks, name)})
        kinds = list(tqdm(pool.map(lambda e: llm.parse(
            [{"role": "system", "content": KIND_PROMPT}, {"role": "user", "content": e["about"]}], KindAnswer, 60,
            0.0).kinds, out), total=len(out), desc="Kinds"))
    for e, k in zip(out, kinds):
        e["kind"] = k[0]
    unique(out)
    common = common_entries(out, bodies)
    for e in out:
        e["search"] = e["kind"] != NOT_A_METHOD and e["name"] not in common
    print(f"{len(out)} entries with {MIN_PAPERS}+ papers; not searched as too common: {sorted(common)}")
    return [{k: v for k, v in e.items() if k not in ("papers", "about") and not (k == "search" and v)
             and not (k == "also" and not v)}
            for e in sorted(out, key=lambda e: (KINDS.index(e["kind"]), e["name"].casefold()))]


def unique(entries: list[dict]) -> None:
    """Drops other names that another entry has too (the list allows each name once), from the smaller entry."""
    owner = {}
    for e in sorted(entries, key=lambda e: -e["papers"]):
        owner.setdefault(key(e["name"]), e["name"])
    for e in sorted(entries, key=lambda e: -e["papers"]):
        e["also"] = [a for a in e["also"] if owner.setdefault(key(a), e["name"]) == e["name"]]


def spelled_out(wordings: list[str], forms: set[str]) -> set[str]:
    """Full names that wordings give for an acronym of the entry: 'Yonsei University (YSU) scheme' -> 'Yonsei
    University', if the initials spell it."""
    acronyms = {f for f in forms if is_acronym(f)}
    out = set()
    for w in wordings:
        for m in re.finditer(r"([A-Za-z][\w\- ]{3,80}?)\s*\(\s*([A-Za-z0-9][\w\-]{1,12})\s*[;),]", w):
            if m.group(2) in acronyms and (phrase := expansion(m.group(1).split(), m.group(2))):
                out.add(phrase)
    return out


def expansion(words: list[str], acronym: str) -> str:
    """The shortest run of the last words whose initials (small words aside) are the acronym's letters, or ''."""
    letters = "".join(c.lower() for c in acronym if c.isalpha())
    for start in range(len(words) - 1, -1, -1):
        run = words[start:]
        initials = "".join(w[0].lower() for w in run if w.lower() not in SMALL)
        if initials == letters and run[0].lower() not in SMALL:
            return " ".join(run)
        if len(initials) > len(letters):
            break
    return ""


def common_entries(entries: list[dict], bodies: dict[str, str]) -> set[str]:
    """Entries whose names more than COMMON_SHARE of the papers' texts contain: too common to tell anything."""
    matchers = [Matcher(e) for e in entries if e["kind"] != NOT_A_METHOD]
    counts = Counter()
    for text in tqdm(bodies.values(), desc="Counting names in the texts", unit="paper"):
        lower = text.lower()
        counts.update(m.name for m in matchers if m.positions(text, lower))
    return {n for n, c in counts.items() if c > COMMON_SHARE * len(bodies)}


class UnionFind:
    def __init__(self, items):
        self.parent = {i: i for i in items}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def join(self, a, b):
        """Joins the sets of a and b; returns the root, the smaller of the two."""
        ra, rb = self.find(a), self.find(b)
        root, other = min(ra, rb), max(ra, rb)
        self.parent[other] = root
        return root

    def sets(self, name):
        out = defaultdict(list)
        for x in self.parent:
            out[self.find(x)].append(name(x))
        return list(out.values())


# ---------- 3. the text search ----------
def norm(text: str) -> str:
    """Spaces, line breaks, hyphens, and underscores alike, so that 'Businger-Dyer' finds 'Businger Dyer'."""
    return re.sub(r"[\s\-–‐_]+", " ", text)


def is_acronym(form: str) -> bool:
    """WRF, ERA5, W71; not a year or another number."""
    return (bool(re.fullmatch(r"[A-Z0-9][A-Za-z0-9\-]*", form)) and sum(c.isupper() or c.isdigit() for c in form) >= 2
            and len(form) <= 12 and any(c.isalpha() for c in form))


def initials_spell(words: list[str], acronym: str) -> bool:
    """Whether the initials of the last words (small words aside) end in the acronym's letters."""
    letters = "".join(c.lower() for c in acronym if c.isalpha())
    initials = "".join(w[0].lower() for w in words[-len(letters) - 3:] if w.lower() not in SMALL)
    return bool(letters) and initials.endswith(letters)


def forms(entry: dict) -> set[str]:
    """What to search for: the entry's names without a trailing kind word where what is left is still specific, and
    acronyms in parentheses. A bare acronym left over ('TKE' of 'TKE closure') names a quantity or a family, not the
    method, unless it is the entry's own name; nor are authors alone ('Businger et al.' of 'Businger et al. stability
    functions'), which would find every citation of them."""
    out = set()
    own = re.sub(r"\s*\([^)]*\)", "", entry["name"]).strip()
    for a in (entry["name"], *entry["also"]):
        out |= {x for x in re.findall(r"\(([A-Za-z0-9][\w\-]{1,12})\)", a) if is_acronym(x)}
        a = re.sub(r"\s*\([^)]*\)", "", a).strip()
        out.add(a)
        core = re.sub(rf"(\s+{KIND_WORDS})+$", "", a, flags=re.I).strip() or a
        bare = re.fullmatch(r"[A-Z0-9][A-Z0-9\-]*[A-Z0-9]", core) and core != own
        specific = (len(core.split()) >= 2 or (re.search(r"[A-Z].*|\d", core) and not core[:1].isupper())
                    or re.fullmatch(r"[A-Z][a-z]+(-[A-Z][a-z]+)+|[A-Z0-9][\w-]*[A-Z0-9][\w-]*", core))
        if core != a and not bare and specific and not core.endswith("et al."):
            out.add(core)
    return {f for f in out if len(f) >= 2}


def pattern(form: str) -> str | None:
    """An acronym matches as written, a name in any case and with a plural s; None for what is not worth searching."""
    if is_acronym(form):
        return None if form in STOP else r"\b" + re.escape(norm(form)) + r"\b"
    return None if len(form) < 5 else r"(?i:\b" + re.escape(norm(form)) + r"s?\b)"


class Matcher:
    """Finds an entry's names in a paper's text (norm()ed), and tells an acronym the paper uses for something else."""

    def __init__(self, entry: dict):
        self.name = entry["name"]
        found = [(f, p) for f in sorted(forms(entry)) if (p := pattern(f))]
        self.regex = re.compile("|".join(sorted({p for _, p in found}, key=len, reverse=True))) if found else None
        # quick tests before the regex: (literal, whether it is case-sensitive)
        self.literals = [(norm(f), True) if p.startswith(r"\b") else (norm(f).lower(), False) for f, p in found]
        self.acronyms = [f for f, cs in self.literals if cs]
        self.known = self._known_words(entry)

    def _known_words(self, entry: dict) -> set[str]:
        """Words of the entry's spelled-out names: those whose initials spell one of its acronyms, and names in lower
        case. Empty if none spells an acronym out."""
        words = set()
        for f in (entry["name"], *entry["also"]):
            bare = re.sub(r"\s*\([^)]*\)", "", f)
            tokens = re.findall(r"[A-Za-z][\w]*", bare)
            if any(initials_spell(tokens, a) and len(tokens) >= len([c for c in a if c.isalpha()]) for a in self.acronyms) \
                    or (not re.search(r"[A-Z]{2}", f) and not re.search(r",|/", f)):
                words |= {w for w in re.findall(r"[a-z]{4,}", bare.lower()) if w not in GENERIC}
        return words

    def positions(self, text: str, lower: str) -> list[int]:
        if not self.regex or not any((f in text) if cs else (f in lower) for f, cs in self.literals):
            return []
        return [m.start() for m in self.regex.finditer(text)]

    def acronym_only(self, text: str, lower: str) -> bool:
        return all(cs for f, cs in self.literals if ((f in text) if cs else (f in lower)))

    def definitions(self, text: str):
        """(acronym, words before it, where) for each '(ACR)' whose preceding words' initials spell it."""
        for a in self.acronyms:
            for m in re.finditer(r"\(\s*" + re.escape(a) + r"\s*[;),]", text):
                before = re.findall(r"[A-Za-z][\w]*", text[max(0, m.start() - 100):m.start()])
                if initials_spell(before, a):
                    yield a, before, m

    def redefined(self, text: str, lower: str) -> bool:
        """Whether the paper names only the acronym and spells it out as something else ('energy and flux budget
        (EFB)' for Exclusive Feature Bundling). Needs the entry's own spelled-out name to tell."""
        if not self.known or not self.acronym_only(text, lower):
            return False
        defined = False
        for _, before, _ in self.definitions(text):
            if self.known & {w.lower() for w in before}:
                return False
            defined = True
        return defined

    def definition(self, text: str) -> str:
        """Where the paper spells the acronym out, for the LLM: '... integrated forecasting system (IFS)'."""
        for _, _, m in self.definitions(text):
            return text[max(0, m.start() - 70):m.end()]
        return ""


def junk(passage: str) -> float:
    """Share of a passage that is not running text: digits, table bars, dot leaders (indexes, contents, tables)."""
    return (sum(c.isdigit() for c in passage) + 3 * passage.count("|") + passage.count("..")) / max(len(passage), 1)


def passages(text: str, positions: list[int], width: int = CONTEXT) -> list[str]:
    """Up to three passages around the first, middle, and last mention in running text."""
    ok = [p for p in positions if junk(text[max(0, p - width):p + width]) < JUNK] or positions
    out, last = [], -1
    for p in sorted({ok[0], ok[len(ok) // 2], ok[-1]}):
        if p < last:
            continue
        a, z = max(0, p - width), min(len(text), p + width)
        last = z
        out.append("..." + text[a:z].replace("\n", " ") + "...")
    return out


def describe(entry: dict) -> str:
    also = [a for a in entry["also"] if not re.search(r",| and |/| with ", a)][:3]
    return (entry["name"] + f" [{entry['kind'] or 'method'}" + ("; also written: " + "; ".join(also) if also else "")
            + "]")


class RoleAnswer(BaseModel):
    index: int
    role: TextRole


class RolesAnswer(BaseModel):
    answers: list[RoleAnswer] = Field(max_length=PER_CALL + 2)


ROLE_PROMPT = """\
You read passages of a scientific paper (atmospheric science, turbulence, optics, or machine learning) that name certain \
methods, models, instruments, or datasets. For each numbered method, say what THIS paper does with it:
- proposed: the paper introduces it (it is new here)
- modified: the paper substantially changes or extends it
- used: the paper applies it as a tool in its own work: runs the model, takes the data, measures with the instrument, \
computes with the formula, trains the network
- evaluated: the paper assesses, validates, or compares it as a subject of its own work
- explained: the paper explains, reviews, or teaches it as one of its subjects (a textbook chapter, a review, a \
tutorial, a manual) without applying it to its own data or problem
- mentioned: the paper only refers to it: background, related work, citations of others' results, or a discussion \
without applying it
- other meaning: the passages use the name for something else than the method described after its number (an \
acronym can stand for different things)
Judge only by what the passages show the paper itself doing. Phrases like 'we use', 'was computed with', 'our \
simulations', a description of the paper's own setup, or its results mean used or evaluated; 'has been used by', \
'e.g.', 'see', or a list of earlier studies mean mentioned. When the passages do not show the paper applying it, answer \
mentioned."""


def ask_roles(title: str, year, items: list[tuple[dict, list[str], str, int]]) -> list[str | None]:
    """items: (entry, passages, the paper's definition of its acronym or '', mentions) -> a role per item."""
    user = f"Paper: {title} ({year or 'n.d.'})\n\n" + "\n\n".join(
        f"{j + 1}. {describe(e)} ({n} mentions)\n" + "\n".join(ps)
        + (f"\nThis paper defines the acronym here: ...{d}" if d else "")
        for j, (e, ps, d, n) in enumerate(items))
    answer = llm.parse([{"role": "system", "content": ROLE_PROMPT}, {"role": "user", "content": user}], RolesAnswer,
                       600, 0.0)
    got = {a.index: a.role for a in answer.answers}
    return [got.get(j + 1) for j in range(len(items))]


def body(paper_id: str) -> str:
    return norm(without_references(markdown(TEXT_DIR / f"{paper_id}.json")))


def search_paper(paper_id: str, record: dict, methods: list[dict], matchers: list[Matcher], title: str, year) -> dict:
    """The record with its text answers brought up to date with the list: each searched entry its text names at least
    MIN_MENTIONS times that the paper's step 3b labels lack, asked about anew if the entry changed."""
    text = body(paper_id)
    lower = text.lower()
    labelled = {m["name"] for m in align({"split": record.get("split", [])}, methods)}
    by_name = {e["name"]: e for e in methods}
    old, keep, todo = record.get("text") or {}, {}, []
    for m in matchers:
        if m.name in labelled:
            continue
        pos = m.positions(text, lower)
        if len(pos) < MIN_MENTIONS or m.redefined(text, lower):
            continue
        e = by_name[m.name]
        if (a := old.get(m.name)) and a.get("sig") == entry_sig(e):
            keep[m.name] = a
            continue
        d = m.definition(text) if m.acronym_only(text, lower) else ""
        todo.append((e, passages(text, pos), d, len(pos), pos))
    for i in range(0, len(todo), PER_CALL):
        part = todo[i:i + PER_CALL]
        roles = ask_roles(title, year, [(e, ps, d, n) for e, ps, d, n, _ in part])
        for (e, _, _, n, pos), role in zip(part, roles):
            if role:
                p = [x for x in pos if junk(text[max(0, x - PASSAGE):x + PASSAGE]) < JUNK] or pos
                passage = text[max(0, p[0] - PASSAGE):p[0] + PASSAGE].replace("\n", " ").strip()
                keep[e["name"]] = {"role": role, "mentions": n, "passage": passage, "sig": entry_sig(e)}
    return {**record, "text": dict(sorted(keep.items())), "list": list_hash(methods)}


def run_search(ids: list[str], methods: list[dict], metadata: dict, limit: int | None, recheck: list[str] = ()) -> None:
    """Searches the papers not yet searched for the current list. With `recheck` (entry names), every paper, asking
    anew about those entries: after a change of how names are searched, which the list's hash does not see."""
    version = list_hash(methods)
    unknown = set(recheck) - {e["name"] for e in methods}
    if unknown:
        raise SystemExit(f"Not in {METHODS_PATH.name}: {', '.join(sorted(unknown))}")
    if recheck:
        for i in ids:
            if (r := read_record(i)) and "split" in r:
                write_record(i, {**r, "list": "", "text": {n: a for n, a in (r.get("text") or {}).items()
                                                           if n not in recheck}})
    todo = [i for i in ids if (r := read_record(i)) and "split" in r and r.get("list") != version][:limit]
    if not todo:
        print("Every paper's text is searched for the current method list.")
        return
    matchers = [Matcher(e) for e in methods if e["search"] and e["kind"] != NOT_A_METHOD]
    asked = Counter()
    with ThreadPoolExecutor(llm.workers(LLM_CONCURRENCY)) as pool:
        futures = {pool.submit(search_paper, i, read_record(i), methods, matchers, title_of(i, metadata),
                               metadata.get(i, {}).get("year")): i for i in todo}
        for fut in tqdm(as_completed(futures), total=len(futures), desc="Searching the texts", unit="paper"):
            i = futures[fut]
            try:
                record = fut.result()
            except Exception as exc:
                tqdm.write(f"FAILED {i}: {exc}")
                continue
            asked.update(a["role"] for a in record["text"].values())
            write_record(i, record)
    print("Methods found in the texts of these papers, by role:", dict(asked.most_common()))


# ---------- records ----------
def read_record(paper_id: str) -> dict:
    path = OUTPUT_DIR / f"{paper_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write_record(paper_id: str, record: dict) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / f"{paper_id}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")


def title_of(paper_id: str, metadata: dict) -> str:
    return metadata.get(paper_id, {}).get("title") or guess_title(TEXT_DIR / f"{paper_id}.json")


def main(limit: int | None = None, draft: bool = False, recheck: list[str] = ()) -> None:
    ids = [p.stem for p in papers_in(CONTRIBUTION_DIR)]
    metadata = load_metadata()
    t = time.time()
    run_split(ids, metadata, limit)
    if draft:
        if METHODS_PATH.exists():
            raise SystemExit(f"{METHODS_PATH} exists; edit it by hand, or move it away for a new draft.")
        records = {i: r for i in ids if (r := read_record(i))}
        bodies = {i: body(i) for i in tqdm(records, desc="Reading the texts", unit="paper")}
        entries = draft_list(records, bodies)
        METHODS_PATH.write_text(dump_list(entries, HEADER.rstrip()), encoding="utf-8")
        parse_methods(METHODS_PATH.read_text(encoding="utf-8"))
        print(f"Wrote {len(entries)} entries to {METHODS_PATH} in {time.time() - t:.0f} s; review it, then run "
              "lw step 3e.")
        return
    methods = load_methods()
    if methods is None:
        print(f"No {METHODS_PATH.name}: write a first one with lw step 3e --draft-list.")
        return
    run_search(ids, methods, metadata, limit, recheck)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, help="split and search at most this many pending papers")
    parser.add_argument("--draft-list", action="store_true", help=f"write a first {METHODS_PATH.name} from all papers")
    parser.add_argument("--recheck", nargs="+", default=[], metavar="NAME",
                        help="search every paper's text again for these entries and ask about them anew")
    args = parser.parse_args()
    main(args.limit, args.draft_list, args.recheck)
