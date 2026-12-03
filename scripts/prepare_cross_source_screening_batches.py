"""Prepare non-overlapping external title/abstract screening batches.

Inputs are the read-only post-manual-review deduplication artifacts. This script
only creates a new queue and blank decision templates; it makes no decisions.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]

LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_INPUT_DIR = LITERATURE_REVIEW_DIR / "deduplication" / "20261003_cross_source_manual_review"
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "screening_batches" / "20261003_cross_source_manual_review"

QUEUE_FIELDS = [
    "screening_record_id", "canonical_record_id", "screening_metadata_record_id",
    "source_databases", "source_record_count", "search_ids", "title", "authors",
    "year", "journal", "doi", "pmid", "abstract", "article_url", "document_type",
    "existing_pubmed_status", "existing_pubmed_record_id",
    "existing_pubmed_title_abstract_decision", "existing_pubmed_full_text_decision",
    "manual_review_status", "screening_status", "title_abstract_decision",
    "title_abstract_reason", "title_abstract_next_action", "deduplication_provenance", "notes",
]
BATCH_RECORD_FIELDS = [
    "screening_record_id", "canonical_record_id", "screening_metadata_record_id",
    "source_databases", "source_record_count", "search_ids", "title", "authors",
    "year", "journal", "doi", "pmid", "abstract", "article_url", "document_type",
    "manual_review_status", "deduplication_provenance", "notes",
]
DECISION_FIELDS = [
    "screening_record_id", "assistant_decision", "assistant_reason",
    "assistant_next_action", "screened_on", "review_status",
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


def numeric_suffix(value: str) -> int:
    match = re.search(r"(\d+)$", value)
    if not match:
        raise ValueError(f"Identifier lacks numeric suffix: {value}")
    return int(match.group(1))


def completeness(record: dict[str, str]) -> int:
    return sum(bool(record.get(name, "")) for name in (
        "title", "authors", "year", "journal", "doi", "pmid", "abstract", "article_url", "document_type"
    ))


def load_inputs(input_dir: Path) -> dict[str, Any]:
    paths = {
        "ledger": input_dir / "post_manual_deduplication_ledger.csv",
        "groups": input_dir / "post_manual_duplicate_groups.csv",
        "summary": input_dir / "post_manual_deduplication_summary.json",
        "decisions": input_dir / "manual_duplicate_review_decisions.csv",
    }
    missing = [name for name, path in paths.items() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing post-manual-review input(s): {', '.join(missing)}")
    ledger_fields, ledger = read_csv(paths["ledger"])
    group_fields, groups = read_csv(paths["groups"])
    _decision_fields, decisions = read_csv(paths["decisions"])
    summary = json.loads(paths["summary"].read_text(encoding="utf-8"))
    for field, fields in (("post_manual_group_id", ledger_fields), ("post_manual_is_canonical", ledger_fields), ("post_manual_group_id", group_fields)):
        if field not in fields:
            raise ValueError(f"Required input field missing: {field}")
    groups_by_id = {row["post_manual_group_id"]: row for row in groups}
    if len(groups_by_id) != len(groups) or len(ledger) != summary["input_records"]:
        raise ValueError("Post-manual group or ledger integrity check failed.")
    if len(groups) != summary["unique_after_manual_review"] or len(decisions) != summary["manual_review_decisions"]["candidate_pairs"]:
        raise ValueError("Post-manual summary count check failed.")
    records_by_group: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in ledger:
        group_id = row["post_manual_group_id"]
        if group_id not in groups_by_id:
            raise ValueError(f"Unknown group in ledger: {group_id}")
        records_by_group[group_id].append(row)
    for group_id, group in groups_by_id.items():
        members = records_by_group[group_id]
        if len(members) != int(group["member_count"]):
            raise ValueError(f"Member count mismatch: {group_id}")
        if sum(row["post_manual_is_canonical"] == "yes" for row in members) != 1:
            raise ValueError(f"Group does not have exactly one canonical record: {group_id}")
    return {
        "paths": paths,
        "hashes": {name: sha256(path) for name, path in paths.items()},
        "ledger": ledger,
        "groups": groups_by_id,
        "records": records_by_group,
        "summary": summary,
    }


def make_queue(context: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, str]], Counter[str]]:
    queue: list[dict[str, str]] = []
    pending: list[dict[str, str]] = []
    statuses: Counter[str] = Counter()
    for group_id in sorted(context["groups"], key=numeric_suffix):
        group = context["groups"][group_id]
        members = context["records"][group_id]
        canonical = next(row for row in members if row["post_manual_is_canonical"] == "yes")
        metadata = max(members, key=lambda row: (completeness(row), row["record_id"] == canonical["record_id"], row["record_id"]))
        pubmed = [row for row in members if row.get("existing_pubmed_status", "")]
        inherited_statuses = {row["existing_pubmed_status"] for row in pubmed}
        if len(inherited_statuses) > 1:
            raise ValueError(f"Conflicting inherited PubMed status: {group_id}")
        if pubmed:
            inherited = pubmed[0]
            status = f"inherited_pubmed_{inherited['existing_pubmed_status']}"
            decision = inherited.get("existing_pubmed_title_abstract_decision", "")
            reason = "Inherited only as provenance from the reconciled PubMed ledger; no external rescreening performed."
            next_action = "retain_pubmed_provenance"
        else:
            inherited = {}
            status, decision, reason, next_action = "pending_title_abstract_screening", "", "", "screen_title_abstract"
        row = {
            "screening_record_id": group_id,
            "canonical_record_id": canonical["record_id"],
            "screening_metadata_record_id": metadata["record_id"],
            "source_databases": group["source_databases"],
            "source_record_count": group["member_count"],
            "search_ids": group["search_ids"],
            "title": metadata["title"], "authors": metadata["authors"], "year": metadata["year"],
            "journal": metadata["journal"], "doi": metadata["doi"], "pmid": metadata["pmid"],
            "abstract": metadata["abstract"], "article_url": metadata["article_url"], "document_type": metadata["document_type"],
            "existing_pubmed_status": inherited.get("existing_pubmed_status", ""),
            "existing_pubmed_record_id": inherited.get("existing_pubmed_record_id", ""),
            "existing_pubmed_title_abstract_decision": inherited.get("existing_pubmed_title_abstract_decision", ""),
            "existing_pubmed_full_text_decision": inherited.get("existing_pubmed_full_text_decision", ""),
            "manual_review_status": group["manual_review_status"],
            "screening_status": status,
            "title_abstract_decision": decision,
            "title_abstract_reason": reason,
            "title_abstract_next_action": next_action,
            "deduplication_provenance": group["deterministic_group_ids"],
            "notes": group["notes"],
        }
        queue.append(row)
        statuses[status] += 1
        if status == "pending_title_abstract_screening":
            pending.append(row)
    return queue, pending, statuses


def write_readme(output_dir: Path, manifest: dict[str, Any]) -> None:
    text = f"""# Batch Screening Lintas-Sumber — {manifest['run_id']}

