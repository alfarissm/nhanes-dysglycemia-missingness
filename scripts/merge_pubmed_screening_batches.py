"""Validate and merge assisted title/abstract screening batches into one queue."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
VALID_DECISIONS = {"full_text_review", "background_only", "exclude"}
STATUS_BY_DECISION = {
    "full_text_review": "pending_full_text_review",
    "background_only": "background_only",
    "exclude": "exclude",
}
EXTRA_FIELDS = ["title_abstract_screened_on", "title_abstract_review_status"]


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames or [], list(reader)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_batch_decisions(batches_dir: Path) -> tuple[dict[str, dict[str, str]], list[dict[str, object]]]:
    manifest_path = batches_dir / "batch_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    decisions_by_record_id: dict[str, dict[str, str]] = {}
    batch_summary: list[dict[str, object]] = []

    for batch in manifest["batches"]:
        decisions_path = batches_dir / batch["decisions_file"]
        _, decisions = read_csv(decisions_path)
        if len(decisions) != batch["record_count"]:
            raise ValueError(f"{decisions_path.name}: expected {batch['record_count']} rows, found {len(decisions)}")
        counts = Counter()
        for decision in decisions:
            record_id = decision["record_id"]
            if record_id in decisions_by_record_id:
                raise ValueError(f"Duplicate decision for {record_id}")
            if decision["assistant_decision"] not in VALID_DECISIONS:
                raise ValueError(f"{record_id}: invalid decision {decision['assistant_decision']!r}")
            if not decision["assistant_reason"] or not decision["assistant_next_action"]:
                raise ValueError(f"{record_id}: decision reason and next action are required")
            decisions_by_record_id[record_id] = decision
            counts[decision["assistant_decision"]] += 1
        batch_summary.append({"batch": batch["batch"], "decision_counts": dict(sorted(counts.items()))})
    return decisions_by_record_id, batch_summary


def merge_batches(run_id: str) -> tuple[Path, Path, Path]:
    queue_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}.csv"
    batches_dir = LITERATURE_REVIEW_DIR / "screening_batches" / run_id
    fieldnames, queue_rows = read_csv(queue_path)
    decisions_by_record_id, batch_summary = load_batch_decisions(batches_dir)

    pending_ids = {
        row["record_id"]
        for row in queue_rows
        if row["current_status"] == "pending_title_abstract_screening"
    }
    decision_ids = set(decisions_by_record_id)
    if pending_ids != decision_ids:
        missing = sorted(pending_ids - decision_ids)
        unexpected = sorted(decision_ids - pending_ids)
        raise ValueError(
            f"Batch decisions do not match pending queue rows; missing={missing[:10]}, unexpected={unexpected[:10]}"
        )

    output_fields = fieldnames + [field for field in EXTRA_FIELDS if field not in fieldnames]
    merged_rows: list[dict[str, str]] = []
    for row in queue_rows:
        if row["record_id"] in decisions_by_record_id:
            decision = decisions_by_record_id[row["record_id"]]
            row["title_abstract_decision"] = decision["assistant_decision"]
            row["title_abstract_reason"] = decision["assistant_reason"]
            row["title_abstract_next_action"] = decision["assistant_next_action"]
            row["title_abstract_screened_on"] = decision["screened_on"]
            row["title_abstract_review_status"] = decision["review_status"]
            row["current_status"] = STATUS_BY_DECISION[decision["assistant_decision"]]
        else:
            row.setdefault("title_abstract_screened_on", "")
            row.setdefault("title_abstract_review_status", "")
        merged_rows.append(row)

    merged_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}_title_abstract_screened.csv"
    write_csv(merged_path, output_fields, merged_rows)
    full_text_rows = [row for row in merged_rows if row["current_status"] == "pending_full_text_review"]
    full_text_path = LITERATURE_REVIEW_DIR / f"pubmed_full_text_queue_{run_id}.csv"
    write_csv(full_text_path, output_fields, full_text_rows)

    summary = {
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_queue": queue_path.name,
        "batch_manifest": str((batches_dir / "batch_manifest.json").relative_to(LITERATURE_REVIEW_DIR)),
        "records_in_merged_queue": len(merged_rows),
        "assisted_title_abstract_screened_records": len(decisions_by_record_id),
        "current_status_counts": dict(sorted(Counter(row["current_status"] for row in merged_rows).items())),
        "full_text_queue_records": len(full_text_rows),
        "batch_decision_counts": batch_summary,
        "validation": "all original pending PubMed records have one valid assisted title/abstract decision",
    }
    summary_path = LITERATURE_REVIEW_DIR / f"pubmed_title_abstract_screening_{run_id}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return merged_path, full_text_path, summary_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    for path in merge_batches(args.run_id):
        print(path)


if __name__ == "__main__":
    main()
