"""Build a non-destructive deterministic cross-source SLR deduplication package.

The script reads only the inputs registered in the dated input manifest. It
validates hashes and record counts before writing a new derived-output folder;
it never edits raw exports or the historical PubMed screening ledger.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from typing import Any
from urllib.parse import unquote


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]

LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_INPUT_MANIFEST = LITERATURE_REVIEW_DIR / "cross_source_deduplication_input_manifest_20261003.json"

SOURCE_PRIORITY = {
    "PubMed": 0,
    "Scopus": 1,
    "IEEE Xplore": 2,
    "OpenAlex": 3,
}

SOURCE_RECORD_FIELDS = [
    "record_id",
    "source_database",
    "search_id",
    "source_file",
    "source_position_or_work_id",
    "source_sha256",
    "source_record_id",
    "title",
    "authors",
    "year",
    "journal",
    "doi",
    "pmid",
    "abstract",
    "article_url",
    "document_type",
    "existing_pubmed_status",
    "existing_pubmed_record_id",
    "existing_pubmed_title_abstract_decision",
    "existing_pubmed_full_text_decision",
    "notes",
]

LEDGER_FIELDS = SOURCE_RECORD_FIELDS + [
    "title_normalized",
    "doi_normalized",
    "pmid_normalized",
    "dedup_group_id",
    "canonical_record_id",
    "is_canonical",
    "deduplication_basis",
    "deduplication_status",
    "manual_review_status",
]

GROUP_FIELDS = [
    "dedup_group_id",
    "canonical_record_id",
    "canonical_source_database",
    "canonical_title",
    "member_count",
    "source_databases",
    "search_ids",
    "matching_bases",
    "all_normalized_dois",
    "all_normalized_pmids",
    "member_record_ids",
    "existing_pubmed_statuses",
    "manual_review_status",
    "notes",
]

MANUAL_REVIEW_FIELDS = [
    "candidate_id",
    "candidate_types",
    "match_bases",
    "identifier_conflicts",
    "candidate_details",
    "dedup_group_id_a",
    "dedup_group_id_b",
    "same_deterministic_group",
    "record_id_a",
    "source_database_a",
    "search_id_a",
    "year_a",
    "title_a",
    "doi_a",
    "pmid_a",
    "record_id_b",
    "source_database_b",
    "search_id_b",
    "year_b",
    "title_b",
    "doi_b",
    "pmid_b",
    "title_similarity",
    "token_jaccard",
    "year_difference",
    "initial_recommendation",
    "review_decision",
    "review_notes",
]

TITLE_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "using",
    "with",
}


class DisjointSet:
    """Small union-find implementation for deterministic record components."""

    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, item: int) -> int:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left: int, right: int) -> bool:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return False
        if self.rank[left_root] < self.rank[right_root]:
            left_root, right_root = right_root, left_root
        self.parent[right_root] = left_root
        if self.rank[left_root] == self.rank[right_root]:
            self.rank[left_root] += 1
        return True


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def count_records(path: Path) -> int:
    if path.suffix.lower() == ".json":
        payload = read_json(path)
        results = payload.get("results")
        if not isinstance(results, list):
            raise ValueError(f"OpenAlex response has no list-valued results field: {path}")
        return len(results)
    return len(read_csv(path))


def as_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def normalize_doi(value: Any) -> str:
    doi = unquote(as_text(value)).casefold()
    if not doi:
        return ""
    doi = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", doi)
    doi = re.sub(r"^doi\s*:\s*", "", doi)
    doi = doi.strip().rstrip(".,;")
    return doi if doi.startswith("10.") else ""


def normalize_pmid(value: Any) -> str:
    pmid = as_text(value)
    if not pmid:
        return ""
    if re.fullmatch(r"\d+", pmid):
        return pmid
    match = re.search(r"pubmed(?:\.ncbi\.nlm\.nih\.gov)?/([0-9]+)", pmid, flags=re.IGNORECASE)
    if match:
        return match.group(1)
    match = re.fullmatch(r"(?:pmid\s*:\s*)?([0-9]+)", pmid, flags=re.IGNORECASE)
    return match.group(1) if match else ""


def normalize_title(value: Any) -> str:
    text = unicodedata.normalize("NFKD", as_text(value)).casefold()
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^\w]+", "", text, flags=re.UNICODE)


def title_tokens(value: Any) -> set[str]:
    text = unicodedata.normalize("NFKD", as_text(value)).casefold()
    text = "".join(character for character in text if not unicodedata.combining(character))
    tokens = set(re.findall(r"[^\W_]+", text, flags=re.UNICODE))
    return {token for token in tokens if len(token) >= 4 and token not in TITLE_STOPWORDS}


def parse_year(value: Any) -> int | None:
    match = re.search(r"\b(18|19|20)\d{2}\b", as_text(value))
    return int(match.group(0)) if match else None


def jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def nested_value(value: Any, *keys: str) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def reconstruct_openalex_abstract(inverted_index: Any) -> str:
    if not isinstance(inverted_index, dict):
        return ""
    words_by_position: dict[int, str] = {}
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for position in positions:
            if isinstance(position, int) and position not in words_by_position:
                words_by_position[position] = str(word)
    return " ".join(words_by_position[position] for position in sorted(words_by_position))


def openalex_authors(work: dict[str, Any]) -> str:
    names: list[str] = []
    for authorship in work.get("authorships", []):
        name = nested_value(authorship, "author", "display_name")
        if name:
            names.append(as_text(name))
    return "; ".join(names)


def openalex_journal(work: dict[str, Any]) -> str:
    for location_key in ("primary_location", "best_oa_location"):
        name = nested_value(work, location_key, "source", "display_name")
        if name:
            return as_text(name)
    for location in work.get("locations", []):
        name = nested_value(location, "source", "display_name")
        if name:
            return as_text(name)
    return ""


def openalex_article_url(work: dict[str, Any]) -> str:
    for value in (
        work.get("doi"),
        nested_value(work, "primary_location", "landing_page_url"),
        nested_value(work, "best_oa_location", "landing_page_url"),
        work.get("id"),
    ):
        if value:
            return as_text(value)
    return ""


def empty_source_record() -> dict[str, str]:
    return {field: "" for field in SOURCE_RECORD_FIELDS}


def make_record(
    *,
    record_id: str,
    source_database: str,
    search_id: str,
    source_file: str,
    source_sha256: str,
    source_position_or_work_id: str,
    source_record_id: str,
    title: Any,
    authors: Any = "",
    year: Any = "",
    journal: Any = "",
    doi: Any = "",
    pmid: Any = "",
    abstract: Any = "",
    article_url: Any = "",
    document_type: Any = "",
    existing_pubmed_status: Any = "",
    existing_pubmed_record_id: Any = "",
    existing_pubmed_title_abstract_decision: Any = "",
    existing_pubmed_full_text_decision: Any = "",
    notes: Any = "",
) -> dict[str, Any]:
    record = empty_source_record()
    record.update(
        {
            "record_id": as_text(record_id),
            "source_database": as_text(source_database),
            "search_id": as_text(search_id),
            "source_file": as_text(source_file),
            "source_position_or_work_id": as_text(source_position_or_work_id),
            "source_sha256": as_text(source_sha256),
            "source_record_id": as_text(source_record_id),
            "title": as_text(title),
            "authors": as_text(authors),
            "year": as_text(year),
            "journal": as_text(journal),
            "doi": as_text(doi),
            "pmid": as_text(pmid),
            "abstract": as_text(abstract),
            "article_url": as_text(article_url),
            "document_type": as_text(document_type),
            "existing_pubmed_status": as_text(existing_pubmed_status),
            "existing_pubmed_record_id": as_text(existing_pubmed_record_id),
            "existing_pubmed_title_abstract_decision": as_text(existing_pubmed_title_abstract_decision),
            "existing_pubmed_full_text_decision": as_text(existing_pubmed_full_text_decision),
            "notes": as_text(notes),
        }
    )
    record["title_normalized"] = normalize_title(record["title"])
    record["doi_normalized"] = normalize_doi(record["doi"])
    record["pmid_normalized"] = normalize_pmid(record["pmid"])
    record["_title_tokens"] = title_tokens(record["title"])
    return record


def validate_inputs(
    manifest_path: Path,
    manifest: dict[str, Any],
) -> tuple[Path, list[dict[str, Any]]]:
    literature_dir = manifest_path.parent
    validated: list[dict[str, Any]] = []
    for item in manifest["inputs"]:
        file_key = "raw_record_file" if "raw_record_file" in item else "file"
        hash_key = "raw_record_sha256" if "raw_record_sha256" in item else "sha256"
        relative_file = Path(item[file_key])
        if relative_file.is_absolute() or ".." in relative_file.parts:
            raise ValueError(f"Input path must be relative to literature_review: {relative_file}")
        path = literature_dir / relative_file
        if not path.exists():
            raise FileNotFoundError(f"Registered input is missing: {path}")
        expected_hash = item[hash_key]
        observed_hash = sha256(path)
        if observed_hash != expected_hash:
            raise ValueError(f"SHA-256 mismatch for {path}: {observed_hash} != {expected_hash}")
        expected_count = int(item.get("records", item.get("records_archived")))
        observed_count = count_records(path)
        if observed_count != expected_count:
            raise ValueError(f"Record-count mismatch for {path}: {observed_count} != {expected_count}")
        validation = {
            "database": item["database"],
            "search_id": item.get("search_id", ";".join(item.get("search_ids", []))),
            "file": relative_file.as_posix(),
            "sha256": observed_hash,
            "record_count": observed_count,
            "item": item,
            "path": path,
        }
        if "decision_provenance_file" in item:
            decision_path = literature_dir / item["decision_provenance_file"]
            if not decision_path.exists():
                raise FileNotFoundError(f"PubMed decision provenance is missing: {decision_path}")
            decision_hash = sha256(decision_path)
            if decision_hash != item["decision_provenance_sha256"]:
                raise ValueError(f"SHA-256 mismatch for PubMed decision provenance: {decision_path}")
            decision_count = count_records(decision_path)
            if decision_count != expected_count:
                raise ValueError(
                    f"Record-count mismatch for PubMed decision provenance: {decision_count} != {expected_count}"
                )
            validation["decision_provenance"] = {
                "file": item["decision_provenance_file"],
                "sha256": decision_hash,
                "record_count": decision_count,
                "path": decision_path,
            }
        validated.append(validation)
    expected_total = int(manifest["expected_input_record_count"])
    observed_total = sum(entry["record_count"] for entry in validated)
    if observed_total != expected_total:
        raise ValueError(f"Registered input total mismatch: {observed_total} != {expected_total}")
    for relative_path in manifest.get("source_manifests", []):
        source_manifest = literature_dir / relative_path
        if not source_manifest.exists():
            raise FileNotFoundError(f"Referenced source manifest is missing: {source_manifest}")
    return literature_dir, validated


def load_pubmed_records(validation: dict[str, Any]) -> list[dict[str, Any]]:
    item = validation["item"]
    decisions = {
        row["pmid"]: row
        for row in read_csv(validation["decision_provenance"]["path"])
        if row.get("pmid")
    }
    records: list[dict[str, Any]] = []
    for position, row in enumerate(read_csv(validation["path"]), start=1):
        pmid = as_text(row.get("pmid"))
        decision = decisions.get(pmid, {})
        records.append(
            make_record(
                record_id=f"PubMed-PMID-{pmid or position}",
                source_database="PubMed",
                search_id=row.get("search_ids", ""),
                source_file=validation["file"],
                source_sha256=validation["sha256"],
                source_position_or_work_id=f"row-{position};PMID-{pmid}",
                source_record_id=f"PMID-{pmid or position}",
                title=row.get("title"),
                authors=row.get("authors"),
                year=row.get("year"),
                journal=row.get("journal"),
                doi=row.get("doi"),
                pmid=pmid,
                abstract=row.get("abstract"),
                article_url=row.get("article_url"),
                document_type=row.get("publication_types"),
                existing_pubmed_status=decision.get("current_status"),
                existing_pubmed_record_id=decision.get("record_id"),
                existing_pubmed_title_abstract_decision=decision.get("title_abstract_decision"),
                existing_pubmed_full_text_decision=decision.get("full_text_decision"),
                notes="PubMed input was already PMID-deduplicated across P01-P04 before cross-source processing.",
            )
        )
    return records


def load_scopus_records(validation: dict[str, Any]) -> list[dict[str, Any]]:
    item = validation["item"]
    records: list[dict[str, Any]] = []
    for position, row in enumerate(read_csv(validation["path"]), start=1):
        eid = as_text(row.get("EID"))
        source_record_id = eid or f"row-{position}"
        records.append(
            make_record(
                record_id=f"Scopus-{item['search_id']}-{position:04d}",
                source_database="Scopus",
                search_id=item["search_id"],
                source_file=validation["file"],
                source_sha256=validation["sha256"],
                source_position_or_work_id=f"row-{position};EID={eid}" if eid else f"row-{position}",
                source_record_id=source_record_id,
                title=row.get("Title"),
                authors=row.get("Authors"),
                year=row.get("Year"),
                journal=row.get("Source title"),
                doi=row.get("DOI"),
                pmid=row.get("PubMed ID"),
                abstract=row.get("Abstract"),
                article_url=row.get("Link"),
                document_type=row.get("Document Type"),
            )
        )
    return records


def load_ieee_records(validation: dict[str, Any]) -> list[dict[str, Any]]:
    item = validation["item"]
    records: list[dict[str, Any]] = []
    for position, row in enumerate(read_csv(validation["path"]), start=1):
        document_identifier = as_text(row.get("Document Identifier"))
        note = ""
        if document_identifier:
            note = (
                "IEEE Document Identifier is retained as metadata only; it is not used as a unique record identifier. "
                f"value={document_identifier}"
            )
        records.append(
            make_record(
                record_id=f"IEEE-{item['search_id']}-{Path(validation['file']).stem}-{position:04d}",
                source_database="IEEE Xplore",
                search_id=item["search_id"],
                source_file=validation["file"],
                source_sha256=validation["sha256"],
                source_position_or_work_id=f"row-{position}",
                source_record_id=f"row-{position}",
                title=row.get("Document Title"),
                authors=row.get("Authors"),
                year=row.get("Publication Year"),
                journal=row.get("Publication Title"),
                doi=row.get("DOI"),
                abstract=row.get("Abstract"),
                article_url=row.get("PDF Link"),
                document_type="",
                notes=note,
            )
        )
    return records


def load_openalex_records(validation: dict[str, Any]) -> list[dict[str, Any]]:
    item = validation["item"]
    payload = read_json(validation["path"])
    records: list[dict[str, Any]] = []
    for position, work in enumerate(payload["results"], start=1):
        if not isinstance(work, dict):
            raise ValueError(f"OpenAlex result {position} is not an object in {validation['path']}")
        work_id = as_text(work.get("id"))
        work_short_id = work_id.rsplit("/", maxsplit=1)[-1] if work_id else f"result-{position}"
        pmid = nested_value(work, "ids", "pmid")
        records.append(
            make_record(
                record_id=f"OpenAlex-{item['search_id']}-{position:04d}-{work_short_id}",
                source_database="OpenAlex",
                search_id=item["search_id"],
                source_file=validation["file"],
                source_sha256=validation["sha256"],
                source_position_or_work_id=f"result-{position};work={work_id}",
                source_record_id=work_id or f"result-{position}",
                title=work.get("title") or work.get("display_name"),
                authors=openalex_authors(work),
                year=work.get("publication_year"),
                journal=openalex_journal(work),
                doi=work.get("doi"),
                pmid=pmid,
                abstract=reconstruct_openalex_abstract(work.get("abstract_inverted_index")),
                article_url=openalex_article_url(work),
                document_type=work.get("type"),
                notes=f"OpenAlex work ID: {work_id}" if work_id else "",
            )
        )
    return records


def load_records(validated: list[dict[str, Any]], expected_total: int) -> list[dict[str, Any]]:
    all_records: list[dict[str, Any]] = []
    loaders = {
        "PubMed": load_pubmed_records,
        "Scopus": load_scopus_records,
        "IEEE Xplore": load_ieee_records,
        "OpenAlex": load_openalex_records,
    }
    for validation in validated:
        database = validation["database"]
        if database not in loaders:
            raise ValueError(f"No input reader for database: {database}")
        records = loaders[database](validation)
        if len(records) != validation["record_count"]:
            raise ValueError(
                f"Reader count mismatch for {validation['file']}: {len(records)} != {validation['record_count']}"
            )
        all_records.extend(records)
    if len(all_records) != expected_total:
        raise ValueError(f"Loaded source records mismatch: {len(all_records)} != {expected_total}")
    record_ids = [record["record_id"] for record in all_records]
    if len(record_ids) != len(set(record_ids)):
        raise ValueError("Generated record IDs are not unique.")
    return all_records


def records_by_value(records: list[dict[str, Any]], field: str) -> dict[str, list[int]]:
    groups: dict[str, list[int]] = defaultdict(list)
    for index, record in enumerate(records):
        value = record[field]
        if value:
            groups[value].append(index)
    return groups


def merge_identifier_groups(
    groups: dict[str, list[int]],
    union_find: DisjointSet,
    basis: str,
    merge_edges: list[tuple[int, int, str, str]],
) -> None:
    for value, indices in groups.items():
        if len(indices) < 2:
            continue
        anchor = indices[0]
        for index in indices[1:]:
            if union_find.union(anchor, index):
                merge_edges.append((anchor, index, basis, value))


def add_candidate(
    candidates: dict[tuple[int, int], dict[str, Any]],
    left: int,
    right: int,
    *,
    candidate_type: str,
    match_basis: str,
    identifier_conflict: str = "",
    detail: str = "",
    title_similarity: float | None = None,
    token_jaccard: float | None = None,
) -> None:
    if left == right:
        return
    left, right = sorted((left, right))
    candidate = candidates.setdefault(
        (left, right),
        {
            "left": left,
            "right": right,
            "candidate_types": set(),
            "match_bases": set(),
            "identifier_conflicts": set(),
            "details": set(),
            "title_similarity": None,
            "token_jaccard": None,
        },
    )
    candidate["candidate_types"].add(candidate_type)
    candidate["match_bases"].add(match_basis)
    if identifier_conflict:
        candidate["identifier_conflicts"].add(identifier_conflict)
    if detail:
        candidate["details"].add(detail)
    if title_similarity is not None:
        candidate["title_similarity"] = max(candidate["title_similarity"] or 0.0, title_similarity)
    if token_jaccard is not None:
        candidate["token_jaccard"] = max(candidate["token_jaccard"] or 0.0, token_jaccard)


def add_identifier_conflict_candidates(
    groups: dict[str, list[int]],
    records: list[dict[str, Any]],
    *,
    shared_field: str,
    conflicting_field: str,
    candidate_type: str,
    candidates: dict[tuple[int, int], dict[str, Any]],
) -> None:
    for shared_value, indices in groups.items():
        by_conflicting_value: dict[str, int] = {}
        for index in indices:
            conflicting_value = records[index][conflicting_field]
            if conflicting_value:
                by_conflicting_value.setdefault(conflicting_value, index)
        if len(by_conflicting_value) < 2:
            continue
        for left, right in combinations(by_conflicting_value.values(), 2):
            add_candidate(
                candidates,
                left,
                right,
                candidate_type=candidate_type,
                match_basis=f"shared_{shared_field}",
                identifier_conflict=f"conflicting_{conflicting_field}",
                detail=f"shared {shared_field}={shared_value}",
            )


def component_representatives(indices: list[int], union_find: DisjointSet) -> list[int]:
    representative_by_root: dict[int, int] = {}
    for index in indices:
        representative_by_root.setdefault(union_find.find(index), index)
    return list(representative_by_root.values())


def add_exact_title_conflict_candidates(
    title_groups: dict[str, list[int]],
    records: list[dict[str, Any]],
    union_find: DisjointSet,
    candidates: dict[tuple[int, int], dict[str, Any]],
) -> None:
    for normalized_title, indices in title_groups.items():
        if len(indices) < 2:
            continue
        doi_values = {records[index]["doi_normalized"] for index in indices if records[index]["doi_normalized"]}
        pmid_values = {records[index]["pmid_normalized"] for index in indices if records[index]["pmid_normalized"]}
        conflicts: list[str] = []
        if len(doi_values) > 1:
            conflicts.append("conflicting_doi_normalized")
        if len(pmid_values) > 1:
            conflicts.append("conflicting_pmid_normalized")
        if not conflicts:
            continue
        representatives = component_representatives(indices, union_find)
        for left, right in combinations(representatives, 2):
            add_candidate(
                candidates,
                left,
                right,
                candidate_type="exact_normalized_title_identifier_conflict",
                match_basis="exact_normalized_title",
                identifier_conflict=";".join(conflicts),
                detail=f"normalized_title={normalized_title}",
                title_similarity=1.0,
                token_jaccard=1.0,
            )


def metadata_completeness(record: dict[str, Any]) -> int:
    return sum(
        bool(record[field])
        for field in ("title", "authors", "year", "journal", "doi", "pmid", "abstract", "article_url", "document_type")
    )


def build_components(
    records: list[dict[str, Any]],
    union_find: DisjointSet,
    merge_edges: list[tuple[int, int, str, str]],
) -> tuple[list[dict[str, Any]], dict[int, str], dict[int, dict[str, Any]]]:
    by_root: dict[int, list[int]] = defaultdict(list)
    for index in range(len(records)):
        by_root[union_find.find(index)].append(index)
    bases_by_root: dict[int, set[str]] = defaultdict(set)
    for left, _right, basis, _value in merge_edges:
        bases_by_root[union_find.find(left)].add(basis)

    components: list[dict[str, Any]] = []
    group_id_by_index: dict[int, str] = {}
    component_by_index: dict[int, dict[str, Any]] = {}
    for number, (_root, indices) in enumerate(sorted(by_root.items(), key=lambda item: min(item[1])), start=1):
        indices = sorted(indices)
        root = union_find.find(indices[0])
        canonical_index = min(
            indices,
            key=lambda index: (
                SOURCE_PRIORITY.get(records[index]["source_database"], 99),
                -metadata_completeness(records[index]),
                records[index]["record_id"],
            ),
        )
        group_id = f"D{number:05d}"
        bases = sorted(bases_by_root[root]) or ["unique"]
        component = {
            "group_id": group_id,
            "indices": indices,
            "canonical_index": canonical_index,
            "bases": bases,
            "manual_review_status": "not_flagged",
        }
        components.append(component)
        for index in indices:
            group_id_by_index[index] = group_id
            component_by_index[index] = component
    return components, group_id_by_index, component_by_index


def generate_near_title_candidates(
    records: list[dict[str, Any]],
    components: list[dict[str, Any]],
    group_id_by_index: dict[int, str],
    candidates: dict[tuple[int, int], dict[str, Any]],
) -> None:
    representative_indices = [component["canonical_index"] for component in components]
    token_index: dict[str, set[int]] = defaultdict(set)
    for index in representative_indices:
        for token in records[index]["_title_tokens"]:
            if len(token) >= 5:
                token_index[token].add(index)

    for left in representative_indices:
        left_record = records[left]
        left_title = left_record["title_normalized"]
        left_tokens = left_record["_title_tokens"]
        if not left_title or not left_tokens:
            continue
        possible: set[int] = set()
        for token in left_tokens:
            members = token_index.get(token, set())
            if len(members) <= 75:
                possible.update(members)
        for right in sorted(possible):
            if right <= left or group_id_by_index[left] == group_id_by_index[right]:
                continue
            right_record = records[right]
            right_title = right_record["title_normalized"]
            if not right_title or right_title == left_title:
                continue
            shared_tokens = left_tokens & right_record["_title_tokens"]
            if len(shared_tokens) < 2 and left_title[:12] != right_title[:12]:
                continue
            left_year = parse_year(left_record["year"])
            right_year = parse_year(right_record["year"])
            if left_year is not None and right_year is not None and abs(left_year - right_year) > 1:
                continue
            similarity = SequenceMatcher(None, left_title, right_title, autojunk=False).ratio()
            token_similarity = jaccard(left_tokens, right_record["_title_tokens"])
            shorter_is_contained = (
                min(len(left_title), len(right_title)) >= 20
                and (left_title in right_title or right_title in left_title)
            )
            is_candidate = (
                (similarity >= 0.92 and token_similarity >= 0.55)
                or (similarity >= 0.85 and token_similarity >= 0.78)
                or (shorter_is_contained and token_similarity >= 0.75)
            )
            if not is_candidate:
                continue
            add_candidate(
                candidates,
                left,
                right,
                candidate_type="near_title_variant",
                match_basis="title_similarity_heuristic",
                detail="Not merged automatically; review title/year/author metadata.",
                title_similarity=similarity,
                token_jaccard=token_similarity,
            )


def candidate_rows(
    candidates: dict[tuple[int, int], dict[str, Any]],
    records: list[dict[str, Any]],
    group_id_by_index: dict[int, str],
) -> list[dict[str, str]]:
    ordered = sorted(
        candidates.values(),
        key=lambda candidate: (
            "near_title_variant" in candidate["candidate_types"],
            records[candidate["left"]]["record_id"],
            records[candidate["right"]]["record_id"],
        ),
    )
    rows: list[dict[str, str]] = []
    for number, candidate in enumerate(ordered, start=1):
        left = records[candidate["left"]]
        right = records[candidate["right"]]
        left_year = parse_year(left["year"])
        right_year = parse_year(right["year"])
        same_group = group_id_by_index[candidate["left"]] == group_id_by_index[candidate["right"]]
        recommendation = (
            "verify_identifier_conflict_within_deterministic_group"
            if same_group
            else "decide_merge_or_retain_distinct"
        )
        rows.append(
            {
                "candidate_id": f"MR{number:05d}",
                "candidate_types": ";".join(sorted(candidate["candidate_types"])),
                "match_bases": ";".join(sorted(candidate["match_bases"])),
                "identifier_conflicts": ";".join(sorted(candidate["identifier_conflicts"])),
                "candidate_details": " | ".join(sorted(candidate["details"])),
                "dedup_group_id_a": group_id_by_index[candidate["left"]],
                "dedup_group_id_b": group_id_by_index[candidate["right"]],
                "same_deterministic_group": "yes" if same_group else "no",
                "record_id_a": left["record_id"],
                "source_database_a": left["source_database"],
                "search_id_a": left["search_id"],
                "year_a": left["year"],
                "title_a": left["title"],
                "doi_a": left["doi"],
                "pmid_a": left["pmid"],
                "record_id_b": right["record_id"],
                "source_database_b": right["source_database"],
                "search_id_b": right["search_id"],
                "year_b": right["year"],
                "title_b": right["title"],
                "doi_b": right["doi"],
                "pmid_b": right["pmid"],
                "title_similarity": (
                    f"{candidate['title_similarity']:.4f}" if candidate["title_similarity"] is not None else ""
                ),
                "token_jaccard": (
                    f"{candidate['token_jaccard']:.4f}" if candidate["token_jaccard"] is not None else ""
                ),
                "year_difference": str(abs(left_year - right_year)) if left_year is not None and right_year is not None else "",
                "initial_recommendation": recommendation,
                "review_decision": "pending_manual_duplicate_review",
                "review_notes": "",
            }
        )
    return rows


def apply_deduplication_fields(
    records: list[dict[str, Any]],
    components: list[dict[str, Any]],
    component_by_index: dict[int, dict[str, Any]],
    manual_indices: set[int],
) -> list[dict[str, str]]:
    for component in components:
        component["manual_review_status"] = (
            "pending_manual_duplicate_review"
            if any(index in manual_indices for index in component["indices"])
            else "not_flagged"
        )
    output_rows: list[dict[str, str]] = []
    for index, record in enumerate(records):
        component = component_by_index[index]
        canonical = records[component["canonical_index"]]
        is_canonical = index == component["canonical_index"]
        if len(component["indices"]) == 1:
            deduplication_status = "unique_after_deterministic_matching"
        elif is_canonical:
            deduplication_status = "retained_canonical_after_deterministic_matching"
        else:
            deduplication_status = "deterministic_duplicate_of_canonical"
        row = {field: as_text(record.get(field, "")) for field in SOURCE_RECORD_FIELDS}
        row.update(
            {
                "title_normalized": record["title_normalized"],
                "doi_normalized": record["doi_normalized"],
                "pmid_normalized": record["pmid_normalized"],
                "dedup_group_id": component["group_id"],
                "canonical_record_id": canonical["record_id"],
                "is_canonical": "yes" if is_canonical else "no",
                "deduplication_basis": ";".join(component["bases"]),
                "deduplication_status": deduplication_status,
                "manual_review_status": (
                    "pending_manual_duplicate_review" if index in manual_indices else "not_flagged"
                ),
            }
        )
        output_rows.append(row)
    return output_rows


def component_rows(components: list[dict[str, Any]], records: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for component in components:
        members = [records[index] for index in component["indices"]]
        canonical = records[component["canonical_index"]]
        databases = sorted({member["source_database"] for member in members}, key=lambda value: SOURCE_PRIORITY.get(value, 99))
        search_ids = sorted({member["search_id"] for member in members if member["search_id"]})
        dois = sorted({member["doi_normalized"] for member in members if member["doi_normalized"]})
        pmids = sorted({member["pmid_normalized"] for member in members if member["pmid_normalized"]})
        pubmed_statuses = sorted({member["existing_pubmed_status"] for member in members if member["existing_pubmed_status"]})
        notes = ""
        if len(component["indices"]) == 1:
            notes = "No deterministic duplicate identifier found within the registered input."
        rows.append(
            {
                "dedup_group_id": component["group_id"],
                "canonical_record_id": canonical["record_id"],
                "canonical_source_database": canonical["source_database"],
                "canonical_title": canonical["title"],
                "member_count": str(len(component["indices"])),
                "source_databases": ";".join(databases),
                "search_ids": ";".join(search_ids),
                "matching_bases": ";".join(component["bases"]),
                "all_normalized_dois": ";".join(dois),
                "all_normalized_pmids": ";".join(pmids),
                "member_record_ids": ";".join(member["record_id"] for member in members),
                "existing_pubmed_statuses": ";".join(pubmed_statuses),
                "manual_review_status": component["manual_review_status"],
                "notes": notes,
            }
        )
    return rows


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_readme(output_dir: Path, summary: dict[str, Any]) -> None:
    manual = summary["manual_review"]
    o03 = summary["openalex_o03_retrieval_boundary"]
    text = f"""# Deduplikasi Lintas-Sumber — {summary['run_id']}

