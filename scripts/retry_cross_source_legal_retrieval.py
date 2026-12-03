"""Continue legal full-text retrieval for Batch 01 candidates without a verified PDF.

This follow-up uses only (1) OpenAlex locations marked open access, (2) public
repository landing pages listed in those locations, and (3) the official PMC
ESearch-to-S3 Article Dataset pipeline. It does not use credentials, bypass
access controls, scrape PMC article pages, make eligibility decisions, or alter
previous logs, screening queues, raw exports, or PubMed ledgers.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlparse
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]

LITERATURE_REVIEW_DIR = PROJECT_ROOT / "docs" / "literature_review"
DEFAULT_PRIOR_LOG = (
    LITERATURE_REVIEW_DIR
    / "full_text_retrieval"
    / "20261004_cross_source_batch_01_legal_oa_pdf_attempt"
    / "legal_oa_pdf_access_log.csv"
)
DEFAULT_RETRIEVAL_QUEUE = (
    LITERATURE_REVIEW_DIR
    / "full_text_retrieval"
    / "20261004_cross_source_batch_01_openalex_oa_check"
    / "full_text_retrieval_queue.csv"
)
DEFAULT_RETRIEVAL_SUMMARY = (
    LITERATURE_REVIEW_DIR
    / "full_text_retrieval"
    / "20261004_cross_source_batch_01_openalex_oa_check"
    / "retrieval_summary.json"
)
DEFAULT_OUTPUT_DIR = (
    LITERATURE_REVIEW_DIR
    / "full_text_retrieval"
    / "20261004_cross_source_batch_01_legal_retrieval_follow_up"
)
MAX_FILE_BYTES = 30 * 1024 * 1024
USER_AGENT = "OpenCode SLR legal full-text retrieval (metadata and public repositories only)"
S3_BUCKET_HTTPS = "https://pmc-oa-opendata.s3.amazonaws.com/"
S3_NAMESPACE = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

QUEUE_FIELDS = [
    "screening_record_id", "title", "doi", "prior_retrieval_status",
    "openalex_metadata_status", "pmc_dataset_status", "pmc_dataset_license",
    "legal_pdf_candidates_discovered", "legal_pdf_download_attempts",
    "retrieval_follow_up_status", "verified_pdf_file", "verified_pdf_bytes",
    "verified_pdf_sha256", "retrieval_next_action", "notes",
]
PDF_LOG_FIELDS = [
    "screening_record_id", "doi", "legal_basis", "license", "source_url",
    "attempted_at_utc", "http_status", "content_type", "attempt_status",
    "file_name", "bytes_downloaded", "sha256", "error",
]
METADATA_LOG_FIELDS = [
    "screening_record_id", "doi", "service", "request_url", "checked_at_utc",
    "http_status", "status", "final_url", "detail", "error",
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


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_doi(value: str | None) -> str:
    value = (value or "").strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.startswith(prefix):
            value = value[len(prefix):]
    return value.rstrip(".")


def s3_to_https(value: str) -> str:
    if not value.startswith("s3://pmc-oa-opendata/"):
        raise ValueError(f"Unexpected PMC S3 object URL: {value}")
    return S3_BUCKET_HTTPS + value.removeprefix("s3://pmc-oa-opendata/")


def base_metadata_log(record_id: str, doi: str, service: str, request_url: str) -> dict[str, str]:
    return {
        "screening_record_id": record_id,
        "doi": doi,
        "service": service,
        "request_url": request_url,
        "checked_at_utc": utc_now(),
        "http_status": "",
        "status": "",
        "final_url": "",
        "detail": "",
        "error": "",
    }


def get_bytes(url: str, *, max_bytes: int = MAX_FILE_BYTES) -> tuple[bytes | None, dict[str, str]]:
    """Retrieve one public URL with bounded size; never supplies credentials."""
    event = {"http_status": "", "content_type": "", "final_url": "", "error": ""}
    try:
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=45) as response:  # nosec B310: URLs are provenance-vetted public locations
            event.update(
                {
                    "http_status": str(response.status),
                    "content_type": response.headers.get_content_type(),
                    "final_url": response.url,
                }
            )
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Response exceeds {max_bytes} byte size limit")
                chunks.append(chunk)
        return b"".join(chunks), event
    except HTTPError as error:
        event.update({"http_status": str(error.code), "error": str(error)})
    except URLError as error:
        event["error"] = str(error.reason)
    except (TimeoutError, OSError, ValueError) as error:
        event["error"] = str(error)
    return None, event


def get_json(url: str) -> tuple[dict[str, Any] | None, dict[str, str]]:
    payload, event = get_bytes(url, max_bytes=5 * 1024 * 1024)
    if payload is None:
        return None, event
    try:
        return json.loads(payload.decode("utf-8")), event
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        event["error"] = f"Invalid JSON response: {error}"
        return None, event


class PdfLinkParser(HTMLParser):
    """Extract publisher/repository-declared PDF links, not arbitrary page links."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        if tag.lower() == "meta" and values.get("name", "").lower() == "citation_pdf_url":
            self.links.append(values.get("content", ""))
        elif tag.lower() == "link" and values.get("type", "").lower() == "application/pdf":
            self.links.append(values.get("href", ""))


