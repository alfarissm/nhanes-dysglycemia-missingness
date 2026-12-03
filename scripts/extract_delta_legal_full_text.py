#!/usr/bin/env python3
"""Extract verified legal delta full texts without changing their retrieval ledger.

This is a derived, hash-verifying extraction only. It reads the 2026-10-05
bounded-delta retrieval output and writes text plus short review digests for the
12 PDFs verified through its documented legal routes. It makes no eligibility
decision and performs no web request.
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

from pypdf import PdfReader


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


RUN_ID = "20261005_delta_legal_full_text_extraction"
LITERATURE = ROOT / "docs" / "literature_review"
RETRIEVAL_DIR = LITERATURE / "full_text_retrieval" / "20261005_delta_legal_full_text_retrieval"
RETRIEVAL_LEDGER = RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv"
DEFAULT_OUTPUT_DIR = LITERATURE / "full_text_screening" / RUN_ID

FIELDS = [
    "delta_candidate_id", "title", "doi", "retrieval_status", "verified_full_text_type",
    "source_full_text_file", "source_full_text_sha256", "source_full_text_bytes", "legal_basis",
    "license", "extraction_status", "extracted_text_file", "review_digest_file", "page_count",
    "extracted_character_count", "error",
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
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def write_manifest(output_dir: Path, summary: dict[str, Any]) -> None:
    files = [
        {"path": str(path.relative_to(output_dir)), "sha256": sha256(path), "bytes": path.stat().st_size}
        for path in sorted(output_dir.rglob("*"))
        if path.is_file() and path.name != "manifest.json"
    ]
    (output_dir / "manifest.json").write_text(
        json.dumps({**summary, "files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def make_digest(row: dict[str, str], text: str, pages: int) -> str:
    preview = text[:8_000].strip()
    return (
        f"# {row['delta_candidate_id']} — extraction review digest\n\n"
        f"- **Title:** {row['title']}\n"
        f"- **DOI:** {row['doi']}\n"
        f"- **Verified legal route:** {row['legal_basis']}\n"
        f"- **License:** {row['license'] or 'not declared in retrieval metadata'}\n"
        f"- **PDF pages:** {pages}\n"
        f"- **Extracted characters:** {len(text)}\n"
        f"- **Use restriction:** extraction supports agent draft review only; it does not establish eligibility, inclusion, or independent review.\n\n"
        "## Initial text preview\n\n"
        "```text\n"
        f"{preview}\n"
        "```\n"
    )


def run(output_dir: Path = DEFAULT_OUTPUT_DIR, overwrite: bool = False) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Output directory already exists: {output_dir}")
        shutil.rmtree(output_dir)
    rows = read_csv(RETRIEVAL_LEDGER)
    verified_statuses = {
        "legal_full_text_downloaded",
        "legal_full_text_recovered_from_interrupted_authorised_round",
    }
    inputs = [row for row in rows if row["retrieval_status"] in verified_statuses]
    if len(inputs) != 12:
        raise ValueError(f"Expected 12 verified legal delta full texts, got {len(inputs)}")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    output: list[dict[str, str]] = []
    try:
        text_dir = stage_dir / "extracted_text"
        digest_dir = stage_dir / "review_digests"
        text_dir.mkdir()
        digest_dir.mkdir()
        for row in inputs:
            source = RETRIEVAL_DIR / row["verified_full_text_file"]
            result = {
                "delta_candidate_id": row["delta_candidate_id"],
                "title": row["title"],
                "doi": row["doi"],
                "retrieval_status": row["retrieval_status"],
                "verified_full_text_type": row["verified_full_text_type"],
                "source_full_text_file": str(source),
                "source_full_text_sha256": row["verified_full_text_sha256"],
                "source_full_text_bytes": row["verified_full_text_bytes"],
                "legal_basis": row["legal_basis"],
                "license": row["license"],
                "extraction_status": "",
                "extracted_text_file": "",
                "review_digest_file": "",
                "page_count": "",
                "extracted_character_count": "",
                "error": "",
            }
            if not source.exists() or sha256(source) != row["verified_full_text_sha256"]:
                result.update({"extraction_status": "source_file_missing_or_hash_mismatch", "error": "File absent or SHA-256 differs from retrieval ledger."})
                output.append(result)
                continue
            try:
                reader = PdfReader(str(source))
                text = "\n\n".join(f"\n--- PAGE {index + 1} ---\n{page.extract_text() or ''}" for index, page in enumerate(reader.pages))
                text_file = text_dir / f"{row['delta_candidate_id']}.txt"
                digest_file = digest_dir / f"{row['delta_candidate_id']}.md"
                text_file.write_text(text, encoding="utf-8")
                digest_file.write_text(make_digest(row, text, len(reader.pages)), encoding="utf-8")
                result.update(
                    {
                        "extraction_status": "extracted_pdf_text",
                        "extracted_text_file": str(text_file.relative_to(stage_dir)),
                        "review_digest_file": str(digest_file.relative_to(stage_dir)),
                        "page_count": str(len(reader.pages)),
                        "extracted_character_count": str(len(text)),
                    }
                )
            except Exception as error:  # Record individual extraction failures without losing other source files.
                result.update({"extraction_status": "extraction_failed", "error": f"{type(error).__name__}: {error}"})
            output.append(result)
        counts = Counter(row["extraction_status"] for row in output)
        summary = {
            "run_id": RUN_ID,
            "created_at_utc": utc_now(),
            "status": "derived_hash_verified_extraction_complete",
            "source_retrieval_ledger": str(RETRIEVAL_LEDGER),
            "source_retrieval_ledger_sha256": sha256(RETRIEVAL_LEDGER),
            "verified_legal_full_text_inputs": len(inputs),
            "extraction_status_counts": dict(sorted(counts.items())),
            "new_web_requests_performed": False,
            "eligibility_decisions_performed": False,
            "independent_second_reviewer_claimed": False,
        }
        write_csv(stage_dir / "delta_full_text_extraction_ledger.csv", FIELDS, output)
        (stage_dir / "extraction_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "README.md").write_text(
            "# Delta legal full-text extraction\n\n"
            "Each source PDF is hash-verified against the documented 2026-10-05 legal retrieval ledger before text extraction. "
            "This package is derived only: it makes no web request and no eligibility decision.\n",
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
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--overwrite-derived", action="store_true")
    args = parser.parse_args()
    print(run(args.output_dir, args.overwrite_derived))


if __name__ == "__main__":
    main()
