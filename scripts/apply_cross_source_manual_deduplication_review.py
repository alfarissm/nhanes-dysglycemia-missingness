"""Apply documented manual duplicate decisions to a new derived SLR package.

The deterministic package, raw exports, and historical PubMed ledgers are read
only. A fresh output directory is required; existing output is never replaced.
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
DEFAULT_DETERMINISTIC_DIR = LITERATURE_REVIEW_DIR / "deduplication" / "20261003_cross_source"
DEFAULT_DECISIONS = LITERATURE_REVIEW_DIR / "deduplication" / "manual_duplicate_review_decisions_20261003.csv"
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "deduplication" / "20261003_cross_source_manual_review"
ALLOWED_DECISIONS = {"merge", "retain_distinct", "unresolved"}
SOURCE_PRIORITY = {"PubMed": 0, "Scopus": 1, "IEEE Xplore": 2, "OpenAlex": 3}

POST_LEDGER_FIELDS = [
    "post_manual_group_id",
    "post_manual_canonical_record_id",
    "post_manual_is_canonical",
    "post_manual_deduplication_status",
    "manual_review_resolution",
]
POST_GROUP_FIELDS = [
    "post_manual_group_id",
    "canonical_record_id",
    "canonical_source_database",
    "canonical_title",
    "member_count",
    "deterministic_group_ids",
    "source_databases",
    "search_ids",
    "matching_bases",
    "all_normalized_dois",
    "all_normalized_pmids",
    "member_record_ids",
    "manual_candidate_ids",
    "manual_decisions",
    "manual_review_status",
    "notes",
]


class DisjointSet:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, value: int) -> int:
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, left: int, right: int) -> bool:
        left_root, right_root = self.find(left), self.find(right)
        if left_root == right_root:
            return False
        if self.rank[left_root] < self.rank[right_root]:
            left_root, right_root = right_root, left_root
        self.parent[right_root] = left_root
        if self.rank[left_root] == self.rank[right_root]:
            self.rank[left_root] += 1
        return True


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames or [], list(reader)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def numeric_suffix(value: str) -> int:
    match = re.search(r"(\d+)$", value)
    if not match:
        raise ValueError(f"Identifier lacks numeric suffix: {value}")
    return int(match.group(1))


def metadata_completeness(record: dict[str, str]) -> int:
    fields = ("title", "authors", "year", "journal", "doi", "pmid", "abstract", "article_url", "document_type")
    return sum(bool(record.get(field, "")) for field in fields)


def load_and_validate(deterministic_dir: Path, decisions_path: Path) -> dict[str, Any]:
    paths = {
        "ledger": deterministic_dir / "normalized_source_record_ledger.csv",
        "groups": deterministic_dir / "deterministic_duplicate_groups.csv",
        "queue": deterministic_dir / "manual_duplicate_review_queue.csv",
        "summary": deterministic_dir / "deduplication_summary.json",
        "decisions": decisions_path,
    }
    missing = [name for name, path in paths.items() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing input(s): {', '.join(missing)}")
    ledger_fields, ledger_rows = read_csv(paths["ledger"])
    group_fields, group_rows = read_csv(paths["groups"])
    queue_fields, queue_rows = read_csv(paths["queue"])
    decision_fields, decision_rows = read_csv(paths["decisions"])
    summary = json.loads(paths["summary"].read_text(encoding="utf-8"))
    required_fields = (
        (ledger_fields, "record_id"),
        (ledger_fields, "dedup_group_id"),
        (group_fields, "dedup_group_id"),
        (queue_fields, "candidate_id"),
        (queue_fields, "dedup_group_id_a"),
        (queue_fields, "dedup_group_id_b"),
        (decision_fields, "candidate_id"),
        (decision_fields, "decision"),
    )
    for fields, required in required_fields:
        if required not in fields:
            raise ValueError(f"Required field missing: {required}")
    ledger_by_id = {row["record_id"]: row for row in ledger_rows}
    groups_by_id = {row["dedup_group_id"]: row for row in group_rows}
    queue_by_id = {row["candidate_id"]: row for row in queue_rows}
    decisions_by_id = {row["candidate_id"]: row for row in decision_rows}
    if len(ledger_by_id) != len(ledger_rows) or len(groups_by_id) != len(group_rows):
        raise ValueError("Deterministic record or group IDs are not unique.")
    if len(queue_by_id) != len(queue_rows) or len(decisions_by_id) != len(decision_rows):
        raise ValueError("Manual candidate or decision IDs are not unique.")
    if set(queue_by_id) != set(decisions_by_id):
        raise ValueError("Every manual candidate must have exactly one decision and vice versa.")
    if any(row["decision"] not in ALLOWED_DECISIONS for row in decision_rows):
        raise ValueError("Decision CSV contains an unsupported decision value.")
    for candidate in queue_rows:
        if candidate["dedup_group_id_a"] not in groups_by_id or candidate["dedup_group_id_b"] not in groups_by_id:
            raise ValueError(f"Manual candidate references an unknown deterministic group: {candidate['candidate_id']}")
    if len(ledger_rows) != summary["preflight"]["input_records"]:
        raise ValueError("Deterministic ledger size does not match its summary.")
    if len(group_rows) != summary["unique_after_deterministic_deduplication"]:
        raise ValueError("Deterministic group size does not match its summary.")
    if len(queue_rows) != summary["manual_review"]["candidate_pairs"]:
        raise ValueError("Manual queue size does not match its summary.")
    member_counts = Counter(row["dedup_group_id"] for row in ledger_rows)
    for group_id, group in groups_by_id.items():
        if member_counts[group_id] != int(group["member_count"]):
            raise ValueError(f"Deterministic member count mismatch: {group_id}")
    return {
        "paths": paths,
        "input_hashes": {name: sha256(path) for name, path in paths.items()},
        "ledger_fields": ledger_fields,
        "ledger_rows": ledger_rows,
        "groups_by_id": groups_by_id,
        "queue_by_id": queue_by_id,
        "decision_fields": decision_fields,
        "decision_rows": decision_rows,
        "decisions_by_id": decisions_by_id,
        "summary": summary,
    }


def build_components(context: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], int]:
    group_ids = sorted(context["groups_by_id"], key=numeric_suffix)
    group_index = {group_id: index for index, group_id in enumerate(group_ids)}
    union_find = DisjointSet(len(group_ids))
    candidate_ids_by_group: dict[str, set[str]] = defaultdict(set)
    decisions_by_group: dict[str, set[str]] = defaultdict(set)
    manual_reductions = 0
    for candidate_id, candidate in context["queue_by_id"].items():
        decision = context["decisions_by_id"][candidate_id]["decision"]
        left, right = candidate["dedup_group_id_a"], candidate["dedup_group_id_b"]
        candidate_ids_by_group[left].add(candidate_id)
        candidate_ids_by_group[right].add(candidate_id)
        decisions_by_group[left].add(decision)
        decisions_by_group[right].add(decision)
        if decision == "merge" and union_find.union(group_index[left], group_index[right]):
            manual_reductions += 1
    records_by_group: dict[str, list[dict[str, str]]] = defaultdict(list)
    for record in context["ledger_rows"]:
        records_by_group[record["dedup_group_id"]].append(record)
    group_ids_by_root: dict[int, list[str]] = defaultdict(list)
    for group_id in group_ids:
        group_ids_by_root[union_find.find(group_index[group_id])].append(group_id)
    components: list[dict[str, Any]] = []
    component_by_group: dict[str, dict[str, Any]] = {}
    ordered_group_sets = sorted(group_ids_by_root.values(), key=lambda values: min(numeric_suffix(value) for value in values))
    for position, deterministic_ids in enumerate(ordered_group_sets, start=1):
        deterministic_ids = sorted(deterministic_ids, key=numeric_suffix)
        members = [record for group_id in deterministic_ids for record in records_by_group[group_id]]
        canonical = min(
            members,
            key=lambda record: (
                SOURCE_PRIORITY.get(record["source_database"], 99),
                -metadata_completeness(record),
                record["record_id"],
            ),
        )
        candidate_ids = sorted(
            {candidate_id for group_id in deterministic_ids for candidate_id in candidate_ids_by_group[group_id]},
            key=numeric_suffix,
        )
        decisions = sorted({decision for group_id in deterministic_ids for decision in decisions_by_group[group_id]})
        if "unresolved" in decisions:
            review_status = "unresolved_manual_duplicate_review"
        elif candidate_ids:
            review_status = "assisted_metadata_review_complete_pending_user_or_supervisor_audit"
        else:
            review_status = "no_manual_candidate"
        component = {
            "post_manual_group_id": f"M{position:05d}",
            "deterministic_ids": deterministic_ids,
            "members": members,
            "canonical": canonical,
            "candidate_ids": candidate_ids,
            "decisions": decisions,
            "review_status": review_status,
        }
        components.append(component)
        for group_id in deterministic_ids:
            component_by_group[group_id] = component
    return components, component_by_group, manual_reductions


def make_post_ledger(context: dict[str, Any], component_by_group: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for record in context["ledger_rows"]:
        component = component_by_group[record["dedup_group_id"]]
        canonical = component["canonical"]
        is_canonical = record["record_id"] == canonical["record_id"]
        merged = len(component["deterministic_ids"]) > 1
        resolutions = ";".join(component["decisions"]) or "not_applicable"
        if merged:
            status = "retained_canonical_after_manual_merge" if is_canonical else "manual_duplicate_of_canonical"
        elif "retain_distinct" in component["decisions"]:
            status = "retained_distinct_after_manual_review"
        elif "unresolved" in component["decisions"]:
            status = "pending_unresolved_manual_review"
        else:
            status = record["deduplication_status"]
        row = dict(record)
        row.update(
            {
                "post_manual_group_id": component["post_manual_group_id"],
                "post_manual_canonical_record_id": canonical["record_id"],
                "post_manual_is_canonical": "yes" if is_canonical else "no",
                "post_manual_deduplication_status": status,
                "manual_review_resolution": resolutions,
            }
        )
        rows.append(row)
    return rows


def make_post_groups(context: dict[str, Any], components: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for component in components:
        deterministic_groups = [context["groups_by_id"][group_id] for group_id in component["deterministic_ids"]]
        members = component["members"]
        bases = {
            basis
            for group in deterministic_groups
            for basis in group["matching_bases"].split(";")
            if basis
        }
        if len(component["deterministic_ids"]) > 1:
            bases.add("manual_review_merge")
        if len(component["deterministic_ids"]) > 1:
            notes = "Deterministic groups joined only after documented assisted manual review."
        elif "retain_distinct" in component["decisions"]:
            notes = "Candidate reviewed and retained as a distinct bibliographic report."
        else:
            notes = ""
        rows.append(
            {
                "post_manual_group_id": component["post_manual_group_id"],
                "canonical_record_id": component["canonical"]["record_id"],
                "canonical_source_database": component["canonical"]["source_database"],
                "canonical_title": component["canonical"]["title"],
                "member_count": str(len(members)),
                "deterministic_group_ids": ";".join(component["deterministic_ids"]),
                "source_databases": ";".join(sorted({record["source_database"] for record in members}, key=lambda value: SOURCE_PRIORITY.get(value, 99))),
                "search_ids": ";".join(sorted({record["search_id"] for record in members if record["search_id"]})),
                "matching_bases": ";".join(sorted(bases)),
                "all_normalized_dois": ";".join(sorted({record["doi_normalized"] for record in members if record["doi_normalized"]})),
                "all_normalized_pmids": ";".join(sorted({record["pmid_normalized"] for record in members if record["pmid_normalized"]})),
                "member_record_ids": ";".join(record["record_id"] for record in members),
                "manual_candidate_ids": ";".join(component["candidate_ids"]),
                "manual_decisions": ";".join(component["decisions"]),
                "manual_review_status": component["review_status"],
                "notes": notes,
            }
        )
    return rows


def write_readme(output_dir: Path, summary: dict[str, Any]) -> None:
    decisions = summary["manual_review_decisions"]
    boundary = summary["openalex_o03_retrieval_boundary"]
    text = f"""# Hasil Review Manual Deduplikasi — {summary['run_id']}