def public_repository_pdf_urls(
    record_id: str,
    doi: str,
    landing_url: str,
    metadata_log: list[dict[str, str]],
) -> list[str]:
    """Read one OpenAlex-identified repository page for its declared PDF URL."""
    log = base_metadata_log(record_id, doi, "openalex_oa_repository_landing_page", landing_url)
    payload, event = get_bytes(landing_url, max_bytes=5 * 1024 * 1024)
    log.update({key: event[key] for key in ("http_status", "final_url", "error")})
    if payload is None:
        log["status"] = "request_failed"
        metadata_log.append(log)
        return []
    try:
        html = payload.decode("utf-8", errors="replace")
        parser = PdfLinkParser()
        parser.feed(html)
        urls = []
        for raw in parser.links:
            url = urljoin(event["final_url"] or landing_url, raw.strip())
            if urlparse(url).scheme in {"http", "https"} and url not in urls:
                urls.append(url)
        log.update({"status": "pdf_metadata_parsed", "detail": f"declared_pdf_urls={len(urls)}"})
        metadata_log.append(log)
        return urls
    except (OSError, ValueError) as error:
        log.update({"status": "parse_failed", "error": str(error)})
        metadata_log.append(log)
        return []


def pmc_dataset_candidates(
    record_id: str,
    doi: str,
    metadata_log: list[dict[str, str]],
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Use NCBI's documented ESearch-to-S3 Article Dataset pipeline only."""
    term = f"{doi}[doi] AND (open_access[Filter] OR author_manuscript[Filter])"
    search_url = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pmc&retmode=json&term="
        + quote(term)
    )
    log = base_metadata_log(record_id, doi, "pmc_esearch", search_url)
    search_payload, event = get_json(search_url)
    log.update({key: event[key] for key in ("http_status", "final_url", "error")})
    if search_payload is None:
        log["status"] = "request_failed"
        metadata_log.append(log)
        return [], {"status": "pmc_esearch_failed", "records": []}
    identifiers = search_payload.get("esearchresult", {}).get("idlist", [])
    log.update({"status": "success", "detail": f"pmc_ids={len(identifiers)}"})
    metadata_log.append(log)
    candidates: list[dict[str, str]] = []
    checked_versions: list[dict[str, Any]] = []
    for numeric_id in identifiers:
        pmcid = f"PMC{numeric_id}"
        listing_url = (
            "https://pmc-oa-opendata.s3.amazonaws.com/?list-type=2&delimiter=/&prefix="
            + quote(f"{pmcid}.")
        )
        list_log = base_metadata_log(record_id, doi, "pmc_cloud_s3_listing", listing_url)
        listing_payload, list_event = get_bytes(listing_url, max_bytes=5 * 1024 * 1024)
        list_log.update({key: list_event[key] for key in ("http_status", "final_url", "error")})
        if listing_payload is None:
            list_log["status"] = "request_failed"
            metadata_log.append(list_log)
            continue
        try:
            root = ET.fromstring(listing_payload)
            versions = [
                node.text.rstrip("/")
                for node in root.findall(".//s3:CommonPrefixes/s3:Prefix", S3_NAMESPACE)
                if node.text
            ]
            list_log.update({"status": "success", "detail": f"versions={len(versions)}"})
            metadata_log.append(list_log)
        except ET.ParseError as error:
            list_log.update({"status": "invalid_xml", "error": str(error)})
            metadata_log.append(list_log)
            continue
        for version in versions:
            metadata_url = f"{S3_BUCKET_HTTPS}{version}/{version}.json"
            version_log = base_metadata_log(record_id, doi, "pmc_cloud_s3_metadata", metadata_url)
            metadata, metadata_event = get_json(metadata_url)
            version_log.update({key: metadata_event[key] for key in ("http_status", "final_url", "error")})
            if metadata is None:
                version_log["status"] = "request_failed"
                metadata_log.append(version_log)
                continue
            metadata_doi = normalize_doi(str(metadata.get("doi") or ""))
            if metadata_doi != normalize_doi(doi):
                version_log.update({"status": "doi_mismatch_skipped", "detail": metadata_doi})
                metadata_log.append(version_log)
                continue
            version_log.update(
                {
                    "status": "success",
                    "detail": json.dumps(
                        {
                            "version": version,
                            "license_code": metadata.get("license_code"),
                            "is_pmc_openaccess": metadata.get("is_pmc_openaccess"),
                            "is_manuscript": metadata.get("is_manuscript"),
                            "pdf_available": bool(metadata.get("pdf_url")),
                            "xml_available": bool(metadata.get("xml_url")),
                        },
                        ensure_ascii=False,
                    ),
                }
            )
            metadata_log.append(version_log)
            checked_versions.append(
                {
                    "version": version,
                    "pmcid": metadata.get("pmcid"),
                    "license_code": metadata.get("license_code"),
                    "is_pmc_openaccess": metadata.get("is_pmc_openaccess"),
                    "is_manuscript": metadata.get("is_manuscript"),
                    "pdf_url": metadata.get("pdf_url"),
                    "xml_url": metadata.get("xml_url"),
                }
            )
            if metadata.get("pdf_url"):
                candidates.append(
                    {
                        "url": s3_to_https(str(metadata["pdf_url"])),
                        "legal_basis": "pmc_cloud_article_dataset_pdf",
                        "license": str(metadata.get("license_code") or ""),
                    }
                )
    if not checked_versions:
        status = "no_matching_pmc_dataset_record"
    elif any(item.get("pdf_url") for item in checked_versions):
        status = "matching_pmc_dataset_pdf_available"
    elif any(item.get("xml_url") for item in checked_versions):
        status = "matching_pmc_dataset_xml_available_no_pdf"
    else:
        status = "matching_pmc_dataset_record_no_machine_readable_full_text"
    return candidates, {"status": status, "records": checked_versions}