## Status

Deduplikasi deterministik selesai pada `{summary['created_at_utc']}`. Hasil ini
belum merupakan set akhir screening karena `{manual['candidate_pairs']}` pasangan
masih memerlukan review manual. Tidak ada keputusan screening atau eligibility
yang dibuat oleh run ini.

## Batas Integritas

- Input manifest: `{summary['input_manifest']}`.
- Semua hash dan jumlah input lulus preflight sebelum output dibuat.
- Ekspor mentah serta ledger PubMed historis hanya dibaca; keduanya tidak diubah.
- OpenAlex O03 menyumbang `{o03['records_archived']}` record yang diarsipkan dari
  `{o03['reported_hits']}` hasil dilaporkan. `{o03['unarchived_reported_hits']}`
  hasil sisanya tidak diambil karena cap `{o03['retrieval_limit_per_query']}` dan
  tidak diperlakukan sebagai error, duplikat, record disaring, atau eksklusi.

## Keluaran

- `normalized_source_record_ledger.csv`: seluruh record input dan provenance.
- `deterministic_duplicate_groups.csv`: `{summary['unique_after_deterministic_deduplication']}`
  kelompok/record unik setelah pencocokan DOI, PMID, dan judul persis yang aman.
- `manual_duplicate_review_queue.csv`: konflik identifier dan kandidat variasi
  judul yang harus diputuskan sebelum screening.