Antrean dan batch title/abstract telah disiapkan pada `{manifest['created_at_utc']}`.
Tidak ada keputusan screening dibuat oleh proses ini. Audit pengguna/pembimbing
atas keputusan deduplikasi manual tetap tertunda.

- Kelompok pascareview: `{manifest['post_manual_groups']}`.
- Kelompok yang mewarisi provenance keputusan PubMed: `{manifest['inherited_pubmed_groups']}`.
- Record eksternal menunggu title/abstract screening: `{manifest['pending_external_title_abstract_screening']}`.
- Batch non-overlap: `{manifest['batch_count']}` dengan ukuran maksimal `{manifest['batch_size']}`.

Gunakan `cross_source_screening_queue.csv` sebagai ledger awal dan pasangan
`batch_XX_records.csv` / `batch_XX_decisions.csv` untuk screening. Jangan ubah
ekspor mentah, ledger PubMed historis, atau paket deduplikasi sebelumnya.
"""
    (output_dir / "README.md").write_text(text, encoding="utf-8")


def prepare_batches(input_dir: Path = DEFAULT_INPUT_DIR, output_dir: Path = DEFAULT_OUTPUT_DIR, batch_size: int = 50) -> tuple[Path, dict[str, Any]]:
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    input_dir, output_dir = input_dir.resolve(), output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    context = load_inputs(input_dir)
    queue, pending, statuses = make_queue(context)
    inherited = sum(count for status, count in statuses.items() if status.startswith("inherited_pubmed_"))
    if len(queue) != len(context["groups"]) or inherited + len(pending) != len(queue):
        raise ValueError("Screening queue count integrity check failed.")
    batches = [pending[start : start + batch_size] for start in range(0, len(pending), batch_size)]
    manifest: dict[str, Any] = {
        "run_id": output_dir.name,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "screening_queue_and_batches_prepared_no_screening_decisions",
        "screening_performed": False,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "input_post_manual_package": str(input_dir),
        "input_hashes": context["hashes"],
        "post_manual_groups": len(context["groups"]),
        "inherited_pubmed_groups": inherited,
        "pending_external_title_abstract_screening": len(pending),
        "screening_status_counts": dict(sorted(statuses.items())),
        "batch_size": batch_size,
        "batch_count": len(batches),
        "openalex_o03_retrieval_boundary": context["summary"]["openalex_o03_retrieval_boundary"],
    }
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(temporary_dir / "cross_source_screening_queue.csv", QUEUE_FIELDS, queue)
        manifest["batches"] = []
        for number, batch in enumerate(batches, start=1):
            label = f"batch_{number:02d}"
            records_file, decisions_file = f"{label}_records.csv", f"{label}_decisions.csv"
            write_csv(temporary_dir / records_file, BATCH_RECORD_FIELDS, batch)
            write_csv(temporary_dir / decisions_file, DECISION_FIELDS, [
                {"screening_record_id": row["screening_record_id"], "assistant_decision": "pending", "assistant_reason": "", "assistant_next_action": "", "screened_on": "", "review_status": "assisted_first_pass_pending"}
                for row in batch
            ])
            manifest["batches"].append({"batch": label, "record_count": len(batch), "records_file": records_file, "decisions_file": decisions_file, "first_screening_record_id": batch[0]["screening_record_id"], "last_screening_record_id": batch[-1]["screening_record_id"]})
        (temporary_dir / "batch_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_readme(temporary_dir, manifest)
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        context = load_inputs(args.input_dir.resolve())
        _queue, pending, statuses = make_queue(context)
        print(json.dumps({"post_manual_groups": len(context["groups"]), "pending_external_title_abstract_screening": len(pending), "screening_status_counts": dict(sorted(statuses.items())), "target_output_directory": str(args.output_dir.resolve()), "target_output_directory_exists": args.output_dir.exists()}, ensure_ascii=False, indent=2))
        return
    output_dir, manifest = prepare_batches(args.input_dir, args.output_dir, args.batch_size)
    print(output_dir)
    print(json.dumps({"pending_external_title_abstract_screening": manifest["pending_external_title_abstract_screening"], "batch_count": manifest["batch_count"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
