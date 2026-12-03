"""Export the prespecified PubMed searches used by the SLR protocol."""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPORT_ROOT = PROJECT_ROOT / "docs" / "literature_review" / "search_exports" / "pubmed"
BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
TOOL_NAME = "nhanes_missingness_slr"
REQUEST_INTERVAL_SECONDS = 0.4
FETCH_BATCH_SIZE = 100

SEARCHES = {
    "P01": {
        "scope": "Applied NHANES dysglycemia screening or prediction",
        "query": (
            '(("National Health and Nutrition Examination Survey"[Title/Abstract] '
            'OR NHANES[Title/Abstract]) AND (prediabet*[Title/Abstract] '
            'OR dysglycem*[Title/Abstract] OR "undiagnosed diabetes"[Title/Abstract] '
            'OR "diabetes screening"[Title/Abstract]) AND ("prediction model"[Title/Abstract] '
            'OR "risk prediction"[Title/Abstract] OR "machine learning"[Title/Abstract] '
            'OR screen*[Title/Abstract]))'
        ),
    },
    "P02": {
        "scope": "CCA MI IPW and missing predictors in prediction modeling",
        "query": (
            '(("complete case"[Title/Abstract] OR "complete-case"[Title/Abstract] '
            'OR "multiple imputation"[Title/Abstract] OR MICE[Title/Abstract] '
            'OR "inverse probability weighting"[Title/Abstract] '
            'OR "inverse-probability weighting"[Title/Abstract]) '
            'AND ("missing data"[Title/Abstract] OR missingness[Title/Abstract] '
            'OR "missing predictor"[Title/Abstract] OR "missing covariate"[Title/Abstract]) '
            'AND ("prediction model"[Title/Abstract] OR "prediction models"[Title/Abstract] '
            'OR "clinical prediction"[Title/Abstract] OR "risk prediction"[Title/Abstract]))'
        ),
    },
    "P03": {
        "scope": "Temporal or external validation with missing-data strategies",
        "query": (
            '(("temporal validation"[Title/Abstract] OR "external validation"[Title/Abstract] '
            'OR transportability[Title/Abstract]) AND ("prediction model"[Title/Abstract] '
            'OR "prediction models"[Title/Abstract] OR "risk prediction"[Title/Abstract]) '
            'AND ("missing data"[Title/Abstract] OR "complete case"[Title/Abstract] '
            'OR "multiple imputation"[Title/Abstract] '
            'OR "inverse probability weighting"[Title/Abstract]))'
        ),
    },
    "P04": {
        "scope": "Direct NHANES diabetes and missing-data intersection",
        "query": (
            '(("National Health and Nutrition Examination Survey"[Title/Abstract] '
            'OR NHANES[Title/Abstract]) AND ("complete case"[Title/Abstract] '
            'OR "multiple imputation"[Title/Abstract] '
            'OR "inverse probability weighting"[Title/Abstract]) '
            'AND (prediabet*[Title/Abstract] OR dysglycem*[Title/Abstract] '
            'OR diabetes[Title/Abstract]))'
        ),
    },
}

FIELDNAMES = [
    "pmid",
    "search_ids",
    "year",
    "title",
    "journal",
    "authors",
    "doi",
    "article_url",
    "abstract",
    "publication_types",
    "retrieved_at_utc",
]


class EntrezClient:
    def __init__(self, email: str | None) -> None:
        self.email = email
        self.last_request_at = 0.0

    def get(self, endpoint: str, params: dict[str, str]) -> tuple[bytes, str]:
        request_params = {"tool": TOOL_NAME, **params}
        if self.email:
            request_params["email"] = self.email
        url = f"{BASE_URL}/{endpoint}?{urllib.parse.urlencode(request_params)}"

        for attempt in range(4):
            elapsed = time.monotonic() - self.last_request_at
            if elapsed < REQUEST_INTERVAL_SECONDS:
                time.sleep(REQUEST_INTERVAL_SECONDS - elapsed)
            try:
                with urllib.request.urlopen(url, timeout=60) as response:
                    self.last_request_at = time.monotonic()
                    return response.read(), url
            except urllib.error.HTTPError as error:
                self.last_request_at = time.monotonic()
                if error.code not in {429, 500, 502, 503, 504} or attempt == 3:
                    raise
                time.sleep(2**attempt)

        raise RuntimeError("Unreachable retry state")


def normalized_text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