def openalex_candidates(
    record_id: str,
    doi: str,
    prior_urls: set[str],
    metadata_log: list[dict[str, str]],
) -> tuple[list[dict[str, str]], dict[str, Any] | None, str]:
    select = "id,doi,open_access,locations"
    url = f"https://api.openalex.org/works/{quote('https://doi.org/' + doi, safe='')}?select={select}"
    log = base_metadata_log(record_id, doi, "openalex_work_metadata", url)
    payload, event = get_json(url)
    log.update({key: event[key] for key in ("http_status", "final_url", "error")})
    if payload is None:
        log["status"] = "request_failed"
        metadata_log.append(log)
        return [], None, "openalex_lookup_failed"
    log.update({"status": "success", "detail": f"locations={len(payload.get('locations') or [])}"})
    metadata_log.append(log)
    candidates: list[dict[str, str]] = []
    for location in payload.get("locations") or []:
        if not location.get("is_oa"):
            continue
        license_name = str(location.get("license") or "")
        pdf_url = str(location.get("pdf_url") or "")
        if pdf_url and pdf_url not in prior_urls:
            candidates.append(
                {
                    "url": pdf_url,
                    "legal_basis": "openalex_oa_location_direct_pdf",
                    "license": license_name,
                }
            )
        source = location.get("source") or {}
        landing_url = str(location.get("landing_page_url") or "")
        if (
            landing_url
            and source.get("type") == "repository"
            and "pmc.ncbi.nlm.nih.gov" not in landing_url
            and "ncbi.nlm.nih.gov/pmc" not in landing_url
        ):
            for repository_pdf_url in public_repository_pdf_urls(record_id, doi, landing_url, metadata_log):
                if repository_pdf_url not in prior_urls:
                    candidates.append(
                        {
                            "url": repository_pdf_url,
                            "legal_basis": "openalex_oa_repository_declared_pdf",
                            "license": license_name,
                        }
                    )
    return candidates, payload, "success"


