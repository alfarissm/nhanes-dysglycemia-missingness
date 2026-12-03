"""Retrieve provenance-vetted legal full text for external SLR candidates.

The only retrieval routes are OpenAlex locations marked open access (including
repository pages that explicitly declare a PDF) and NCBI's official PMC
ESearch-to-Cloud-S3 Article Dataset pipeline. No credentials, paywall bypass,
publisher-page scraping, or automatic exclusion is used. A failed download is
recorded as unresolved access, never as an eligibility exclusion.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
import time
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
DEFAULT_PRIORITY_QUEUE = (
    LITERATURE_REVIEW_DIR
    / "screening_reports"
    / "20261004_cross_source_manual_screening_complete"
    / "full_text_review_priority_queue.csv"
)
DEFAULT_OUTPUT_DIR = LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_all_candidates_legal_retrieval"
DEFAULT_PRIOR_PDF_LOGS = (
    LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_batch_01_legal_oa_pdf_attempt" / "legal_oa_pdf_access_log.csv",
    LITERATURE_REVIEW_DIR / "full_text_retrieval" / "20261004_cross_source_batch_01_legal_retrieval_follow_up" / "legal_pdf_download_attempt_log.csv",
)

USER_AGENT = "OpenCode SLR legal full-text retrieval; public OA metadata/repositories only"
MAX_PDF_BYTES = 30 * 1024 * 1024
MAX_XML_BYTES = 20 * 1024 * 1024
OPENALEX_DELAY_SECONDS = 0.15
S3_BUCKET_HTTPS = "https://pmc-oa-opendata.s3.amazonaws.com/"
S3_NAMESPACE = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

RETRIEVAL_FIELDS = [
    "retrieval_order",
    "priority_tier",
    "priority_label",
    "screening_batch",
    "screening_record_id",
    "source_databases",
    "search_ids",
    "title",
    "authors",
    "year",
    "journal",
    "doi",
    "pmid",
    "assistant_decision",
    "openalex_lookup_status",
    "openalex_work_id",
    "openalex_match_basis",
    "pmc_dataset_status",
    "legal_pdf_candidates_discovered",
    "legal_xml_candidates_discovered",
    "legal_download_attempts",
    "retrieval_status",
    "verified_full_text_type",
    "verified_full_text_file",
    "verified_full_text_bytes",
    "verified_full_text_sha256",
    "legal_basis",
    "license",
    "source_url",
    "retrieval_next_action",
    "notes",
]
ACCESS_LOG_FIELDS = [
    "screening_record_id",
    "priority_tier",
    "doi",
    "pmid",
    "service",
    "legal_basis",
    "license",
    "request_url",
    "attempted_at_utc",
    "http_status",
    "content_type",
    "status",
    "final_url",
    "bytes_downloaded",
    "sha256",
    "detail",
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


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_doi(value: str | None) -> str:
    result = (value or "").strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if result.startswith(prefix):
            result = result[len(prefix):]
    return result.rstrip(".")


def normalize_title(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def base_log(record: dict[str, str], service: str, url: str, **extra: str) -> dict[str, str]:
    return {
        "screening_record_id": record["screening_record_id"],
        "priority_tier": record["priority_tier"],
        "doi": record.get("doi", ""),
        "pmid": record.get("pmid", ""),
        "service": service,
        "legal_basis": extra.get("legal_basis", ""),
        "license": extra.get("license", ""),
        "request_url": url,
        "attempted_at_utc": utc_now(),
        "http_status": "",
        "content_type": "",
        "status": "",
        "final_url": "",
        "bytes_downloaded": "",
        "sha256": "",
        "detail": "",
        "error": "",
    }


def get_bytes(url: str, *, max_bytes: int) -> tuple[bytes | None, dict[str, str]]:
    event = {"http_status": "", "content_type": "", "final_url": "", "error": ""}
    try:
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=45) as response:  # nosec B310: vetted public OA provenance routes only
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
                    raise ValueError(f"Response exceeds {max_bytes} byte limit")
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
        event["error"] = f"Invalid JSON: {error}"
        return None, event


class PdfLinkParser(HTMLParser):
    """Extract only repository-declared PDF links."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        if tag.lower() == "meta" and values.get("name", "").lower() == "citation_pdf_url":
            self.links.append(values.get("content", ""))
        elif tag.lower() == "link" and values.get("type", "").lower() == "application/pdf":
            self.links.append(values.get("href", ""))


