"""A paper's text for the LLM steps: the DoclingDocument as markdown, without the reference list, cut to fit.

Shared by steps 2, 3, 3b and 3c (titles), so that every step reads a paper the same way.
"""

import functools
import json
from pathlib import Path
import re
import threading

from docling_core.types.doc import DoclingDocument

from config import cfg

MAX_PAPER_TOKENS = 24_000  # Must fit vllm.max_model_len together with a step's prompt and answer
HEAD_FRACTION = 0.75       # Of a truncated paper, keep this share from the start and the rest from the end
MIN_CHARS = 400            # Less text than this is not summarized: the LLM would invent a paper

REF_HEADING_RE = re.compile(
    r"(?im)^#{1,3}\s+(?:[\dA-Z]+(?:\.\d+)*\.?\s+)?"
    r"(references?(?: and notes)?|bibliography|works cited|literature cited)\s*:?\s*$"
)
# The reference list is cut off at its heading only if enough text comes before it. A heading near the start is a
# table of contents, a bibliography-first PDF or a misread page; cutting there left some papers with no text at
# all, and the LLM made up a summary of a different paper.
REF_CUT_MIN_SHARE = 0.15
REF_CUT_MIN_CHARS = 4000


# Some attachments are a book's reference list on its own (e.g. 'References_2019_Sub-Seasonal-to-Seasonal-
# Prediction.pdf', 'Literature_Mesoscale.pdf'). The LLM summarized them as papers about what they cite. They open
# with a reference heading and are mostly citations; real papers in the library reach at most ~20% citation-like
# paragraphs before their own reference list.
REF_LIST_MIN_SHARE = 0.3
YEAR_RE = re.compile(r"\b(1[89]\d\d|20[0-3]\d)[a-z]?\b")
CITATION_RE = re.compile(r"(et al\.|pp\.|vol\.|\bJ\.|Journal|Proc\.|doi|\d+\s*[-–]\s*\d+)", re.I)

_tokenizer_lock = threading.Lock()


@functools.cache
def _load_tokenizer():
    from transformers import AutoTokenizer  # only the LLM steps need it, and it is slow to import
    return AutoTokenizer.from_pretrained(cfg.llm.tokenizer)


def tokenizer():
    # transformers' lazy imports are not thread-safe: the steps' worker threads must not load it at the same time
    with _tokenizer_lock:
        return _load_tokenizer()


def without_references(md: str) -> str:
    """The text up to its last reference-list heading, if that leaves enough of it."""
    for m in reversed(list(REF_HEADING_RE.finditer(md))):
        if m.start() >= max(REF_CUT_MIN_CHARS, REF_CUT_MIN_SHARE * len(md)):
            return md[: m.start()].rstrip()
    return md


def markdown(doc_path: Path) -> str:
    # export_to_markdown() excludes page headers/footers (furniture layer) by default
    return DoclingDocument.load_from_json(doc_path).export_to_markdown()


def cut_tokens(text: str, max_tokens: int, head_fraction: float = HEAD_FRACTION) -> str:
    """Cut long texts (mostly books) to a token budget, keeping the start and the end (conclusions)."""
    ids = tokenizer().encode(text, add_special_tokens=False)
    if len(ids) <= max_tokens:
        return text
    head = int(max_tokens * head_fraction)
    return tokenizer().decode(ids[:head]) + "\n\n[...]\n\n" + tokenizer().decode(ids[-(max_tokens - head):])


def is_reference_list(md: str) -> bool:
    """A document that opens with a reference heading and consists mostly of citations."""
    first = REF_HEADING_RE.search(md)
    if not first or len(md[: first.start()].strip()) >= MIN_CHARS:
        return False
    paras = [x.strip() for x in md.splitlines() if len(x.strip()) > 40 and not x.startswith("#")]
    cites = [x for x in paras if len(x) < 600 and YEAR_RE.search(x) and CITATION_RE.search(x)]
    return len(cites) >= REF_LIST_MIN_SHARE * max(len(paras), 1)


class TooLittleText(ValueError):
    """Not worth summarizing: almost no text, or only a reference list."""


def paper_body(doc_path: Path) -> str:
    """The paper without its reference list, cut to MAX_PAPER_TOKENS; raises TooLittleText if there is no paper."""
    md = markdown(doc_path)
    if is_reference_list(md):
        raise TooLittleText("only a reference list")
    text = without_references(md)
    if len(text.strip()) < MIN_CHARS:
        raise TooLittleText(f"only {len(text.strip())} characters of text")
    return cut_tokens(text, MAX_PAPER_TOKENS)


def guess_title(doc_path: Path) -> str:
    """First section header on the opening pages that looks like a title (for papers missing from Zotero).

    Headers with fewer than 4 words are usually journal names or 'Abstract'.
    """
    texts = json.loads(doc_path.read_text(encoding="utf-8"))["texts"]
    headers = [t["text"] for t in texts if t["label"] in ("title", "section_header")][:3]
    return next((h for h in headers if len(h.split()) >= 4), headers[0] if headers else doc_path.stem)