def deduplicate_candidates(candidates: list[dict[str, str]]) -> list[dict[str, str]]:
    ordered: list[dict[str, str]] = []
    seen: set[str] = set()
    for candidate in candidates:
        url = candidate["url"].strip()
        if url in seen or urlparse(url).scheme not in {"http", "https"}:
            continue
        seen.add(url)
        ordered.append(candidate)
    return ordered


def download_pdf(
    record_id: str,
    doi: str,
    candidate: dict[str, str],
    pdf_dir: Path,
) -> dict[str, str]:
    result = {
        "screening_record_id": record_id,
        "doi": doi,
        "legal_basis": candidate["legal_basis"],
        "license": candidate["license"],
        "source_url": candidate["url"],
        "attempted_at_utc": utc_now(),
        "http_status": "",
        "content_type": "",
        "attempt_status": "",
        "file_name": "",
        "bytes_downloaded": "",
        "sha256": "",
        "error": "",
    }
    temporary_path = pdf_dir / f".{record_id}.partial"
    final_name = f"{record_id}.pdf"
    final_path = pdf_dir / final_name
    try:
        request = Request(candidate["url"], headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=45) as response:  # nosec B310: candidate is provenance-vetted public location
            result["http_status"] = str(response.status)
            result["content_type"] = response.headers.get_content_type()
            digest = hashlib.sha256()
            total = 0
            first_chunk = b""
            with temporary_path.open("wb") as handle:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    if not first_chunk:
                        first_chunk = chunk
                    total += len(chunk)
                    if total > MAX_FILE_BYTES:
                        raise ValueError(f"Response exceeds {MAX_FILE_BYTES} byte size limit")
                    digest.update(chunk)
                    handle.write(chunk)
        result["bytes_downloaded"] = str(total)
        if not first_chunk.startswith(b"%PDF-"):
            result.update(
                {
                    "attempt_status": "downloaded_response_not_pdf",
                    "error": "Response did not begin with a PDF signature.",
                }
            )
            return result
        temporary_path.replace(final_path)
        result.update(
            {
                "attempt_status": "legal_pdf_downloaded",
                "file_name": final_name,
                "sha256": digest.hexdigest(),
            }
        )
    except HTTPError as error:
        result.update({"http_status": str(error.code), "attempt_status": "download_http_error", "error": str(error)})
    except URLError as error:
        result.update({"attempt_status": "download_url_error", "error": str(error.reason)})
    except (TimeoutError, OSError, ValueError) as error:
        result.update({"attempt_status": "download_error", "error": str(error)})
    finally:
        temporary_path.unlink(missing_ok=True)
    return result