def repository_declared_pdf_urls(record: dict[str, str], landing_url: str, log_rows: list[dict[str, str]]) -> list[str]:
    log = base_log(record, "openalex_oa_repository_landing_page", landing_url, legal_basis="openalex_oa_repository_declared_pdf")
    payload, event = get_bytes(landing_url, max_bytes=5 * 1024 * 1024)
    log.update({key: event[key] for key in ("http_status", "content_type", "final_url", "error")})
    if payload is None:
        log["status"] = "request_failed"
        log_rows.append(log)
        return []
    parser = PdfLinkParser()
    parser.feed(payload.decode("utf-8", errors="replace"))
    urls: list[str] = []
    for link in parser.links:
        url = urljoin(event["final_url"] or landing_url, link.strip())
        if urlparse(url).scheme in {"http", "https"} and url not in urls:
            urls.append(url)
    log.update({"status": "pdf_metadata_parsed", "detail": f"declared_pdf_urls={len(urls)}"})
    log_rows.append(log)
    return urls


def lookup_openalex(record: dict[str, str], log_rows: list[dict[str, str]]) -> tuple[dict[str, Any] | None, str, str]:
    """Look up a DOI, or use an exact-normalized-title match when DOI is absent."""
    doi = normalize_doi(record.get("doi"))
    if doi:
        url = f"https://api.openalex.org/works/{quote('https://doi.org/' + doi, safe='')}?select=id,doi,display_name,open_access,locations"
        log = base_log(record, "openalex_work_by_doi", url)
        payload, event = get_json(url)
        log.update({key: event[key] for key in ("http_status", "content_type", "final_url", "error")})
        log["status"] = "success" if payload is not None else "request_failed"
        log_rows.append(log)
        time.sleep(OPENALEX_DELAY_SECONDS)
        return payload, ("success" if payload else "lookup_failed"), ("doi_exact" if payload else "")
    title = record.get("title", "")
    url = "https://api.openalex.org/works?per-page=5&search=" + quote(title) + "&select=id,doi,display_name,open_access,locations"
    log = base_log(record, "openalex_work_by_exact_title", url)
    payload, event = get_json(url)
    log.update({key: event[key] for key in ("http_status", "content_type", "final_url", "error")})
    selected: dict[str, Any] | None = None
    if payload is not None:
        normalized = normalize_title(title)
        for item in payload.get("results") or []:
            if normalize_title(str(item.get("display_name") or "")) == normalized:
                selected = item
                break
    log.update({"status": "exact_title_match" if selected else "no_exact_title_match"})
    log_rows.append(log)
    time.sleep(OPENALEX_DELAY_SECONDS)
    return selected, ("success" if selected else "no_exact_title_match"), ("normalized_title_exact" if selected else "")


def s3_to_https(value: str) -> str:
    if not value.startswith("s3://pmc-oa-opendata/"):
        raise ValueError(f"Unexpected PMC S3 URL: {value}")
    return S3_BUCKET_HTTPS + value.removeprefix("s3://pmc-oa-opendata/")


