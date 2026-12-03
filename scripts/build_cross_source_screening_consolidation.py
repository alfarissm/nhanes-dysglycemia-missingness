"""Consolidate provisional cross-source title/abstract screening artifacts.

This script reads the immutable batch records and documented decision files,
validates their coverage against the final revised derived queue, and creates:

* a 959-record external screening ledger plus a Batch 04--20 subset;
* a transparent, provisional full-text retrieval priority queue;
* a consolidated Batch 04--20 screening report; and
* a pending audit sheet for Batch 02--20 decisions.

It never edits raw exports, source batch files, decision files, historical
PubMed ledgers, or an existing derived queue.  It also does not make audit,
full-text eligibility, citation-chaining, CHARMS, or PROBAST decisions.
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
DEFAULT_BATCHES_DIR = LITERATURE_REVIEW_DIR / "screening_batches" / "20261003_cross_source_manual_review"
DEFAULT_DECISIONS_DIR = LITERATURE_REVIEW_DIR / "screening_decisions" / "20261004_cross_source_manual_review"
DEFAULT_FINAL_QUEUE = (
    LITERATURE_REVIEW_DIR
    / "screening_progress"
    / "20261004_cross_source_manual_review_revision_01_batch_20"
    / "cross_source_screening_queue.csv"
)
DEFAULT_REPORT_DIR = LITERATURE_REVIEW_DIR / "screening_reports" / "20261004_cross_source_manual_screening_complete"
DEFAULT_AUDIT_DIR = LITERATURE_REVIEW_DIR / "audit_packages" / "20261004_cross_source_batches_02_to_20_screening"
DEFAULT_PRIOR_AUDIT_DIR = LITERATURE_REVIEW_DIR / "audit_packages" / "20261004_manual_deduplication_and_batch_01_screening"

BATCH_NUMBERS = tuple(range(1, 21))
LATER_BATCH_NUMBERS = tuple(range(4, 21))
AUDIT_BATCH_NUMBERS = tuple(range(2, 21))
VALID_DECISIONS = {"full_text_review", "background_only", "exclude"}
STATUS_BY_DECISION = {
    "full_text_review": "pending_full_text_review",
    "background_only": "background_only",
    "exclude": "exclude",
}

# Batch 13 revision 01 corrects M01289 to exclude because it is pediatric and
# preserves the original decision file as historical provenance.
SELECTED_DECISION_FILENAMES = {
    13: "batch_13_assisted_decisions_revision_01.csv",
}

# The tier assignments below were manually set from the completed title/abstract
# first pass.  They are a retrieval planning order only, not a rule-based
# screening decision and not a final eligibility determination.  Every other
# full-text-review candidate is explicitly placed in P3 after that manual pass.
P1_DIRECT_CORE_IDS = {
    "M00653", "M00654", "M00656", "M00657", "M00658", "M00659", "M00662",
    "M00671", "M00672", "M00674",
    "M00705", "M00709", "M00715", "M00720", "M00721", "M00723", "M00726",
    "M00735", "M00754", "M00758", "M00761", "M00764", "M00766", "M00775",
    "M00779", "M00780",
    "M00804", "M00823", "M00825", "M00833", "M00838", "M00844", "M00845",
    "M00853", "M00857", "M00884", "M00885", "M00886", "M00898",
    "M00902", "M00903", "M00920", "M00945", "M00946", "M00947", "M00973",
    "M00974", "M00978",
    "M01004", "M01029", "M01064", "M01073", "M01075",
    "M01105", "M01118", "M01143", "M01151", "M01183", "M01184",
    "M01238", "M01276", "M01281", "M01309", "M01311", "M01313", "M01314",
    "M01315", "M01330", "M01363", "M01376",
    "M01443", "M01444", "M01445", "M01449", "M01452", "M01458", "M01469",
    "M01477", "M01480", "M01481", "M01522", "M01533", "M01546",
}
P2_TRANSFERABLE_OR_SCOPE_UNCLEAR_IDS = {
    "M00670", "M00685", "M00689", "M00690", "M00693", "M00694", "M00716",
    "M00736", "M00753", "M00763", "M00768", "M00771", "M00776", "M00777",
    "M00778", "M00781", "M00782", "M00784", "M00788", "M00789", "M00799",
    "M00803", "M00808", "M00817", "M00818", "M00819", "M00830", "M00837",
    "M00840", "M00841", "M00850", "M00854", "M00855", "M00867", "M00881",
    "M00890", "M00905", "M00907", "M00912", "M00919", "M00956", "M00963",
    "M00969", "M00971", "M00977", "M00987", "M00993", "M01017", "M01025",
    "M01048", "M01059", "M01061", "M01067", "M01070", "M01087", "M01089",
    "M01093", "M01108", "M01122", "M01125", "M01134", "M01176", "M01194",
    "M01237", "M01240", "M01244", "M01245", "M01254", "M01260", "M01272",
    "M01345", "M01411", "M01491", "M01611",
}

LEDGER_FIELDS = [
    "screening_batch",
    "screening_record_id",
    "canonical_record_id",
    "screening_metadata_record_id",
    "source_databases",
    "source_record_count",
    "search_ids",
    "title",
    "authors",
    "year",
    "journal",
    "doi",
    "pmid",
    "abstract",
    "article_url",
    "document_type",
    "manual_review_status",
    "deduplication_provenance",
    "notes",
    "assistant_decision",
    "assistant_reason",
    "assistant_next_action",
    "screened_on",
    "assistant_review_status",
    "selected_decision_file",
    "final_derived_screening_status",
]

PRIORITY_FIELDS = [
    "priority_tier",
    "priority_label",
    "priority_rationale",
] + LEDGER_FIELDS

AUDIT_FIELDS = [
    "screening_batch",
    "screening_record_id",
    "canonical_record_id",
    "screening_metadata_record_id",
    "source_databases",
    "search_ids",
    "title",
    "authors",
    "year",
    "journal",
    "doi",
    "pmid",
    "abstract",
    "article_url",
    "document_type",
    "assistant_decision",
    "assistant_reason",
    "assistant_next_action",
    "screened_on",
    "assistant_review_status",
    "selected_decision_file",
    "final_derived_screening_status",
    "auditor_decision",
    "audit_rationale",
    "auditor",
    "audited_on",
    "audit_status",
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


def decision_filename(batch_number: int) -> str:
    return SELECTED_DECISION_FILENAMES.get(batch_number, f"batch_{batch_number:02d}_assisted_decisions.csv")


def audit_columns() -> dict[str, str]:
    return {
        "auditor_decision": "pending",
        "audit_rationale": "",
        "auditor": "",
        "audited_on": "",
        "audit_status": "pending_user_or_supervisor_audit",
    }


def priority_for(record_id: str) -> dict[str, str]:
    if record_id in P1_DIRECT_CORE_IDS:
        return {
            "priority_tier": "P1",
            "priority_label": "direct_core",
            "priority_rationale": (
                "Direct adult dysglycemia screening/prediction or direct missing-predictor "
                "prediction-method evidence on the title/abstract; retrieve lawfully after audit."
            ),
        }
    if record_id in P2_TRANSFERABLE_OR_SCOPE_UNCLEAR_IDS:
        return {
            "priority_tier": "P2",
            "priority_label": "transferable_or_scope_unclear",
            "priority_rationale": (
                "Potentially transferable clinical missing-data evidence or a diabetes record with "
                "population/outcome scope still unclear on title/abstract; consider after P1 and audit."
            ),
        }
    return {
        "priority_tier": "P3",
        "priority_label": "audit_confirmation_required",
        "priority_rationale": (
            "Broad, non-clinical, or insufficiently specific title/abstract match; confirm the provisional "
            "full-text-review decision in audit before any retrieval priority is assigned."
        ),
    }


def format_count_table(rows: list[dict[str, Any]]) -> str:
    lines = [
        "| Batch | Records | Full-text review | Background only | Exclude |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['screening_batch']} | {row['record_count']} | {row['full_text_review']} | "
            f"{row['background_only']} | {row['exclude']} |"
        )
    return "\n".join(lines)


def build_consolidation(
    batches_dir: Path = DEFAULT_BATCHES_DIR,
    decisions_dir: Path = DEFAULT_DECISIONS_DIR,
    final_queue_path: Path = DEFAULT_FINAL_QUEUE,
    report_dir: Path = DEFAULT_REPORT_DIR,
    audit_dir: Path = DEFAULT_AUDIT_DIR,
    prior_audit_dir: Path = DEFAULT_PRIOR_AUDIT_DIR,
) -> tuple[Path, Path, dict[str, Any]]:
    """Validate selected decisions and write new report/audit packages."""
    batches_dir = batches_dir.resolve()
    decisions_dir = decisions_dir.resolve()
    final_queue_path = final_queue_path.resolve()
    report_dir = report_dir.resolve()
    audit_dir = audit_dir.resolve()
    prior_audit_dir = prior_audit_dir.resolve()
    if report_dir.exists() or audit_dir.exists():
        existing = [str(path) for path in (report_dir, audit_dir) if path.exists()]
        raise FileExistsError(f"Refusing to overwrite existing output directory/directories: {', '.join(existing)}")

    batch_manifest_path = batches_dir / "batch_manifest.json"
    required_paths = [batch_manifest_path, final_queue_path, prior_audit_dir / "audit_manifest.json"]
    for batch_number in BATCH_NUMBERS:
        required_paths.append(batches_dir / f"batch_{batch_number:02d}_records.csv")
        required_paths.append(decisions_dir / decision_filename(batch_number))
    missing = [str(path) for path in required_paths if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing consolidation input(s): {', '.join(missing)}")

    batch_manifest = json.loads(batch_manifest_path.read_text(encoding="utf-8"))
    all_rows: list[dict[str, str]] = []
    per_batch_rows: list[dict[str, Any]] = []
    record_ids_seen: set[str] = set()
    selected_input_hashes: dict[str, str] = {
        "batch_manifest": sha256(batch_manifest_path),
        "final_revised_derived_queue": sha256(final_queue_path),
        "prior_audit_manifest": sha256(prior_audit_dir / "audit_manifest.json"),
    }

    for batch_number in BATCH_NUMBERS:
        batch_label = f"batch_{batch_number:02d}"
        records_path = batches_dir / f"{batch_label}_records.csv"
        decisions_path = decisions_dir / decision_filename(batch_number)
        selected_input_hashes[f"{batch_label}_records"] = sha256(records_path)
        selected_input_hashes[f"{batch_label}_selected_decisions"] = sha256(decisions_path)
        _record_fields, records = read_csv(records_path)
        _decision_fields, decisions = read_csv(decisions_path)
        records_by_id = {row["screening_record_id"]: row for row in records}
        decisions_by_id = {row["screening_record_id"]: row for row in decisions}
        if len(records_by_id) != len(records) or len(decisions_by_id) != len(decisions):
            raise ValueError(f"{batch_label} has duplicate screening record IDs.")
        if set(records_by_id) != set(decisions_by_id):
            raise ValueError(f"{batch_label} decision file does not exactly cover its source batch.")
        if set(records_by_id) & record_ids_seen:
            raise ValueError(f"{batch_label} overlaps a prior batch.")
        bad_decisions = {
            record_id: decision["assistant_decision"]
            for record_id, decision in decisions_by_id.items()
            if decision["assistant_decision"] not in VALID_DECISIONS
        }
        if bad_decisions:
            raise ValueError(f"{batch_label} contains invalid decision values: {bad_decisions}")
        record_ids_seen.update(records_by_id)
        decision_counts = Counter(decision["assistant_decision"] for decision in decisions)
        per_batch_rows.append(
            {
                "screening_batch": batch_label,
                "record_count": len(records),
                "full_text_review": decision_counts["full_text_review"],
                "background_only": decision_counts["background_only"],
                "exclude": decision_counts["exclude"],
                "selected_decision_file": decisions_path.name,
            }
        )
        for record_id in sorted(records_by_id):
            record, decision = records_by_id[record_id], decisions_by_id[record_id]
            row = {
                "screening_batch": batch_label,
                "screening_record_id": record_id,
                "canonical_record_id": record["canonical_record_id"],
                "screening_metadata_record_id": record["screening_metadata_record_id"],
                "source_databases": record["source_databases"],
                "source_record_count": record.get("source_record_count", ""),
                "search_ids": record["search_ids"],
                "title": record["title"],
                "authors": record["authors"],
                "year": record["year"],
                "journal": record["journal"],
                "doi": record["doi"],
                "pmid": record["pmid"],
                "abstract": record["abstract"],
                "article_url": record["article_url"],
                "document_type": record["document_type"],
                "manual_review_status": record["manual_review_status"],
                "deduplication_provenance": record["deduplication_provenance"],
                "notes": record["notes"],
                "assistant_decision": decision["assistant_decision"],
                "assistant_reason": decision["assistant_reason"],
                "assistant_next_action": decision["assistant_next_action"],
                "screened_on": decision["screened_on"],
                "assistant_review_status": decision["review_status"],
                "selected_decision_file": decisions_path.name,
                "final_derived_screening_status": "",
            }
            all_rows.append(row)

    _final_queue_fields, final_queue_rows = read_csv(final_queue_path)
    final_by_id = {row["screening_record_id"]: row for row in final_queue_rows}
    if len(final_by_id) != len(final_queue_rows):
        raise ValueError("The final derived queue has duplicate screening record IDs.")
    if len(final_queue_rows) != 1611:
        raise ValueError(f"Expected 1,611 records in the final derived queue; found {len(final_queue_rows)}.")
    for row in all_rows:
        final_row = final_by_id.get(row["screening_record_id"])
        if final_row is None:
            raise ValueError(f"Batched external record missing from final queue: {row['screening_record_id']}")
        expected_status = STATUS_BY_DECISION[row["assistant_decision"]]
        if final_row["screening_status"] != expected_status:
            raise ValueError(
                f"Final queue status mismatch for {row['screening_record_id']}: "
                f"expected {expected_status}, found {final_row['screening_status']}"
            )
        if final_row["title_abstract_decision"] != row["assistant_decision"]:
            raise ValueError(f"Final queue decision mismatch for {row['screening_record_id']}")
        row["final_derived_screening_status"] = final_row["screening_status"]

    full_text_ids = {row["screening_record_id"] for row in all_rows if row["assistant_decision"] == "full_text_review"}
    assigned_priority_ids = P1_DIRECT_CORE_IDS | P2_TRANSFERABLE_OR_SCOPE_UNCLEAR_IDS
    if P1_DIRECT_CORE_IDS & P2_TRANSFERABLE_OR_SCOPE_UNCLEAR_IDS:
        raise ValueError("A full-text candidate cannot have both P1 and P2 retrieval priority.")
    if not assigned_priority_ids <= full_text_ids:
        invalid_ids = sorted(assigned_priority_ids - full_text_ids)
        raise ValueError(f"Priority assignment includes a non-candidate or unknown record: {invalid_ids}")

    all_rows.sort(key=lambda row: (row["screening_batch"], row["screening_record_id"]))
    later_rows = [
        row for row in all_rows if int(row["screening_batch"].removeprefix("batch_")) in LATER_BATCH_NUMBERS
    ]
    audit_rows = [
        row for row in all_rows if int(row["screening_batch"].removeprefix("batch_")) in AUDIT_BATCH_NUMBERS
    ]
    priority_rows: list[dict[str, str]] = []
    for row in all_rows:
        if row["assistant_decision"] != "full_text_review":
            continue
        priority_row = priority_for(row["screening_record_id"])
        priority_row.update(row)
        priority_rows.append(priority_row)
    priority_rows.sort(key=lambda row: (row["priority_tier"], row["screening_batch"], row["screening_record_id"]))

    for row in audit_rows:
        row.update(audit_columns())

    all_decision_counts = Counter(row["assistant_decision"] for row in all_rows)
    later_decision_counts = Counter(row["assistant_decision"] for row in later_rows)
    priority_counts = Counter(row["priority_tier"] for row in priority_rows)
    final_status_counts = Counter(row["screening_status"] for row in final_queue_rows)
    later_source_counts = Counter()
    for row in later_rows:
        for source in row["source_databases"].split(";"):
            later_source_counts[source.strip()] += 1

    o03_boundary = batch_manifest["openalex_o03_retrieval_boundary"]
    prior_audit_manifest = json.loads((prior_audit_dir / "audit_manifest.json").read_text(encoding="utf-8"))
    created_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    consolidation_manifest: dict[str, Any] = {
        "run_id": report_dir.name,
        "created_at_utc": created_at,
        "status": "all_external_title_abstract_decisions_consolidated_pending_user_or_supervisor_audit",
        "screening_performed": True,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "selected_decision_policy": {
            "batches_01_to_12_and_14_to_20": "batch_nn_assisted_decisions.csv",
            "batch_13": "batch_13_assisted_decisions_revision_01.csv",
            "batch_13_revision_reason": "M01289 was reclassified from full_text_review to exclude because it is a pediatric diabetes model outside the adult applied-evidence criterion; the original file is preserved.",
        },
        "input_hashes": selected_input_hashes,
        "records": {
            "all_external_batches_01_to_20": len(all_rows),
            "batches_04_to_20": len(later_rows),
            "final_revised_derived_queue": len(final_queue_rows),
        },
        "provisional_decision_counts": {
            "all_external_batches_01_to_20": dict(sorted(all_decision_counts.items())),
            "batches_04_to_20": dict(sorted(later_decision_counts.items())),
        },
        "final_revised_queue_status_counts": dict(sorted(final_status_counts.items())),
        "pending_full_text_review_candidates": len(priority_rows),
        "provisional_retrieval_priority_counts": dict(sorted(priority_counts.items())),
        "audit_workload": {
            "batch_04_to_20_screening_decisions_pending": len(later_rows),
            "batch_02_to_20_screening_decisions_pending": len(audit_rows),
            "batch_01_screening_decisions_pending_in_prior_package": prior_audit_manifest["batch_01_screening_decisions_for_audit"],
            "manual_duplicate_decisions_pending_in_prior_package": prior_audit_manifest["manual_duplicate_decisions_for_audit"],
            "total_external_screening_decisions_pending": len(all_rows),
            "total_pending_audit_rows_including_manual_duplicates": (
                len(audit_rows)
                + prior_audit_manifest["batch_01_screening_decisions_for_audit"]
                + prior_audit_manifest["manual_duplicate_decisions_for_audit"]
            ),
        },
        "openalex_o03_retrieval_boundary": o03_boundary,
        "audit_gate": {
            "audit_decisions_made_by_this_run": 0,
            "all_external_assisted_decisions_remain_provisional": True,
            "downstream_full_text_eligibility_citation_chaining_charms_probast_synthesis_and_prisma_are_not_started": True,
        },
        "outputs": {
            "report_directory": str(report_dir),
            "audit_directory": str(audit_dir),
            "final_derived_queue": str(final_queue_path),
        },
    }

    report_dir.parent.mkdir(parents=True, exist_ok=True)
    audit_dir.parent.mkdir(parents=True, exist_ok=True)
    report_stage = Path(tempfile.mkdtemp(prefix=f".{report_dir.name}_", dir=report_dir.parent))
    audit_stage = Path(tempfile.mkdtemp(prefix=f".{audit_dir.name}_", dir=audit_dir.parent))
    try:
        write_csv(report_stage / "external_batches_01_to_20_provisional_screening_ledger.csv", LEDGER_FIELDS, all_rows)
        write_csv(report_stage / "batch_04_to_20_provisional_screening_ledger.csv", LEDGER_FIELDS, later_rows)
        write_csv(
            report_stage / "batch_decision_summary.csv",
            ["screening_batch", "record_count", "full_text_review", "background_only", "exclude", "selected_decision_file"],
            per_batch_rows,
        )
        write_csv(report_stage / "full_text_review_priority_queue.csv", PRIORITY_FIELDS, priority_rows)
        (report_stage / "screening_consolidation_manifest.json").write_text(
            json.dumps(consolidation_manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        later_batch_summaries = [
            row for row in per_batch_rows if int(row["screening_batch"].removeprefix("batch_")) in LATER_BATCH_NUMBERS
        ]
        report = f"""# Consolidated External Title/Abstract Screening Report

