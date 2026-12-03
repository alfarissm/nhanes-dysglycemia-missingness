#!/usr/bin/env python3
"""Perform the single authorised legal-retrieval round for delta candidates.

Only the 23 new `full_text_review` records from the locked bounded-delta ledger
are eligible. Permitted routes are OpenAlex OA locations/repository-declared PDFs
and the official PMC ESearch-to-Cloud-S3 Article Dataset route. No credentials,
paywall bypass, publisher scraping, new database search, or citation chaining is
performed. Failed legal routes remain unresolved access, never exclusions.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_cross_source_legal_full_text_retrieval as legal_routes
from run_cross_source_legal_full_text_retrieval import (
    ACCESS_LOG_FIELDS,
    deduplicate_candidates,
    download_candidate,
    lookup_openalex,
    openalex_candidates,
    pmc_dataset_candidates,
)


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


RUN_ID = "20261005_delta_legal_full_text_retrieval"
REVIEW_DATE = "2026-10-05"
REVIEWER = "GPT-5.6 Terra agent (not an independent second reviewer)"
REVIEW_STATUS = "agent_provisional_delta_legal_retrieval_pending_user_or_supervisor_audit"
METADATA_REQUEST_TIMEOUT_SECONDS = 12
FULL_TEXT_REQUEST_TIMEOUT_SECONDS = 30
MAX_DOWNLOAD_CANDIDATES_PER_RECORD = 1
LITERATURE = ROOT / "docs" / "literature_review"
DELTA_LEDGER = (
    LITERATURE
    / "citation_chaining"
    / "20261005_bounded_provisional_core_openalex_delta_check"
    / "delta_candidate_screening_ledger.csv"
)
DEFAULT_OUTPUT_DIR = LITERATURE / "full_text_retrieval" / RUN_ID
# This private staging directory was produced by two interrupted executions of
# this same authorised script before hard total-request limits were added. It is
# used only to retain successfully validated PDFs rather than re-download them;
# the final ledger explicitly marks every recovered file and re-resolves its
# OpenAlex provenance where possible.
INTERRUPTED_STAGE_CACHE = LITERATURE / "full_text_retrieval" / ".20261005_delta_legal_full_text_retrieval_85i51o9u"

QUEUE_FIELDS = [
    "retrieval_order", "priority_tier", "priority_label", "priority_rationale",
    "integrated_queue_id", "origin", "screening_record_id", "delta_candidate_id",
    "source_databases", "search_ids", "title", "authors", "year", "journal", "doi", "pmid",
    "title_abstract_decision", "title_abstract_audit_status", "openalex_work_id",
    "delta_candidate_openalex_url", "delta_open_access_url", "delta_source_seed_ids", "is_final_decision", "audit_required", "review_status",
]

RETRIEVAL_FIELDS = [
    "retrieval_order", "priority_tier", "priority_label", "integrated_queue_id", "origin",
    "screening_record_id", "delta_candidate_id", "source_databases", "search_ids", "title",
    "authors", "year", "journal", "doi", "pmid", "title_abstract_decision",
    "title_abstract_audit_status", "openalex_lookup_status", "openalex_work_id",
    "openalex_match_basis", "pmc_dataset_status", "legal_pdf_candidates_discovered",
    "legal_xml_candidates_discovered", "legal_download_attempts", "retrieval_status",
    "verified_full_text_type", "verified_full_text_file", "verified_full_text_bytes",
    "verified_full_text_sha256", "legal_basis", "license", "source_url",
    "recovery_cache_status",
    "retrieval_next_action", "notes", "is_final_decision", "audit_required", "review_status",
]


def bounded_get_bytes(url: str, *, max_bytes: int) -> tuple[bytes | None, dict[str, str]]:
    """Fetch a vetted legal route with a hard wall-clock and byte bound.

    ``urllib`` socket timeouts reset after each received block, so a slow stream
    could otherwise delay a bounded retrieval indefinitely. ``curl`` supplies a
    process-level ``--max-time`` that is enforced for metadata, landing pages,
    and files alike. It is used only for the URLs handed to the pre-existing
    legal-route functions.
    """
    event = {"http_status": "", "content_type": "", "final_url": "", "error": ""}
    timeout = FULL_TEXT_REQUEST_TIMEOUT_SECONDS if max_bytes > 5 * 1024 * 1024 else METADATA_REQUEST_TIMEOUT_SECONDS
    payload_path: Path | None = None
    try:
        handle = tempfile.NamedTemporaryFile(prefix="delta_legal_route_", suffix=".bin", delete=False)
        payload_path = Path(handle.name)
        handle.close()
        command = [
            "curl.exe",
            "--location",
            "--silent",
            "--show-error",
            "--connect-timeout", "6",
            "--max-time", str(timeout),
            "--max-filesize", str(max_bytes),
            "--proto", "=http,https",
            "--user-agent", legal_routes.USER_AGENT,
            "--output", str(payload_path),
            "--write-out", "%{http_code}\t%{content_type}\t%{url_effective}",
            url,
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 8,
            check=False,
        )
        parts = result.stdout.strip().rsplit("\t", maxsplit=2)
        if len(parts) == 3:
            event.update({"http_status": parts[0], "content_type": parts[1], "final_url": parts[2]})
        if result.returncode != 0:
            event["error"] = (result.stderr.strip() or f"curl exit status {result.returncode}")[:1000]
            return None, event
        try:
            status = int(event["http_status"])
        except ValueError:
            status = 0
        if status < 200 or status >= 300:
            event["error"] = f"HTTP status {event['http_status'] or 'unavailable'}"
            return None, event
        if payload_path.stat().st_size > max_bytes:
            event["error"] = f"Response exceeds {max_bytes} byte limit"
            return None, event
        return payload_path.read_bytes(), event
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        event["error"] = str(error)
        return None, event
    finally:
        if payload_path is not None:
            payload_path.unlink(missing_ok=True)


# Imported legal-route helpers resolve get_bytes from their defining module. Patch
# only this process so the authorised single round has a documented stop bound.
legal_routes.get_bytes = bounded_get_bytes


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def priority(row: dict[str, str]) -> tuple[str, str, str]:
    signals = set(row["preliminary_scope_signals"].split(";"))
    if "diabetes" in signals and "prediction" in signals:
        return (
            "P1",
            "direct_dysglycemia_prediction",
            "Delta title/abstract directly describes dysglycemia, diabetes, or prediabetes prediction/screening; full text is needed for eligibility verification.",
        )
    if "missingness" in signals and "prediction" in signals:
        return (
            "P1",
            "direct_missing_predictor_method",
            "Delta title/abstract directly describes missing-data handling in a prediction workflow; full text is needed for method-scope verification.",
        )
    return (
        "P2",
        "scope_confirmation_required",
        "Metadata routed to full-text review but scope signal is incomplete; full text is needed for confirmation.",
    )


def build_queue(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    eligible = [
        row for row in rows
        if row["prior_representation_status"] == "delta_unique_candidate"
        and row["title_abstract_screening_decision"] == "full_text_review"
    ]
    if len(eligible) != 23 or len({row["delta_candidate_id"] for row in eligible}) != 23:
        raise ValueError("Expected exactly 23 unique delta full_text_review candidates")
    queue: list[dict[str, str]] = []
    for row in eligible:
        tier, label, rationale = priority(row)
        queue.append(
            {
                "retrieval_order": "",
                "priority_tier": tier,
                "priority_label": label,
                "priority_rationale": rationale,
                "integrated_queue_id": f"DELTA-{row['delta_candidate_id']}",
                "origin": "bounded_provisional_core_delta",
                "screening_record_id": row["delta_candidate_id"],
                "delta_candidate_id": row["delta_candidate_id"],
                "source_databases": "OpenAlex bounded provisional-core delta",
                "search_ids": "CDELTA-20261005",
                "title": row["title"],
                "authors": row["authors"],
                "year": row["publication_year"],
                "journal": row["journal_or_source"],
                "doi": row["candidate_doi"],
                "pmid": "",
                "title_abstract_decision": "full_text_review",
                "title_abstract_audit_status": "agent_provisional_delta_screening_pending_user_or_supervisor_audit",
                "openalex_work_id": row["candidate_openalex_work_id"],
                "delta_candidate_openalex_url": row["candidate_openalex_work_url"],
                "delta_open_access_url": row["open_access_url"],
                "delta_source_seed_ids": row["discovered_from_seed_ids"],
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    rank = {"P1": 1, "P2": 2, "P3": 3}
    queue.sort(key=lambda row: (rank[row["priority_tier"]], row["screening_record_id"]))
    for number, row in enumerate(queue, start=1):
        row["retrieval_order"] = str(number)
    return queue


def write_manifest(output_dir: Path, summary: dict[str, Any]) -> None:
    files = [
        {"path": str(path.relative_to(output_dir)), "sha256": sha256(path), "bytes": path.stat().st_size}
        for path in sorted(output_dir.rglob("*"))
        if path.is_file() and path.name != "manifest.json"
    ]
    (output_dir / "manifest.json").write_text(
        json.dumps({**summary, "files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def recover_interrupted_pdf(
    source: dict[str, str],
    stage_dir: Path,
    legal_candidates: list[dict[str, str]],
) -> dict[str, str] | None:
    """Copy a valid PDF from the interrupted same-round staging directory.

    This intentionally does not infer eligibility from the file. The final
    ledger flags recovery separately so a supervisor can distinguish it from a
    file downloaded during the hard-bounded completion pass.
    """
    cached = INTERRUPTED_STAGE_CACHE / "pdfs" / f"{source['screening_record_id']}.pdf"
    if not cached.exists() or not cached.is_file():
        return None
    payload = cached.read_bytes()
    if not payload.startswith(b"%PDF-"):
        return None
    destination_dir = stage_dir / "pdfs"
    destination_dir.mkdir(exist_ok=True)
    destination = destination_dir / cached.name
    shutil.copy2(cached, destination)
    matched = next((candidate for candidate in legal_candidates if candidate["file_type"] == "pdf"), None)
    source_url = (matched or {}).get("url") or source.get("delta_open_access_url", "")
    legal_basis = (matched or {}).get("legal_basis") or "interrupted_same_authorised_legal_round_openalex_recorded_oa_url"
    license_name = (matched or {}).get("license", "")
    return {
        "file_type": "pdf",
        "file": str(destination.relative_to(stage_dir)),
        "bytes": str(destination.stat().st_size),
        "sha256": sha256(destination),
        "legal_basis": legal_basis,
        "license": license_name,
        "source_url": source_url,
        "recovery_cache_status": "recovered_valid_pdf_from_interrupted_same_authorised_legal_round",
    }


def run(output_dir: Path = DEFAULT_OUTPUT_DIR, overwrite: bool = False) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Output directory already exists: {output_dir}")
        shutil.rmtree(output_dir)
    source_rows = read_csv(DELTA_LEDGER)
    queue = build_queue(source_rows)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    access_logs: list[dict[str, str]] = []
    retrieval_rows: list[dict[str, str]] = []
    raw_openalex: list[dict[str, Any]] = []
    raw_pmc: list[dict[str, Any]] = []
    try:
        for source in queue:
            record = {**source, "assistant_decision": "full_text_review", "screening_batch": "bounded_delta"}
            openalex_payload, openalex_status, openalex_match_basis = lookup_openalex(record, access_logs)
            openalex_legal = deduplicate_candidates(openalex_candidates(record, openalex_payload, access_logs))
            raw_openalex.append(
                {
                    "delta_candidate_id": source["delta_candidate_id"],
                    "lookup_status": openalex_status,
                    "match_basis": openalex_match_basis,
                    "payload": openalex_payload,
                }
            )
            verified = recover_interrupted_pdf(source, stage_dir, openalex_legal)
            attempts = 0
            attempted_keys: set[tuple[str, str]] = set()
            pmc_candidates: list[dict[str, str]] = []
            pmc_raw: list[dict[str, Any]] = []
            if verified is not None:
                pmc_status = "not_attempted_recovered_interrupted_authorised_round"
            else:
                for candidate in openalex_legal[:MAX_DOWNLOAD_CANDIDATES_PER_RECORD]:
                    attempts += 1
                    attempted_keys.add((candidate["file_type"], candidate["url"]))
                    verified = download_candidate(record, candidate, stage_dir, access_logs)
                    if verified is not None:
                        break
                if verified is not None:
                    pmc_status = "not_attempted_openalex_verified"
                elif attempts >= MAX_DOWNLOAD_CANDIDATES_PER_RECORD:
                    pmc_status = "not_attempted_download_attempt_cap_reached"
                else:
                    pmc_candidates, pmc_status, pmc_raw = pmc_dataset_candidates(record, access_logs)
                    pmc_candidates = deduplicate_candidates(pmc_candidates)
                    for candidate in pmc_candidates:
                        key = (candidate["file_type"], candidate["url"])
                        if key in attempted_keys:
                            continue
                        if attempts >= MAX_DOWNLOAD_CANDIDATES_PER_RECORD:
                            break
                        attempts += 1
                        attempted_keys.add(key)
                        verified = download_candidate(record, candidate, stage_dir, access_logs)
                        if verified is not None:
                            break
            raw_pmc.append(
                {
                    "delta_candidate_id": source["delta_candidate_id"],
                    "status": pmc_status,
                    "metadata": pmc_raw,
                }
            )
            candidates = deduplicate_candidates(openalex_legal + pmc_candidates)
            pdf_count = sum(candidate["file_type"] == "pdf" for candidate in candidates)
            xml_count = sum(candidate["file_type"] == "xml" for candidate in candidates)
            if verified is not None:
                status = (
                    "legal_full_text_recovered_from_interrupted_authorised_round"
                    if verified.get("recovery_cache_status")
                    else "legal_full_text_downloaded"
                )
                next_action = "hash-verify and extract text; then make an agent draft-final full-text decision with supervisor audit required"
                notes = (
                    "A valid PDF recovered from an interrupted staging run of this same authorised legal-retrieval round; provenance was re-resolved via the bounded OpenAlex lookup where available. Access establishes neither eligibility nor inclusion."
                    if verified.get("recovery_cache_status")
                    else "Verified legal full text establishes access only, not eligibility or inclusion."
                )
            elif candidates:
                status = "legal_full_text_candidate_not_verified"
                next_action = "retain as unresolved_access under stopping rule; do not retry beyond this documented legal round"
                notes = "A provenance-vetted public candidate did not pass file validation; this is not an eligibility exclusion."
            else:
                status = "no_additional_legal_full_text_identified"
                next_action = "retain as unresolved_access under stopping rule; do not retry beyond this documented legal round"
                notes = "No permitted legal OpenAlex/repository/PMC route identified usable full text; this is not an eligibility exclusion."
            retrieval_rows.append(
                {
                    "retrieval_order": source["retrieval_order"],
                    "priority_tier": source["priority_tier"],
                    "priority_label": source["priority_label"],
                    "integrated_queue_id": source["integrated_queue_id"],
                    "origin": source["origin"],
                    "screening_record_id": source["screening_record_id"],
                    "delta_candidate_id": source["delta_candidate_id"],
                    "source_databases": source["source_databases"],
                    "search_ids": source["search_ids"],
                    "title": source["title"],
                    "authors": source["authors"],
                    "year": source["year"],
                    "journal": source["journal"],
                    "doi": source["doi"],
                    "pmid": source["pmid"],
                    "title_abstract_decision": source["title_abstract_decision"],
                    "title_abstract_audit_status": source["title_abstract_audit_status"],
                    "openalex_lookup_status": openalex_status,
                    "openalex_work_id": str((openalex_payload or {}).get("id") or source["openalex_work_id"]),
                    "openalex_match_basis": openalex_match_basis,
                    "pmc_dataset_status": pmc_status,
                    "legal_pdf_candidates_discovered": str(pdf_count),
                    "legal_xml_candidates_discovered": str(xml_count),
                    "legal_download_attempts": str(attempts),
                    "retrieval_status": status,
                    "verified_full_text_type": verified["file_type"] if verified else "",
                    "verified_full_text_file": verified["file"] if verified else "",
                    "verified_full_text_bytes": verified["bytes"] if verified else "",
                    "verified_full_text_sha256": verified["sha256"] if verified else "",
                    "legal_basis": verified["legal_basis"] if verified else "",
                    "license": verified["license"] if verified else "",
                    "source_url": verified["source_url"] if verified else "",
                    "recovery_cache_status": verified.get("recovery_cache_status", "") if verified else "",
                    "retrieval_next_action": next_action,
                    "notes": notes,
                    "is_final_decision": "no",
                    "audit_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )
        counts = Counter(row["retrieval_status"] for row in retrieval_rows)
        summary: dict[str, Any] = {
            "run_id": RUN_ID,
            "created_at_utc": utc_now(),
            "review_date": REVIEW_DATE,
            "status": "one_round_legal_retrieval_complete_stopping_rule_applied",
            "reviewer": REVIEWER,
            "independent_second_reviewer_claimed": False,
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "new_database_search_performed": False,
            "new_citation_chaining_performed": False,
            "source_delta_ledger": str(DELTA_LEDGER),
            "source_delta_ledger_sha256": sha256(DELTA_LEDGER),
            "full_text_review_candidates": len(queue),
            "retrieval_status_counts": dict(sorted(counts.items())),
            "stopping_rule": "Every candidate without verified legal PDF/XML after the documented OpenAlex OA/repository/PMC round remains unresolved_access; it is neither included nor excluded for lack of access.",
            "metadata_request_timeout_seconds": METADATA_REQUEST_TIMEOUT_SECONDS,
            "full_text_request_timeout_seconds": FULL_TEXT_REQUEST_TIMEOUT_SECONDS,
            "maximum_download_candidates_per_record": MAX_DOWNLOAD_CANDIDATES_PER_RECORD,
            "interrupted_staging_cache": str(INTERRUPTED_STAGE_CACHE),
            "interrupted_staging_cache_recovery_policy": "Only valid PDF files generated by this same authorised retrieval script before a process timeout were copied, rehashed, explicitly flagged, and never treated as an eligibility decision.",
            "permitted_routes": [
                "OpenAlex OA direct PDFs",
                "OpenAlex OA repository landing pages with declared PDFs",
                "PMC ESearch-to-Cloud-S3 Article Dataset",
            ],
        }
        write_csv(stage_dir / "delta_legal_retrieval_queue.csv", QUEUE_FIELDS, queue)
        write_csv(stage_dir / "legal_full_text_retrieval_ledger.csv", RETRIEVAL_FIELDS, retrieval_rows)
        write_csv(stage_dir / "legal_full_text_access_log.csv", ACCESS_LOG_FIELDS, access_logs)
        (stage_dir / "openalex_metadata_raw.json").write_text(json.dumps(raw_openalex, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "pmc_dataset_metadata_raw.json").write_text(json.dumps(raw_pmc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "retrieval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "README.md").write_text(
            "# One-round legal retrieval for bounded-delta candidates\n\n"
            "This derived run is limited to the 23 new delta candidates already marked `full_text_review`. "
            "It uses only permitted OpenAlex OA/repository and official PMC routes; it performs no database search or citation chaining. "
            f"Metadata/landing-page requests are bounded to {METADATA_REQUEST_TIMEOUT_SECONDS} seconds, full-text requests to {FULL_TEXT_REQUEST_TIMEOUT_SECONDS} seconds, and at most {MAX_DOWNLOAD_CANDIDATES_PER_RECORD} legal file candidate is downloaded per record. "
            "Valid PDFs retained in the interrupted staging directory from this same authorised round are rehashed, copied, and explicitly labelled as recovered rather than newly downloaded. "
            "Candidates without a verified legal PDF/XML after this documented round remain `unresolved_access`, not included or excluded. "
            "Retrieval status is not an eligibility decision and all later decisions require supervisor audit.\n",
            encoding="utf-8",
        )
        write_manifest(stage_dir, summary)
        stage_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--overwrite-derived", action="store_true")
    args = parser.parse_args()
    print(run(args.output_dir, args.overwrite_derived))


if __name__ == "__main__":
    main()
