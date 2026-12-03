"""Build one PMID-deduplicated PubMed screening queue for an SLR export run."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
EXPORT_DIR = LITERATURE_REVIEW_DIR / "search_exports" / "pubmed"

FIELDNAMES = [
    "record_id",
    "pmid",
    "search_ids",
    "doi",
    "year",
    "title",
    "journal",
    "article_url",
    "publication_types",
    "initial_record_id",
    "title_abstract_decision",
    "title_abstract_reason",
    "title_abstract_next_action",
    "full_text_decision",
    "full_text_reason",
    "full_text_next_action",
    "current_status",
    "deduplication_status",
    "duplicate_of",
]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_initial_decisions(run_id: str) -> dict[str, dict[str, str]]:
    screened_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}_title_abstract_screened.csv"
    if screened_path.exists():
        return {
            row["pmid"]: {
                "record_id": row["initial_record_id"] or row["record_id"],
                "title_abstract_decision": row["title_abstract_decision"],
                "reason": row["title_abstract_reason"],
                "next_action": row["title_abstract_next_action"],
            }
            for row in read_rows(screened_path)
        }
    initial_path = LITERATURE_REVIEW_DIR / "screening_log.csv"
    return {row["pmid"]: row for row in read_rows(initial_path)}


def current_status(initial: dict[str, str] | None, full_text: dict[str, str] | None) -> str:
    if full_text:
        decision = full_text["full_text_decision"]
        return {
            "include": "provisional_include",
            "include_applied": "provisional_include",
            "include_methodological": "provisional_include",
            "background_only": "background_only",
            "exclude": "exclude",
            "unresolved_full_text": "unresolved_full_text",
        }.get(decision, "pending_full_text_review")
    if not initial:
        return "pending_title_abstract_screening"
    decision = initial["title_abstract_decision"]
    if decision == "full_text_review":
        return "pending_full_text_review"
    return decision


def build_queue(run_id: str) -> tuple[Path, Path]:
    combined_path = EXPORT_DIR / f"pubmed_combined_{run_id}_records.csv"
    full_text_path = LITERATURE_REVIEW_DIR / "full_text_screening_log.csv"
    if not combined_path.exists():
        raise FileNotFoundError(f"Combined PubMed export not found: {combined_path}")

    initial_by_pmid = load_initial_decisions(run_id)
    full_text_by_pmid = {row["pmid"]: row for row in read_rows(full_text_path)}
    queue: list[dict[str, str]] = []

    for raw_record in read_rows(combined_path):
        pmid = raw_record["pmid"]
        initial = initial_by_pmid.get(pmid)
        full_text = full_text_by_pmid.get(pmid)
        queue.append(
            {
                "record_id": f"PMID-{pmid}",
                "pmid": pmid,
                "search_ids": raw_record["search_ids"],
                "doi": raw_record["doi"],
                "year": raw_record["year"],
                "title": raw_record["title"],
                "journal": raw_record["journal"],
                "article_url": raw_record["article_url"],
                "publication_types": raw_record["publication_types"],
                "initial_record_id": initial["record_id"] if initial else "",
                "title_abstract_decision": initial["title_abstract_decision"] if initial else "",
                "title_abstract_reason": initial["reason"] if initial else "",
                "title_abstract_next_action": initial["next_action"] if initial else "",
                "full_text_decision": full_text["full_text_decision"] if full_text else "",
                "full_text_reason": full_text["reason"] if full_text else "",
                "full_text_next_action": full_text["next_action"] if full_text else "",
                "current_status": current_status(initial, full_text),
                "deduplication_status": "unique_pmid",
                "duplicate_of": "",
            }
        )

    queue_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(queue)

    status_counts = Counter(row["current_status"] for row in queue)
    summary_path = LITERATURE_REVIEW_DIR / f"pubmed_screening_queue_{run_id}_summary.json"
    summary = {
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_export": combined_path.name,
        "records_in_queue": len(queue),
        "deduplication_basis": "unique PubMed PMID across P01-P04 only",
        "status_counts": dict(sorted(status_counts.items())),
    }
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return queue_path, summary_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    queue_path, summary_path = build_queue(args.run_id)
    print(queue_path)
    print(summary_path)


if __name__ == "__main__":
    main()
