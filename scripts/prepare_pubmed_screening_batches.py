"""Create non-overlapping title/abstract screening batches from a PubMed queue."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
EXPORT_DIR = LITERATURE_REVIEW_DIR / "search_exports" / "pubmed"

RECORD_FIELDS = [
    "record_id",
    "pmid",
    "search_ids",
    "doi",
    "year",
    "title",
    "journal",
    "publication_types",
    "abstract",
]
DECISION_FIELDS = [
    "record_id",
    "pmid",
    "assistant_decision",
    "assistant_reason",
    "assistant_next_action",
    "screened_on",
    "review_status",
]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_rows(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_batches(run_id: str, batch_size: int, overwrite: bool) -> Path:
    queue_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}.csv"
    combined_path = EXPORT_DIR / f"pubmed_combined_{run_id}_records.csv"
    if not queue_path.exists() or not combined_path.exists():
        raise FileNotFoundError("Build the PubMed export and screening queue before creating batches.")

    batches_dir = LITERATURE_REVIEW_DIR / "screening_batches" / run_id
    if batches_dir.exists() and not overwrite:
        raise FileExistsError(f"Batch directory already exists: {batches_dir}. Use --overwrite to replace it.")
    batches_dir.mkdir(parents=True, exist_ok=True)

    raw_by_pmid = {row["pmid"]: row for row in read_rows(combined_path)}
    pending_rows = [
        row
        for row in read_rows(queue_path)
        if row["current_status"] == "pending_title_abstract_screening"
    ]
    record_rows: list[dict[str, str]] = []
    for row in pending_rows:
        raw = raw_by_pmid[row["pmid"]]
        record_rows.append(
            {
                "record_id": row["record_id"],
                "pmid": row["pmid"],
                "search_ids": row["search_ids"],
                "doi": row["doi"],
                "year": row["year"],
                "title": row["title"],
                "journal": row["journal"],
                "publication_types": row["publication_types"],
                "abstract": raw["abstract"],
            }
        )

    batch_manifest: dict[str, object] = {
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_queue": queue_path.name,
        "source_export": combined_path.name,
        "pending_records": len(record_rows),
        "batch_size": batch_size,
        "batches": [],
    }
    for batch_index, start in enumerate(range(0, len(record_rows), batch_size), start=1):
        batch = record_rows[start : start + batch_size]
        batch_name = f"batch_{batch_index:02d}"
        records_path = batches_dir / f"{batch_name}_records.csv"
        decisions_path = batches_dir / f"{batch_name}_decisions.csv"
        write_rows(records_path, RECORD_FIELDS, batch)
        write_rows(
            decisions_path,
            DECISION_FIELDS,
            [
                {
                    "record_id": row["record_id"],
                    "pmid": row["pmid"],
                    "assistant_decision": "pending",
                    "assistant_reason": "",
                    "assistant_next_action": "",
                    "screened_on": "",
                    "review_status": "assisted_first_pass_pending",
                }
                for row in batch
            ],
        )
        batch_manifest["batches"].append(
            {
                "batch": batch_name,
                "record_count": len(batch),
                "records_file": records_path.name,
                "decisions_file": decisions_path.name,
            }
        )

    manifest_path = batches_dir / "batch_manifest.json"
    manifest_path.write_text(json.dumps(batch_manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    print(build_batches(args.run_id, args.batch_size, args.overwrite))


if __name__ == "__main__":
    main()