def publication_year(article: ET.Element) -> str:
    for path in (
        "./MedlineCitation/Article/Journal/JournalIssue/PubDate/Year",
        "./MedlineCitation/Article/ArticleDate/Year",
        "./MedlineCitation/DateCompleted/Year",
        "./MedlineCitation/DateRevised/Year",
    ):
        value = article.findtext(path)
        if value:
            return value

    medline_date = article.findtext("./MedlineCitation/Article/Journal/JournalIssue/PubDate/MedlineDate", "")
    for token in medline_date.split():
        if len(token) == 4 and token.isdigit():
            return token
    return ""


def author_names(article: ET.Element) -> str:
    names: list[str] = []
    for author in article.findall("./MedlineCitation/Article/AuthorList/Author"):
        collective_name = normalized_text(author.find("CollectiveName"))
        if collective_name:
            names.append(collective_name)
            continue
        family_name = normalized_text(author.find("LastName"))
        initials = normalized_text(author.find("Initials"))
        if family_name:
            names.append(f"{family_name} {initials}".strip())
    return "; ".join(names)


def book_author_names(book_document: ET.Element) -> str:
    names: list[str] = []
    for author in book_document.findall("./Book/AuthorList/Author"):
        collective_name = normalized_text(author.find("CollectiveName"))
        if collective_name:
            names.append(collective_name)
            continue
        family_name = normalized_text(author.find("LastName"))
        initials = normalized_text(author.find("Initials"))
        if family_name:
            names.append(f"{family_name} {initials}".strip())
    return "; ".join(names)


def article_record(article: ET.Element, retrieved_at_utc: str) -> dict[str, str]:
    pmid = normalized_text(article.find("./MedlineCitation/PMID"))
    doi = ""
    for article_id in article.findall("./PubmedData/ArticleIdList/ArticleId"):
        if article_id.attrib.get("IdType") == "doi":
            doi = normalized_text(article_id)
            break

    abstract_parts: list[str] = []
    for abstract_section in article.findall("./MedlineCitation/Article/Abstract/AbstractText"):
        section = normalized_text(abstract_section)
        label = abstract_section.attrib.get("Label", "").strip()
        if section:
            abstract_parts.append(f"{label}: {section}" if label else section)

    return {
        "pmid": pmid,
        "search_ids": "",
        "year": publication_year(article),
        "title": normalized_text(article.find("./MedlineCitation/Article/ArticleTitle")),
        "journal": normalized_text(article.find("./MedlineCitation/Article/Journal/Title")),
        "authors": author_names(article),
        "doi": doi,
        "article_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
        "abstract": " ".join(abstract_parts),
        "publication_types": "; ".join(
            normalized_text(node)
            for node in article.findall("./MedlineCitation/Article/PublicationTypeList/PublicationType")
            if normalized_text(node)
        ),
        "retrieved_at_utc": retrieved_at_utc,
    }


def book_record(book_article: ET.Element, retrieved_at_utc: str) -> dict[str, str]:
    document = book_article.find("BookDocument")
    if document is None:
        return {}

    pmid = normalized_text(document.find("PMID"))
    doi = ""
    for article_id in document.findall("./ArticleIdList/ArticleId"):
        if article_id.attrib.get("IdType") == "doi":
            doi = normalized_text(article_id)
            break

    abstract_parts: list[str] = []
    for abstract_section in document.findall("./Abstract/AbstractText"):
        section = normalized_text(abstract_section)
        label = abstract_section.attrib.get("Label", "").strip()
        if section:
            abstract_parts.append(f"{label}: {section}" if label else section)

    return {
        "pmid": pmid,
        "search_ids": "",
        "year": normalized_text(document.find("./Book/PubDate/Year")),
        "title": normalized_text(document.find("./Book/BookTitle")),
        "journal": normalized_text(document.find("./Book/CollectionTitle"))
        or normalized_text(document.find("./Book/Publisher/PublisherName")),
        "authors": book_author_names(document),
        "doi": doi,
        "article_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
        "abstract": " ".join(abstract_parts),
        "publication_types": "; ".join(
            normalized_text(node)
            for node in document.findall("./PublicationType")
            if normalized_text(node)
        ),
        "retrieved_at_utc": retrieved_at_utc,
    }


