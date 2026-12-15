"""Step 1: Convert unprocessed PDFs from the Zotero storage to DoclingDocument JSON, and save each one's text.

paths.pdfs in the config is a glob for the files: zips of Zotero's WebDAV storage (<attachment key>.zip, the PDF
inside) or PDFs in the storage folder of a local Zotero (storage/<attachment key>/<file>.pdf). The key, the paper id
of every later step, is the zip's name or the PDF's folder.

Two ways, chosen by docling.mode in the config:
- "server": docling-serve (start_docling.sh). Its VLM pipeline (the default, granite-docling on start_vllm.sh)
  reads each page image on the GPUs; --pipeline standard uses the layout model and OCR instead, for the few PDFs
  the VLM fails on.
- "local": docling in this process, the standard pipeline (layout and table models, OCR only if docling.ocr).
  Needs no server and runs on a CPU: ~1.5 s per page on 2 cores (3 GB of memory), fine for a few new papers.
Both write the same JSON, so later steps do not care which made it. Later steps read only the text file saved next to it
(paper_text.save_text: the markdown and a title guess, config.TEXT_DIR), which lw pull and lw push carry with the rest
of the pipeline's work; the DoclingDocument stays on this machine, zstd-compressed (<key>.json.zst). Documents converted
before the text files existed get theirs on the next run.

  lw step 1 --dry-run   # list the PDFs that would be converted
"""

import argparse
from io import BytesIO
from pathlib import Path
import zipfile

from tqdm import tqdm

from libwalk_core.config import DOCLING_DIR as OUTPUT_DIR, TEXT_DIR, cfg, paper_key, pdf_files

from .ignored import ignored
from .paper_text import DOC_SUFFIX, doc_key, save_text, write_document
from .zotero_db import load_metadata


def find_pdf_in_zip(zf: zipfile.ZipFile) -> str | None:
    """Return the first PDF member in a ZIP archive, ignoring macOS metadata."""
    for name in zf.namelist():
        if name.lower().endswith(".pdf") and not name.startswith("__MACOSX/"):
            return name
    return None


Job = tuple[str, Path, str | None]  # (attachment key, file, PDF member of a zip or None)


def pending_jobs(limit: int | None) -> list[Job]:
    """Every file paths.pdfs matches whose key has neither a text file (converted here or elsewhere) nor a converted
    document; the first file of each key. Without the ignored ones (data/curated/ignore.txt)."""
    jobs, seen = [], ignored()
    for path in pdf_files():
        key = paper_key(path)
        if key in seen or (TEXT_DIR / f"{key}.json").exists() or (OUTPUT_DIR / f"{key}{DOC_SUFFIX}").exists():
            continue
        member = None
        if path.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(path) as zf:
                    member = find_pdf_in_zip(zf)
            except zipfile.BadZipFile:
                tqdm.write(f"SKIPPED {path.name}: not a zip file")
                continue
            if not member:  # web snapshots, EPUBs and the like have no PDF
                continue
        seen.add(key)
        jobs.append((key, path, member))
    return jobs[:limit]


def read_pdf(path: Path, member: str | None) -> bytes:
    if member is None:
        return path.read_bytes()
    with zipfile.ZipFile(path) as zf:
        return zf.read(member)


def convert_with_server(jobs: list[Job], pipeline: str) -> None:
    from docling.datamodel.base_models import ConversionStatus, DocumentStream
    from docling.datamodel.service.options import ConvertDocumentsOptions
    from docling.service_client import DoclingServiceClient

    options = {
        # The server's default preset sends pages to vLLM (see start_docling.sh).
        "vlm": ConvertDocumentsOptions(pipeline="vlm", vlm_pipeline_preset="default", to_formats=["json"]),
        "standard": ConvertDocumentsOptions(pipeline="standard", to_formats=["json"]),
    }[pipeline]

    def sources():
        # Read lazily so only the PDFs currently in flight are held in memory.
        for key, path, member in jobs:
            yield DocumentStream(name=f"{key}.pdf", stream=BytesIO(read_pdf(path, member)))

    with DoclingServiceClient(url=cfg.docling.url, max_concurrency=cfg.docling.workers,
                              job_timeout=cfg.docling.job_timeout) as client:
        # convert_all yields results in input order, so they line up with jobs.
        results = client.convert_all(sources(), options=options)
        for (key, path, _), result in tqdm(zip(jobs, results), total=len(jobs), desc="Converting PDFs", unit="pdf"):
            if result.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
                errors = "; ".join(e.error_message for e in result.errors)
                tqdm.write(f"FAILED {key} ({path.name}): {errors or result.status}")
                continue
            save(key, result.document)


