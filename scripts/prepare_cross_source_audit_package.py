"""Create read-only audit sheets for manual deduplication and one screening batch.

The resulting package contains pending audit columns only. It does not change
the decisions under audit, source ledgers, raw exports, or screening queues.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]

LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_DETERMINISTIC_DIR = LITERATURE_REVIEW_DIR / "deduplication" / "20261003_cross_source"
DEFAULT_POST_MANUAL_DIR = LITERATURE_REVIEW_DIR / "deduplication" / "20261003_cross_source_manual_review"
DEFAULT_MANUAL_DECISIONS = LITERATURE_REVIEW_DIR / "deduplication" / "manual_duplicate_review_decisions_20261003.csv"
DEFAULT_BATCHES_DIR = LITERATURE_REVIEW_DIR / "screening_batches" / "20261003_cross_source_manual_review"
DEFAULT_BATCH_DECISIONS = LITERATURE_REVIEW_DIR / "screening_decisions" / "20261004_cross_source_manual_review" / "batch_01_assisted_decisions.csv"
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "audit_packages" / "20261004_manual_deduplication_and_batch_01_screening"

AUDIT_FIELDS = ["auditor_decision", "audit_rationale", "auditor", "audited_on", "audit_status"]
MANUAL_AUDIT_FIELDS = [
    "candidate_id", "candidate_types", "dedup_group_id_a", "dedup_group_id_b",
    "record_id_a", "source_a", "title_a", "doi_a", "record_id_b", "source_b", "title_b", "doi_b",
    "assistant_decision", "decision_basis", "assistant_rationale", "assistant_review_status",
] + AUDIT_FIELDS
SCREENING_AUDIT_FIELDS = [
    "screening_record_id", "canonical_record_id", "screening_metadata_record_id", "source_databases", "search_ids",
    "title", "authors", "year", "journal", "doi", "pmid", "abstract",
    "assistant_decision", "assistant_reason", "assistant_next_action", "screened_on", "assistant_review_status",
] + AUDIT_FIELDS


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


def audit_columns() -> dict[str, str]:
    return {
        "auditor_decision": "pending",
        "audit_rationale": "",
        "auditor": "",
        "audited_on": "",
        "audit_status": "pending_user_or_supervisor_audit",
    }


def prepare_audit_package(
    deterministic_dir: Path = DEFAULT_DETERMINISTIC_DIR,
    post_manual_dir: Path = DEFAULT_POST_MANUAL_DIR,
    manual_decisions_path: Path = DEFAULT_MANUAL_DECISIONS,
    batches_dir: Path = DEFAULT_BATCHES_DIR,
    batch_decisions_path: Path = DEFAULT_BATCH_DECISIONS,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, dict[str, Any]]:
    deterministic_dir, post_manual_dir = deterministic_dir.resolve(), post_manual_dir.resolve()
    manual_decisions_path, batches_dir = manual_decisions_path.resolve(), batches_dir.resolve()
    batch_decisions_path, output_dir = batch_decisions_path.resolve(), output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    paths = {
        "manual_queue": deterministic_dir / "manual_duplicate_review_queue.csv",
        "deterministic_ledger": deterministic_dir / "normalized_source_record_ledger.csv",
        "manual_decisions": manual_decisions_path,
        "batch_records": batches_dir / "batch_01_records.csv",
        "batch_decisions": batch_decisions_path,
        "post_manual_summary": post_manual_dir / "post_manual_deduplication_summary.json",
    }
    missing = [name for name, path in paths.items() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing audit input(s): {', '.join(missing)}")
    _queue_fields, manual_queue = read_csv(paths["manual_queue"])
    _ledger_fields, ledger = read_csv(paths["deterministic_ledger"])
    _manual_decision_fields, manual_decisions = read_csv(paths["manual_decisions"])
    _batch_record_fields, batch_records = read_csv(paths["batch_records"])
    _batch_decision_fields, batch_decisions = read_csv(paths["batch_decisions"])
    ledger_by_id = {row["record_id"]: row for row in ledger}
    queue_by_id = {row["candidate_id"]: row for row in manual_queue}
    manual_by_id = {row["candidate_id"]: row for row in manual_decisions}
    if len(queue_by_id) != len(manual_queue) or len(manual_by_id) != len(manual_decisions):
        raise ValueError("Manual audit inputs contain duplicate candidate IDs.")
    if set(queue_by_id) != set(manual_by_id):
        raise ValueError("Manual decision file does not exactly cover the manual queue.")
    record_by_id = {row["screening_record_id"]: row for row in batch_records}
    batch_by_id = {row["screening_record_id"]: row for row in batch_decisions}
    if len(record_by_id) != len(batch_records) or len(batch_by_id) != len(batch_decisions):
        raise ValueError("Batch audit inputs contain duplicate screening record IDs.")
    if set(record_by_id) != set(batch_by_id):
        raise ValueError("Batch decision file does not exactly cover batch_01 records.")
    manual_rows: list[dict[str, str]] = []
    for candidate_id in sorted(queue_by_id):
        candidate, decision = queue_by_id[candidate_id], manual_by_id[candidate_id]
        left, right = ledger_by_id[candidate["record_id_a"]], ledger_by_id[candidate["record_id_b"]]
        row = {
            "candidate_id": candidate_id,
            "candidate_types": candidate["candidate_types"],
            "dedup_group_id_a": candidate["dedup_group_id_a"],
            "dedup_group_id_b": candidate["dedup_group_id_b"],
            "record_id_a": left["record_id"], "source_a": left["source_database"], "title_a": left["title"], "doi_a": left["doi"],
            "record_id_b": right["record_id"], "source_b": right["source_database"], "title_b": right["title"], "doi_b": right["doi"],
            "assistant_decision": decision["decision"],
            "decision_basis": decision.get("decision_basis", ""),
            "assistant_rationale": decision.get("decision_rationale", ""),
            "assistant_review_status": decision.get("review_status", ""),
        }
        row.update(audit_columns())
        manual_rows.append(row)
    screening_rows: list[dict[str, str]] = []
    for record_id in sorted(record_by_id):
        record, decision = record_by_id[record_id], batch_by_id[record_id]
        row = {
            "screening_record_id": record_id,
            "canonical_record_id": record["canonical_record_id"],
            "screening_metadata_record_id": record["screening_metadata_record_id"],
            "source_databases": record["source_databases"], "search_ids": record["search_ids"],
            "title": record["title"], "authors": record["authors"], "year": record["year"],
            "journal": record["journal"], "doi": record["doi"], "pmid": record["pmid"], "abstract": record["abstract"],
            "assistant_decision": decision["assistant_decision"],
            "assistant_reason": decision["assistant_reason"],
            "assistant_next_action": decision["assistant_next_action"],
            "screened_on": decision["screened_on"], "assistant_review_status": decision["review_status"],
        }
        row.update(audit_columns())
        screening_rows.append(row)
    post_summary = json.loads(paths["post_manual_summary"].read_text(encoding="utf-8"))
    manifest: dict[str, Any] = {
        "run_id": output_dir.name,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "audit_sheets_prepared_no_audit_decisions_made",
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "manual_duplicate_decisions_for_audit": len(manual_rows),
        "batch_01_screening_decisions_for_audit": len(screening_rows),
        "input_hashes": {name: sha256(path) for name, path in paths.items()},
        "openalex_o03_retrieval_boundary": post_summary["openalex_o03_retrieval_boundary"],
        "audit_instructions": {
            "allowed_auditor_decision_values": ["confirm", "override", "needs_discussion"],
            "pending_value": "pending",
            "all_decisions_remain_provisional_until_audited": True,
        },
    }
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(temporary_dir / "manual_duplicate_decisions_audit_sheet.csv", MANUAL_AUDIT_FIELDS, manual_rows)
        write_csv(temporary_dir / "batch_01_screening_decisions_audit_sheet.csv", SCREENING_AUDIT_FIELDS, screening_rows)
        (temporary_dir / "audit_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        readme = (
            "# Paket Audit Keputusan SLR\n\n"
            "Paket ini menyiapkan 14 keputusan duplikat manual dan 50 keputusan title/abstract batch 01 untuk audit. "
            "Tidak ada audit decision dibuat oleh proses ini. Isi `auditor_decision` dengan `confirm`, `override`, atau "
            "`needs_discussion`, lalu lengkapi alasan, auditor, dan tanggal. Semua keputusan tetap provisional sampai audit selesai.\n\n"
            "Batas O03 tetap 200 dari 223 hasil dilaporkan; 23 hasil tidak diambil karena cap dan bukan exclusion.\n"
        )
        (temporary_dir / "README.md").write_text(readme, encoding="utf-8")
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"target_output_directory": str(args.output_dir.resolve()), "target_output_directory_exists": args.output_dir.exists(), "manual_duplicate_decisions_for_audit": 14, "batch_01_screening_decisions_for_audit": 50}, ensure_ascii=False, indent=2))
        return
    output_dir, manifest = prepare_audit_package(output_dir=args.output_dir)
    print(output_dir)
    print(json.dumps({"manual_duplicate_decisions_for_audit": manifest["manual_duplicate_decisions_for_audit"], "batch_01_screening_decisions_for_audit": manifest["batch_01_screening_decisions_for_audit"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
