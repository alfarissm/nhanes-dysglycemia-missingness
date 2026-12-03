"""Run a legal open-access metadata check for screened cross-source full-text candidates.

Only OpenAlex metadata is requested. The script does not download PDFs, bypass
access controls, alter source ledgers, or treat missing OA links as exclusions.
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
from urllib.parse import quote
from urllib.request import Request, urlopen


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]

LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_QUEUE = LITERATURE_REVIEW_DIR / "screening_progress" / "20261004_cross_source_manual_review_batch_01" / "cross_source_screening_queue.csv"
DEFAULT_BATCH_MANIFEST = LITERATURE_REVIEW_DIR / "screening_batches" / "20261003_cross_source_manual_review" / "batch_manifest.json"
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_batch_01_openalex_oa_check"

QUEUE_FIELDS = [
    "screening_record_id", "canonical_record_id", "screening_metadata_record_id", "source_databases", "search_ids",
    "title", "authors", "year", "journal", "doi", "pmid", "article_url", "screening_decision",
    "screening_review_status", "openalex_lookup_status", "openalex_work_id", "open_access_is_oa",
    "open_access_status", "legal_oa_pdf_url", "legal_oa_landing_url", "oa_license", "retrieval_status",
    "retrieval_next_action", "notes",
]
ACCESS_LOG_FIELDS = [
    "screening_record_id", "doi", "lookup_url", "checked_at_utc", "http_status", "lookup_status",
    "openalex_work_id", "open_access_is_oa", "open_access_status", "legal_oa_pdf_url", "legal_oa_landing_url",
    "oa_license", "error",
]


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames or [], list(reader)


def write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lookup_openalex(doi: str) -> tuple[dict[str, Any] | None, dict[str, str]]:
    select = "id,doi,display_name,open_access,best_oa_location,primary_location"
    lookup_url = f"https://api.openalex.org/works/{quote('https://doi.org/' + doi, safe='')}?select={select}"
    checked_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    log = {"lookup_url": lookup_url, "checked_at_utc": checked_at, "http_status": "", "lookup_status": "", "error": ""}
    try:
        request = Request(lookup_url, headers={"User-Agent": "OpenCode SLR legal-OA metadata check"})
        with urlopen(request, timeout=30) as response:  # nosec B310: HTTPS OpenAlex API only
            payload = json.loads(response.read().decode("utf-8"))
            log["http_status"] = str(response.status)
            log["lookup_status"] = "success"
            return payload, log
    except HTTPError as error:
        log.update({"http_status": str(error.code), "lookup_status": "http_error", "error": str(error)})
    except URLError as error:
        log.update({"lookup_status": "url_error", "error": str(error.reason)})
    except (TimeoutError, json.JSONDecodeError, OSError) as error:
        log.update({"lookup_status": "lookup_error", "error": str(error)})
    return None, log


def oa_fields(payload: dict[str, Any] | None) -> dict[str, str]:
    if payload is None:
        return {
            "openalex_work_id": "", "open_access_is_oa": "", "open_access_status": "",
            "legal_oa_pdf_url": "", "legal_oa_landing_url": "", "oa_license": "",
        }
    open_access = payload.get("open_access") or {}
    location = payload.get("best_oa_location") or {}
    return {
        "openalex_work_id": payload.get("id", ""),
        "open_access_is_oa": str(open_access.get("is_oa", "")).lower() if "is_oa" in open_access else "",
        "open_access_status": open_access.get("oa_status") or "",
        "legal_oa_pdf_url": location.get("pdf_url") or open_access.get("oa_url") or "",
        "legal_oa_landing_url": location.get("landing_page_url") or "",
        "oa_license": location.get("license") or "",
    }


def status_and_action(lookup_status: str, oa: dict[str, str]) -> tuple[str, str, str]:
    if lookup_status != "success":
        return "oa_metadata_lookup_unresolved", "check DOI landing page or library access", "OpenAlex lookup failed; absence of metadata is not an exclusion."
    if oa["open_access_is_oa"] == "true" and oa["legal_oa_pdf_url"]:
        return "legal_oa_pdf_candidate_identified", "open legal OA PDF and assess full text", "OA PDF candidate identified from OpenAlex metadata; no PDF downloaded by this run."
    if oa["open_access_is_oa"] == "true":
        return "legal_oa_landing_page_candidate_identified", "open OA landing page and locate permitted full text", "OpenAlex reports OA but no direct PDF URL in the selected metadata."
    return "no_legal_oa_link_identified_by_openalex", "seek library access or author/repository copy", "OpenAlex metadata does not identify a legal OA link; this is not an exclusion."


def prepare_queue(queue_path: Path = DEFAULT_QUEUE, batch_manifest_path: Path = DEFAULT_BATCH_MANIFEST, output_dir: Path = DEFAULT_OUTPUT_DIR) -> tuple[Path, dict[str, Any]]:
    queue_path, batch_manifest_path, output_dir = queue_path.resolve(), batch_manifest_path.resolve(), output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    if not queue_path.exists() or not batch_manifest_path.exists():
        raise FileNotFoundError("The screened queue and batch manifest must exist before retrieval metadata checks.")
    _fields, all_rows = read_csv(queue_path)
    candidates = [row for row in all_rows if row.get("screening_status") == "pending_full_text_review"]
    if not candidates:
        raise ValueError("No pending_full_text_review candidates found in the source queue.")
    if any(not row.get("doi", "").strip() for row in candidates):
        raise ValueError("This retrieval run requires DOI metadata for all candidates.")
    batch_manifest = json.loads(batch_manifest_path.read_text(encoding="utf-8"))
    retrieval_rows: list[dict[str, str]] = []
    access_logs: list[dict[str, str]] = []
    raw_lookup: list[dict[str, Any]] = []
    for candidate in candidates:
        payload, log = lookup_openalex(candidate["doi"])
        oa = oa_fields(payload)
        retrieval_status, next_action, notes = status_and_action(log["lookup_status"], oa)
        log.update({"screening_record_id": candidate["screening_record_id"], "doi": candidate["doi"], **oa})
        access_logs.append(log)
        raw_lookup.append({"screening_record_id": candidate["screening_record_id"], "doi": candidate["doi"], "lookup": payload, "access_log": log})
        retrieval_rows.append({
            "screening_record_id": candidate["screening_record_id"],
            "canonical_record_id": candidate["canonical_record_id"],
            "screening_metadata_record_id": candidate["screening_metadata_record_id"],
            "source_databases": candidate["source_databases"], "search_ids": candidate["search_ids"],
            "title": candidate["title"], "authors": candidate["authors"], "year": candidate["year"],
            "journal": candidate["journal"], "doi": candidate["doi"], "pmid": candidate["pmid"],
            "article_url": candidate["article_url"], "screening_decision": candidate["title_abstract_decision"],
            "screening_review_status": candidate["title_abstract_review_status"], **oa,
            "openalex_lookup_status": log["lookup_status"], "retrieval_status": retrieval_status,
            "retrieval_next_action": next_action, "notes": notes,
        })
    status_counts = Counter(row["retrieval_status"] for row in retrieval_rows)
    summary: dict[str, Any] = {
        "run_id": output_dir.name,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "legal_open_access_metadata_check_complete_full_text_review_pending",
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "pdfs_downloaded": False,
        "source_queue": str(queue_path),
        "source_queue_sha256": sha256(queue_path),
        "source_batch_manifest": str(batch_manifest_path),
        "source_batch_manifest_sha256": sha256(batch_manifest_path),
        "full_text_candidates": len(retrieval_rows),
        "retrieval_status_counts": dict(sorted(status_counts.items())),
        "openalex_o03_retrieval_boundary": batch_manifest["openalex_o03_retrieval_boundary"],
        "outputs": {
            "retrieval_queue": "full_text_retrieval_queue.csv",
            "access_log": "legal_open_access_metadata_access_log.csv",
            "raw_openalex_metadata": "openalex_oa_lookup_raw.json",
        },
    }
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(temporary_dir / "full_text_retrieval_queue.csv", QUEUE_FIELDS, retrieval_rows)
        write_csv(temporary_dir / "legal_open_access_metadata_access_log.csv", ACCESS_LOG_FIELDS, access_logs)
        (temporary_dir / "openalex_oa_lookup_raw.json").write_text(json.dumps(raw_lookup, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (temporary_dir / "retrieval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        readme = (
            "# Legal Open-Access Metadata Check — Cross-Source Batch 01\n\n"
            "This run queried OpenAlex metadata for the 22 provisional `full_text_review` candidates. "
            "It did not download PDFs or make final eligibility decisions. A missing legal OA link is not an exclusion; "
            "use library or author/repository access where needed. All title/abstract decisions remain provisional pending audit.\n\n"
            "OpenAlex O03 remains 200 archived records of 223 reported; its 23 unarchived results are not retrieval failures, exclusions, or screened records.\n"
        )
        (temporary_dir / "README.md").write_text(readme, encoding="utf-8")
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--batch-manifest", type=Path, default=DEFAULT_BATCH_MANIFEST)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        _fields, rows = read_csv(args.queue.resolve())
        candidates = [row for row in rows if row.get("screening_status") == "pending_full_text_review"]
        print(json.dumps({"full_text_candidates": len(candidates), "all_candidates_have_doi": all(row.get("doi", "").strip() for row in candidates), "target_output_directory": str(args.output_dir.resolve()), "target_output_directory_exists": args.output_dir.exists()}, ensure_ascii=False, indent=2))
        return
    output_dir, summary = prepare_queue(args.queue, args.batch_manifest, args.output_dir)
    print(output_dir)
    print(json.dumps({"full_text_candidates": summary["full_text_candidates"], "retrieval_status_counts": summary["retrieval_status_counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