**Run:** `{report_dir.name}`  
**Status:** all decisions are provisional assisted first-pass decisions pending user/supervisor audit. No audit decision was made by this run.

## Scope and integrity

- Batch 04--20 screening is complete: **{len(later_rows)}** non-overlapping external records.
- Across external Batch 01--20, **{len(all_rows)}** records have documented provisional decisions. The revised final derived queue contains **{len(final_queue_rows)}** canonical records and no external record remains in `pending_title_abstract_screening`.
- The report validates every selected decision file against its immutable batch-record file and verifies that every resulting decision agrees with `{final_queue_path.relative_to(PROJECT_ROOT)}`.
- Batch 13 uses `batch_13_assisted_decisions_revision_01.csv`. It preserves the original Batch 13 file and changes only `M01289` from `full_text_review` to `exclude`, because the pediatric diabetes model is outside the adult applied-evidence criterion. Batch 13--20 were re-derived from that revision; no prior artifact was overwritten.
- Raw exports, source batch files, historical PubMed ledgers, and existing queue artifacts were not modified.

## Batch 04--20 provisional results

{format_count_table(later_batch_summaries)}

| Total | {len(later_rows)} | {later_decision_counts['full_text_review']} | {later_decision_counts['background_only']} | {later_decision_counts['exclude']} |

