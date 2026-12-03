#!/usr/bin/env python3
"""Extract text from verified legal full texts in the reconciled citation queue.

The module reads only PDF/XML files recorded in the lawful retrieval ledger,
verifies their hashes before extraction, and writes derived text/digests. It
makes no eligibility decision and does not modify any source ledger.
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
from xml.etree import ElementTree as ET

from pypdf import PdfReader


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


RUN_ID = "20261004_citation_chain_agent_audited_legal_full_text_extraction"
LITERATURE = ROOT / "docs" / "literature_review"
DEFAULT_RETRIEVAL_DIR = LITERATURE / "full_text_retrieval" / "20261004_citation_chain_agent_audited_legal_retrieval"
DEFAULT_OUTPUT_DIR = LITERATURE / "full_text_screening" / RUN_ID

EXTRACTION_FIELDS = [
    "screening_record_id", "citation_candidate_id", "identity_group_id", "priority_tier", "title", "doi", "pmid", "retrieval_status", "verified_full_text_type", "source_full_text_file", "source_full_text_sha256", "source_full_text_bytes", "legal_basis", "license", "extraction_status", "extracted_text_file", "review_digest_file", "page_count", "extracted_character_count", "error",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def extract_pdf(path: Path) -> tuple[str, int]:
    reader = PdfReader(str(path))
    return "\n\n".join(page.extract_text() or "" for page in reader.pages), len(reader.pages)


def extract_xml(path: Path) -> tuple[str, int]:
    root = ET.parse(path).getroot()
    return "\n".join(part.strip() for part in root.itertext() if part.strip()), 0


def digest(text: str, limit: int = 14000) -> str:
    return text[:limit] + ("\n\n[Digest truncated; consult the full derived text file.]\n" if len(text) > limit else "")


def write_manifest(output_dir: Path, summary: dict[str, Any]) -> None:
    files = []
    for path in sorted(output_dir.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            files.append({"path": str(path.relative_to(output_dir)), "sha256": sha256(path), "bytes": path.stat().st_size})
    (output_dir / "manifest.json").write_text(json.dumps({**summary, "files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(retrieval_dir: Path = DEFAULT_RETRIEVAL_DIR, output_dir: Path = DEFAULT_OUTPUT_DIR) -> Path:
    retrieval_dir, output_dir = retrieval_dir.resolve(), output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    ledger_path = retrieval_dir / "legal_full_text_retrieval_ledger.csv"
    records = read_csv(ledger_path)
    accessible = [row for row in records if row.get("verified_full_text_file")]
    if len(records) != 40 or len(accessible) != 23:
        raise ValueError("Expected 40 retrieval rows and 23 verified legal full texts.")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        text_dir = stage_dir / "extracted_text"
        digest_dir = stage_dir / "review_digests"
        text_dir.mkdir()
        digest_dir.mkdir()
        output_rows: list[dict[str, str]] = []
        for record in accessible:
            source_path = retrieval_dir / record["verified_full_text_file"]
            row = {
                "screening_record_id": record["screening_record_id"],
                "citation_candidate_id": record["citation_candidate_id"],
                "identity_group_id": record["identity_group_id"],
                "priority_tier": record["priority_tier"],
                "title": record["title"],
                "doi": record["doi"],
                "pmid": record["pmid"],
                "retrieval_status": record["retrieval_status"],
                "verified_full_text_type": record["verified_full_text_type"],
                "source_full_text_file": str(source_path),
                "source_full_text_sha256": record["verified_full_text_sha256"],
                "source_full_text_bytes": record["verified_full_text_bytes"],
                "legal_basis": record["legal_basis"],
                "license": record["license"],
                "extraction_status": "",
                "extracted_text_file": "",
                "review_digest_file": "",
                "page_count": "",
                "extracted_character_count": "",
                "error": "",
            }
            try:
                if not source_path.exists():
                    raise FileNotFoundError("Verified source file missing")
                if sha256(source_path) != record["verified_full_text_sha256"]:
                    raise ValueError("Verified source file hash mismatch")
                if record["verified_full_text_type"] == "pdf":
                    text, pages = extract_pdf(source_path)
                elif record["verified_full_text_type"] == "xml":
                    text, pages = extract_xml(source_path)
                else:
                    raise ValueError(f"Unsupported file type: {record['verified_full_text_type']}")
                if not text.strip():
                    raise ValueError("No extractable text")
                text_path = text_dir / f"{record['screening_record_id']}.txt"
                review_path = digest_dir / f"{record['screening_record_id']}.txt"
                text_path.write_text(text, encoding="utf-8")
                review_path.write_text(
                    "\n".join(
                        [
                            f"RECORD: {record['screening_record_id']}",
                            f"TITLE: {record['title']}",
                            f"DOI: {record['doi']}",
                            f"PRIORITY: {record['priority_tier']}",
                            "",
                            digest(text),
                        ]
                    ),
                    encoding="utf-8",
                )
                row.update(
                    {
                        "extraction_status": "text_extracted",
                        "extracted_text_file": str(text_path.relative_to(stage_dir)),
                        "review_digest_file": str(review_path.relative_to(stage_dir)),
                        "page_count": str(pages),
                        "extracted_character_count": str(len(text)),
                    }
                )
            except Exception as error:  # Extraction failures remain non-eligibility events.
                row.update({"extraction_status": "text_extraction_failed", "error": f"{type(error).__name__}: {error}"})
            output_rows.append(row)
        counts = Counter(row["extraction_status"] for row in output_rows)
        summary: dict[str, Any] = {
            "run_id": RUN_ID,
            "created_at_utc": utc_now(),
            "status": "legal_full_text_text_extraction_complete_eligibility_not_decided_by_extraction",
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "source_retrieval_ledger": str(ledger_path),
            "source_retrieval_ledger_sha256": sha256(ledger_path),
            "verified_legal_full_text_records": len(accessible),
            "extraction_status_counts": dict(sorted(counts.items())),
        }
        write_csv(stage_dir / "full_text_extraction_ledger.csv", EXTRACTION_FIELDS, output_rows)
        (stage_dir / "extraction_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "README.md").write_text(
            "# Derived legal full-text extraction — citation-chain candidates\n\n"
            "Text was extracted only from verified legal PDF/XML files in the cited retrieval ledger, after hash verification. This package makes no eligibility, inclusion, appraisal, or final-review decision.\n",
            encoding="utf-8",
        )
        write_manifest(stage_dir, summary)
        stage_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-dir", type=Path, default=DEFAULT_RETRIEVAL_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"target_output_directory": str(args.output_dir.resolve()), "target_exists": args.output_dir.exists(), "expected_verified_legal_texts": 23}, ensure_ascii=False, indent=2))
        return
    print(run(args.retrieval_dir, args.output_dir))


if __name__ == "__main__":
    main()