def execute_follow_up(
    prior_log_path: Path = DEFAULT_PRIOR_LOG,
    retrieval_queue_path: Path = DEFAULT_RETRIEVAL_QUEUE,
    retrieval_summary_path: Path = DEFAULT_RETRIEVAL_SUMMARY,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, dict[str, Any]]:
    prior_log_path = prior_log_path.resolve()
    retrieval_queue_path = retrieval_queue_path.resolve()
    retrieval_summary_path = retrieval_summary_path.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    for path in (prior_log_path, retrieval_queue_path, retrieval_summary_path):
        if not path.exists():
            raise FileNotFoundError(f"Missing required retrieval input: {path}")
    prior_rows = read_csv(prior_log_path)
    queue_rows = read_csv(retrieval_queue_path)
    queue_by_id = {row["screening_record_id"]: row for row in queue_rows}
    unverified = [row for row in prior_rows if row["retrieval_status"] != "legal_oa_pdf_downloaded"]
    if len(unverified) != len({row["screening_record_id"] for row in unverified}):
        raise ValueError("Prior access log has duplicate unresolved screening record IDs.")
    if not unverified or not all(row["screening_record_id"] in queue_by_id for row in unverified):
        raise ValueError("Prior unresolved records do not match the legal-OA retrieval queue.")
    prior_urls = {row["legal_oa_pdf_url"].strip() for row in prior_rows if row["legal_oa_pdf_url"].strip()}
    source_summary = json.loads(retrieval_summary_path.read_text(encoding="utf-8"))
    metadata_log: list[dict[str, str]] = []
    pdf_log: list[dict[str, str]] = []
    queue_output: list[dict[str, str]] = []
    openalex_raw: list[dict[str, Any]] = []
    pmc_raw: list[dict[str, Any]] = []
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        pdf_dir = temporary_dir / "pdfs"
        pdf_dir.mkdir()
        for previous in sorted(unverified, key=lambda row: row["screening_record_id"]):
            record_id = previous["screening_record_id"]
            source = queue_by_id[record_id]
            doi = source["doi"]
            openalex, openalex_raw_item, openalex_status = openalex_candidates(
                record_id, doi, prior_urls, metadata_log
            )
            pmc, pmc_raw_item = pmc_dataset_candidates(record_id, doi, metadata_log)
            openalex_raw.append(
                {
                    "screening_record_id": record_id,
                    "doi": doi,
                    "openalex_lookup_status": openalex_status,
                    "payload": openalex_raw_item,
                }
            )
            pmc_raw.append({"screening_record_id": record_id, "doi": doi, **pmc_raw_item})
            candidates = deduplicate_candidates(pmc + openalex)
            record_attempts: list[dict[str, str]] = []
            successful: dict[str, str] | None = None
            for candidate in candidates:
                attempt = download_pdf(record_id, doi, candidate, pdf_dir)
                pdf_log.append(attempt)
                record_attempts.append(attempt)
                if attempt["attempt_status"] == "legal_pdf_downloaded":
                    successful = attempt
                    break
            if successful:
                follow_up_status = "legal_pdf_downloaded_from_follow_up"
                next_action = "hold full-text eligibility assessment until required audit is complete"
                notes = "Verified PDF retrieved from a provenance-vetted legal public source; retrieval alone is not an eligibility decision."
            elif pmc_raw_item["status"] == "matching_pmc_dataset_xml_available_no_pdf":
                follow_up_status = "legal_machine_readable_full_text_available_no_pdf"
                next_action = "hold assessment until audit; seek permitted PDF or use approved library access if needed"
                notes = "Official PMC Article Dataset has matching XML but no distributable PDF; PMC article-page scraping was not used."
            elif candidates:
                follow_up_status = "legal_pdf_candidate_not_verified_after_follow_up"
                next_action = "use library access or manually open the provenance-vetted public source"
                notes = "At least one legal PDF candidate was found but no response passed the PDF signature check."
            else:
                follow_up_status = "no_additional_legal_pdf_candidate_identified"
                next_action = "seek library access or author/repository copy after audit"
                notes = "No new provenance-vetted legal PDF URL was identified; this is not an exclusion."
            queue_output.append(
                {
                    "screening_record_id": record_id,
                    "title": source["title"],
                    "doi": doi,
                    "prior_retrieval_status": previous["retrieval_status"],
                    "openalex_metadata_status": openalex_status,
                    "pmc_dataset_status": pmc_raw_item["status"],
                    "pmc_dataset_license": "; ".join(
                        sorted({str(item.get("license_code") or "") for item in pmc_raw_item["records"] if item.get("license_code")})
                    ),
                    "legal_pdf_candidates_discovered": str(len(candidates)),
                    "legal_pdf_download_attempts": str(len(record_attempts)),
                    "retrieval_follow_up_status": follow_up_status,
                    "verified_pdf_file": successful["file_name"] if successful else "",
                    "verified_pdf_bytes": successful["bytes_downloaded"] if successful else "",
                    "verified_pdf_sha256": successful["sha256"] if successful else "",
                    "retrieval_next_action": next_action,
                    "notes": notes,
                }
            )
        counts = Counter(row["retrieval_follow_up_status"] for row in queue_output)
        downloaded = [row for row in queue_output if row["retrieval_follow_up_status"] == "legal_pdf_downloaded_from_follow_up"]
        summary: dict[str, Any] = {
            "run_id": output_dir.name,
            "created_at_utc": utc_now(),
            "status": "legal_retrieval_follow_up_complete_full_text_eligibility_deferred_pending_audit",
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "title_abstract_decisions_modified": False,
            "full_text_eligibility_decisions_made": 0,
            "citation_chaining_performed": False,
            "charms_extraction_performed": False,
            "probast_appraisal_performed": False,
            "source_prior_access_log": str(prior_log_path),
            "source_prior_access_log_sha256": sha256(prior_log_path),
            "source_retrieval_queue": str(retrieval_queue_path),
            "source_retrieval_queue_sha256": sha256(retrieval_queue_path),
            "source_retrieval_summary": str(retrieval_summary_path),
            "source_retrieval_summary_sha256": sha256(retrieval_summary_path),
            "unverified_candidates_followed_up": len(queue_output),
            "additional_verified_pdfs_downloaded": len(downloaded),
            "follow_up_status_counts": dict(sorted(counts.items())),
            "pmc_automated_access_method": "official_entrez_esearch_to_pmc_cloud_s3_pipeline",
            "pmc_article_page_scraping_performed": False,
            "openalex_o03_retrieval_boundary": source_summary["openalex_o03_retrieval_boundary"],
            "outputs": {
                "follow_up_queue": "legal_retrieval_follow_up_queue.csv",
                "pdf_attempt_log": "legal_pdf_download_attempt_log.csv",
                "metadata_access_log": "metadata_access_log.csv",
                "openalex_metadata": "openalex_metadata_recheck_raw.json",
                "pmc_dataset_metadata": "pmc_dataset_metadata_recheck_raw.json",
                "pdf_directory": "pdfs",
            },
        }
        write_csv(temporary_dir / "legal_retrieval_follow_up_queue.csv", QUEUE_FIELDS, queue_output)
        write_csv(temporary_dir / "legal_pdf_download_attempt_log.csv", PDF_LOG_FIELDS, pdf_log)
        write_csv(temporary_dir / "metadata_access_log.csv", METADATA_LOG_FIELDS, metadata_log)
        (temporary_dir / "openalex_metadata_recheck_raw.json").write_text(
            json.dumps(openalex_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (temporary_dir / "pmc_dataset_metadata_recheck_raw.json").write_text(
            json.dumps(pmc_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (temporary_dir / "retrieval_follow_up_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        readme = (
            "# Legal Retrieval Follow-up — Cross-Source Batch 01\n\n"
            "This package follows up the 19 Batch 01 candidates without a previously verified PDF. "
            "It only uses OpenAlex locations marked open access, repository PDF links declared by those locations, "
            "and the official NCBI ESearch-to-PMC Cloud S3 pipeline. It uses no credentials and does not scrape PMC article pages.\n\n"
            "A retrieved PDF is an access artifact only. No full-text eligibility decision, citation chaining, CHARMS extraction, "
            "or PROBAST appraisal is made before the required duplicate and Batch 01 screening audits are complete. Failed or absent "
            "legal access is not an exclusion.\n\n"
            "OpenAlex O03 remains 200 archived records from 223 reported results; the other 23 are not acquired due to the retrieval cap, "
            "not screened, and not exclusions.\n"
        )
        (temporary_dir / "README.md").write_text(readme, encoding="utf-8")
        temporary_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return output_dir, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior-log", type=Path, default=DEFAULT_PRIOR_LOG)
    parser.add_argument("--retrieval-queue", type=Path, default=DEFAULT_RETRIEVAL_QUEUE)
    parser.add_argument("--retrieval-summary", type=Path, default=DEFAULT_RETRIEVAL_SUMMARY)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        unresolved = sum(
            row["retrieval_status"] != "legal_oa_pdf_downloaded"
            for row in read_csv(args.prior_log.resolve())
        )
        print(
            json.dumps(
                {
                    "unverified_candidates_for_follow_up": unresolved,
                    "target_output_directory": str(args.output_dir.resolve()),
                    "target_output_directory_exists": args.output_dir.exists(),
                    "full_text_eligibility_decisions_will_be_made": 0,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    output_dir, summary = execute_follow_up(
        args.prior_log, args.retrieval_queue, args.retrieval_summary, args.output_dir
    )
    print(output_dir)
    print(
        json.dumps(
            {
                "additional_verified_pdfs_downloaded": summary["additional_verified_pdfs_downloaded"],
                "follow_up_status_counts": summary["follow_up_status_counts"],
                "full_text_eligibility_decisions_made": 0,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
