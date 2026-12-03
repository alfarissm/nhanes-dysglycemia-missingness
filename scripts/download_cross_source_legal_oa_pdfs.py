"""Attempt legal download of OpenAlex-identified OA PDFs for screened candidates.

Only records marked as legal OA PDF candidates are requested. The script verifies
PDF signatures, caps file size, logs every outcome, and never treats a failed or
unavailable download as an exclusion or final screening decision.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]

LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_RETRIEVAL_QUEUE = LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_batch_01_openalex_oa_check" / "full_text_retrieval_queue.csv"
DEFAULT_RETRIEVAL_SUMMARY = LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_batch_01_openalex_oa_check" / "retrieval_summary.json"
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_batch_01_legal_oa_pdf_attempt"
MAX_PDF_BYTES = 30 * 1024 * 1024

ACCESS_LOG_FIELDS = [
    "screening_record_id", "title", "doi", "legal_oa_pdf_url", "attempted_at_utc", "http_status",
    "content_type", "retrieval_status", "file_name", "bytes_downloaded", "sha256", "error",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def attempt_download(row: dict[str, str], pdf_dir: Path) -> dict[str, str]:
    timestamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    result = {
        "screening_record_id": row["screening_record_id"], "title": row["title"], "doi": row["doi"],
        "legal_oa_pdf_url": row["legal_oa_pdf_url"], "attempted_at_utc": timestamp, "http_status": "",
        "content_type": "", "retrieval_status": "", "file_name": "", "bytes_downloaded": "", "sha256": "", "error": "",
    }
    temporary_path = pdf_dir / f".{row['screening_record_id']}.partial"
    final_name = f"{row['screening_record_id']}.pdf"
    final_path = pdf_dir / final_name
    try:
        request = Request(row["legal_oa_pdf_url"], headers={"User-Agent": "OpenCode SLR legal-OA full-text retrieval"})
        with urlopen(request, timeout=45) as response:  # nosec B310: URL is from OpenAlex OA metadata
            result["http_status"] = str(response.status)
            result["content_type"] = response.headers.get_content_type()
            digest = hashlib.sha256()
            total = 0
            first_chunk = b""
            with temporary_path.open("wb") as handle:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    if not first_chunk:
                        first_chunk = chunk
                    total += len(chunk)
                    if total > MAX_PDF_BYTES:
                        raise ValueError(f"Response exceeds {MAX_PDF_BYTES} byte size limit")
                    digest.update(chunk)
                    handle.write(chunk)
        result["bytes_downloaded"] = str(total)
        if not first_chunk.startswith(b"%PDF-"):
            result["retrieval_status"] = "downloaded_response_not_pdf"
            result["error"] = "Response did not begin with a PDF signature."
            temporary_path.unlink(missing_ok=True)
            return result
        temporary_path.replace(final_path)
        result.update({"retrieval_status": "legal_oa_pdf_downloaded", "file_name": final_name, "sha256": digest.hexdigest()})
    except HTTPError as error:
        result.update({"http_status": str(error.code), "retrieval_status": "download_http_error", "error": str(error)})
    except URLError as error:
        result.update({"retrieval_status": "download_url_error", "error": str(error.reason)})
    except (TimeoutError, OSError, ValueError) as error:
        result.update({"retrieval_status": "download_error", "error": str(error)})
    finally:
        temporary_path.unlink(missing_ok=True)
    return result


def attempt_legal_oa_downloads(
    retrieval_queue_path: Path = DEFAULT_RETRIEVAL_QUEUE,
    retrieval_summary_path: Path = DEFAULT_RETRIEVAL_SUMMARY,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, dict[str, Any]]:
    retrieval_queue_path, retrieval_summary_path, output_dir = retrieval_queue_path.resolve(), retrieval_summary_path.resolve(), output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    if not retrieval_queue_path.exists() or not retrieval_summary_path.exists():
        raise FileNotFoundError("Legal-OA metadata queue and summary must exist before PDF retrieval.")
    rows = read_csv(retrieval_queue_path)
    source_summary = json.loads(retrieval_summary_path.read_text(encoding="utf-8"))
    oa_candidates = [row for row in rows if row["retrieval_status"] == "legal_oa_pdf_candidate_identified"]
    unavailable = [row for row in rows if row["retrieval_status"] != "legal_oa_pdf_candidate_identified"]
    if not oa_candidates:
        raise ValueError("No legal OA PDF candidates in retrieval queue.")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        pdf_dir = temporary_dir / "pdfs"
        pdf_dir.mkdir()
        log_rows = [attempt_download(row, pdf_dir) for row in oa_candidates]
        for row in unavailable:
            log_rows.append({
                "screening_record_id": row["screening_record_id"], "title": row["title"], "doi": row["doi"],
                "legal_oa_pdf_url": row["legal_oa_pdf_url"], "attempted_at_utc": "", "http_status": "", "content_type": "",
                "retrieval_status": "not_attempted_no_legal_oa_pdf_url", "file_name": "", "bytes_downloaded": "", "sha256": "",
                "error": "OpenAlex metadata did not identify a legal OA PDF URL; seek library or author/repository access.",
            })
        counts = Counter(row["retrieval_status"] for row in log_rows)
        downloaded = [row for row in log_rows if row["retrieval_status"] == "legal_oa_pdf_downloaded"]
        summary: dict[str, Any] = {
            "run_id": output_dir.name,
            "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "status": "legal_oa_pdf_retrieval_attempt_complete_full_text_screening_pending",
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "source_retrieval_queue": str(retrieval_queue_path),
            "source_retrieval_queue_sha256": sha256(retrieval_queue_path),
            "source_retrieval_summary": str(retrieval_summary_path),
            "source_retrieval_summary_sha256": sha256(retrieval_summary_path),
            "full_text_candidates": len(rows),
            "legal_oa_pdf_candidates": len(oa_candidates),
            "pdfs_downloaded": len(downloaded),
            "pdf_download_status_counts": dict(sorted(counts.items())),
            "max_pdf_bytes": MAX_PDF_BYTES,
            "openalex_o03_retrieval_boundary": source_summary["openalex_o03_retrieval_boundary"],
            "outputs": {"access_log": "legal_oa_pdf_access_log.csv", "pdf_directory": "pdfs"},
        }
        write_csv(temporary_dir / "legal_oa_pdf_access_log.csv", ACCESS_LOG_FIELDS, log_rows)
        (temporary_dir / "pdf_retrieval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        readme = (
            "# Legal OA PDF Retrieval Attempt — Cross-Source Batch 01\n\n"
            "Only URLs marked as legal OA PDF candidates by the prior OpenAlex metadata check were requested. "
            "Responses were stored only when they passed a PDF signature check and a 30 MiB limit. Failed, unavailable, "
            "or non-PDF responses are not exclusions and require library or author/repository follow-up. PDFs do not imply final inclusion; "
            "all title/abstract decisions remain provisional pending audit and full-text eligibility assessment.\n"
        )
        (temporary_dir / "README.md").write_text(readme, encoding="utf-8")
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-queue", type=Path, default=DEFAULT_RETRIEVAL_QUEUE)
    parser.add_argument("--retrieval-summary", type=Path, default=DEFAULT_RETRIEVAL_SUMMARY)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        rows = read_csv(args.retrieval_queue.resolve())
        candidates = sum(row["retrieval_status"] == "legal_oa_pdf_candidate_identified" for row in rows)
        print(json.dumps({"full_text_candidates": len(rows), "legal_oa_pdf_candidates": candidates, "target_output_directory": str(args.output_dir.resolve()), "target_output_directory_exists": args.output_dir.exists()}, ensure_ascii=False, indent=2))
        return
    output_dir, summary = attempt_legal_oa_downloads(args.retrieval_queue, args.retrieval_summary, args.output_dir)
    print(output_dir)
    print(json.dumps({"pdfs_downloaded": summary["pdfs_downloaded"], "status_counts": summary["pdf_download_status_counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