def pmc_dataset_candidates(record: dict[str, str], log_rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], str, list[dict[str, Any]]]:
    """Discover PDF/XML through the official PMC ESearch-to-S3 path only."""
    doi = normalize_doi(record.get("doi"))
    pmid = (record.get("pmid") or "").strip()
    if doi:
        term = f"{doi}[doi] AND (open_access[Filter] OR author_manuscript[Filter])"
    elif pmid:
        term = f"{pmid}[pmid] AND (open_access[Filter] OR author_manuscript[Filter])"
    else:
        return [], "not_attempted_no_doi_or_pmid", []
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pmc&retmode=json&term=" + quote(term)
    search_log = base_log(record, "pmc_esearch", search_url)
    search_payload, event = get_json(search_url)
    search_log.update({key: event[key] for key in ("http_status", "content_type", "final_url", "error")})
    if search_payload is None:
        search_log["status"] = "request_failed"
        log_rows.append(search_log)
        return [], "pmc_esearch_failed", []
    identifiers = search_payload.get("esearchresult", {}).get("idlist", [])
    search_log.update({"status": "success", "detail": f"pmc_ids={len(identifiers)}"})
    log_rows.append(search_log)
    candidates: list[dict[str, str]] = []
    raw_metadata: list[dict[str, Any]] = []
    for numeric_id in identifiers:
        pmcid = f"PMC{numeric_id}"
        list_url = "https://pmc-oa-opendata.s3.amazonaws.com/?list-type=2&delimiter=/&prefix=" + quote(f"{pmcid}.")
        list_log = base_log(record, "pmc_cloud_s3_listing", list_url)
        listing, list_event = get_bytes(list_url, max_bytes=5 * 1024 * 1024)
        list_log.update({key: list_event[key] for key in ("http_status", "content_type", "final_url", "error")})
        if listing is None:
            list_log["status"] = "request_failed"
            log_rows.append(list_log)
            continue
        try:
            root = ET.fromstring(listing)
            versions = [
                node.text.rstrip("/")
                for node in root.findall(".//s3:CommonPrefixes/s3:Prefix", S3_NAMESPACE)
                if node.text
            ]
            list_log.update({"status": "success", "detail": f"versions={len(versions)}"})
            log_rows.append(list_log)
        except ET.ParseError as error:
            list_log.update({"status": "invalid_xml", "error": str(error)})
            log_rows.append(list_log)
            continue
        for version in versions:
            metadata_url = f"{S3_BUCKET_HTTPS}{version}/{version}.json"
            metadata_log = base_log(record, "pmc_cloud_s3_metadata", metadata_url)
            metadata, metadata_event = get_json(metadata_url)
            metadata_log.update({key: metadata_event[key] for key in ("http_status", "content_type", "final_url", "error")})
            if metadata is None:
                metadata_log["status"] = "request_failed"
                log_rows.append(metadata_log)
                continue
            matched = (
                normalize_doi(str(metadata.get("doi") or "")) == doi
                if doi
                else str(metadata.get("pmid") or "") == pmid
            )
            if not matched:
                metadata_log.update({"status": "identifier_mismatch_skipped"})
                log_rows.append(metadata_log)
                continue
            pdf_url = str(metadata.get("pdf_url") or "")
            xml_url = str(metadata.get("xml_url") or "")
            license_name = str(metadata.get("license_code") or "")
            metadata_log.update(
                {
                    "status": "success",
                    "license": license_name,
                    "detail": json.dumps({"pdf_available": bool(pdf_url), "xml_available": bool(xml_url), "pmcid": metadata.get("pmcid")}),
                }
            )
            log_rows.append(metadata_log)
            raw_metadata.append(metadata)
            if pdf_url:
                candidates.append({"url": s3_to_https(pdf_url), "file_type": "pdf", "legal_basis": "pmc_cloud_article_dataset_pdf", "license": license_name})
            if xml_url:
                candidates.append({"url": s3_to_https(xml_url), "file_type": "xml", "legal_basis": "pmc_cloud_article_dataset_xml", "license": license_name})
    if not candidates:
        return [], "no_matching_pmc_dataset_full_text", raw_metadata
    if any(candidate["file_type"] == "pdf" for candidate in candidates):
        return candidates, "matching_pmc_dataset_pdf_available", raw_metadata
    return candidates, "matching_pmc_dataset_xml_available_no_pdf", raw_metadata