The Batch 04--20 records came from {', '.join(f'**{source}** ({count})' for source, count in sorted(later_source_counts.items()))}. Each record, including its batch, source, reason, and next action, is in `batch_04_to_20_provisional_screening_ledger.csv`.

## All external batches and final queue context

| Scope | Records | Full-text review | Background only | Exclude |
|---|---:|---:|---:|---:|
| Batch 01--03 | {len(all_rows) - len(later_rows)} | {all_decision_counts['full_text_review'] - later_decision_counts['full_text_review']} | {all_decision_counts['background_only'] - later_decision_counts['background_only']} | {all_decision_counts['exclude'] - later_decision_counts['exclude']} |
| Batch 04--20 | {len(later_rows)} | {later_decision_counts['full_text_review']} | {later_decision_counts['background_only']} | {later_decision_counts['exclude']} |
| **Batch 01--20** | **{len(all_rows)}** | **{all_decision_counts['full_text_review']}** | **{all_decision_counts['background_only']}** | **{all_decision_counts['exclude']}** |

`full_text_review` means that title/abstract screening could not make a final eligibility decision. It is not an inclusion decision. The final revised queue has these status counts:

| Queue status | Records |
|---|---:|
{''.join(f'| `{status}` | {count} |\n' for status, count in sorted(final_status_counts.items()))}