Review metadata manual berbantuan selesai pada `{summary['created_at_utc']}` dan
masih menunggu audit pengguna atau pembimbing. Tidak ada screening, retrieval,
appraisal, sintesis, perubahan ekspor mentah, atau perubahan ledger PubMed.

- Kelompok setelah deduplikasi deterministik: `{summary['deterministic_unique_groups']}`.
- Keputusan manual: `{decisions['merge']}` merge, `{decisions['retain_distinct']}` retain distinct, dan `{decisions['unresolved']}` unresolved.
- Pengurangan kelompok aktual akibat merge manual: `{summary['manual_group_reductions']}`.
- Kelompok unik sementara setelah review manual: `{summary['unique_after_manual_review']}`.

`manual_duplicate_review_decisions.csv` menyimpan alasan setiap keputusan.
Gunakan `post_manual_duplicate_groups.csv` sebagai dasar antrean screening
berikutnya, setelah audit bila diperlukan.

OpenAlex O03 tetap menyumbang `{boundary['records_archived']}` dari
`{boundary['reported_hits']}` hasil yang dilaporkan. `{boundary['unarchived_reported_hits']}`
record tidak diambil karena cap `{boundary['retrieval_limit_per_query']}`, bukan
error, duplikat, record disaring, atau eksklusi.
"""
    (output_dir / "README.md").write_text(text, encoding="utf-8")


def apply_manual_review(
    deterministic_dir: Path = DEFAULT_DETERMINISTIC_DIR,
    decisions_path: Path = DEFAULT_DECISIONS,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, dict[str, Any]]:
    deterministic_dir = deterministic_dir.resolve()
    decisions_path = decisions_path.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    context = load_and_validate(deterministic_dir, decisions_path)
    components, component_by_group, manual_reductions = build_components(context)
    ledger_rows = make_post_ledger(context, component_by_group)
    group_rows = make_post_groups(context, components)
    if sum(row["post_manual_is_canonical"] == "yes" for row in ledger_rows) != len(components):
        raise ValueError("Post-manual canonical count failed validation.")
    if sum(int(row["member_count"]) for row in group_rows) != len(ledger_rows):
        raise ValueError("Post-manual group membership failed validation.")
    decision_counts = Counter(row["decision"] for row in context["decision_rows"])
    summary: dict[str, Any] = {
        "run_id": output_dir.name,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "assisted_manual_duplicate_review_complete_pending_user_or_supervisor_audit",
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "screening_performed": False,
        "input_deterministic_package": str(deterministic_dir),
        "input_hashes": context["input_hashes"],
        "input_records": len(context["ledger_rows"]),
        "deterministic_unique_groups": len(context["groups_by_id"]),
        "manual_review_decisions": {
            "candidate_pairs": len(context["decision_rows"]),
            "merge": decision_counts["merge"],
            "retain_distinct": decision_counts["retain_distinct"],
            "unresolved": decision_counts["unresolved"],
            "review_status": "assisted_metadata_review_pending_user_or_supervisor_audit",
        },
        "manual_group_reductions": manual_reductions,
        "unique_after_manual_review": len(components),
        "openalex_o03_retrieval_boundary": context["summary"]["openalex_o03_retrieval_boundary"],
        "outputs": {
            "manual_decisions": "manual_duplicate_review_decisions.csv",
            "post_manual_ledger": "post_manual_deduplication_ledger.csv",
            "post_manual_groups": "post_manual_duplicate_groups.csv",
            "readme": "README.md",
        },
    }
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(temporary_dir / "manual_duplicate_review_decisions.csv", context["decision_fields"], context["decision_rows"])
        write_csv(temporary_dir / "post_manual_deduplication_ledger.csv", context["ledger_fields"] + POST_LEDGER_FIELDS, ledger_rows)
        write_csv(temporary_dir / "post_manual_duplicate_groups.csv", POST_GROUP_FIELDS, group_rows)
        (temporary_dir / "post_manual_deduplication_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        write_readme(temporary_dir, summary)
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, summary


def preflight_summary(deterministic_dir: Path, decisions_path: Path, output_dir: Path) -> dict[str, Any]:
    context = load_and_validate(deterministic_dir.resolve(), decisions_path.resolve())
    counts = Counter(row["decision"] for row in context["decision_rows"])
    return {
        "deterministic_input_records": len(context["ledger_rows"]),
        "deterministic_groups": len(context["groups_by_id"]),
        "manual_candidates": len(context["queue_by_id"]),
        "decision_counts": dict(sorted(counts.items())),
        "target_output_directory": str(output_dir.resolve()),
        "target_output_directory_exists": output_dir.exists(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deterministic-dir", type=Path, default=DEFAULT_DETERMINISTIC_DIR)
    parser.add_argument("--decisions", type=Path, default=DEFAULT_DECISIONS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true", help="Write a new post-manual-review package.")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps(preflight_summary(args.deterministic_dir, args.decisions, args.output_dir), ensure_ascii=False, indent=2))
        return
    output_dir, summary = apply_manual_review(args.deterministic_dir, args.decisions, args.output_dir)
    print(output_dir)
    print(json.dumps({"unique_after_manual_review": summary["unique_after_manual_review"], "manual_group_reductions": summary["manual_group_reductions"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