def openalex_candidates(record: dict[str, str], payload: dict[str, Any] | None, log_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    if payload is None:
        return []
    candidates: list[dict[str, str]] = []
    for location in payload.get("locations") or []:
        if not location.get("is_oa"):
            continue
        license_name = str(location.get("license") or "")
        direct_pdf = str(location.get("pdf_url") or "")
        if direct_pdf:
            candidates.append({"url": direct_pdf, "file_type": "pdf", "legal_basis": "openalex_oa_location_direct_pdf", "license": license_name})
        source = location.get("source") or {}
        landing_url = str(location.get("landing_page_url") or "")
        if (
            landing_url
            and source.get("type") == "repository"
            and "pmc.ncbi.nlm.nih.gov" not in landing_url
            and "ncbi.nlm.nih.gov/pmc" not in landing_url
        ):
            for repository_pdf in repository_declared_pdf_urls(record, landing_url, log_rows):
                candidates.append({"url": repository_pdf, "file_type": "pdf", "legal_basis": "openalex_oa_repository_declared_pdf", "license": license_name})
    return candidates


def deduplicate_candidates(candidates: list[dict[str, str]]) -> list[dict[str, str]]:
    output: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for candidate in candidates:
        key = (candidate["file_type"], candidate["url"].strip())
        if key in seen or urlparse(candidate["url"]).scheme not in {"http", "https"}:
            continue
        seen.add(key)
        output.append(candidate)
    # Prefer PDF to XML if both are legal options.
    return sorted(output, key=lambda candidate: (candidate["file_type"] != "pdf", candidate["url"]))


def download_candidate(record: dict[str, str], candidate: dict[str, str], stage_dir: Path, log_rows: list[dict[str, str]]) -> dict[str, str] | None:
    file_type = candidate["file_type"]
    directory = stage_dir / ("pdfs" if file_type == "pdf" else "xml")
    directory.mkdir(exist_ok=True)
    final_path = directory / f"{record['screening_record_id']}.{file_type}"
    temporary_path = directory / f".{record['screening_record_id']}.partial"
    max_bytes = MAX_PDF_BYTES if file_type == "pdf" else MAX_XML_BYTES
    log = base_log(
        record,
        "legal_full_text_download",
        candidate["url"],
        legal_basis=candidate["legal_basis"],
        license=candidate["license"],
    )
    payload, event = get_bytes(candidate["url"], max_bytes=max_bytes)
    log.update({key: event[key] for key in ("http_status", "content_type", "final_url", "error")})
    if payload is None:
        log["status"] = "download_failed"
        log_rows.append(log)
        return None
    valid = payload.startswith(b"%PDF-") if file_type == "pdf" else payload.lstrip().startswith(b"<")
    if not valid:
        log.update({"status": "downloaded_response_wrong_signature", "bytes_downloaded": str(len(payload)), "error": "Response did not have the expected file signature."})
        log_rows.append(log)
        return None
    try:
        if file_type == "xml":
            ET.fromstring(payload)
        temporary_path.write_bytes(payload)
        temporary_path.replace(final_path)
    except (ET.ParseError, OSError) as error:
        temporary_path.unlink(missing_ok=True)
        log.update({"status": "downloaded_file_validation_failed", "bytes_downloaded": str(len(payload)), "error": str(error)})
        log_rows.append(log)
        return None
    digest = hashlib.sha256(payload).hexdigest()
    log.update({"status": "legal_full_text_downloaded", "bytes_downloaded": str(len(payload)), "sha256": digest, "detail": str(final_path.relative_to(stage_dir))})
    log_rows.append(log)
    return {
        "file_type": file_type,
        "file": str(final_path.relative_to(stage_dir)),
        "bytes": str(len(payload)),
        "sha256": digest,
        "legal_basis": candidate["legal_basis"],
        "license": candidate["license"],
        "source_url": event["final_url"] or candidate["url"],
    }


def prior_verified_full_text() -> dict[str, dict[str, str]]:
    output: dict[str, dict[str, str]] = {}
    for log_path in DEFAULT_PRIOR_PDF_LOGS:
        if not log_path.exists():
            continue
        for row in read_csv(log_path):
            status = row.get("retrieval_status") or row.get("attempt_status")
            if status != "legal_oa_pdf_downloaded" and status != "legal_pdf_downloaded":
                continue
            file_name = row.get("file_name", "")
            candidate_path = log_path.parent / "pdfs" / file_name
            if not file_name or not candidate_path.exists() or not candidate_path.read_bytes().startswith(b"%PDF-"):
                continue
            output[row["screening_record_id"]] = {
                "file_type": "pdf",
                "file": str(candidate_path),
                "bytes": str(candidate_path.stat().st_size),
                "sha256": sha256(candidate_path),
                "legal_basis": row.get("legal_basis", "prior_openalex_legal_oa_pdf") or "prior_openalex_legal_oa_pdf",
                "license": row.get("license", ""),
                "source_url": row.get("source_url", row.get("legal_oa_pdf_url", "")),
            }
    return output


def run_retrieval(
    priority_queue_path: Path = DEFAULT_PRIORITY_QUEUE,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, dict[str, Any]]:
    priority_queue_path = priority_queue_path.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    if not priority_queue_path.exists():
        raise FileNotFoundError(f"Missing priority queue: {priority_queue_path}")
    records = read_csv(priority_queue_path)
    if len(records) != 250 or len({row["screening_record_id"] for row in records}) != 250:
        raise ValueError("Expected exactly 250 unique full-text candidates.")
    if any(row["assistant_decision"] != "full_text_review" for row in records):
        raise ValueError("The priority queue must contain only full_text_review candidates.")
    tier_order = {"P1": 1, "P2": 2, "P3": 3}
    records.sort(key=lambda row: (tier_order.get(row["priority_tier"], 99), row["screening_batch"], row["screening_record_id"]))
    prior_files = prior_verified_full_text()
    access_logs: list[dict[str, str]] = []
    retrieval_rows: list[dict[str, str]] = []
    raw_openalex: list[dict[str, Any]] = []
    raw_pmc: list[dict[str, Any]] = []

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        for order, record in enumerate(records, start=1):
            prior = prior_files.get(record["screening_record_id"])
            openalex_payload: dict[str, Any] | None = None
            openalex_status = "not_checked_prior_verified_pdf" if prior else ""
            openalex_match_basis = "" if not prior else "prior_verified_pdf"
            pmc_status = "not_checked_prior_verified_pdf" if prior else ""
            candidates: list[dict[str, str]] = []
            pmc_raw: list[dict[str, Any]] = []
            if prior is None:
                openalex_payload, openalex_status, openalex_match_basis = lookup_openalex(record, access_logs)
                candidates.extend(openalex_candidates(record, openalex_payload, access_logs))
                pmc_candidates, pmc_status, pmc_raw = pmc_dataset_candidates(record, access_logs)
                candidates.extend(pmc_candidates)
                raw_openalex.append({"screening_record_id": record["screening_record_id"], "lookup_status": openalex_status, "match_basis": openalex_match_basis, "payload": openalex_payload})
                raw_pmc.append({"screening_record_id": record["screening_record_id"], "status": pmc_status, "metadata": pmc_raw})
            candidates = deduplicate_candidates(candidates)
            verified = prior
            attempts = 0
            if verified is None:
                for candidate in candidates:
                    attempts += 1
                    verified = download_candidate(record, candidate, stage_dir, access_logs)
                    if verified is not None:
                        break
            pdf_candidates = sum(candidate["file_type"] == "pdf" for candidate in candidates)
            xml_candidates = sum(candidate["file_type"] == "xml" for candidate in candidates)
            if verified is not None:
                status = "legal_full_text_available_from_prior_run" if prior else "legal_full_text_downloaded"
                next_action = "extract text and perform provisional full-text eligibility assessment"
                notes = "Legal full text is available; availability alone does not imply inclusion."
            elif candidates:
                status = "legal_full_text_candidate_not_verified"
                next_action = "retain unresolved; a provenance-vetted public candidate did not yield a validated PDF/XML"
                notes = "No candidate response passed the expected file validation; not an exclusion."
            else:
                status = "no_additional_legal_full_text_identified"
                next_action = "retain unresolved; legal OA metadata/repository/PMC routes did not identify usable full text"
                notes = "No legal full text was identified by the permitted routes; not an exclusion."
            retrieval_rows.append(
                {
                    "retrieval_order": str(order),
                    "priority_tier": record["priority_tier"],
                    "priority_label": record["priority_label"],
                    "screening_batch": record["screening_batch"],
                    "screening_record_id": record["screening_record_id"],
                    "source_databases": record["source_databases"],
                    "search_ids": record["search_ids"],
                    "title": record["title"],
                    "authors": record["authors"],
                    "year": record["year"],
                    "journal": record["journal"],
                    "doi": record["doi"],
                    "pmid": record["pmid"],
                    "assistant_decision": record["assistant_decision"],
                    "openalex_lookup_status": openalex_status,
                    "openalex_work_id": str((openalex_payload or {}).get("id") or ""),
                    "openalex_match_basis": openalex_match_basis,
                    "pmc_dataset_status": pmc_status,
                    "legal_pdf_candidates_discovered": str(pdf_candidates),
                    "legal_xml_candidates_discovered": str(xml_candidates),
                    "legal_download_attempts": str(attempts),
                    "retrieval_status": status,
                    "verified_full_text_type": verified["file_type"] if verified else "",
                    "verified_full_text_file": verified["file"] if verified else "",
                    "verified_full_text_bytes": verified["bytes"] if verified else "",
                    "verified_full_text_sha256": verified["sha256"] if verified else "",
                    "legal_basis": verified["legal_basis"] if verified else "",
                    "license": verified["license"] if verified else "",
                    "source_url": verified["source_url"] if verified else "",
                    "retrieval_next_action": next_action,
                    "notes": notes,
                }
            )
        status_counts = Counter(row["retrieval_status"] for row in retrieval_rows)
        tier_counts = {
            tier: dict(sorted(Counter(row["retrieval_status"] for row in retrieval_rows if row["priority_tier"] == tier).items()))
            for tier in ("P1", "P2", "P3")
        }
        summary: dict[str, Any] = {
            "run_id": output_dir.name,
            "created_at_utc": utc_now(),
            "status": "legal_retrieval_complete_full_text_eligibility_pending",
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "source_priority_queue": str(priority_queue_path),
            "source_priority_queue_sha256": sha256(priority_queue_path),
            "full_text_candidates": len(records),
            "retrieval_order": ["P1", "P2", "P3"],
            "prior_verified_legal_pdfs_reused": len(prior_files),
            "retrieval_status_counts": dict(sorted(status_counts.items())),
            "retrieval_status_counts_by_priority_tier": tier_counts,
            "permitted_routes": [
                "OpenAlex locations marked open access",
                "OpenAlex-identified repository pages with explicitly declared PDF links",
                "official PMC ESearch-to-Cloud-S3 Article Dataset pipeline",
            ],
            "disallowed_routes_not_used": ["credentials", "paywall bypass", "publisher-page scraping", "unvetted web PDF links"],
            "outputs": {
                "retrieval_ledger": "legal_full_text_retrieval_ledger.csv",
                "access_log": "legal_full_text_access_log.csv",
                "openalex_metadata": "openalex_metadata_raw.json",
                "pmc_metadata": "pmc_dataset_metadata_raw.json",
                "pdf_directory": "pdfs",
                "xml_directory": "xml",
            },
        }
        write_csv(stage_dir / "legal_full_text_retrieval_ledger.csv", RETRIEVAL_FIELDS, retrieval_rows)
        write_csv(stage_dir / "legal_full_text_access_log.csv", ACCESS_LOG_FIELDS, access_logs)
        (stage_dir / "openalex_metadata_raw.json").write_text(json.dumps(raw_openalex, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "pmc_dataset_metadata_raw.json").write_text(json.dumps(raw_pmc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "retrieval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        readme = """# Legal full-text retrieval — all external candidates

The 250 candidates were processed sequentially in the documented P1, P2, P3
order. Only provenance-vetted OpenAlex OA locations/repositories and the
official PMC ESearch-to-Cloud-S3 Article Dataset pipeline were used. Existing
verified legal Batch 01 PDFs were referenced rather than re-downloaded.

An inaccessible, failed, or unavailable full text remains unresolved and is not
an exclusion. Downloaded full text supports a subsequent provisional eligibility
assessment but does not establish final inclusion.
"""
        (stage_dir / "README.md").write_text(readme, encoding="utf-8")
        stage_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return output_dir, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--priority-queue", type=Path, default=DEFAULT_PRIORITY_QUEUE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"target_output_directory": str(args.output_dir.resolve()), "target_output_directory_exists": args.output_dir.exists()}, indent=2))
        return
    output_dir, summary = run_retrieval(args.priority_queue, args.output_dir)
    print(output_dir)
    print(json.dumps({"full_text_candidates": summary["full_text_candidates"], "retrieval_status_counts": summary["retrieval_status_counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
