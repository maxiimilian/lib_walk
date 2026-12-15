"""A paper's text for the LLM steps: the DoclingDocument as markdown, without the reference list, cut to fit.

Step 1 saves each converted document's markdown and a title guess to a text file (config.TEXT_DIR/<key>.json), a
twentieth of the DoclingDocument's size; steps 2, 3, 3b, 3c and 3d (titles) read only that, so the documents need not
leave the machine that converted them and every step reads a paper the same way.

The DoclingDocuments themselves are stored zstd-compressed (<key>.json.zst, write_document and read_document): about
2.3 times smaller; more than half their bytes are embedded page images, already compressed.
"""

from compression import zstd
import json
from pathlib import Path
import re

from docling_core.types.doc import DoclingDocument

from libwalk_core.tokens import tokenizer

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

def without_references(md: str) -> str:
    """The text up to its last reference-list heading, if that leaves enough of it."""
    for m in reversed(list(REF_HEADING_RE.finditer(md))):
        if m.start() >= max(REF_CUT_MIN_CHARS, REF_CUT_MIN_SHARE * len(md)):
            return md[: m.start()].rstrip()
    return md


DOC_SUFFIX = ".json.zst"  # a converted document's file: <key>.json.zst
ZSTD_LEVEL = 3            # higher levels gain nothing on these files and are slower


def doc_key(doc_path: Path) -> str:
    return doc_path.name.removesuffix(DOC_SUFFIX)


def write_document(document: DoclingDocument, doc_path: Path) -> None:
    """The document as compressed JSON (what save_as_json writes, embedded images included), written atomically."""
    data = zstd.compress(json.dumps(document.export_to_dict(), ensure_ascii=False).encode("utf-8"), level=ZSTD_LEVEL)
    tmp = doc_path.with_name(doc_path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(doc_path)


def read_document(doc_path: Path) -> DoclingDocument:
    return DoclingDocument.model_validate_json(zstd.decompress(doc_path.read_bytes()))


def save_text(doc_path: Path, text_path: Path) -> None:
    """A converted document's text file: its markdown and a guess at its title."""
    doc = read_document(doc_path)
    texts = doc.export_to_dict()["texts"]
    # export_to_markdown() excludes page headers/footers (furniture layer) by default
    record = {"title": _title(texts, doc_key(doc_path)), "markdown": doc.export_to_markdown()}
    tmp = text_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    tmp.replace(text_path)


def markdown(text_path: Path) -> str:
    return json.loads(text_path.read_text(encoding="utf-8"))["markdown"]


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


def paper_body(text_path: Path) -> str:
    """The paper without its reference list, cut to MAX_PAPER_TOKENS; raises TooLittleText if there is no paper."""
    md = markdown(text_path)
    if is_reference_list(md):
        raise TooLittleText("only a reference list")
    text = without_references(md)
    if len(text.strip()) < MIN_CHARS:
        raise TooLittleText(f"only {len(text.strip())} characters of text")
    return cut_tokens(text, MAX_PAPER_TOKENS)


def guess_title(text_path: Path) -> str:
    """The title step 1 guessed, for papers missing from Zotero."""
    return json.loads(text_path.read_text(encoding="utf-8"))["title"]


def _title(texts: list[dict], key: str) -> str:
    """First section header on the opening pages that looks like a title. Headers with fewer than 4 words are usually
    journal names or 'Abstract'."""
    headers = [t["text"] for t in texts if t["label"] in ("title", "section_header")][:3]
    return next((h for h in headers if len(h.split()) >= 4), headers[0] if headers else key)
