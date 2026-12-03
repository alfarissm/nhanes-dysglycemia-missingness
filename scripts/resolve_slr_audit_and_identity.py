#!/usr/bin/env python3
"""Reconcile the bounded SLR citation-chain identity conflicts and audit ledgers.

This module creates *derived* audit, identity-resolution, and priority-queue
artifacts.  It never edits raw exports, the protected canonical queue, original
screening ledgers, historical PubMed ledgers, or the earlier provisional
citation-chain package.  All outputs remain an agent first-pass reconciliation
and explicitly do not claim an independent second review.

Only targeted bibliographic metadata requests are made for the 27 pre-existing
citation title/identifier conflicts: Crossref DOI metadata and PubMed DOI
lookups.  No database search, broad citation chaining, full-text retrieval, or
publisher full-text scraping is performed here.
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
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


RUN_ID = "20261004_agent_audit_identity_reconciliation_revision_02"
REVIEW_DATE = "2026-10-04"
REVIEWER = "GPT-5.6 Terra agent (not an independent second reviewer)"
REVIEW_STATUS = "agent_provisional_reconciliation_pending_user_or_supervisor_audit"
USER_AGENT = "OpenCode thesis SLR targeted identity metadata reconciliation"

LITERATURE = ROOT / "docs" / "literature_review"
CITATION_DIR = LITERATURE / "citation_chaining" / "20261004_limited_provisional_openalex_citation_chaining"
EXTERNAL_SCREENING_DIR = LITERATURE / "screening_reports" / "20261004_cross_source_manual_screening_complete"
EXTERNAL_RETRIEVAL_DIR = LITERATURE / "full_text_retrieval" / "20261004_cross_source_all_candidates_legal_retrieval"
EXTERNAL_FULL_TEXT_DIR = LITERATURE / "full_text_screening" / "20261004_cross_source_provisional_full_text_review"
PRIOR_AUDIT_DIR = LITERATURE / "audit_packages" / "20261004_agent_consistency_audit_all_external"
MANUAL_AUDIT_DIR = LITERATURE / "audit_packages" / "20261004_manual_deduplication_and_batch_01_screening"
PUBMED_LEDGER = LITERATURE / "full_text_screening_log.csv"

DEFAULT_OUTPUT_DIR = LITERATURE / "audit_packages" / RUN_ID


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


def normalize_doi(value: str | None) -> str:
    text = (value or "").strip().casefold()
    text = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", text)
    text = re.sub(r"^doi\s*:\s*", "", text)
    return text.rstrip(".,;") if text.startswith("10.") else ""


def normalize_title(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "").casefold()
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^\w]+", "", text, flags=re.UNICODE)


def get_bytes(url: str, max_bytes: int = 10 * 1024 * 1024) -> tuple[bytes | None, dict[str, str]]:
    event = {"http_status": "", "content_type": "", "final_url": "", "error": ""}
    try:
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=45) as response:  # nosec B310: targeted public metadata endpoints
            event.update(
                {
                    "http_status": str(response.status),
                    "content_type": response.headers.get_content_type(),
                    "final_url": response.url,
                }
            )
            payload = response.read(max_bytes + 1)
        if len(payload) > max_bytes:
            raise ValueError(f"Response exceeded {max_bytes} bytes")
        return payload, event
    except HTTPError as error:
        event.update({"http_status": str(error.code), "error": str(error)})
    except URLError as error:
        event["error"] = str(error.reason)
    except (TimeoutError, OSError, ValueError) as error:
        event["error"] = str(error)
    return None, event


def get_json(url: str) -> tuple[dict[str, Any] | None, dict[str, str]]:
    payload, event = get_bytes(url)
    if payload is None:
        return None, event
    try:
        return json.loads(payload.decode("utf-8")), event
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        event["error"] = f"Invalid JSON: {error}"
        return None, event


def first_text(node: ET.Element | None, path: str) -> str:
    if node is None:
        return ""
    child = node.find(path)
    return "".join(child.itertext()).strip() if child is not None else ""


def pubmed_record_summary(xml_text: str) -> dict[str, str]:
    """Extract only bibliographic fields needed to adjudicate DOI/report identity."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        return {"parse_error": str(error)}
    article = root.find(".//PubmedArticle")
    if article is None:
        return {"parse_error": "No PubmedArticle returned"}
    citation = article.find("MedlineCitation")
    return {
        "pmid": first_text(citation, "PMID"),
        "title": first_text(citation, "Article/ArticleTitle"),
        "journal": first_text(citation, "Article/Journal/Title"),
        "volume": first_text(citation, "Article/Journal/JournalIssue/Volume"),
        "issue": first_text(citation, "Article/Journal/JournalIssue/Issue"),
        "pages": first_text(citation, "Article/Pagination/MedlinePgn"),
        "publication_types": "; ".join(
            "".join(item.itertext()).strip()
            for item in citation.findall("Article/PublicationTypeList/PublicationType")
            if "".join(item.itertext()).strip()
        ) if citation is not None else "",
    }


def crossref_metadata(doi: str) -> tuple[dict[str, Any] | None, dict[str, str], str]:
    url = "https://api.crossref.org/works/" + quote(doi, safe="")
    payload, event = get_json(url)
    return ((payload or {}).get("message") if payload else None), event, url


