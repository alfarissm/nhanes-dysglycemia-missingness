"""Apply one documented external title/abstract screening batch to a derived queue.

The source queue and batch records are read only. Decisions are supplied in a
separate CSV, validated against one batch, and written to a new output package.
This script never changes raw exports, PubMed ledgers, or the blank batch files.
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
DEFAULT_QUEUE = DEFAULT_BATCHES_DIR / "cross_source_screening_queue.csv"
VALID_DECISIONS = {"full_text_review", "background_only", "exclude"}
STATUS_BY_DECISION = {
    "full_text_review": "pending_full_text_review",
    "background_only": "background_only",
    "exclude": "exclude",
}
EXTRA_FIELDS = ["title_abstract_screened_on", "title_abstract_review_status"]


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


def load_batch(batches_dir: Path, batch_label: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    manifest_path = batches_dir / "batch_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing batch manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    batch = next((item for item in manifest["batches"] if item["batch"] == batch_label), None)
    if batch is None:
        raise ValueError(f"Unknown batch label: {batch_label}")
    records_path = batches_dir / batch["records_file"]
    _fields, records = read_csv(records_path)
    if len(records) != batch["record_count"]:
        raise ValueError(f"{records_path.name}: expected {batch['record_count']} rows, found {len(records)}")
    ids = [row["screening_record_id"] for row in records]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{records_path.name}: duplicate screening record ID")
    return batch, records


def load_decisions(path: Path, expected_ids: set[str]) -> tuple[list[str], dict[str, dict[str, str]]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing decision file: {path}")
    fields, rows = read_csv(path)
    for required in ("screening_record_id", "assistant_decision", "assistant_reason", "assistant_next_action", "screened_on", "review_status"):
        if required not in fields:
            raise ValueError(f"Decision file lacks required field: {required}")
    by_id = {row["screening_record_id"]: row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError("Decision file has duplicate screening record IDs.")
    if set(by_id) != expected_ids:
        missing = sorted(expected_ids - set(by_id))
        unexpected = sorted(set(by_id) - expected_ids)
        raise ValueError(f"Decision coverage mismatch; missing={missing[:5]}, unexpected={unexpected[:5]}")
    for record_id, decision in by_id.items():
        if decision["assistant_decision"] not in VALID_DECISIONS:
            raise ValueError(f"{record_id}: invalid decision {decision['assistant_decision']!r}")
        if not decision["assistant_reason"].strip() or not decision["assistant_next_action"].strip():
            raise ValueError(f"{record_id}: decision reason and next action are required")
        if not decision["screened_on"].strip() or not decision["review_status"].strip():
            raise ValueError(f"{record_id}: screened_on and review_status are required")
    return fields, by_id


def apply_batch(
    batches_dir: Path,
    queue_path: Path,
    batch_label: str,
    decisions_path: Path,
    output_dir: Path,
) -> tuple[Path, dict[str, Any]]:
    batches_dir, queue_path = batches_dir.resolve(), queue_path.resolve()
    decisions_path, output_dir = decisions_path.resolve(), output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    batch, records = load_batch(batches_dir, batch_label)
    queue_fields, queue = read_csv(queue_path)
    if "screening_record_id" not in queue_fields or "screening_status" not in queue_fields:
        raise ValueError("Queue lacks screening_record_id or screening_status.")
    queue_by_id = {row["screening_record_id"]: row for row in queue}
    if len(queue_by_id) != len(queue):
        raise ValueError("Queue screening record IDs are not unique.")
    expected_ids = {row["screening_record_id"] for row in records}
    if not expected_ids <= set(queue_by_id):
        raise ValueError("Batch record IDs do not all occur in queue.")
    not_pending = [record_id for record_id in expected_ids if queue_by_id[record_id]["screening_status"] != "pending_title_abstract_screening"]
    if not_pending:
        raise ValueError(f"Batch includes records no longer pending: {not_pending[:5]}")
    decision_fields, decisions = load_decisions(decisions_path, expected_ids)
    output_fields = queue_fields + [field for field in EXTRA_FIELDS if field not in queue_fields]
    updated_queue: list[dict[str, str]] = []
    for row in queue:
        record_id = row["screening_record_id"]
        if record_id in decisions:
            decision = decisions[record_id]
            updated = dict(row)
            updated.update(
                {
                    "title_abstract_decision": decision["assistant_decision"],
                    "title_abstract_reason": decision["assistant_reason"],
                    "title_abstract_next_action": decision["assistant_next_action"],
                    "title_abstract_screened_on": decision["screened_on"],
                    "title_abstract_review_status": decision["review_status"],
                    "screening_status": STATUS_BY_DECISION[decision["assistant_decision"]],
                }
            )
            updated_queue.append(updated)
        else:
            unchanged = dict(row)
            unchanged.setdefault("title_abstract_screened_on", "")
            unchanged.setdefault("title_abstract_review_status", "")
            updated_queue.append(unchanged)
    counts = Counter(row["screening_status"] for row in updated_queue)
    decision_counts = Counter(row["assistant_decision"] for row in decisions.values())
    if sum(decision_counts.values()) != batch["record_count"]:
        raise ValueError("Decision count check failed.")
    summary: dict[str, Any] = {
        "run_id": output_dir.name,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "assisted_title_abstract_batch_complete_pending_user_or_supervisor_audit",
        "batch": batch_label,
        "batch_records_screened": batch["record_count"],
        "screening_performed": True,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "input_batch_directory": str(batches_dir),
        "input_queue": str(queue_path),
        "input_hashes": {
            "batch_manifest": sha256(batches_dir / "batch_manifest.json"),
            "batch_records": sha256(batches_dir / batch["records_file"]),
            "queue": sha256(queue_path),
            "decisions": sha256(decisions_path),
        },
        "decision_counts": dict(sorted(decision_counts.items())),
        "queue_records": len(updated_queue),
        "screening_status_counts": dict(sorted(counts.items())),
        "pending_external_title_abstract_screening_remaining": counts["pending_title_abstract_screening"],
        "pending_full_text_review": counts["pending_full_text_review"],
        "outputs": {
            "screened_queue": "cross_source_screening_queue.csv",
            "documented_batch_decisions": f"{batch_label}_assisted_decisions.csv",
        },
    }
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(temporary_dir / "cross_source_screening_queue.csv", output_fields, updated_queue)
        write_csv(temporary_dir / f"{batch_label}_assisted_decisions.csv", decision_fields, list(decisions.values()))
        (temporary_dir / "screening_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        readme = (
            f"# Assisted title/abstract screening — {batch_label}\n\n"
            f"Sebanyak {batch['record_count']} record pada {batch_label} telah diberi keputusan "
            "berbantuan berdasarkan title/abstract. Semua keputusan masih menunggu audit "
            "pengguna/pembimbing. Berkas ini tidak mengubah ekspor mentah, ledger PubMed, "
            "atau antrean batch sumber.\n\n"
            f"Keputusan: {dict(sorted(decision_counts.items()))}. Record yang masih menunggu "
            f"screening eksternal: {counts['pending_title_abstract_screening']}.\n"
        )
        (temporary_dir / "README.md").write_text(readme, encoding="utf-8")
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batches-dir", type=Path, default=DEFAULT_BATCHES_DIR)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output_dir, summary = apply_batch(args.batches_dir, args.queue, args.batch, args.decisions, args.output_dir)
    print(output_dir)
    print(json.dumps({"decision_counts": summary["decision_counts"], "pending_remaining": summary["pending_external_title_abstract_screening_remaining"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
