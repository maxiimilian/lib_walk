"""Acronym expansions for search queries, mined from the summaries and the vocabulary.

bge-m3 scores a bare acronym such as 'LES' far from 'large-eddy simulation', and step 3 writes every
acronym out as 'large-eddy simulation (LES)'. Expanding a query to the same form lets it match.
"""

from collections import Counter, defaultdict
import re

# 'long form (SHORT)': the short form has 2-10 characters with an uppercase letter or a digit.
PAREN_RE = re.compile(r"\(([A-Za-z][A-Za-z0-9\-]{1,9})\)")
SHORT_OK_RE = re.compile(r"[A-Z0-9]")
# The long form is searched among the words just before the parenthesis, back to the last clause break.
CLAUSE_BREAK_RE = re.compile(r".*[.;:,()]\s")
MAX_PHRASE_WORDS = 6  # Fallback for short forms that are not initials, such as 'Cn2' or 'S2S'
PHRASE_STOPWORDS = {"a", "an", "the", "of", "and", "or", "in", "on", "for", "with", "to", "by", "from", "at"}


def clause_words(before: str) -> list[str]:
    return CLAUSE_BREAK_RE.sub("", before.rstrip()).split()


def long_form(words: list[str], short: str) -> str | None:
    """Schwartz and Hearst (2003): match the short form's characters right to left in the preceding
    words, the first one at the start of a word. Returns the shortest such long form."""
    cand = " ".join(words[-min(len(short) + 5, 2 * len(short)):])
    s, i = len(short) - 1, len(cand) - 1
    while s >= 0:
        c = short[s].lower()
        if not c.isalnum():
            s -= 1
            continue
        while i >= 0 and (cand[i].lower() != c or (s == 0 and i > 0 and cand[i - 1].isalnum())):
            i -= 1
        if i < 0:
            return None
        s -= 1
        i -= 1
    long = cand[i + 1:]
    # The long form must be longer than the short form and not just repeat it.
    return long if len(long) > len(short) + 1 and long.lower() != short.lower() else None


def common_phrase(contexts: list[list[str]]) -> str | None:
    """Longest ending phrase that precedes the short form in most of its occurrences (at least 2),
    not counting phrases that start with an article or preposition."""
    for n in range(MAX_PHRASE_WORDS, 0, -1):
        tails: dict[str, Counter] = defaultdict(Counter)  # lowercased phrase -> its spellings
        for ws in contexts:
            if len(ws) >= n and ws[-n].lower() not in PHRASE_STOPWORDS:
                phrase = " ".join(ws[-n:])
                tails[phrase.lower()][phrase] += 1
        top = max(tails.values(), key=lambda c: sum(c.values()), default=None)
        if top and sum(top.values()) >= max(2, len(contexts) / 2):
            return pick_casing(top)
    return None


def pick_casing(forms: Counter) -> str:
    """Most frequent long form, lowercase where it also appears that way (not just at sentence starts)."""
    best = forms.most_common(1)[0][0]
    lower = best[0].lower() + best[1:]
    return lower if lower in forms else best


def build_acronyms(texts: list[str], vocab_entries: list[dict]) -> dict[str, str]:
    """Short form -> its most frequent long form across the texts and vocabulary canonical names."""
    contexts: dict[str, list[list[str]]] = defaultdict(list)
    for text in [*texts, *(e["canonical"] for e in vocab_entries)]:
        for m in PAREN_RE.finditer(text):
            if SHORT_OK_RE.search(m.group(1)):
                contexts[m.group(1)].append(clause_words(text[: m.start()]))
    acronyms = {}
    for short, ctxs in contexts.items():
        forms: dict[str, Counter] = defaultdict(Counter)  # lowercased long form -> its spellings
        for ws in ctxs:
            if long := long_form(ws, short):
                forms[long.lower()][long] += 1
        if forms:
            acronyms[short] = pick_casing(max(forms.values(), key=lambda c: sum(c.values())))
        elif phrase := common_phrase(ctxs):
            acronyms[short] = phrase
    return acronyms


def expand(query: str, acronyms: dict[str, str]) -> str:
    """Write each known acronym in the query out as 'long form (SHORT)', unless it already is."""
    def sub(m: re.Match) -> str:
        short, long = m.group(0), acronyms[m.group(0)]
        already = long.lower() in query.lower() or query[m.end():m.end() + 1] == ")"
        return short if already else f"{long} ({short})"
    if not acronyms:
        return query
    keys = sorted(acronyms, key=len, reverse=True)
    pattern = r"(?<![\w-])(?:" + "|".join(map(re.escape, keys)) + r")(?![\w-])"
    return re.sub(pattern, sub, query)
