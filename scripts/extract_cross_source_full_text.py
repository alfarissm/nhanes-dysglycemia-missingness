"""Extract text from legally retrieved external full texts for manual screening.

This utility does not make eligibility decisions. It reads only files recorded
as verified legal PDF/XML in the retrieval ledger and writes a separate,
derived text-extraction package with provenance and hashes.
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
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]


LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_RETRIEVAL_DIR = LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_all_candidates_legal_retrieval"
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "full_text_screening" / "20261004_cross_source_legal_full_text_extraction"

EXTRACTION_FIELDS = [
    "screening_record_id",
    "priority_tier",
    "screening_batch",
    "title",
    "doi",
    "pmid",
    "retrieval_status",
    "verified_full_text_type",
    "source_full_text_file",
    "source_full_text_sha256",
    "source_full_text_bytes",
    "legal_basis",
    "license",
    "extraction_status",
    "extracted_text_file",
    "page_count",
    "extracted_character_count",
    "error",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_source_file(retrieval_dir: Path, value: str) -> Path:
    candidate = Path(value)
    return candidate if candidate.is_absolute() else retrieval_dir / candidate


def extract_pdf(path: Path) -> tuple[str, int]:
    reader = PdfReader(str(path))
    text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    return text, len(reader.pages)


def extract_xml(path: Path) -> tuple[str, int]:
    root = ET.parse(path).getroot()
    return "\n".join(part.strip() for part in root.itertext() if part.strip()), 0


def make_digest(text: str, limit: int = 12000) -> str:
    """Keep the opening full-text portion, which contains abstract/methods in most records."""
    return text[:limit] + ("\n\n[Digest truncated; consult extracted_text for full derived text.]\n" if len(text) > limit else "")


def extract_all(
    retrieval_dir: Path = DEFAULT_RETRIEVAL_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, dict[str, Any]]:
    retrieval_dir = retrieval_dir.resolve()
    output_dir = output_dir.resolve()
    ledger_path = retrieval_dir / "legal_full_text_retrieval_ledger.csv"
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    if not ledger_path.exists():
        raise FileNotFoundError(f"Retrieval ledger is missing: {ledger_path}")
    records = read_csv(ledger_path)
    accessible = [row for row in records if row.get("verified_full_text_file")]
    if len(records) != 250 or not accessible:
        raise ValueError("Expected 250 retrieval records and at least one verified legal full text.")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    text_dir = stage_dir / "extracted_text"
    digest_dir = stage_dir / "review_digests"
    text_dir.mkdir()
    digest_dir.mkdir()
    rows: list[dict[str, str]] = []
    try:
        for record in accessible:
            source_path = resolve_source_file(retrieval_dir, record["verified_full_text_file"])
            row = {
                "screening_record_id": record["screening_record_id"],
                "priority_tier": record["priority_tier"],
                "screening_batch": record["screening_batch"],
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
                "page_count": "",
                "extracted_character_count": "",
                "error": "",
            }
            try:
                if not source_path.exists():
                    raise FileNotFoundError("Verified source full-text file is missing")
                if sha256(source_path) != record["verified_full_text_sha256"]:
                    raise ValueError("Verified source full-text hash mismatch")
                if record["verified_full_text_type"] == "pdf":
                    text, pages = extract_pdf(source_path)
                elif record["verified_full_text_type"] == "xml":
                    text, pages = extract_xml(source_path)
                else:
                    raise ValueError(f"Unsupported file type: {record['verified_full_text_type']}")
                if not text.strip():
                    raise ValueError("No extractable text")
                text_file = text_dir / f"{record['screening_record_id']}.txt"
                digest_file = digest_dir / f"{record['screening_record_id']}.txt"
                text_file.write_text(text, encoding="utf-8")
                digest_file.write_text(
                    "\n".join(
                        [
                            f"RECORD: {record['screening_record_id']}",
                            f"PRIORITY: {record['priority_tier']}",
                            f"TITLE: {record['title']}",
                            f"DOI: {record['doi']}",
                            "",
                            make_digest(text),
                        ]
                    ),
                    encoding="utf-8",
                )
                row.update(
                    {
                        "extraction_status": "text_extracted",
                        "extracted_text_file": str(text_file.relative_to(stage_dir)),
                        "page_count": str(pages),
                        "extracted_character_count": str(len(text)),
                    }
                )
            except Exception as error:  # extraction failures are logged, not screening decisions
                row.update({"extraction_status": "text_extraction_failed", "error": f"{type(error).__name__}: {error}"})
            rows.append(row)
        counts = Counter(row["extraction_status"] for row in rows)
        summary: dict[str, Any] = {
            "run_id": output_dir.name,
            "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "status": "legal_full_text_text_extraction_complete_eligibility_decisions_not_made_by_this_run",
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "source_retrieval_ledger": str(ledger_path),
            "source_retrieval_ledger_sha256": sha256(ledger_path),
            "verified_legal_full_text_records": len(accessible),
            "extraction_status_counts": dict(sorted(counts.items())),
            "outputs": {"extraction_ledger": "full_text_extraction_ledger.csv", "text_directory": "extracted_text", "review_digest_directory": "review_digests"},
        }
        write_csv(stage_dir / "full_text_extraction_ledger.csv", EXTRACTION_FIELDS, rows)
        (stage_dir / "extraction_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "README.md").write_text(
            "# Derived legal full-text extraction\n\n"
            "Text was extracted only from files recorded as verified legal PDF/XML in the retrieval ledger. "
            "This package contains no eligibility decisions; extracted text must be interpreted with the source file and retrieval provenance.\n",
            encoding="utf-8",
        )
        stage_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return output_dir, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-dir", type=Path, default=DEFAULT_RETRIEVAL_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"target_output_directory": str(args.output_dir.resolve()), "target_output_directory_exists": args.output_dir.exists()}, indent=2))
        return
    output_dir, summary = extract_all(args.retrieval_dir, args.output_dir)
    print(output_dir)
    print(json.dumps({"verified_legal_full_text_records": summary["verified_legal_full_text_records"], "extraction_status_counts": summary["extraction_status_counts"]}))


if __name__ == "__main__":
    main()