- `deduplication_summary.json`: ringkasan run yang dapat dibaca mesin.

## Urutan Berikutnya

Review `manual_duplicate_review_queue.csv` dengan keputusan `merge`,
`retain_distinct`, atau `unresolved`. Setelah itu, buat batch title/abstract
screening dari record canonical yang tersisa. Jangan mengubah file dalam
`search_exports/` atau ledger PubMed historis.
"""
    (output_dir / "README.md").write_text(text, encoding="utf-8")


def prepare_deduplication(input_manifest_path: Path = DEFAULT_INPUT_MANIFEST) -> tuple[Path, dict[str, Any]]:
    """Validate registered inputs and write one new deterministic deduplication package."""

    input_manifest_path = input_manifest_path.resolve()
    manifest = read_json(input_manifest_path)
    literature_dir, validated = validate_inputs(input_manifest_path, manifest)
    target_relative = Path(manifest["target_output_directory"])
    if target_relative.is_absolute() or ".." in target_relative.parts:
        raise ValueError("target_output_directory must be a safe path relative to literature_review")
    output_dir = literature_dir / target_relative
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")

    records = load_records(validated, int(manifest["expected_input_record_count"]))
    union_find = DisjointSet(len(records))
    merge_edges: list[tuple[int, int, str, str]] = []
    doi_groups = records_by_value(records, "doi_normalized")
    pmid_groups = records_by_value(records, "pmid_normalized")
    title_groups = records_by_value(records, "title_normalized")

    merge_identifier_groups(doi_groups, union_find, "normalized_doi", merge_edges)
    merge_identifier_groups(pmid_groups, union_find, "normalized_pmid", merge_edges)

    candidates: dict[tuple[int, int], dict[str, Any]] = {}
    add_identifier_conflict_candidates(
        doi_groups,
        records,
        shared_field="doi",
        conflicting_field="pmid_normalized",
        candidate_type="shared_doi_conflicting_pmid",
        candidates=candidates,
    )
    add_identifier_conflict_candidates(
        pmid_groups,
        records,
        shared_field="pmid",
        conflicting_field="doi_normalized",
        candidate_type="shared_pmid_conflicting_doi",
        candidates=candidates,
    )

    for normalized_title, indices in title_groups.items():
        if len(indices) < 2:
            continue
        doi_values = {records[index]["doi_normalized"] for index in indices if records[index]["doi_normalized"]}
        pmid_values = {records[index]["pmid_normalized"] for index in indices if records[index]["pmid_normalized"]}
        if len(doi_values) > 1 or len(pmid_values) > 1:
            continue
        anchor = indices[0]
        for index in indices[1:]:
            if union_find.union(anchor, index):
                merge_edges.append((anchor, index, "exact_normalized_title", normalized_title))

    add_exact_title_conflict_candidates(title_groups, records, union_find, candidates)
    components, group_id_by_index, component_by_index = build_components(records, union_find, merge_edges)
    generate_near_title_candidates(records, components, group_id_by_index, candidates)
    manual_indices = {
        index
        for candidate in candidates.values()
        for index in (candidate["left"], candidate["right"])
    }
    manual_rows = candidate_rows(candidates, records, group_id_by_index)
    ledger_rows = apply_deduplication_fields(records, components, component_by_index, manual_indices)
    groups_rows = component_rows(components, records)

    input_counts_by_database = Counter(record["source_database"] for record in records)
    input_counts_by_search = Counter(record["search_id"] for record in records)
    group_bases = Counter(";".join(component["bases"]) for component in components)
    manual_type_counts = Counter(
        candidate_type
        for candidate in candidates.values()
        for candidate_type in candidate["candidate_types"]
    )
    manual_group_ids = {
        group_id_by_index[index]
        for index in manual_indices
    }
    openalex_o03 = next(
        validation["item"]
        for validation in validated
        if validation["database"] == "OpenAlex" and validation["item"].get("search_id") == "O03"
    )
    summary: dict[str, Any] = {
        "run_id": target_relative.name,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": "deterministic_deduplication_complete_pending_manual_review",
        "input_manifest": input_manifest_path.name,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "preflight": {
            "all_registered_hashes_match": True,
            "all_registered_record_counts_match": True,
            "input_records": len(records),
            "validated_inputs": [
                {
                    "database": validation["database"],
                    "search_id": validation["search_id"],
                    "file": validation["file"],
                    "sha256": validation["sha256"],
                    "record_count": validation["record_count"],
                }
                for validation in validated
            ],
        },
        "input_counts_by_database": dict(sorted(input_counts_by_database.items())),
        "input_counts_by_search": dict(sorted(input_counts_by_search.items())),
        "unique_after_deterministic_deduplication": len(components),
        "deterministic_duplicate_records_collapsed": len(records) - len(components),
        "groups_by_matching_basis": dict(sorted(group_bases.items())),
        "manual_review": {
            "candidate_pairs": len(manual_rows),
            "record_instances_flagged": len(manual_indices),
            "deterministic_groups_flagged": len(manual_group_ids),
            "candidate_type_counts": dict(sorted(manual_type_counts.items())),
            "status": "pending_manual_duplicate_review",
        },
        "openalex_o03_retrieval_boundary": {
            "reported_hits": openalex_o03["reported_hits"],
            "records_archived": openalex_o03["records_archived"],
            "unarchived_reported_hits": openalex_o03["unarchived_reported_hits"],
            "retrieval_limit_per_query": openalex_o03["retrieval_limit_per_query"],
            "classification": "intentional_retrieval_cap_not_an_error_not_screened_not_deduplicated",
        },
        "outputs": {
            "normalized_source_record_ledger": "normalized_source_record_ledger.csv",
            "deterministic_duplicate_groups": "deterministic_duplicate_groups.csv",
            "manual_duplicate_review_queue": "manual_duplicate_review_queue.csv",
            "readme": "README.md",
        },
    }

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(temporary_dir / "normalized_source_record_ledger.csv", LEDGER_FIELDS, ledger_rows)
        write_csv(temporary_dir / "deterministic_duplicate_groups.csv", GROUP_FIELDS, groups_rows)
        write_csv(temporary_dir / "manual_duplicate_review_queue.csv", MANUAL_REVIEW_FIELDS, manual_rows)
        (temporary_dir / "deduplication_summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        write_readme(temporary_dir, summary)
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, summary


def preflight_summary(input_manifest_path: Path = DEFAULT_INPUT_MANIFEST) -> dict[str, Any]:
    """Return a read-only validation summary without writing a deduplication package."""

    input_manifest_path = input_manifest_path.resolve()
    manifest = read_json(input_manifest_path)
    literature_dir, validated = validate_inputs(input_manifest_path, manifest)
    output_dir = literature_dir / manifest["target_output_directory"]
    return {
        "input_manifest": str(input_manifest_path),
        "input_records": sum(validation["record_count"] for validation in validated),
        "validated_inputs": [
            {
                "database": validation["database"],
                "search_id": validation["search_id"],
                "file": validation["file"],
                "record_count": validation["record_count"],
                "sha256": validation["sha256"],
            }
            for validation in validated
        ],
        "target_output_directory": str(output_dir),
        "target_output_directory_exists": output_dir.exists(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-manifest",
        type=Path,
        default=DEFAULT_INPUT_MANIFEST,
        help="Path to the immutable cross-source input manifest.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Write the new derived deduplication package. Without this flag, only preflight is run.",
    )
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps(preflight_summary(args.input_manifest), indent=2, ensure_ascii=False))
        return
    output_dir, summary = prepare_deduplication(args.input_manifest)
    print(output_dir)
    print(
        json.dumps(
            {
                "unique_after_deterministic_deduplication": summary["unique_after_deterministic_deduplication"],
                "manual_candidate_pairs": summary["manual_review"]["candidate_pairs"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