def save(key: str, document) -> None:
    result_path = OUTPUT_DIR / f"{key}{DOC_SUFFIX}"
    write_document(document, result_path)
    save_text(result_path, TEXT_DIR / f"{key}.json")


def missing_texts() -> list[Path]:
    """Documents converted before the text files existed (or whose text file was lost)."""
    skip = ignored()
    return [p for p in sorted(OUTPUT_DIR.glob(f"*{DOC_SUFFIX}"))
            if doc_key(p) not in skip and not (TEXT_DIR / f"{doc_key(p)}.json").exists()]


def save_missing_texts() -> None:
    missing = missing_texts()
    for path in tqdm(missing, desc="Saving texts", unit="doc", disable=not missing):
        save_text(path, TEXT_DIR / f"{doc_key(path)}.json")


def convert_locally(jobs: list[Job]) -> None:
    from docling.datamodel.base_models import ConversionStatus, DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(do_ocr=cfg.docling.ocr, do_table_structure=True)
    opts.accelerator_options.num_threads = cfg.docling.threads
    opts.accelerator_options.device = cfg.docling.device
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    for key, path, member in tqdm(jobs, desc="Converting PDFs", unit="pdf"):
        try:
            result = converter.convert(DocumentStream(name=f"{key}.pdf", stream=BytesIO(read_pdf(path, member))))
        except Exception as exc:
            tqdm.write(f"FAILED {key} ({path.name}): {exc}")
            continue
        if result.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
            tqdm.write(f"FAILED {key} ({path.name}): {result.status}")
            continue
        save(key, result.document)


def describe(job: Job, meta: dict[str, dict]) -> str:
    """A pending PDF in one line: key, first author, year and title from Zotero, or else its file name."""
    key, path, member = job
    if not (m := meta.get(key)):
        return f"{key}  [no Zotero item] {member or path.name}"
    authors = m["authors"]
    byline = " ".join(str(x) for x in (authors[0] + (" et al." if len(authors) > 1 else "") if authors else "", m["year"])
                      if x)
    return f"{key}  {byline + ': ' if byline else ''}{m['title'] or member or path.name}"


def dry_run(limit: int | None) -> None:
    """Lists what a run would convert; writes nothing."""
    if texts := missing_texts():
        print(f"{len(texts)} converted documents would get their text file.")
    jobs = pending_jobs(limit)
    if not jobs:
        print("No new PDFs to convert.")
        return
    meta = load_metadata()
    print(f"{len(jobs)} PDFs would be converted:")
    for job in jobs:
        print("  " + describe(job, meta))
    if any(key not in meta for key, _, _ in jobs):
        print("[no Zotero item]: newer than the copy of the metadata (run step 0), in the trash, or without a parent item.")


def main(pipeline: str | None = None, limit: int | None = None) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    save_missing_texts()
    jobs = pending_jobs(limit)
    if not jobs:
        print("No new PDFs to convert.")
        return
    if cfg.docling.mode == "local":
        convert_locally(jobs)
    else:
        convert_with_server(jobs, pipeline or cfg.docling.pipeline)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pipeline", choices=("vlm", "standard"), help="server mode: overrides docling.pipeline")
    parser.add_argument("--limit", type=int, help="convert at most this many pending PDFs")
    parser.add_argument("--dry-run", action="store_true", help="list the PDFs that would be converted, write nothing")
    args = parser.parse_args()
    if args.dry_run:
        dry_run(args.limit)
    else:
        main(args.pipeline, args.limit)
