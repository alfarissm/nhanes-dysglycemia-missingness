"""Validate and merge assisted full-text screening batches into one canonical log."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
VALID_DECISIONS = {
    "include",
    "include_applied",
    "include_methodological",
    "background_only",
    "exclude",
    "unresolved_full_text",
}
STATUS_BY_DECISION = {
    "include": "provisional_include",
    "include_applied": "provisional_include",
    "include_methodological": "provisional_include",
    "background_only": "background_only",
    "exclude": "exclude",
    "unresolved_full_text": "unresolved_full_text",
}
OUTPUT_FIELDS = [
    "record_id",
    "search_id",
    "pmid",
    "doi",
    "full_text_url",
    "access_status",
    "full_text_decision",
    "reason",
    "study_design",
    "data_source_and_sample",
    "outcome",
    "missing_data_strategy",
    "next_action",
    "screened_on",
    "review_status",
]
LEDGER_EXTRA_FIELDS = ["full_text_screened_on", "full_text_review_status"]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def batch_log_rows(batches_dir: Path) -> tuple[list[dict[str, str]], list[dict[str, object]]]:
    manifest_path = batches_dir / "batch_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    output_rows: list[dict[str, str]] = []
    seen_pmids: set[str] = set()
    batch_summary: list[dict[str, object]] = []

    for batch in manifest["batches"]:
        records_path = batches_dir / batch["records_file"]
        decisions_path = batches_dir / batch["decisions_file"]
        records = read_rows(records_path)
        decisions = read_rows(decisions_path)
        if len(records) != batch["record_count"] or len(decisions) != batch["record_count"]:
            raise ValueError(f"{batch['batch']}: record and decision counts must match the manifest")

        records_by_id = {row["record_id"]: row for row in records}
        decisions_by_id = {row["record_id"]: row for row in decisions}
        if set(records_by_id) != set(decisions_by_id):
            raise ValueError(f"{batch['batch']}: record IDs and decision IDs do not match")

        decision_counts = Counter()
        for record in records:
            decision = decisions_by_id[record["record_id"]]
            decision_name = decision["full_text_decision"]
            if decision_name not in VALID_DECISIONS:
                raise ValueError(f"{record['record_id']}: invalid full-text decision {decision_name!r}")
            for field in ("full_text_reason", "next_action", "screened_on", "review_status"):
                if not decision[field]:
                    raise ValueError(f"{record['record_id']}: {field} is required")
            if record["pmid"] in seen_pmids:
                raise ValueError(f"Duplicate batch PMID: {record['pmid']}")
            seen_pmids.add(record["pmid"])
            decision_counts[decision_name] += 1
            output_rows.append(
                {
                    "record_id": record["record_id"],
                    "search_id": record["search_ids"],
                    "pmid": record["pmid"],
                    "doi": record["doi"],
                    "full_text_url": record["article_url"],
                    "access_status": decision["access_status"],
                    "full_text_decision": decision_name,
                    "reason": decision["full_text_reason"],
                    "study_design": decision["study_design"],
                    "data_source_and_sample": decision["data_source_and_sample"],
                    "outcome": decision["outcome"],
                    "missing_data_strategy": decision["missing_data_strategy"],
                    "next_action": decision["next_action"],
                    "screened_on": decision["screened_on"],
                    "review_status": decision["review_status"],
                }
            )
        batch_summary.append({"batch": batch["batch"], "decision_counts": dict(sorted(decision_counts.items()))})

    return output_rows, batch_summary


def update_title_abstract_ledger(
    run_id: str,
    batch_rows: list[dict[str, str]],
    full_text_rows: list[dict[str, str]],
) -> tuple[list[str], list[dict[str, str]], list[dict[str, str]]]:
    ledger_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}_title_abstract_screened.csv"
    with ledger_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        ledger_rows = list(reader)
    required_fields = {
        "pmid",
        "full_text_decision",
        "full_text_reason",
        "full_text_next_action",
        "current_status",
    }
    missing_fields = required_fields - set(fieldnames)
    if missing_fields:
        raise ValueError(f"Title/abstract ledger is missing fields: {sorted(missing_fields)}")

    full_text_by_pmid = {row["pmid"]: row for row in full_text_rows}
    ledger_by_pmid = {row["pmid"]: row for row in ledger_rows}
    if len(ledger_by_pmid) != len(ledger_rows):
        raise ValueError("Title/abstract ledger contains duplicate PMIDs")
    unknown_log_pmids = set(full_text_by_pmid) - set(ledger_by_pmid)
    if unknown_log_pmids:
        raise ValueError(f"Full-text log PMIDs missing from title/abstract ledger: {sorted(unknown_log_pmids)[:10]}")

    batch_pmids = {row["pmid"] for row in batch_rows}
    pending_pmids = {
        row["pmid"] for row in ledger_rows if row["current_status"] == "pending_full_text_review"
    }
    unexpected_pending = sorted(pending_pmids - batch_pmids)
    if unexpected_pending:
        raise ValueError(
            "Pending full-text ledger rows do not have a batch decision; "
            f"missing={unexpected_pending[:10]}"
        )
    for pmid in batch_pmids:
        ledger_row = ledger_by_pmid[pmid]
        if ledger_row["current_status"] == "pending_full_text_review":
            continue
        full_text = full_text_by_pmid[pmid]
        expected_status = STATUS_BY_DECISION[full_text["full_text_decision"]]
        if (
            ledger_row["full_text_decision"] != full_text["full_text_decision"]
            or ledger_row["current_status"] != expected_status
        ):
            raise ValueError(f"{pmid}: title/abstract ledger conflicts with the full-text decision")

    output_fields = fieldnames + [field for field in LEDGER_EXTRA_FIELDS if field not in fieldnames]
    updated_rows: list[dict[str, str]] = []
    for row in ledger_rows:
        full_text = full_text_by_pmid.get(row["pmid"])
        if full_text is not None:
            decision = full_text["full_text_decision"]
            row["full_text_decision"] = decision
            row["full_text_reason"] = full_text["reason"]
            row["full_text_next_action"] = full_text["next_action"]
            row["current_status"] = STATUS_BY_DECISION[decision]
            row["full_text_screened_on"] = full_text["screened_on"]
            row["full_text_review_status"] = full_text["review_status"]
        else:
            row.setdefault("full_text_screened_on", "")
            row.setdefault("full_text_review_status", "")
        updated_rows.append(row)

    follow_up_rows = [row for row in updated_rows if row["current_status"] == "unresolved_full_text"]
    return output_fields, updated_rows, follow_up_rows


def merge_batches(run_id: str) -> tuple[Path, Path]:
    batches_dir = LITERATURE_REVIEW_DIR / "full_text_batches" / run_id
    canonical_path = LITERATURE_REVIEW_DIR / "full_text_screening_log.csv"
    existing_rows = read_rows(canonical_path) if canonical_path.exists() else []
    batch_rows, batch_summary = batch_log_rows(batches_dir)
    merged_rows = list(existing_rows)
    rows_by_pmid = {row["pmid"]: row for row in existing_rows}
    batch_records_added_this_run = 0

    if len(rows_by_pmid) != len(existing_rows):
        raise ValueError("Existing full-text log contains duplicate PMIDs")
    for row in batch_rows:
        existing = rows_by_pmid.get(row["pmid"])
        if existing is not None:
            if existing["full_text_decision"] != row["full_text_decision"]:
                raise ValueError(f"Conflicting full-text decision for PMID {row['pmid']}")
            continue
        rows_by_pmid[row["pmid"]] = row
        merged_rows.append(row)
        batch_records_added_this_run += 1

    ledger_fields, ledger_rows, follow_up_rows = update_title_abstract_ledger(
        run_id, batch_rows, merged_rows
    )
    write_rows(canonical_path, merged_rows)
    ledger_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}_title_abstract_screened.csv"
    write_csv(ledger_path, ledger_fields, ledger_rows)
    active_queue_path = LITERATURE_REVIEW_DIR / f"pubmed_full_text_queue_{run_id}.csv"
    write_csv(active_queue_path, ledger_fields, follow_up_rows)
    decision_counts = Counter(row["full_text_decision"] for row in merged_rows)
    batch_decision_counts = Counter(row["full_text_decision"] for row in batch_rows)
    summary = {
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "canonical_log": canonical_path.name,
        "preexisting_full_text_records": len(existing_rows),
        "batch_records_reconciled": len(batch_rows),
        "batch_records_added_this_run": batch_records_added_this_run,
        "total_full_text_records": len(merged_rows),
        "decision_counts": dict(sorted(decision_counts.items())),
        "batch_disposition_counts": dict(sorted(batch_decision_counts.items())),
        "provisional_includes": {
            "applied": decision_counts["include"] + decision_counts["include_applied"],
            "methodological": decision_counts["include_methodological"],
        },
        "resolved_batch_records": len(batch_rows) - batch_decision_counts["unresolved_full_text"],
        "unresolved_full_text_records": len(follow_up_rows),
        "canonical_title_abstract_ledger": ledger_path.name,
        "title_abstract_ledger_status_counts": dict(
            sorted(Counter(row["current_status"] for row in ledger_rows).items())
        ),
        "active_full_text_queue": active_queue_path.name,
        "batch_breakdown": batch_summary,
        "validation": "every batch record has one completed decision and no conflicting PMID exists",
    }
    summary_path = LITERATURE_REVIEW_DIR / f"pubmed_full_text_screening_{run_id}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return canonical_path, summary_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    for path in merge_batches(args.run_id):
        print(path)


if __name__ == "__main__":
    main()