## Provisional full-text retrieval order

The queue contains **{len(priority_rows)}** `pending_full_text_review` candidates: **{priority_counts['P1']} P1**, **{priority_counts['P2']} P2**, and **{priority_counts['P3']} P3**. These manually assigned bands are a retrieval-planning sequence only:

- **P1 / direct core:** direct adult dysglycemia screening/prediction or direct missing-predictor prediction-method evidence on title/abstract.
- **P2 / transferable or scope unclear:** potentially transferable clinical missing-data work or diabetes work whose population/outcome remains unclear.
- **P3 / audit confirmation required:** broad, non-clinical, or insufficiently specific records; audit the provisional decision before prioritizing retrieval.

Use `full_text_review_priority_queue.csv` only after the audit gate. It does not authorize full-text eligibility decisions, citation chaining, CHARMS extraction, PROBAST appraisal, synthesis, or PRISMA reporting.

## Audit gate and pending workload

| Pending audit component | Rows | Artifact |
|---|---:|---|
| Manual duplicate decisions | {prior_audit_manifest['manual_duplicate_decisions_for_audit']} | `{prior_audit_dir.relative_to(PROJECT_ROOT)}/manual_duplicate_decisions_audit_sheet.csv` |
| Batch 01 screening decisions | {prior_audit_manifest['batch_01_screening_decisions_for_audit']} | `{prior_audit_dir.relative_to(PROJECT_ROOT)}/batch_01_screening_decisions_audit_sheet.csv` |
| Batch 02--20 screening decisions | {len(audit_rows)} | `{audit_dir.relative_to(PROJECT_ROOT)}/batches_02_to_20_screening_decisions_audit_sheet.csv` |
| **Total pending rows** | **{consolidation_manifest['audit_workload']['total_pending_audit_rows_including_manual_duplicates']}** | **No audit decisions have been recorded.** |

