"""Step 1: Convert unprocessed PDFs from the Zotero storage to DoclingDocument JSON.

Two ways, chosen by docling.mode in the config:
- "server": docling-serve (start_docling.sh). Its VLM pipeline (the default, granite-docling on start_vllm.sh)
  reads each page image on the GPUs; --pipeline standard uses the layout model and OCR instead, for the few PDFs
  the VLM fails on.
- "local": docling in this process, the standard pipeline (layout and table models, OCR only if docling.ocr).
  Needs no server and runs on a CPU: ~1.5 s per page on 2 cores (3 GB of memory), fine for a few new papers.
Both write the same JSON, so later steps do not care which made it.
"""

import argparse
from io import BytesIO
from pathlib import Path
import zipfile

from tqdm import tqdm

from config import DOCLING_DIR as OUTPUT_DIR, LIB_DIR as INPUT_DIR, cfg


def find_pdf_in_zip(zf: zipfile.ZipFile) -> str | None:
    """Return the first PDF member in a ZIP archive, ignoring macOS metadata."""
    for name in zf.namelist():
        if name.lower().endswith(".pdf") and not name.startswith("__MACOSX/"):
            return name
    return None


def pending_jobs(limit: int | None) -> list[tuple[Path, str]]:
    """(zip, PDF member) for every storage zip without a converted document yet."""
    jobs = []
    for zip_path in sorted(INPUT_DIR.glob("*.zip")):
        if (OUTPUT_DIR / f"{zip_path.stem}.json").exists():
            continue
        try:
            with zipfile.ZipFile(zip_path) as zf:
                member = find_pdf_in_zip(zf)
        except zipfile.BadZipFile:
            tqdm.write(f"SKIPPED {zip_path.name}: not a zip file")
            continue
        if member:  # web snapshots, EPUBs and the like have no PDF
            jobs.append((zip_path, member))
    return jobs[:limit]


def read_pdf(zip_path: Path, member: str) -> bytes:
    with zipfile.ZipFile(zip_path) as zf:
        return zf.read(member)


def convert_with_server(jobs: list[tuple[Path, str]], pipeline: str) -> None:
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
        for zip_path, member in jobs:
            yield DocumentStream(name=f"{zip_path.stem}.pdf", stream=BytesIO(read_pdf(zip_path, member)))

    with DoclingServiceClient(url=cfg.docling.url, max_concurrency=cfg.docling.workers,
                              job_timeout=cfg.docling.job_timeout) as client:
        # convert_all yields results in input order, so they line up with jobs.
        results = client.convert_all(sources(), options=options)
        for (zip_path, _), result in tqdm(zip(jobs, results), total=len(jobs), desc="Converting PDFs", unit="pdf"):
            if result.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
                errors = "; ".join(e.error_message for e in result.errors)
                tqdm.write(f"FAILED {zip_path.name}: {errors or result.status}")
                continue
            result.document.save_as_json(OUTPUT_DIR / f"{zip_path.stem}.json")


def convert_locally(jobs: list[tuple[Path, str]]) -> None:
    from docling.datamodel.base_models import ConversionStatus, DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(do_ocr=cfg.docling.ocr, do_table_structure=True)
    opts.accelerator_options.num_threads = cfg.docling.threads
    opts.accelerator_options.device = cfg.docling.device
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    for zip_path, member in tqdm(jobs, desc="Converting PDFs", unit="pdf"):
        try:
            result = converter.convert(DocumentStream(name=f"{zip_path.stem}.pdf", stream=BytesIO(read_pdf(zip_path, member))))
        except Exception as exc:
            tqdm.write(f"FAILED {zip_path.name}: {exc}")
            continue
        if result.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
            tqdm.write(f"FAILED {zip_path.name}: {result.status}")
            continue
        result.document.save_as_json(OUTPUT_DIR / f"{zip_path.stem}.json")


def main(pipeline: str | None = None, limit: int | None = None) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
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
    args = parser.parse_args()
    main(args.pipeline, args.limit)
