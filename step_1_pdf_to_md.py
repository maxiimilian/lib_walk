"""Batch-convert unprocessed PDFs to Markdown via remote docling-serve (VLM pipeline)."""

from io import BytesIO
from pathlib import Path
from tqdm import tqdm
import zipfile


from docling.datamodel.base_models import ConversionStatus, DocumentStream
from docling.datamodel.service.options import ConvertDocumentsOptions
from docling.service_client import DoclingServiceClient

DOCLING_URL = "http://localhost:5001"
INPUT_DIR = Path("data/1_lib")
OUTPUT_DIR = Path("data/2_lib_json")
# Keep in sync with DOCLING_SERVE_ENG_LOC_NUM_WORKERS in start_docling.sh.
NUM_WORKERS = 6
JOB_TIMEOUT = 3600  # seconds per document; VLM on long PDFs exceeds the 300s default

OPTIONS = ConvertDocumentsOptions(
    pipeline="vlm",
    # The server's default preset sends pages to vLLM (see start_docling.sh).
    vlm_pipeline_preset="default",
    to_formats=["json"],
)


def find_pdf_in_zip(zf: zipfile.ZipFile) -> str | None:
    """Return the first PDF member in a ZIP archive, ignoring macOS metadata."""
    for name in zf.namelist():
        if name.lower().endswith(".pdf") and not name.startswith("__MACOSX/"):
            return name
    return None


def process_batch() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    pending = sorted(
        z
        for z in INPUT_DIR.glob("*.zip")
        if not (OUTPUT_DIR / f"{z.stem}.json").exists()
    )

    if not pending:
        print("No new ZIP files to process.")
        return

    jobs: list[tuple[Path, str]] = []
    for zip_path in pending:
        with zipfile.ZipFile(zip_path) as zf:
            pdf_member = find_pdf_in_zip(zf)
        if pdf_member is None:
            tqdm.write(f"SKIPPED {zip_path.name}: no PDF in archive")
            continue
        jobs.append((zip_path, pdf_member))

    def sources():
        # Read lazily so only the PDFs currently in flight are held in memory.
        for zip_path, pdf_member in jobs:
            with zipfile.ZipFile(zip_path) as zf:
                data = zf.read(pdf_member)
            yield DocumentStream(name=f"{zip_path.stem}.pdf", stream=BytesIO(data))

    with DoclingServiceClient(
        url=DOCLING_URL, max_concurrency=NUM_WORKERS, job_timeout=JOB_TIMEOUT
    ) as client:
        # convert_all yields results in input order, so they line up with jobs.
        results = client.convert_all(sources(), options=OPTIONS)
        for (zip_path, _), result in tqdm(
            zip(jobs, results), total=len(jobs), desc="Converting ZIPs", unit="zip"
        ):
            if result.status not in (
                ConversionStatus.SUCCESS,
                ConversionStatus.PARTIAL_SUCCESS,
            ):
                errors = "; ".join(e.error_message for e in result.errors)
                tqdm.write(f"FAILED {zip_path.name}: {errors or result.status}")
                continue
            result.document.save_as_json(OUTPUT_DIR / f"{zip_path.stem}.json")


if __name__ == "__main__":
    process_batch()