The current Batch 04--20 contribution to that workload is **{len(later_rows)}** screening decisions. Audit values are limited to `confirm`, `override`, or `needs_discussion`; any override must be documented through a new revision rather than editing source files or the final queue in place.

## Boundary and limitations

OpenAlex O03 reported **{o03_boundary['reported_hits']}** hits; **{o03_boundary['records_archived']}** were archived and **{o03_boundary['unarchived_reported_hits']}** remain unarchived because of the documented retrieval cap. The {o03_boundary['unarchived_reported_hits']} records are neither exclusions nor screened/deduplicated records. This report is not a PRISMA flow diagram and does not claim review completeness.

## Artifacts

- `external_batches_01_to_20_provisional_screening_ledger.csv`: all {len(all_rows)} external decisions with source and batch provenance.
- `batch_04_to_20_provisional_screening_ledger.csv`: requested {len(later_rows)}-record Batch 04--20 subset.
- `batch_decision_summary.csv`: decision counts and selected decision file for every batch.
- `full_text_review_priority_queue.csv`: {len(priority_rows)} provisional candidates and planning bands.
- `screening_consolidation_manifest.json`: validation inputs, hashes, counts, revision policy, and audit boundary.
- `{audit_dir.relative_to(PROJECT_ROOT)}/`: pending audit sheet for Batch 02--20.
"""
        (report_stage / "README.md").write_text(report, encoding="utf-8")

        write_csv(audit_stage / "batches_02_to_20_screening_decisions_audit_sheet.csv", AUDIT_FIELDS, audit_rows)
        audit_manifest: dict[str, Any] = {
            "run_id": audit_dir.name,
            "created_at_utc": created_at,
            "status": "audit_sheet_prepared_no_audit_decisions_made",
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "screening_decisions_for_audit": len(audit_rows),
            "screening_decisions_by_batch_scope": {
                "batch_02_to_20": len(audit_rows),
                "batch_04_to_20": len(later_rows),
            },
            "related_prior_audit_package": {
                "path": str(prior_audit_dir),
                "manual_duplicate_decisions_for_audit": prior_audit_manifest["manual_duplicate_decisions_for_audit"],
                "batch_01_screening_decisions_for_audit": prior_audit_manifest["batch_01_screening_decisions_for_audit"],
                "note": "The prior package remains the non-duplicated audit location for Batch 01 and manual duplicate decisions.",
            },
            "selected_decision_policy": consolidation_manifest["selected_decision_policy"],
            "input_hashes": selected_input_hashes,
            "openalex_o03_retrieval_boundary": o03_boundary,
            "audit_instructions": {
                "allowed_auditor_decision_values": ["confirm", "override", "needs_discussion"],
                "pending_value": "pending",
                "all_decisions_remain_provisional_until_audited": True,
                "override_handling": "Do not edit a source decision file or derived queue in place; document an audited revision and derive a new queue.",
            },
        }
        (audit_stage / "audit_manifest.json").write_text(
            json.dumps(audit_manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        audit_readme = f"""# Cross-source title/abstract screening audit — Batch 02--20

