"""Looking up step 2's vocabulary: which entry names a paper's term (exactly, or as a spelling variant).

Shared by step 2 (building and checking the vocabulary) and step 3 (each paper's entries for its prompt).
"""

from collections import defaultdict
from collections.abc import Callable
import re


def norm(term: str) -> str:
    """Key for counting and matching terms: case and whitespace insensitive."""
    return " ".join(term.split()).casefold()


def spelling_key(term: str) -> str:
    """Key under which spelling variants coincide: no acronym in parentheses, hyphens, or plural s."""
    words = re.sub(r"\s*\([^)]*\)", "", term).replace("-", " ").casefold().split()
    return " ".join(w.removesuffix("s") for w in words)


def entry_lookup(entries: list[dict]) -> Callable[[str, str], dict | None]:
    """Find the vocabulary entry for a (facet, term): exact match, else a spelling variant.

    Spelling variants that would match more than one entry are left out.
    """
    exact = {(e["facet"], norm(t)): e for e in entries for t in (e["canonical"], *e["aliases"])}
    by_spelling: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in entries:
        for t in (e["canonical"], *e["aliases"]):
            if e not in by_spelling[(e["facet"], spelling_key(t))]:
                by_spelling[(e["facet"], spelling_key(t))].append(e)
    spelling = {k: es[0] for k, es in by_spelling.items() if len(es) == 1}
    return lambda facet, term: exact.get((facet, norm(term))) or spelling.get((facet, spelling_key(term)))