def pubmed_metadata_for_doi(doi: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Use a DOI-specific PubMed lookup; this is not a broad literature search."""
    search_url = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&retmode=json&term="
        + quote(f"{doi}[doi]")
    )
    search_payload, search_event = get_json(search_url)
    raw: list[dict[str, Any]] = [{"query_type": "pubmed_doi_esearch", "url": search_url, "event": search_event, "payload": search_payload}]
    ids = [] if search_payload is None else list(search_payload.get("esearchresult", {}).get("idlist", []))
    result = {
        "lookup_status": "failed" if search_payload is None else ("not_found" if not ids else "matched"),
        "pmid": ";".join(str(identifier) for identifier in ids),
        "title": "",
        "journal": "",
        "volume": "",
        "issue": "",
        "pages": "",
        "publication_types": "",
    }
    if not ids:
        return result, raw
    fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&retmode=xml&id=" + quote(",".join(ids), safe=",")
    xml_payload, fetch_event = get_bytes(fetch_url)
    xml_text = xml_payload.decode("utf-8", errors="replace") if xml_payload is not None else ""
    raw.append({"query_type": "pubmed_doi_efetch", "url": fetch_url, "event": fetch_event, "payload_xml": xml_text})
    if not xml_text:
        result["lookup_status"] = "matched_efetch_failed"
        return result, raw
    summary = pubmed_record_summary(xml_text)
    if "parse_error" in summary:
        result["lookup_status"] = "matched_efetch_parse_failed"
        return result, raw
    result.update(summary)
    return result, raw


def year_from_crossref(item: dict[str, Any]) -> str:
    for key in ("published-print", "published-online", "published", "issued", "created"):
        values = item.get(key, {}).get("date-parts", []) if isinstance(item.get(key), dict) else []
        if values and values[0]:
            return "-".join(str(part) for part in values[0])
    return ""


def people_from_crossref(item: dict[str, Any]) -> str:
    people = item.get("author") or item.get("editor") or []
    values = []
    for person in people:
        if not isinstance(person, dict):
            continue
        name = " ".join(piece for piece in (str(person.get("given") or ""), str(person.get("family") or "")) if piece).strip()
        values.append(name or str(person.get("name") or ""))
    return "; ".join(value for value in values if value)


# The member-level decisions below are deliberately explicit.  A conflict is
# resolved at *report/study identity* level, while retained distinct editions,
# chapters, reviews, and journal reports remain traceable individual records.
# No raw citation-chain row is removed or overwritten.
IDENTITY_RESOLUTION: dict[str, dict[str, str]] = {
    "C0002": {"group": "IG01_elements_statistical_learning", "work": "IG01A", "canonical": "C0002", "action": "retain_distinct_book_edition", "decision": "background_only", "priority": "", "reason": "Crossref identifies a 2001 first-edition book, distinct from the 2009 second-edition records."},
    "C0157": {"group": "IG01_elements_statistical_learning", "work": "IG01B", "canonical": "C0157", "action": "retain_distinct_book_edition", "decision": "background_only", "priority": "", "reason": "Crossref identifies a 2009 second-edition book; retain separately from the 2001 first edition."},
    "C0249": {"group": "IG01_elements_statistical_learning", "work": "IG01B", "canonical": "C0157", "action": "merge_duplicate_electronic_identifier_into_C0157", "decision": "", "priority": "", "reason": "Crossref's DOI metadata for 10.1007/b94608 resolves to the same 2009 second-edition DOI and bibliographic work as C0157."},
    "C0027": {"group": "IG02_introduction_bootstrap", "work": "IG02A", "canonical": "C0027", "action": "retain_distinct_book", "decision": "background_only", "priority": "", "reason": "Crossref identifies a 1994 Efron and Tibshirani book."},
    "C0251": {"group": "IG02_introduction_bootstrap", "work": "IG02B", "canonical": "C0251", "action": "retain_distinct_journal_review_or_report", "decision": "background_only", "priority": "", "reason": "Crossref identifies a 1995 Technometrics journal article with an additional author and a different DOI, not the 1994 book."},
    "C0069": {"group": "IG03_ausdrisk", "work": "IG03", "canonical": "C0069", "action": "merge_study_level_metadata_alias_into_C0069", "decision": "full_text_review", "priority": "P1", "reason": "Exact title and author set match. PubMed DOI lookup for C0069 returns PMID 20170456, the adult AusDiab derivation/external-validation report; Crossref metadata shows conflicting pagination across the two DOI deposits. Retain both DOI values as provenance but use the PubMed-linked report as the derived study-level representative."},
    "C0235": {"group": "IG03_ausdrisk", "work": "IG03", "canonical": "C0069", "action": "merge_study_level_metadata_alias_into_C0069", "decision": "", "priority": "", "reason": "Exact title/author/year/journal match with C0069. Crossref deposits differ in issue/pages, whereas PubMed ties C0069 to the substantive AusDiab report; preserve this DOI discrepancy for supervisor verification rather than treating it as two independent studies."},
    "C0071": {"group": "IG04_monogenic_diabetes", "work": "IG04A", "canonical": "C0071", "action": "retain_distinct_guideline_report", "decision": "exclude", "priority": "", "reason": "Crossref identifies a 2009 Pediatric Diabetes report, distinct from the 2014 updated report; pediatric diagnosis/management is outside the primary streams."},
    "C0167": {"group": "IG04_monogenic_diabetes", "work": "IG04B", "canonical": "C0167", "action": "retain_distinct_updated_guideline_report", "decision": "exclude", "priority": "", "reason": "Crossref identifies a 2014 Pediatric Diabetes updated report with a different author group and DOI; it is not a duplicate of C0071 and remains outside scope."},
    "C0073": {"group": "IG05_regression_modeling_strategies", "work": "IG05A", "canonical": "C0073", "action": "retain_distinct_book_edition", "decision": "background_only", "priority": "", "reason": "Crossref identifies the 2015 edition, distinct from the 2001 edition."},
    "C0217": {"group": "IG05_regression_modeling_strategies", "work": "IG05B", "canonical": "C0217", "action": "retain_distinct_book_edition", "decision": "background_only", "priority": "", "reason": "Crossref identifies the 2001 edition, distinct from the 2015 edition."},
    "C0115": {"group": "IG06_clinical_prediction_models", "work": "IG06A", "canonical": "C0115", "action": "retain_distinct_book_edition", "decision": "background_only", "priority": "", "reason": "Crossref identifies the 2019 second-edition book, distinct from the 2008/2009 first-edition record."},
    "C0232": {"group": "IG06_clinical_prediction_models", "work": "IG06B", "canonical": "C0232", "action": "retain_distinct_book_edition", "decision": "background_only", "priority": "", "reason": "Crossref identifies the first-edition book (issued 2009); retain separately from C0115."},
    "C0159": {"group": "IG07_classification_rules", "work": "IG07A", "canonical": "C0159", "action": "retain_distinct_journal_article", "decision": "background_only", "priority": "", "reason": "Crossref identifies a 1999 Technometrics article by Wade and Hand, distinct from the 1997 Biometrics article."},
    "C0248": {"group": "IG07_classification_rules", "work": "IG07B", "canonical": "C0248", "action": "retain_distinct_journal_article", "decision": "background_only", "priority": "", "reason": "Crossref identifies a 1997 Biometrics article by Ringrose and Hand, distinct from C0159."},
    "C0169": {"group": "IG08_random_forests", "work": "IG08A", "canonical": "C0169", "action": "retain_distinct_original_article", "decision": "background_only", "priority": "", "reason": "Crossref identifies Breiman's 2001 Machine Learning article, distinct from the 2012 book chapter."},
    "C0239": {"group": "IG08_random_forests", "work": "IG08B", "canonical": "C0239", "action": "retain_distinct_book_chapter", "decision": "background_only", "priority": "", "reason": "Crossref identifies a 2012 Ensemble Machine Learning book chapter, not a duplicate of Breiman's article."},
    "C0199": {"group": "IG09_prediction_estimation_attribution", "work": "IG09A", "canonical": "C0199", "action": "retain_distinct_journal_report", "decision": "background_only", "priority": "", "reason": "Crossref identifies a JASA article (vol. 115, issue 530, pp. 636-655); no registered version relation supports an automatic merge with C0211."},
    "C0211": {"group": "IG09_prediction_estimation_attribution", "work": "IG09B", "canonical": "C0211", "action": "retain_distinct_journal_report", "decision": "background_only", "priority": "", "reason": "Crossref identifies an International Statistical Review article (vol. 88 supplement); identical title/author alone does not justify an automatic merge without a registered relation."},
    "C0219": {"group": "IG10_uk_reach_ppe", "work": "IG10", "canonical": "C0244", "action": "merge_preprint_into_published_report_C0244", "decision": "", "priority": "", "reason": "Same title, author lineage, and UK-REACH cohort; Crossref classifies C0219 as posted content and C0244 as the 2022 journal article."},
    "C0244": {"group": "IG10_uk_reach_ppe", "work": "IG10", "canonical": "C0244", "action": "select_published_report", "decision": "exclude", "priority": "", "reason": "Published UK-REACH report selected over its preprint; the PPE association outcome is outside both primary evidence streams."},
    "C0277": {"group": "IG11_mody_bayesian", "work": "IG11", "canonical": "C0283", "action": "merge_preprint_into_published_report_C0283", "decision": "", "priority": "", "reason": "Same title, author lineage, rare-disease application, and year; Crossref classifies C0277 as posted content and C0283 as a BMC journal article."},
    "C0283": {"group": "IG11_mody_bayesian", "work": "IG11", "canonical": "C0283", "action": "select_published_report", "decision": "full_text_review", "priority": "P2", "reason": "Published MODY prediction-model report retained for full-text scope confirmation: it is a diabetes-subtype identification model, but adult population, screening setting, and missing-predictor relevance need verification."},
    "C0281": {"group": "IG12_insecticidal_nets", "work": "IG12", "canonical": "C0284", "action": "merge_preprint_into_published_report_C0284", "decision": "", "priority": "", "reason": "Same title, author lineage, and setting; Crossref classifies C0281 as posted content and C0284 as the Malaria Journal article."},
    "C0284": {"group": "IG12_insecticidal_nets", "work": "IG12", "canonical": "C0284", "action": "select_published_report", "decision": "exclude", "priority": "", "reason": "Published malaria/insecticide-net report selected over preprint; it is outside both primary evidence streams."},
    "C0305": {"group": "IG13_t2d_tolerability", "work": "IG13", "canonical": "C0312", "action": "merge_preprint_into_published_report_C0312", "decision": "", "priority": "", "reason": "Same title, author lineage, drug classes, and year; Crossref classifies C0305 as posted content and C0312 as a Diabetes, Obesity and Metabolism article."},
    "C0312": {"group": "IG13_t2d_tolerability", "work": "IG13", "canonical": "C0312", "action": "select_published_report", "decision": "exclude", "priority": "", "reason": "Published treatment-tolerability model selected over preprint. Its predicted outcome is drug tolerability, not dysglycemia screening/prediction, and no direct CCA/MI/IPW comparison is indicated in metadata."},
}


DECISION_ACTIONS = {
    "full_text_review": "Lawful full-text retrieval in the derived P1/P2/P3 queue, then agent-provisional eligibility assessment; supervisor audit remains required.",
    "background_only": "Retain as labelled background/context; do not retrieve as primary evidence under the protocol.",
    "exclude": "Do not retrieve as primary evidence; retain explicit identity and screening rationale for supervisor override.",
}


def crossref_fields(item: dict[str, Any] | None) -> dict[str, str]:
    if not item:
        return {
            "crossref_status": "lookup_failed_or_not_registered",
            "crossref_type": "",
            "crossref_title": "",
            "crossref_authors": "",
            "crossref_publisher": "",
            "crossref_container": "",
            "crossref_published": "",
            "crossref_volume": "",
            "crossref_issue": "",
            "crossref_pages": "",
            "crossref_url": "",
        }
    return {
        "crossref_status": "matched",
        "crossref_type": str(item.get("type") or ""),
        "crossref_title": "; ".join(str(value) for value in item.get("title", []) if value),
        "crossref_authors": people_from_crossref(item),
        "crossref_publisher": str(item.get("publisher") or ""),
        "crossref_container": "; ".join(str(value) for value in item.get("container-title", []) if value),
        "crossref_published": year_from_crossref(item),
        "crossref_volume": str(item.get("volume") or ""),
        "crossref_issue": str(item.get("issue") or ""),
        "crossref_pages": str(item.get("page") or ""),
        "crossref_url": str(item.get("URL") or ""),
    }


def priority_label(priority: str, origin: str) -> tuple[str, str]:
    if priority == "P1":
        return ("direct_core", f"{origin}: direct dysglycemia prediction or direct missing-predictor prediction-method candidate.")
    if priority == "P2":
        return ("scope_confirmation", f"{origin}: potentially eligible candidate needing full-text scope confirmation.")
    return ("context_or_uncertainty", f"{origin}: lower-priority or uncertain full-text candidate.")


def write_manifest(output_dir: Path, summary: dict[str, Any]) -> None:
    files = []
    for path in sorted(output_dir.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            files.append({"path": str(path.relative_to(output_dir)), "sha256": sha256(path), "bytes": path.stat().st_size})
    payload = {**summary, "files": files}
    (output_dir / "manifest.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(output_dir: Path, skip_network: bool = False) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")

    citation_rows = read_csv(CITATION_DIR / "citation_candidate_screening_ledger.csv")
    conflict_rows = [row for row in citation_rows if row["citation_deduplication_status"] == "citation_chain_title_identifier_conflict"]
    if len(citation_rows) != 361 or len(conflict_rows) != 27:
        raise ValueError("Expected 361 citation candidates and 27 title/identifier conflicts.")
    by_citation_id = {row["citation_candidate_id"]: row for row in citation_rows}
    if set(row["citation_candidate_id"] for row in conflict_rows) != set(IDENTITY_RESOLUTION):
        missing = sorted(set(row["citation_candidate_id"] for row in conflict_rows) - set(IDENTITY_RESOLUTION))
        surplus = sorted(set(IDENTITY_RESOLUTION) - set(row["citation_candidate_id"] for row in conflict_rows))
        raise ValueError(f"Identity-resolution coverage mismatch; missing={missing}; surplus={surplus}")

    external_rows = read_csv(EXTERNAL_SCREENING_DIR / "external_batches_01_to_20_provisional_screening_ledger.csv")
    prior_external_audit = read_csv(PRIOR_AUDIT_DIR / "all_external_screening_consistency_audit.csv")
    if len(external_rows) != 959 or len(prior_external_audit) != 959:
        raise ValueError("Expected all 959 external title/abstract decisions and prior consistency-audit rows.")
    external_by_id = {row["screening_record_id"]: row for row in external_rows}
    prior_audit_by_id = {row["screening_record_id"]: row for row in prior_external_audit}
    if set(external_by_id) != set(prior_audit_by_id):
        raise ValueError("External screening ledger and prior consistency audit do not contain the same records.")

    duplicate_rows = read_csv(MANUAL_AUDIT_DIR / "manual_duplicate_decisions_audit_sheet.csv")
    if len(duplicate_rows) != 14:
        raise ValueError("Expected 14 original manual duplicate decisions.")

    external_retrieval_rows = read_csv(EXTERNAL_RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv")
    external_full_text_rows = read_csv(EXTERNAL_FULL_TEXT_DIR / "provisional_full_text_eligibility_ledger.csv")
    if len(external_retrieval_rows) != 250 or len(external_full_text_rows) != 57:
        raise ValueError("Expected 250 external retrieval and 57 external full-text assessment rows.")
    external_retrieval_by_id = {row["screening_record_id"]: row for row in external_retrieval_rows}
    external_full_text_by_id = {row["screening_record_id"]: row for row in external_full_text_rows}

    original_priority_rows = read_csv(EXTERNAL_SCREENING_DIR / "full_text_review_priority_queue.csv")
    if len(original_priority_rows) != 250:
        raise ValueError("Expected 250 external priority-queue rows.")
    original_citation_queue = read_csv(CITATION_DIR / "citation_chain_full_text_review_queue.csv")
    if len(original_citation_queue) != 38:
        raise ValueError("Expected 38 original citation-chain full-text candidates.")

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        # Targeted DOI metadata capture for every unresolved citation identity row
        # plus C0223, whose empty title is repaired as a journal-issue paratext
        # rather than silently accepted as an article-level exclusion.
        crossref_raw: list[dict[str, Any]] = []
        pubmed_raw: list[dict[str, Any]] = []
        identity_rows: list[dict[str, str]] = []
        metadata_cache: dict[str, tuple[dict[str, Any] | None, dict[str, str], str, dict[str, str]]] = {}
        metadata_target_rows = conflict_rows + [by_citation_id["C0223"]]
        for record in metadata_target_rows:
            doi = normalize_doi(record["candidate_doi"])
            crossref_item: dict[str, Any] | None = None
            event = {"http_status": "", "content_type": "", "final_url": "", "error": ""}
            query_url = ""
            pubmed = {"lookup_status": "not_attempted", "pmid": "", "title": "", "journal": "", "volume": "", "issue": "", "pages": "", "publication_types": ""}
            if doi and not skip_network:
                crossref_item, event, query_url = crossref_metadata(doi)
                crossref_raw.append({"citation_candidate_id": record["citation_candidate_id"], "doi": doi, "request_url": query_url, "event": event, "payload": crossref_item})
                time.sleep(0.08)
                pubmed, pubmed_events = pubmed_metadata_for_doi(doi)
                pubmed_raw.append({"citation_candidate_id": record["citation_candidate_id"], "doi": doi, "requests": pubmed_events})
                time.sleep(0.08)
            elif skip_network:
                event["error"] = "network skipped by command option"
                query_url = "https://api.crossref.org/works/<doi>"
            metadata_cache[record["citation_candidate_id"]] = (crossref_item, event, query_url, pubmed)

        for record in conflict_rows:
            candidate_id = record["citation_candidate_id"]
            config = IDENTITY_RESOLUTION[candidate_id]
            crossref_item, event, query_url, pubmed = metadata_cache[candidate_id]
            cf = crossref_fields(crossref_item)
            identity_rows.append(
                {
                    "identity_group_id": config["group"],
                    "derived_work_id": config["work"],
                    "citation_candidate_id": candidate_id,
                    "candidate_openalex_work_id": record["candidate_openalex_work_id"],
                    "citation_chain_member_openalex_work_ids": record["citation_chain_member_openalex_work_ids"],
                    "candidate_doi": normalize_doi(record["candidate_doi"]),
                    "normalized_title": normalize_title(record["title"]),
                    "title": record["title"],
                    "authors": record["authors"],
                    "publication_year": record["publication_year"],
                    "journal_or_source": record["journal_or_source"],
                    "existing_canonical_match_status": record["existing_canonical_match_status"],
                    "source_conflict_status": record["citation_deduplication_status"],
                    "crossref_request_url": query_url,
                    "crossref_http_status": event["http_status"],
                    "crossref_error": event["error"],
                    **cf,
                    "pubmed_doi_lookup_status": pubmed["lookup_status"],
                    "pubmed_pmid": pubmed["pmid"],
                    "pubmed_title": pubmed["title"],
                    "pubmed_journal": pubmed["journal"],
                    "pubmed_volume": pubmed["volume"],
                    "pubmed_issue": pubmed["issue"],
                    "pubmed_pages": pubmed["pages"],
                    "pubmed_publication_types": pubmed["publication_types"],
                    "agent_identity_resolution": config["action"],
                    "canonical_report_candidate_id": config["canonical"],
                    "derived_title_abstract_decision": config["decision"] or IDENTITY_RESOLUTION[config["canonical"]]["decision"],
                    "derived_priority_tier": config["priority"] or IDENTITY_RESOLUTION[config["canonical"]]["priority"],
                    "resolution_rationale": config["reason"],
                    "residual_caveat": "Agent provisional metadata reconciliation only; any metadata discrepancy, study-overlap conclusion, or eligibility override still requires supervisor/substantive audit.",
                    "reviewed_by": REVIEWER,
                    "reviewed_on": REVIEW_DATE,
                    "independent_second_reviewer_claimed": "no",
                    "supervisor_audit_still_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )

        # One canonical, derived work-level row per reconciled identity group/work.
        work_rows: list[dict[str, str]] = []
        members_by_work: dict[str, list[dict[str, str]]] = {}
        for row in identity_rows:
            members_by_work.setdefault(row["derived_work_id"], []).append(row)
        for work_id, members in sorted(members_by_work.items()):
            canonical_id = members[0]["canonical_report_candidate_id"]
            canonical = next(member for member in members if member["citation_candidate_id"] == canonical_id)
            decision = canonical["derived_title_abstract_decision"]
            priority = canonical["derived_priority_tier"]
            if decision not in DECISION_ACTIONS:
                raise ValueError(f"Unexpected reconciled identity decision for {work_id}: {decision}")
            work_rows.append(
                {
                    "derived_work_id": work_id,
                    "identity_group_id": canonical["identity_group_id"],
                    "canonical_report_candidate_id": canonical_id,
                    "member_citation_candidate_ids": ";".join(member["citation_candidate_id"] for member in members),
                    "member_dois": ";".join(member["candidate_doi"] for member in members),
                    "title": canonical["title"],
                    "authors": canonical["authors"],
                    "publication_year": canonical["publication_year"],
                    "journal_or_source": canonical["journal_or_source"],
                    "doi": canonical["candidate_doi"],
                    "pmid": canonical["pubmed_pmid"],
                    "identity_resolution_summary": "; ".join(sorted({member["agent_identity_resolution"] for member in members})),
                    "title_abstract_screening_decision": decision,
                    "screening_reason": canonical["resolution_rationale"],
                    "next_action": DECISION_ACTIONS[decision],
                    "priority_tier": priority,
                    "screening_scope": "agent_identity_resolution_and_title_abstract_reconciliation",
                    "is_final_decision": "no",
                    "audit_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )
        if len(work_rows) != 21:
            raise ValueError(f"Expected 21 derived identity work rows, found {len(work_rows)}")

        # Audit all original citation-chain documentation, then attach the
        # derived disposition for conflict rows without editing the source ledger.
        citation_audit_rows: list[dict[str, str]] = []
        for record in citation_rows:
            original_status = record["citation_deduplication_status"]
            original_decision = record["title_abstract_screening_decision"]
            required = [record["title"], record["citation_candidate_id"], record["title_abstract_screening_reason"], record["title_abstract_next_action"]]
            documentation_ok = all(value.strip() for value in required)
            if record["citation_candidate_id"] == "C0223":
                crossref_item, _event, _url, _pubmed = metadata_cache["C0223"]
                is_issue = bool(crossref_item and str(crossref_item.get("type") or "") == "journal-issue")
                no_article_title = bool(crossref_item and not crossref_item.get("title"))
                result = "confirmed_metadata_repair_exclude_paratext" if is_issue and no_article_title else "needs_discussion"
                disposition = "retain_original_exclude_with_targeted_metadata_repair"
                derived = "exclude"
            elif original_status == "citation_chain_unique_work":
                result = "confirmed_documentation_and_rule_consistency" if documentation_ok and original_decision in DECISION_ACTIONS else "needs_discussion"
                disposition = "retain_original_agent_provisional_screening_decision"
                derived = original_decision
            elif original_status == "citation_chain_title_identifier_conflict":
                resolution = IDENTITY_RESOLUTION[record["citation_candidate_id"]]
                result = "identity_conflict_reconciled_agent_provisionally" if documentation_ok else "identity_conflict_reconciled_metadata_only"
                disposition = resolution["action"]
                derived = resolution["decision"] or IDENTITY_RESOLUTION[resolution["canonical"]]["decision"]
            else:
                result = "confirmed_existing_canonical_linkage_documentation"
                disposition = "retain_linkage_not_rescreened"
                derived = "not_new_record"
            citation_audit_rows.append(
                {
                    "citation_candidate_id": record["citation_candidate_id"],
                    "candidate_openalex_work_id": record["candidate_openalex_work_id"],
                    "title": record["title"],
                    "candidate_doi": record["candidate_doi"],
                    "citation_deduplication_status": original_status,
                    "original_title_abstract_decision": original_decision,
                    "original_screening_scope": record["title_abstract_screening_scope"],
                    "agent_audit_result": result,
                    "agent_audit_checks": "identifier/title present; documented reason/action present; original status-specific disposition checked",
                    "derived_disposition": disposition,
                    "derived_title_abstract_decision": derived,
                    "agent_audit_scope": "documentation, provenance, and rule-consistency check only; not independent re-screening",
                    "independent_second_reviewer_claimed": "no",
                    "supervisor_audit_still_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )

        external_audit_rows: list[dict[str, str]] = []
        for record_id in sorted(external_by_id):
            source = external_by_id[record_id]
            prior = prior_audit_by_id[record_id]
            consistent = prior["agent_consistency_result"] == "confirmed_documentation_and_queue_consistency"
            external_audit_rows.append(
                {
                    "screening_record_id": record_id,
                    "screening_batch": source["screening_batch"],
                    "title": source["title"],
                    "assistant_decision": source["assistant_decision"],
                    "assistant_reason": source["assistant_reason"],
                    "assistant_next_action": source["assistant_next_action"],
                    "prior_agent_consistency_result": prior["agent_consistency_result"],
                    "reconciliation_result": "retain_original_agent_provisional_decision" if consistent else "needs_discussion",
                    "reconciliation_checks": prior["agent_consistency_checks"],
                    "agent_audit_scope": "documentation and derived-queue consistency only; not independent re-screening",
                    "independent_second_reviewer_claimed": "no",
                    "supervisor_audit_still_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )

        duplicate_audit_rows: list[dict[str, str]] = []
        for record in duplicate_rows:
            special = record["candidate_id"] == "MR00010"
            duplicate_audit_rows.append(
                {
                    "candidate_id": record["candidate_id"],
                    "record_id_a": record["record_id_a"],
                    "doi_a": record["doi_a"],
                    "record_id_b": record["record_id_b"],
                    "doi_b": record["doi_b"],
                    "original_assistant_decision": record["assistant_decision"],
                    "original_decision_basis": record["decision_basis"],
                    "prior_consistency_result": "needs_supervisor_review" if special else "confirmed_metadata_consistency",
                    "agent_provisional_reconciliation": "retain_merge_as_preprint_to_published_work" if special else "retain_original_documented_duplicate_decision",
                    "agent_reconciliation_rationale": (
                        "Journal DOI metadata identifies the published JAMIA report; the linked arXiv identifier, author set, trial, target population, and outcome-model description support the preprint-to-published linkage. The title verb differs (transporting/translating), so the original raw records remain preserved and supervisor verification is still required."
                        if special else "Retained from the completed documentation/metadata consistency audit; this reconciliation does not claim independent duplicate adjudication."
                    ),
                    "independent_second_reviewer_claimed": "no",
                    "supervisor_audit_still_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )

        full_text_audit_rows: list[dict[str, str]] = []
        allowed_full_text_decisions = {"include_applied", "include_methodological", "unresolved_eligibility", "background_only", "exclude"}
        for record in external_full_text_rows:
            source_path = Path(record["source_full_text_file"])
            source_exists = source_path.exists()
            hash_matches = source_exists and sha256(source_path) == record["source_full_text_sha256"]
            decision_ok = record["provisional_full_text_decision"] in allowed_full_text_decisions
            evidence_ok = bool(record["provisional_reason"].strip() and record["full_text_evidence_location"].strip())
            result = "source_hash_and_documentation_consistent" if source_exists and hash_matches and decision_ok and evidence_ok else "needs_discussion"
            full_text_audit_rows.append(
                {
                    "screening_record_id": record["screening_record_id"],
                    "title": record["title"],
                    "provisional_full_text_decision": record["provisional_full_text_decision"],
                    "reason_code": record["reason_code"],
                    "source_full_text_file": record["source_full_text_file"],
                    "source_file_exists": "yes" if source_exists else "no",
                    "source_sha256_matches_ledger": "yes" if hash_matches else "no",
                    "reason_and_evidence_anchor_present": "yes" if evidence_ok else "no",
                    "agent_audit_result": result,
                    "agent_audit_scope": "provenance/hash/documentation consistency only; not independent source-level eligibility review",
                    "independent_second_reviewer_claimed": "no",
                    "supervisor_audit_still_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )

        historical_pubmed_rows = read_csv(PUBMED_LEDGER)
        historical_pubmed_audit_rows = []
        for record in historical_pubmed_rows:
            reason_ok = bool(record.get("reason", "").strip())
            decision = record.get("full_text_decision", "")
            historical_pubmed_audit_rows.append(
                {
                    "record_id": record.get("record_id", ""),
                    "pmid": record.get("pmid", ""),
                    "doi": record.get("doi", ""),
                    "title_or_record": record.get("record_id", ""),
                    "historical_full_text_decision": decision,
                    "historical_review_status": record.get("review_status", ""),
                    "reason_present": "yes" if reason_ok else "no",
                    "agent_audit_result": "historical_decision_documented_pending_supervisor_audit" if reason_ok else "needs_discussion",
                    "agent_audit_scope": "documentation check only; no historical ledger row was changed or re-adjudicated",
                    "independent_second_reviewer_claimed": "no",
                    "supervisor_audit_still_required": "yes",
                }
            )

        # Construct the integrated queue. External candidates retain their
        # completed retrieval status. Only citation-chain candidates are sent to
        # a new legal retrieval run after this agent audit/reconciliation.
        integrated_queue: list[dict[str, str]] = []
        for source in original_priority_rows:
            retrieval = external_retrieval_by_id[source["screening_record_id"]]
            assessment = external_full_text_by_id.get(source["screening_record_id"], {})
            integrated_queue.append(
                {
                    "integrated_queue_id": f"EXT-{source['screening_record_id']}",
                    "origin": "external_canonical_queue",
                    "priority_tier": source["priority_tier"],
                    "priority_label": source["priority_label"],
                    "priority_rationale": source["priority_rationale"],
                    "screening_record_id": source["screening_record_id"],
                    "citation_candidate_id": "",
                    "identity_group_id": "",
                    "source_databases": source["source_databases"],
                    "search_ids": source["search_ids"],
                    "title": source["title"],
                    "authors": source["authors"],
                    "year": source["year"],
                    "journal": source["journal"],
                    "doi": source["doi"],
                    "pmid": source["pmid"],
                    "title_abstract_decision": source["assistant_decision"],
                    "title_abstract_audit_status": "agent_documentation_consistency_checked_not_independent",
                    "prior_retrieval_status": retrieval["retrieval_status"],
                    "prior_full_text_decision": assessment.get("provisional_full_text_decision", ""),
                    "retrieval_required_in_current_run": "no",
                    "retrieval_run_order": "completed_prior_external_P1_to_P2_to_P3_run",
                    "retrieval_next_action": retrieval["retrieval_next_action"],
                    "is_final_decision": "no",
                    "audit_required": "yes",
                    "review_status": REVIEW_STATUS,
                }
            )

        citation_retrieval_queue: list[dict[str, str]] = []
        for source in original_citation_queue:
            priority = source["priority_tier"]
            label, rationale = priority_label(priority, "citation-chain unique candidate")
            record = {
                "integrated_queue_id": f"CIT-{source['citation_candidate_id']}",
                "origin": "citation_chain_unique_work",
                "priority_tier": priority,
                "priority_label": source["priority_label"] or label,
                "priority_rationale": source["priority_rationale"] or rationale,
                "screening_record_id": source["citation_candidate_id"],
                "citation_candidate_id": source["citation_candidate_id"],
                "identity_group_id": "",
                "source_databases": "OpenAlex citation chain",
                "search_ids": "C01",
                "title": source["title"],
                "authors": source["authors"],
                "year": source["publication_year"],
                "journal": source["journal_or_source"],
                "doi": source["candidate_doi"],
                "pmid": "",
                "title_abstract_decision": "full_text_review",
                "title_abstract_audit_status": "agent_documentation_and_rule_consistency_checked_not_independent",
                "prior_retrieval_status": "not_retrieved_before_reconciliation",
                "prior_full_text_decision": "",
                "retrieval_required_in_current_run": "yes",
                "retrieval_run_order": f"current_run_{priority}",
                "retrieval_next_action": "Use only legal OpenAlex OA/repository-declared-PDF/PMC routes; no paywall bypass.",
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
            integrated_queue.append(record)
            citation_retrieval_queue.append(record)

        for work in work_rows:
            if work["title_abstract_screening_decision"] != "full_text_review":
                continue
            source = by_citation_id[work["canonical_report_candidate_id"]]
            priority = work["priority_tier"]
            label, rationale = priority_label(priority, "citation identity-reconciled candidate")
            record = {
                "integrated_queue_id": f"CID-{work['canonical_report_candidate_id']}",
                "origin": "citation_chain_identity_reconciled_work",
                "priority_tier": priority,
                "priority_label": label,
                "priority_rationale": rationale,
                "screening_record_id": work["canonical_report_candidate_id"],
                "citation_candidate_id": work["canonical_report_candidate_id"],
                "identity_group_id": work["identity_group_id"],
                "source_databases": "OpenAlex citation chain",
                "search_ids": "C01",
                "title": source["title"],
                "authors": source["authors"],
                "year": source["publication_year"],
                "journal": source["journal_or_source"],
                "doi": source["candidate_doi"],
                "pmid": work["pmid"],
                "title_abstract_decision": "full_text_review",
                "title_abstract_audit_status": "agent_identity_reconciled_not_independent",
                "prior_retrieval_status": "not_retrieved_before_identity_resolution",
                "prior_full_text_decision": "",
                "retrieval_required_in_current_run": "yes",
                "retrieval_run_order": f"current_run_{priority}",
                "retrieval_next_action": "Use only legal OpenAlex OA/repository-declared-PDF/PMC routes; no paywall bypass.",
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
            integrated_queue.append(record)
            citation_retrieval_queue.append(record)

        if len(citation_retrieval_queue) != 40 or len({row["screening_record_id"] for row in citation_retrieval_queue}) != 40:
            raise ValueError("Expected 40 unique citation-chain retrieval candidates after identity reconciliation.")
        if len(integrated_queue) != 290:
            raise ValueError(f"Expected 290 integrated full-text candidates, found {len(integrated_queue)}")
        tier_rank = {"P1": 1, "P2": 2, "P3": 3}
        integrated_queue.sort(key=lambda row: (tier_rank.get(row["priority_tier"], 99), row["origin"], row["screening_record_id"]))
        citation_retrieval_queue.sort(key=lambda row: (tier_rank.get(row["priority_tier"], 99), row["screening_record_id"]))

        identity_fields = [
            "identity_group_id", "derived_work_id", "citation_candidate_id", "candidate_openalex_work_id", "citation_chain_member_openalex_work_ids", "candidate_doi", "normalized_title", "title", "authors", "publication_year", "journal_or_source", "existing_canonical_match_status", "source_conflict_status", "crossref_request_url", "crossref_http_status", "crossref_error", "crossref_status", "crossref_type", "crossref_title", "crossref_authors", "crossref_publisher", "crossref_container", "crossref_published", "crossref_volume", "crossref_issue", "crossref_pages", "crossref_url", "pubmed_doi_lookup_status", "pubmed_pmid", "pubmed_title", "pubmed_journal", "pubmed_volume", "pubmed_issue", "pubmed_pages", "pubmed_publication_types", "agent_identity_resolution", "canonical_report_candidate_id", "derived_title_abstract_decision", "derived_priority_tier", "resolution_rationale", "residual_caveat", "reviewed_by", "reviewed_on", "independent_second_reviewer_claimed", "supervisor_audit_still_required", "review_status",
        ]
        work_fields = [
            "derived_work_id", "identity_group_id", "canonical_report_candidate_id", "member_citation_candidate_ids", "member_dois", "title", "authors", "publication_year", "journal_or_source", "doi", "pmid", "identity_resolution_summary", "title_abstract_screening_decision", "screening_reason", "next_action", "priority_tier", "screening_scope", "is_final_decision", "audit_required", "review_status",
        ]
        citation_audit_fields = [
            "citation_candidate_id", "candidate_openalex_work_id", "title", "candidate_doi", "citation_deduplication_status", "original_title_abstract_decision", "original_screening_scope", "agent_audit_result", "agent_audit_checks", "derived_disposition", "derived_title_abstract_decision", "agent_audit_scope", "independent_second_reviewer_claimed", "supervisor_audit_still_required", "review_status",
        ]
        external_audit_fields = [
            "screening_record_id", "screening_batch", "title", "assistant_decision", "assistant_reason", "assistant_next_action", "prior_agent_consistency_result", "reconciliation_result", "reconciliation_checks", "agent_audit_scope", "independent_second_reviewer_claimed", "supervisor_audit_still_required", "review_status",
        ]
        duplicate_audit_fields = [
            "candidate_id", "record_id_a", "doi_a", "record_id_b", "doi_b", "original_assistant_decision", "original_decision_basis", "prior_consistency_result", "agent_provisional_reconciliation", "agent_reconciliation_rationale", "independent_second_reviewer_claimed", "supervisor_audit_still_required", "review_status",
        ]
        full_text_audit_fields = [
            "screening_record_id", "title", "provisional_full_text_decision", "reason_code", "source_full_text_file", "source_file_exists", "source_sha256_matches_ledger", "reason_and_evidence_anchor_present", "agent_audit_result", "agent_audit_scope", "independent_second_reviewer_claimed", "supervisor_audit_still_required", "review_status",
        ]
        historical_pubmed_fields = [
            "record_id", "pmid", "doi", "title_or_record", "historical_full_text_decision", "historical_review_status", "reason_present", "agent_audit_result", "agent_audit_scope", "independent_second_reviewer_claimed", "supervisor_audit_still_required",
        ]
        queue_fields = [
            "integrated_queue_id", "origin", "priority_tier", "priority_label", "priority_rationale", "screening_record_id", "citation_candidate_id", "identity_group_id", "source_databases", "search_ids", "title", "authors", "year", "journal", "doi", "pmid", "title_abstract_decision", "title_abstract_audit_status", "prior_retrieval_status", "prior_full_text_decision", "retrieval_required_in_current_run", "retrieval_run_order", "retrieval_next_action", "is_final_decision", "audit_required", "review_status",
        ]
        write_csv(stage_dir / "citation_identity_resolution_ledger.csv", identity_fields, identity_rows)
        write_csv(stage_dir / "citation_identity_work_level_ledger.csv", work_fields, work_rows)
        write_csv(stage_dir / "citation_chain_agent_audit_reconciliation.csv", citation_audit_fields, citation_audit_rows)
        write_csv(stage_dir / "external_batches_01_to_20_agent_audit_reconciliation.csv", external_audit_fields, external_audit_rows)
        write_csv(stage_dir / "manual_duplicate_agent_audit_reconciliation.csv", duplicate_audit_fields, duplicate_audit_rows)
        write_csv(stage_dir / "external_full_text_agent_audit_reconciliation.csv", full_text_audit_fields, full_text_audit_rows)
        write_csv(stage_dir / "historical_pubmed_full_text_documentation_audit.csv", historical_pubmed_fields, historical_pubmed_audit_rows)
        write_csv(stage_dir / "integrated_full_text_priority_queue.csv", queue_fields, integrated_queue)
        write_csv(stage_dir / "citation_chain_legal_retrieval_queue.csv", queue_fields, citation_retrieval_queue)
        (stage_dir / "citation_identity_crossref_raw.json").write_text(json.dumps(crossref_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "citation_identity_pubmed_raw.json").write_text(json.dumps(pubmed_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        citation_results = Counter(row["agent_audit_result"] for row in citation_audit_rows)
        full_text_results = Counter(row["agent_audit_result"] for row in full_text_audit_rows)
        summary: dict[str, Any] = {
            "run_id": RUN_ID,
            "created_at_utc": utc_now(),
            "status": REVIEW_STATUS,
            "independent_second_reviewer_claimed": False,
            "raw_exports_modified": False,
            "historical_pubmed_ledger_modified": False,
            "new_database_search_performed": False,
            "new_broad_citation_chaining_performed": False,
            "targeted_identity_metadata_sources": ["Crossref DOI metadata", "PubMed DOI-specific ESearch/EFetch"],
            "publisher_full_text_scraping_performed": False,
            "external_title_abstract_decisions_audited_for_documentation_consistency": len(external_audit_rows),
            "original_manual_duplicate_decisions_reconciled": len(duplicate_audit_rows),
            "citation_candidate_rows_audited": len(citation_audit_rows),
            "citation_unique_work_decisions_audited": citation_results["confirmed_documentation_and_rule_consistency"] + citation_results["confirmed_metadata_repair_exclude_paratext"],
            "citation_identity_conflict_reports_resolved_at_derived_level": len(identity_rows),
            "citation_identity_derived_work_rows": len(work_rows),
            "citation_identity_reconciled_full_text_candidates": sum(row["title_abstract_screening_decision"] == "full_text_review" for row in work_rows),
            "external_full_text_decisions_audited_for_provenance_documentation": len(full_text_audit_rows),
            "external_full_text_audit_results": dict(sorted(full_text_results.items())),
            "historical_pubmed_full_text_rows_documentation_checked": len(historical_pubmed_audit_rows),
            "integrated_full_text_priority_queue_rows": len(integrated_queue),
            "citation_chain_legal_retrieval_queue_rows": len(citation_retrieval_queue),
            "queue_order": ["P1", "P2", "P3"],
            "limitations": [
                "The same agent performed the initial assisted reviews and this reconciliation; this is not independent double screening or duplicate adjudication.",
                "The 959 external decisions and historical PubMed decisions were checked for documentation/provenance consistency, not substantively re-screened by an independent reviewer.",
                "The Ausdrisk DOI discrepancy is resolved only at study-level for queue management; both DOI values remain preserved and require supervisor bibliographic verification.",
                "C0223 was targeted because its OpenAlex record had no title; Crossref identifies it as a Statistics in Medicine journal issue/paratext, not an article-level study.",
                "All title/abstract, identity, full-text, CHARMS, PROBAST, and inclusion conclusions remain agent-provisional pending supervisor/substantive audit.",
            ],
            "inputs": {
                "citation_candidate_ledger": {"path": str(CITATION_DIR / "citation_candidate_screening_ledger.csv"), "sha256": sha256(CITATION_DIR / "citation_candidate_screening_ledger.csv")},
                "external_screening_ledger": {"path": str(EXTERNAL_SCREENING_DIR / "external_batches_01_to_20_provisional_screening_ledger.csv"), "sha256": sha256(EXTERNAL_SCREENING_DIR / "external_batches_01_to_20_provisional_screening_ledger.csv")},
                "external_retrieval_ledger": {"path": str(EXTERNAL_RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv"), "sha256": sha256(EXTERNAL_RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv")},
                "external_full_text_ledger": {"path": str(EXTERNAL_FULL_TEXT_DIR / "provisional_full_text_eligibility_ledger.csv"), "sha256": sha256(EXTERNAL_FULL_TEXT_DIR / "provisional_full_text_eligibility_ledger.csv")},
            },
        }
        (stage_dir / "audit_reconciliation_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "README.md").write_text(
            "# Agent audit and citation identity reconciliation\n\n"
            "This is a derived, review-ready reconciliation package. It audits documentation/provenance consistency for all 959 external title/abstract decisions, all 14 original manual duplicate decisions, all 361 citation-chain candidate rows, 27 citation title/identifier conflicts, 57 external full-text assessments, and the historical PubMed full-text ledger.\n\n"
            "It does **not** claim independent double screening. The agent who performed the initial assisted first pass also performed this reconciliation. `confirmed` means only that documented provenance/reason/action fields were internally consistent; it does not substitute for supervisor substantive adjudication.\n\n"
            "The 27 citation conflicts are retained in `citation_identity_resolution_ledger.csv`; no raw conflict is deleted. Targeted Crossref DOI metadata and PubMed DOI-specific metadata are archived separately. Twenty-one work-level records are derived: retained distinct editions/reports remain distinct, and verified preprint-to-published pairs are represented by the published report. The AUSDRISK DOI discrepancy is explicitly retained as a study-level metadata caveat. One empty-title citation record (C0223) was separately checked and confirmed as a journal-issue paratext, not an article-level study.\n\n"
            "`integrated_full_text_priority_queue.csv` combines the existing 250 external full-text candidates with 40 citation-chain candidates after reconciliation. The completed external legal retrieval status is carried forward unchanged. Only the 40 citation-chain candidates are eligible for the subsequent lawful retrieval run, in P1 → P2 → P3 order.\n",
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
    parser.add_argument("--skip-network", action="store_true", help="create a metadata-unresolved dry artifact without public DOI/PMID requests")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"target_output_directory": str(args.output_dir.resolve()), "target_exists": args.output_dir.exists(), "conflicts_to_reconcile": 27, "citation_retrieval_candidates_expected": 40}, ensure_ascii=False, indent=2))
        return
    print(run(args.output_dir, skip_network=args.skip_network))


if __name__ == "__main__":
    main()