def write_csv(path: Path, records: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def search_pmids(client: EntrezClient, query: str) -> tuple[int, str, list[str], str]:
    payload, request_url = client.get(
        "esearch.fcgi",
        {"db": "pubmed", "term": query, "retmax": "100000", "retmode": "json"},
    )
    result = json.loads(payload.decode("utf-8"))["esearchresult"]
    return int(result["count"]), result.get("querytranslation", ""), result["idlist"], request_url


def fetch_records(client: EntrezClient, pmids: list[str], retrieved_at_utc: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    records: dict[str, dict[str, str]] = {}
    request_urls: list[str] = []
    for start in range(0, len(pmids), FETCH_BATCH_SIZE):
        batch = pmids[start : start + FETCH_BATCH_SIZE]
        payload, request_url = client.get(
            "efetch.fcgi",
            {"db": "pubmed", "id": ",".join(batch), "retmode": "xml"},
        )
        request_urls.append(request_url)
        root = ET.fromstring(payload)
        for article in root.findall("PubmedArticle"):
            record = article_record(article, retrieved_at_utc)
            if record["pmid"]:
                records[record["pmid"]] = record
        for book_article in root.findall("PubmedBookArticle"):
            record = book_record(book_article, retrieved_at_utc)
            if record.get("pmid"):
                records[record["pmid"]] = record
    return records, request_urls


def export_searches(selected_searches: list[str], run_id: str, email: str | None) -> Path:
    EXPORT_ROOT.mkdir(parents=True, exist_ok=True)
    retrieved_at_utc = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    client = EntrezClient(email)
    ids_by_search: dict[str, list[str]] = {}
    manifests: dict[str, dict[str, object]] = {}

    for search_id in selected_searches:
        count, query_translation, pmids, request_url = search_pmids(client, SEARCHES[search_id]["query"])
        if count != len(pmids):
            raise RuntimeError(f"{search_id}: expected {count} IDs but received {len(pmids)}")
        ids_by_search[search_id] = pmids
        manifests[search_id] = {
            "search_id": search_id,
            "database": "PubMed",
            "platform": "NCBI E-utilities",
            "scope": SEARCHES[search_id]["scope"],
            "protocol_query": SEARCHES[search_id]["query"],
            "pubmed_query_translation": query_translation,
            "records_identified": count,
            "pmids": pmids,
            "esearch_request_url": request_url,
            "retrieved_at_utc": retrieved_at_utc,
        }

    unique_pmids = list(dict.fromkeys(pmid for pmids in ids_by_search.values() for pmid in pmids))
    records_by_pmid, fetch_request_urls = fetch_records(client, unique_pmids, retrieved_at_utc)
    if len(records_by_pmid) != len(unique_pmids):
        missing_pmids = sorted(set(unique_pmids) - set(records_by_pmid))
        raise RuntimeError(f"Metadata missing for {len(missing_pmids)} PubMed records: {missing_pmids[:10]}")

    search_ids_by_pmid: defaultdict[str, list[str]] = defaultdict(list)
    for search_id, pmids in ids_by_search.items():
        for pmid in pmids:
            search_ids_by_pmid[pmid].append(search_id)

    combined_records: list[dict[str, str]] = []
    for pmid in unique_pmids:
        record = records_by_pmid[pmid].copy()
        record["search_ids"] = ";".join(search_ids_by_pmid[pmid])
        combined_records.append(record)

    combined_path = EXPORT_ROOT / f"pubmed_combined_{run_id}_records.csv"
    write_csv(combined_path, combined_records)

    for search_id, pmids in ids_by_search.items():
        search_records: list[dict[str, str]] = []
        for pmid in pmids:
            record = records_by_pmid[pmid].copy()
            record["search_ids"] = ";".join(search_ids_by_pmid[pmid])
            search_records.append(record)
        record_path = EXPORT_ROOT / f"{search_id}_{run_id}_records.csv"
        write_csv(record_path, search_records)
        manifests[search_id]["record_export_file"] = record_path.name
        manifests[search_id]["records_exported"] = len(search_records)
        manifest_path = EXPORT_ROOT / f"{search_id}_{run_id}_manifest.json"
        manifest_path.write_text(json.dumps(manifests[search_id], indent=2) + "\n", encoding="utf-8")

    run_manifest = {
        "run_id": run_id,
        "retrieved_at_utc": retrieved_at_utc,
        "search_ids": selected_searches,
        "raw_records_across_searches": sum(len(pmids) for pmids in ids_by_search.values()),
        "unique_pmids_across_searches": len(unique_pmids),
        "duplicate_hits_across_searches": sum(len(pmids) for pmids in ids_by_search.values()) - len(unique_pmids),
        "combined_record_export_file": combined_path.name,
        "efetch_request_urls": fetch_request_urls,
    }
    run_manifest_path = EXPORT_ROOT / f"pubmed_run_{run_id}_manifest.json"
    run_manifest_path.write_text(json.dumps(run_manifest, indent=2) + "\n", encoding="utf-8")
    return run_manifest_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--search", choices=sorted(SEARCHES), action="append", dest="searches")
    parser.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    parser.add_argument("--email", help="Optional contact email for NCBI E-utilities.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    selected_searches = args.searches or sorted(SEARCHES)
    run_manifest_path = export_searches(selected_searches, args.run_id, args.email)
    print(run_manifest_path)


if __name__ == "__main__":
    main()
