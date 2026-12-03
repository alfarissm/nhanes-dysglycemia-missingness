"""Create a documented agent consistency audit for cross-source screening.

This is a reproducibility and internal-consistency audit, not an independent
second-reviewer assessment. It leaves all existing auditor worksheets untouched,
makes no eligibility override, and does not claim that any decision is final.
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


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]


LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_SCREENING_LEDGER = (
    LITERATURE_REVIEW_DIR
    / "screening_reports"
    / "20261004_cross_source_manual_screening_complete"
    / "external_batches_01_to_20_provisional_screening_ledger.csv"
)
DEFAULT_FINAL_QUEUE = (
    LITERATURE_REVIEW_DIR
    / "screening_progress"
    / "20261004_cross_source_manual_review_revision_01_batch_20"
    / "cross_source_screening_queue.csv"
)
DEFAULT_DUPLICATE_AUDIT_SHEET = (
    LITERATURE_REVIEW_DIR
    / "audit_packages"
    / "20261004_manual_deduplication_and_batch_01_screening"
    / "manual_duplicate_decisions_audit_sheet.csv"
)
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "audit_packages" / "20261004_agent_consistency_audit_all_external"

VALID_DECISIONS = {"full_text_review", "background_only", "exclude"}
EXPECTED_ACTIONS = {
    "full_text_review": "retrieve_full_text",
    "background_only": "citation_chain_only",
    "exclude": "none",
}
EXPECTED_QUEUE_STATUS = {
    "full_text_review": "pending_full_text_review",
    "background_only": "background_only",
    "exclude": "exclude",
}

SCREENING_FIELDS = [
    "screening_batch",
    "screening_record_id",
    "source_databases",
    "search_ids",
    "title",
    "year",
    "document_type",
    "assistant_decision",
    "assistant_reason",
    "assistant_next_action",
    "assistant_review_status",
    "final_derived_screening_status",
    "agent_consistency_result",
    "agent_consistency_checks",
    "agent_audit_recommendation",
    "agent_audit_scope",
    "supervisor_audit_still_required",
]
DUPLICATE_FIELDS = [
    "candidate_id",
    "candidate_types",
    "record_id_a",
    "source_a",
    "title_a",
    "doi_a",
    "record_id_b",
    "source_b",
    "title_b",
    "doi_b",
    "assistant_decision",
    "decision_basis",
    "assistant_rationale",
    "assistant_review_status",
    "agent_consistency_result",
    "agent_audit_recommendation",
    "agent_audit_rationale",
    "agent_audit_scope",
    "supervisor_audit_still_required",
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


def check_screening_row(row: dict[str, str], final_by_id: dict[str, dict[str, str]]) -> tuple[str, str, str]:
    """Check documented fields and queue mapping without re-screening eligibility."""
    checks: list[str] = []
    decision = row.get("assistant_decision", "")
    record_id = row.get("screening_record_id", "")
    if decision not in VALID_DECISIONS:
        checks.append("invalid_decision")
    if not row.get("assistant_reason", "").strip():
        checks.append("missing_reason")
    if row.get("assistant_next_action", "") != EXPECTED_ACTIONS.get(decision, ""):
        checks.append("unexpected_next_action")
    if not row.get("screening_batch", "").strip() or not row.get("source_databases", "").strip():
        checks.append("missing_batch_or_source")
    final_row = final_by_id.get(record_id)
    if final_row is None:
        checks.append("missing_from_final_queue")
    else:
        if final_row.get("screening_status") != EXPECTED_QUEUE_STATUS.get(decision, ""):
            checks.append("queue_status_mismatch")
        if final_row.get("title_abstract_decision") != decision:
            checks.append("queue_decision_mismatch")
    if checks:
        return "needs_supervisor_review", ";".join(checks), "needs_discussion"
    return (
        "confirmed_documentation_and_queue_consistency",
        "valid_decision;reason_present;expected_next_action;source_and_batch_present;final_queue_mapping_matches",
        "confirm",
    )


def check_duplicate_row(row: dict[str, str]) -> tuple[str, str, str]:
    """Review documented duplicate rationale at metadata level only."""
    decision = row.get("assistant_decision", "")
    basis = row.get("decision_basis", "")
    rationale = row.get("assistant_rationale", "")
    fields_present = all(
        row.get(field, "").strip()
        for field in ("record_id_a", "record_id_b", "title_a", "title_b", "doi_a", "doi_b", "assistant_rationale")
    )
    if decision not in {"merge", "retain_distinct"} or not basis or not fields_present:
        return "needs_supervisor_review", "missing_duplicate_metadata_or_invalid_decision", "needs_discussion"
    if decision == "merge" and not any(token in rationale.lower() for token in ("preprint", "repository", "same", "identical")):
        return "needs_supervisor_review", "merge_rationale_not_explicitly_version_or_same_work", "needs_discussion"
    if decision == "retain_distinct" and not any(token in rationale.lower() for token in ("distinct", "separate", "part", "retraction", "letter")):
        return "needs_supervisor_review", "retain_distinct_rationale_not_explicit", "needs_discussion"
    return "confirmed_metadata_consistency", "identifiers_and_documented_basis_support_recorded_action", "confirm"


def run_audit(
    screening_ledger_path: Path = DEFAULT_SCREENING_LEDGER,
    final_queue_path: Path = DEFAULT_FINAL_QUEUE,
    duplicate_audit_sheet_path: Path = DEFAULT_DUPLICATE_AUDIT_SHEET,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, dict[str, Any]]:
    screening_ledger_path = screening_ledger_path.resolve()
    final_queue_path = final_queue_path.resolve()
    duplicate_audit_sheet_path = duplicate_audit_sheet_path.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    for path in (screening_ledger_path, final_queue_path, duplicate_audit_sheet_path):
        if not path.exists():
            raise FileNotFoundError(f"Missing audit input: {path}")

    screening_rows = read_csv(screening_ledger_path)
    final_queue_rows = read_csv(final_queue_path)
    duplicate_rows = read_csv(duplicate_audit_sheet_path)
    if len(screening_rows) != 959 or len({row["screening_record_id"] for row in screening_rows}) != 959:
        raise ValueError("Expected 959 unique external-screening rows.")
    if len(final_queue_rows) != 1611 or len({row["screening_record_id"] for row in final_queue_rows}) != 1611:
        raise ValueError("Expected 1,611 unique final-queue rows.")
    if len(duplicate_rows) != 14 or len({row["candidate_id"] for row in duplicate_rows}) != 14:
        raise ValueError("Expected 14 unique manual duplicate-review rows.")

    final_by_id = {row["screening_record_id"]: row for row in final_queue_rows}
    audited_screening: list[dict[str, str]] = []
    for row in screening_rows:
        result, checks, recommendation = check_screening_row(row, final_by_id)
        audited_screening.append(
            {
                **row,
                "agent_consistency_result": result,
                "agent_consistency_checks": checks,
                "agent_audit_recommendation": recommendation,
                "agent_audit_scope": "documentation_and_derived_queue_consistency_only_not_independent_rescreening",
                "supervisor_audit_still_required": "yes",
            }
        )
    audited_duplicates: list[dict[str, str]] = []
    for row in duplicate_rows:
        result, rationale, recommendation = check_duplicate_row(row)
        audited_duplicates.append(
            {
                **row,
                "agent_consistency_result": result,
                "agent_audit_recommendation": recommendation,
                "agent_audit_rationale": rationale,
                "agent_audit_scope": "metadata_and_documented_rationale_consistency_only_not_independent_duplicate_adjudication",
                "supervisor_audit_still_required": "yes",
            }
        )

    screening_counts = Counter(row["agent_consistency_result"] for row in audited_screening)
    duplicate_counts = Counter(row["agent_consistency_result"] for row in audited_duplicates)
    summary: dict[str, Any] = {
        "run_id": output_dir.name,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "agent_consistency_audit_complete_supervisor_or_second_reviewer_audit_still_required",
        "independent_second_reviewer_claimed": False,
        "full_text_eligibility_decisions_made": 0,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "inputs": {
            "screening_ledger": str(screening_ledger_path),
            "screening_ledger_sha256": sha256(screening_ledger_path),
            "final_queue": str(final_queue_path),
            "final_queue_sha256": sha256(final_queue_path),
            "manual_duplicate_audit_sheet": str(duplicate_audit_sheet_path),
            "manual_duplicate_audit_sheet_sha256": sha256(duplicate_audit_sheet_path),
        },
        "screening_rows_audited_for_documentation_consistency": len(audited_screening),
        "screening_consistency_result_counts": dict(sorted(screening_counts.items())),
        "manual_duplicate_rows_audited_for_metadata_consistency": len(audited_duplicates),
        "duplicate_consistency_result_counts": dict(sorted(duplicate_counts.items())),
        "audit_limitations": [
            "The same agent performed the original assisted first pass and this consistency audit; this is not an independent second review.",
            "The screening audit verifies documented decision/action/status consistency and does not substitute for supervisor substantive eligibility adjudication.",
            "No user/supervisor audit worksheet was edited; those audit decisions remain pending.",
        ],
        "outputs": {
            "screening_consistency_audit": "all_external_screening_consistency_audit.csv",
            "duplicate_consistency_audit": "manual_duplicate_consistency_audit.csv",
        },
    }

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(temporary_dir / "all_external_screening_consistency_audit.csv", SCREENING_FIELDS, audited_screening)
        write_csv(temporary_dir / "manual_duplicate_consistency_audit.csv", DUPLICATE_FIELDS, audited_duplicates)
        (temporary_dir / "audit_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        readme = f"""# Agent consistency audit — external screening and manual duplicates

This package checks documentation, provenance, expected actions, and the mapping
to the final derived queue for 959 external screening decisions. It also checks
the recorded metadata/rationales for 14 manual duplicate decisions.

It is **not an independent second-reviewer audit**, does not resolve the pending
user/supervisor audit, and makes no eligibility override. The original audit
worksheets were not edited. `confirm` in this package means only that the
documented record is internally consistent with its stated decision and derived
queue status.

Any substantive disagreement must be recorded as an audited revision, followed
by a new derived queue; raw exports and historical ledgers must remain unchanged.
"""
        (temporary_dir / "README.md").write_text(readme, encoding="utf-8")
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"target_output_directory": str(args.output_dir.resolve()), "target_output_directory_exists": args.output_dir.exists()}, indent=2))
        return
    output_dir, summary = run_audit(output_dir=args.output_dir)
    print(output_dir)
    print(json.dumps({"screening_rows": summary["screening_rows_audited_for_documentation_consistency"], "duplicate_rows": summary["manual_duplicate_rows_audited_for_metadata_consistency"], "independent_second_reviewer_claimed": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