This package contains **{len(audit_rows)}** provisional assisted first-pass screening decisions for Batch 02--20, including **{len(later_rows)}** decisions from Batch 04--20. No audit decision was created here.

## How to audit

1. Filter `batches_02_to_20_screening_decisions_audit_sheet.csv` by `screening_batch` if reviewing a single batch.
2. For each row, set `auditor_decision` to `confirm`, `override`, or `needs_discussion`.
3. Complete `audit_rationale`, `auditor`, and `audited_on`; set `audit_status` when the row is resolved.
4. Record any override through a new decision-revision artifact and re-derive the queue. Do not overwrite this sheet, a source decision file, a raw export, or a historical PubMed ledger.

Batch 01's 50 decisions and the 14 manual duplicate decisions remain in `{prior_audit_dir.relative_to(PROJECT_ROOT)}` to avoid duplicate audit rows. All {len(all_rows)} external screening decisions remain provisional until their audits are resolved.

The OpenAlex O03 boundary remains unchanged: {o03_boundary['records_archived']} of {o03_boundary['reported_hits']} reported hits were archived; the other {o03_boundary['unarchived_reported_hits']} are an intentional retrieval-cap boundary, not exclusions or audit failures.

No full-text eligibility decisions, citation chaining, CHARMS extraction, PROBAST appraisal, synthesis, PRISMA reporting, or final inclusion decisions may proceed from this package before the audit gate is reconciled.
"""
        (audit_stage / "README.md").write_text(audit_readme, encoding="utf-8")

        report_stage.replace(report_dir)
        audit_stage.replace(audit_dir)
    except BaseException:
        shutil.rmtree(report_stage, ignore_errors=True)
        shutil.rmtree(audit_stage, ignore_errors=True)
        raise

    return report_dir, audit_dir, consolidation_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    parser.add_argument("--audit-dir", type=Path, default=DEFAULT_AUDIT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(
            json.dumps(
                {
                    "target_report_directory": str(args.report_dir.resolve()),
                    "target_audit_directory": str(args.audit_dir.resolve()),
                    "target_report_directory_exists": args.report_dir.exists(),
                    "target_audit_directory_exists": args.audit_dir.exists(),
                    "selected_batch_13_decision_file": SELECTED_DECISION_FILENAMES[13],
                    "intended_audit_scope": "batch_02_to_20",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    report_dir, audit_dir, manifest = build_consolidation(
        report_dir=args.report_dir,
        audit_dir=args.audit_dir,
    )
    print(report_dir)
    print(audit_dir)
    print(
        json.dumps(
            {
                "batches_04_to_20_records": manifest["records"]["batches_04_to_20"],
                "all_external_records": manifest["records"]["all_external_batches_01_to_20"],
                "full_text_review_candidates": manifest["pending_full_text_review_candidates"],
                "pending_audit_rows_including_manual_duplicates": manifest["audit_workload"]["total_pending_audit_rows_including_manual_duplicates"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
