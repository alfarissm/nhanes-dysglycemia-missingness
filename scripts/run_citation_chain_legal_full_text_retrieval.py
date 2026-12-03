#!/usr/bin/env python3
"""Lawfully retrieve agent-audited citation-chain full-text candidates.

This is a generic, derived follow-on to the bounded OpenAlex citation-chain
package. It reads only the 40 candidates in the reconciled priority queue and
uses the same permitted routes as the earlier external retrieval:

* OpenAlex locations marked open access;
* OpenAlex-identified repository landing pages with a declared PDF; and
* the official PMC ESearch-to-Cloud-S3 Article Dataset route.

It does not use credentials, paywall bypasses, publisher-page scraping, or
unvetted PDF links. A failed or unavailable route is recorded as unresolved
access, never as an eligibility exclusion. The queue remains agent-provisional
and this retrieval is not an independent audit.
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

from run_cross_source_legal_full_text_retrieval import (  # Reuse the reviewed legal-route implementation.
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


RUN_ID = "20261004_citation_chain_agent_audited_legal_retrieval"
LITERATURE = ROOT / "docs" / "literature_review"
DEFAULT_QUEUE = (
    LITERATURE
    / "audit_packages"
    / "20261004_agent_audit_identity_reconciliation_revision_02"
    / "citation_chain_legal_retrieval_queue.csv"
)
DEFAULT_OUTPUT_DIR = LITERATURE / "full_text_retrieval" / RUN_ID

RETRIEVAL_FIELDS = [
    "retrieval_order",
    "priority_tier",
    "priority_label",
    "integrated_queue_id",
    "origin",
    "screening_record_id",
    "citation_candidate_id",
    "identity_group_id",
    "source_databases",
    "search_ids",
    "title",
    "authors",
    "year",
    "journal",
    "doi",
    "pmid",
    "title_abstract_decision",
    "title_abstract_audit_status",
    "openalex_lookup_status",
    "openalex_work_id",
    "openalex_match_basis",
    "pmc_dataset_status",
    "legal_pdf_candidates_discovered",
    "legal_xml_candidates_discovered",
    "legal_download_attempts",
    "retrieval_status",
    "verified_full_text_type",
    "verified_full_text_file",
    "verified_full_text_bytes",
    "verified_full_text_sha256",
    "legal_basis",
    "license",
    "source_url",
    "retrieval_next_action",
    "notes",
    "is_final_decision",
    "audit_required",
    "review_status",
]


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
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_manifest(output_dir: Path, summary: dict[str, Any]) -> None:
    files = []
    for path in sorted(output_dir.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            files.append({"path": str(path.relative_to(output_dir)), "sha256": sha256(path), "bytes": path.stat().st_size})
    (output_dir / "manifest.json").write_text(json.dumps({**summary, "files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(queue_path: Path = DEFAULT_QUEUE, output_dir: Path = DEFAULT_OUTPUT_DIR) -> Path:
    queue_path = queue_path.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    records = read_csv(queue_path)
    if len(records) != 40 or len({row["screening_record_id"] for row in records}) != 40:
        raise ValueError("Expected exactly 40 unique reconciled citation-chain retrieval candidates.")
    if any(row["title_abstract_decision"] != "full_text_review" for row in records):
        raise ValueError("Citation retrieval queue must consist only of full_text_review candidates.")
    if any(row["retrieval_required_in_current_run"] != "yes" for row in records):
        raise ValueError("Each citation queue candidate must be marked for current legal retrieval.")
    tier_rank = {"P1": 1, "P2": 2, "P3": 3}
    records.sort(key=lambda row: (tier_rank.get(row["priority_tier"], 99), row["screening_record_id"]))

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    access_logs: list[dict[str, str]] = []
    retrieval_rows: list[dict[str, str]] = []
    raw_openalex: list[dict[str, Any]] = []
    raw_pmc: list[dict[str, Any]] = []
    try:
        for order, source in enumerate(records, start=1):
            # The imported legal-route functions require these conventional keys.
            record = {
                **source,
                "assistant_decision": "full_text_review",
                "screening_batch": "citation_chain_reconciled",
            }
            openalex_payload, openalex_status, openalex_match_basis = lookup_openalex(record, access_logs)
            candidates = openalex_candidates(record, openalex_payload, access_logs)
            pmc_candidates, pmc_status, pmc_raw = pmc_dataset_candidates(record, access_logs)
            candidates.extend(pmc_candidates)
            raw_openalex.append(
                {
                    "screening_record_id": source["screening_record_id"],
                    "citation_candidate_id": source["citation_candidate_id"],
                    "lookup_status": openalex_status,
                    "match_basis": openalex_match_basis,
                    "payload": openalex_payload,
                }
            )
            raw_pmc.append(
                {
                    "screening_record_id": source["screening_record_id"],
                    "citation_candidate_id": source["citation_candidate_id"],
                    "status": pmc_status,
                    "metadata": pmc_raw,
                }
            )
            candidates = deduplicate_candidates(candidates)
            verified: dict[str, str] | None = None
            attempts = 0
            for candidate in candidates:
                attempts += 1
                verified = download_candidate(record, candidate, stage_dir, access_logs)
                if verified is not None:
                    break
            pdf_candidates = sum(candidate["file_type"] == "pdf" for candidate in candidates)
            xml_candidates = sum(candidate["file_type"] == "xml" for candidate in candidates)
            if verified is not None:
                status = "legal_full_text_downloaded"
                next_action = "extract text and perform agent-provisional full-text eligibility assessment; supervisor audit remains required"
                notes = "Verified legal full text is an access artifact and does not establish inclusion."
            elif candidates:
                status = "legal_full_text_candidate_not_verified"
                next_action = "retain unresolved access; provenance-vetted public candidate did not yield a validated PDF/XML"
                notes = "No candidate response passed the expected file validation; this is not an eligibility exclusion."
            else:
                status = "no_additional_legal_full_text_identified"
                next_action = "retain unresolved access; permitted OpenAlex/repository/PMC routes did not identify usable full text"
                notes = "No permitted legal full text was identified; this is not an eligibility exclusion."
            retrieval_rows.append(
                {
                    "retrieval_order": str(order),
                    "priority_tier": source["priority_tier"],
                    "priority_label": source["priority_label"],
                    "integrated_queue_id": source["integrated_queue_id"],
                    "origin": source["origin"],
                    "screening_record_id": source["screening_record_id"],
                    "citation_candidate_id": source["citation_candidate_id"],
                    "identity_group_id": source["identity_group_id"],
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
                    "openalex_work_id": str((openalex_payload or {}).get("id") or ""),
                    "openalex_match_basis": openalex_match_basis,
                    "pmc_dataset_status": pmc_status,
                    "legal_pdf_candidates_discovered": str(pdf_candidates),
                    "legal_xml_candidates_discovered": str(xml_candidates),
                    "legal_download_attempts": str(attempts),
                    "retrieval_status": status,
                    "verified_full_text_type": verified["file_type"] if verified else "",
                    "verified_full_text_file": verified["file"] if verified else "",
                    "verified_full_text_bytes": verified["bytes"] if verified else "",
                    "verified_full_text_sha256": verified["sha256"] if verified else "",
                    "legal_basis": verified["legal_basis"] if verified else "",
                    "license": verified["license"] if verified else "",
                    "source_url": verified["source_url"] if verified else "",
                    "retrieval_next_action": next_action,
                    "notes": notes,
                    "is_final_decision": "no",
                    "audit_required": "yes",
                    "review_status": source["review_status"],
                }
            )
        status_counts = Counter(row["retrieval_status"] for row in retrieval_rows)
        priority_counts = {
            priority: dict(sorted(Counter(row["retrieval_status"] for row in retrieval_rows if row["priority_tier"] == priority).items()))
            for priority in ("P1", "P2", "P3")
        }
        summary: dict[str, Any] = {
            "run_id": RUN_ID,
            "created_at_utc": utc_now(),
            "status": "legal_retrieval_complete_agent_provisional_full_text_assessment_pending",
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "independent_second_reviewer_claimed": False,
            "source_queue": str(queue_path),
            "source_queue_sha256": sha256(queue_path),
            "full_text_candidates": len(records),
            "retrieval_order": ["P1", "P2", "P3"],
            "retrieval_status_counts": dict(sorted(status_counts.items())),
            "retrieval_status_counts_by_priority": priority_counts,
            "permitted_routes": [
                "OpenAlex locations marked open access",
                "OpenAlex-identified repository pages with explicitly declared PDF links",
                "official PMC ESearch-to-Cloud-S3 Article Dataset pipeline",
            ],
            "disallowed_routes_not_used": ["credentials", "paywall bypass", "publisher-page scraping", "unvetted web PDF links"],
            "limitations": [
                "The underlying screening and identity decisions remain agent-provisional and pending supervisor audit.",
                "No lawful full text found through these routes is an unresolved-access status, not an eligibility exclusion.",
                "This retrieval does not update protected source ledgers or make full-text eligibility decisions.",
            ],
        }
        write_csv(stage_dir / "legal_full_text_retrieval_ledger.csv", RETRIEVAL_FIELDS, retrieval_rows)
        write_csv(stage_dir / "legal_full_text_access_log.csv", ACCESS_LOG_FIELDS, access_logs)
        (stage_dir / "openalex_metadata_raw.json").write_text(json.dumps(raw_openalex, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "pmc_dataset_metadata_raw.json").write_text(json.dumps(raw_pmc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "retrieval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "README.md").write_text(
            "# Legal full-text retrieval — reconciled citation-chain candidates\n\n"
            "The 40 candidates were processed in P1 → P2 → P3 order. Only OpenAlex OA locations, OpenAlex-listed repository pages declaring a PDF, and the official PMC ESearch-to-Cloud-S3 Article Dataset path were used. Credentials, paywall bypasses, publisher-page full-text scraping, and unvetted links were not used.\n\n"
            "An unavailable or failed legal route remains `unresolved_access`, never an exclusion. Retrieval does not establish final eligibility, and all prior screening/identity decisions remain agent-provisional pending supervisor audit.\n",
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
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"target_output_directory": str(args.output_dir.resolve()), "target_exists": args.output_dir.exists(), "source_queue": str(args.queue.resolve()), "expected_candidates": 40}, ensure_ascii=False, indent=2))
        return
    print(run(args.queue, args.output_dir))


if __name__ == "__main__":
    main()
