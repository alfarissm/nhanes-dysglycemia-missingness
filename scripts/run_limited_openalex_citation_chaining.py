#!/usr/bin/env python3
"""Build a bounded, provisional OpenAlex citation-chaining package for the SLR.

This only snapshots public OpenAlex bibliographic metadata. It does not change
raw exports, protected ledgers, or the 1,611-record canonical queue; it does not
retrieve new full texts or make final eligibility decisions.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


try:
    PROJECT_ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]


RUN_ID = "20261004_limited_provisional_openalex_citation_chaining"
REVIEW_DATE = "2026-10-04"
REVIEW_STATUS = "agent_provisional_citation_title_abstract_screening_pending_user_or_supervisor_audit"
REVIEWER = "GPT-5.6 Terra agent (not an independent second reviewer)"
USER_AGENT = "OpenCode thesis SLR limited citation chaining; public metadata only"
MAX_FORWARD_PER_SEED = 25
OPENALEX_DELAY_SECONDS = 0.12
BATCH_SIZE = 20

LITERATURE_DIR = PROJECT_ROOT / "docs" / "literature_review"
FULL_TEXT_LEDGER = (
    LITERATURE_DIR
    / "full_text_screening"
    / "20261004_cross_source_provisional_full_text_review"
    / "provisional_full_text_eligibility_ledger.csv"
)
CANONICAL_QUEUE = (
    LITERATURE_DIR
    / "screening_progress"
    / "20261004_cross_source_manual_review_revision_01_batch_20"
    / "cross_source_screening_queue.csv"
)
DEFAULT_OUTPUT_DIR = LITERATURE_DIR / "citation_chaining" / RUN_ID


# This is a deliberately bounded seed set: three direct dysglycemia models and
# five direct missing-predictor prediction-method papers. The decision status of
# all seeds remains provisional. M01281 is retained even if its OpenAlex citation
# fields are empty, so that the metadata limitation is visible in the ledger.
SEEDS = (
    ("M00659", "include_applied", "applied_nhanes_mice_temporal_validation", "Direct adult NHANES undiagnosed-T2D model with MICE and later-cycle validation."),
    ("M01281", "include_applied", "applied_prediabetes_temporal_geographic_validation", "Adult prediabetes progression model with MICE and temporal/geographic validation."),
    ("M01313", "include_applied", "applied_t2d_mice_external_validation", "Adult T2D model with MICE and bidirectional external validation."),
    ("M01443", "include_methodological", "method_mi_cross_validation_binary_prediction", "MI and cross-validation methodology for prediction rules with missing predictors."),
    ("M01444", "include_methodological", "method_lasso_mice_validation", "Foundational lasso-plus-MICE prediction-model validation study."),
    ("M01469", "include_methodological", "method_model_selection_multiply_imputed_prediction", "Model-selection comparison for prediction with multiply imputed data."),
    ("M01477", "include_methodological", "method_t2d_missing_predictor_deployment", "Direct T2D missing-predictor/deployment evidence."),
    ("M01522", "include_methodological", "method_real_time_missing_predictor_imputation", "Clinical real-time missing-predictor imputation comparison."),
)

# Key = OpenAlex work ID. These corrections document an agent semantic check of
# the archived title/abstract metadata after the deliberately sensitive rules
# ran. They are still a single, provisional first pass, not an audit or final
# eligibility judgement.
BACKGROUND_ACTION = "Retain as a labelled background/citation source; do not send to primary full-text retrieval under current criteria."
EXCLUDE_ACTION = "Do not retrieve as primary evidence; retain the raw citation edge and permit supervisor override."
FULL_TEXT_ACTION = "Place in the separate provisional citation-chain full-text queue after audit; do not merge with the original external queue."
SCREENING_OVERRIDES: dict[str, tuple[str, str, str]] = {
    # False-positive primary candidates: generic method, context, or non-primary model work.
    "W1874719720": ("background_only", "Generic Dirichlet-process profile-regression software paper; it discusses prediction/missing covariates but does not evaluate a clinical prediction-model workflow.", BACKGROUND_ACTION),
    "W1913848238": ("background_only", "Compares categorical-data imputation methods on imputation performance, rather than downstream clinical prediction-model performance.", BACKGROUND_ACTION),
    "W1929620983": ("background_only", "Narrative predictive-biomarker overview, not development or validation of a dysglycemia prediction model.", BACKGROUND_ACTION),
    "W2066099410": ("background_only", "Cardiovascular-risk strategy article for people with diabetes; the predicted outcome is not dysglycemia and no missing-data method is evaluated.", BACKGROUND_ACTION),
    "W2069099166": ("background_only", "Methodological rationale for chained equations but no direct prediction-model development, validation, or performance comparison.", BACKGROUND_ACTION),
    "W2115098571": ("background_only", "Software-package description for mice; retain as implementation context, not primary methodological performance evidence.", BACKGROUND_ACTION),
    "W2148092884": ("background_only", "General cardiovascular-risk model; no dysglycemia outcome or missing-predictor-method comparison.", BACKGROUND_ACTION),
    "W2752283454": ("background_only", "A non-glycemic CRT prognostic score that uses MI but does not evaluate missing-data strategies; retain as a limited workflow analogue.", BACKGROUND_ACTION),
    "W3080476633": ("background_only", "Consensus statement on management of latent autoimmune diabetes, not a prediction-model or missing-data study.", BACKGROUND_ACTION),
    "W3080886764": ("background_only", "Precision-medicine overview/context rather than an original missing-predictor or screening-model evaluation.", BACKGROUND_ACTION),
    "W4312177756": ("background_only", "Review of diabetes trend-identification systems; retain only as contextual citation chaining.", BACKGROUND_ACTION),
    "W4312198046": ("background_only", "Comprehensive review, not an original eligible applied or methodological study.", BACKGROUND_ACTION),
    "W4327811752": ("background_only", "General guidance on evaluating imputation methodology, not a direct clinical prediction-model comparison.", BACKGROUND_ACTION),
    "W4380570766": ("background_only", "Broad overview of prognostic and treatment-effect modelling without a missing-predictor methodological evaluation.", BACKGROUND_ACTION),
    "W4383820075": ("background_only", "Book-level overview of Bayesian nonparametrics for causal inference and missing data; not direct prediction-model evidence.", BACKGROUND_ACTION),
    "W4400907450": ("background_only", "EEG imputation comparison is a non-dysglycemia, imputation-accuracy analogue rather than prediction-model evidence.", BACKGROUND_ACTION),
    "W4402046125": ("background_only", "Non-glycemic chronic-lung-disease prognostic model with no direct missing-data strategy evaluation located in title/abstract.", BACKGROUND_ACTION),
    "W4402923565": ("background_only", "Review of diabetes-management machine learning, not original prediction-model evidence.", BACKGROUND_ACTION),
    "W4408912711": ("background_only", "EHR cohort-definition framework, not a dysglycemia prediction model or missing-predictor-method comparison.", BACKGROUND_ACTION),
    # False-positive primary candidates: associations, prevalence, or outside scope.
    "W1980423642": ("exclude", "Association of tea/caffeine intake with diabetes risk; no prediction-model objective.", EXCLUDE_ACTION),
    "W2029289431": ("exclude", "Tuberculosis sputum-quality association study; outside both evidence streams.", EXCLUDE_ACTION),
    "W2153317656": ("exclude", "Adolescent prevalence study, not an adult prediction-model study.", EXCLUDE_ACTION),
    "W2158468809": ("exclude", "Liver-enzyme association study; 'predicts' is used as an epidemiologic association, not a developed prediction model.", EXCLUDE_ACTION),
    "W2522545211": ("exclude", "Nested case-control association of liver enzymes with incident diabetes, not a prediction-model development/validation study.", EXCLUDE_ACTION),
    "W2537734022": ("exclude", "NHANES dietary-pattern association analysis, not a prediction-model study.", EXCLUDE_ACTION),
    "W2806883049": ("exclude", "Fibromyalgia classification study without a dysglycemia outcome or direct missing-predictor-method focus.", EXCLUDE_ACTION),
    "W2942523341": ("exclude", "Pregnancy/gestational-diabetes association study; outside adult non-pregnancy applied scope and not a prediction model.", EXCLUDE_ACTION),
    "W2995681102": ("exclude", "Ultra-processed-food association study, not a prediction-model study.", EXCLUDE_ACTION),
    "W3037904884": ("exclude", "NHANES association analysis of citizenship/insurance and glycaemic management, not a prediction model.", EXCLUDE_ACTION),
    "W3202247598": ("exclude", "Cannabis-abuse machine-learning study; neither dysglycemia prediction nor missing-predictor prediction methodology.", EXCLUDE_ACTION),
    "W4381598535": ("exclude", "Hyperglycemia/stroke association study; neither a dysglycemia prediction model nor direct missing-predictor methodology.", EXCLUDE_ACTION),
    "W4401729522": ("exclude", "Liver-enzyme association study, not a prediction-model development/validation study.", EXCLUDE_ACTION),
    "W4405029011": ("exclude", "Cross-sectional liver-enzyme/diabetes association study, not a prediction model.", EXCLUDE_ACTION),
    "W4406132965": ("exclude", "Treatment-outcomes cohort with no prediction-model or missing-predictor-method objective in title/abstract.", EXCLUDE_ACTION),
    "W4407565809": ("exclude", "Hepatic-enzyme association with prediabetes/diabetes, not a prediction-model study.", EXCLUDE_ACTION),
    "W4414443586": ("exclude", "Non-glycemic cognitive-decline prognostic model with no direct missing-data-method evaluation.", EXCLUDE_ACTION),
    "W4415687647": ("exclude", "Salinity forecasting with missing data; non-clinical and outside both streams.", EXCLUDE_ACTION),
    # Direct methodological records that the generic keyword gate under-called.
    "W2026044573": ("full_text_review", "Direct multiple-imputation variable-selection methods paper; full text is needed to determine prediction-model and validation relevance.", FULL_TEXT_ACTION),
    "W2149752470": ("full_text_review", "Direct resampling-and-imputation variable-selection methods paper for missing data; full text is needed to assess prediction-model relevance.", FULL_TEXT_ACTION),
    "W2161743657": ("full_text_review", "Direct paper on combining estimates after MI in prognostic modelling; full text is needed to assess the prediction workflow and comparators.", FULL_TEXT_ACTION),
    "W2168152978": ("full_text_review", "Direct classification-with-incomplete-data method using Dirichlet-process priors; full text is needed to assess transferable prediction-method relevance.", FULL_TEXT_ACTION),
    "W4281731147": ("full_text_review", "Direct assessment of MI approaches for estimation and prediction in cause-specific Cox models; full text is needed to assess comparators and validation.", FULL_TEXT_ACTION),
    # Core non-primary contextual references that the strict gate otherwise excluded.
    "W1187335281": ("background_only", "General missing-data methodology handbook; retain only as context.", BACKGROUND_ACTION),
    "W1919216911": ("background_only", "General MICE explanatory paper; retain only as missing-data background.", BACKGROUND_ACTION),
    "W1973907010": ("background_only", "General simulation of missing-data procedures, not a prediction-model study.", BACKGROUND_ACTION),
    "W1978954330": ("background_only", "Bootstrap prediction-model development reference with no missing-data comparison; retain as validation context.", BACKGROUND_ACTION),
    "W1985299015": ("background_only", "External-validation methods reference with no missing-predictor focus; retain as validation context.", BACKGROUND_ACTION),
    "W1991418021": ("background_only", "Clinical prediction-model textbook; retain only as methodological background.", BACKGROUND_ACTION),
    "W1997192661": ("background_only", "External-validation framework without direct missing-predictor-method comparison; retain as context.", BACKGROUND_ACTION),
    "W2045030989": ("background_only", "Decision-curve-analysis reference; retain as performance-evaluation context.", BACKGROUND_ACTION),
    "W2074932800": ("background_only", "Internal-validation reference without a missing-predictor focus; retain as context.", BACKGROUND_ACTION),
    "W2109325327": ("background_only", "General prognostic-model selection/estimation reference without a missing-predictor focus.", BACKGROUND_ACTION),
    "W2119910794": ("background_only", "General prediction-model performance reference; retain as reporting context.", BACKGROUND_ACTION),
    "W2171160244": ("background_only", "Focuses on missing outcomes rather than missing predictors; retain only as a labelled methodological analogue.", BACKGROUND_ACTION),
    "W2340023595": ("background_only", "Missing-covariate epidemiologic comparison without a prediction-model objective; retain as a labelled analogue.", BACKGROUND_ACTION),
    "W2480680997": ("background_only", "General missing-data textbook; retain as background only.", BACKGROUND_ACTION),
    "W2765717096": ("background_only", "Time-varying-covariate imputation for mixed models, not direct prediction-model evidence.", BACKGROUND_ACTION),
    "W3111543231": ("background_only", "Sensor-data interpolation work; non-clinical missing-data background only.", BACKGROUND_ACTION),
    "W4362692694": ("background_only", "Sport-science missing-data example, not direct clinical prediction evidence.", BACKGROUND_ACTION),
    "W4388348753": ("background_only", "Generic data-cleaning/imputation text, not prediction-model evidence.", BACKGROUND_ACTION),
    "W650692540": ("background_only", "General prediction-model validation reference; retain as context only.", BACKGROUND_ACTION),
}


SEED_FIELDS = [
    "seed_screening_record_id", "seed_title", "seed_doi", "seed_expected_stream",
    "seed_focus", "seed_rationale", "openalex_lookup_status", "openalex_work_id",
    "openalex_work_url", "openalex_publication_year", "openalex_referenced_work_count",
    "openalex_cited_by_count", "backward_edges_discovered", "backward_metadata_returned",
    "forward_citing_total_reported", "forward_records_retrieved", "forward_cap",
    "forward_citing_truncated", "query_note",
]
EDGE_FIELDS = [
    "citation_edge_id", "seed_screening_record_id", "seed_openalex_work_id", "direction",
    "source_rank", "candidate_openalex_work_id", "candidate_openalex_work_url",
    "candidate_metadata_status", "source_query_type", "source_query_url",
]
CANDIDATE_FIELDS = [
    "citation_candidate_id", "candidate_openalex_work_id", "candidate_openalex_work_url",
    "citation_chain_member_openalex_work_ids", "citation_chain_member_count",
    "citation_chain_internal_dedup_basis", "citation_chain_title_identifier_conflict",
    "candidate_doi", "title", "authors", "publication_year", "publication_date",
    "journal_or_source", "document_type", "open_access_status", "open_access_url",
    "cited_by_count", "abstract_available", "abstract", "discovered_from_seed_ids",
    "discovery_directions", "citation_edge_count", "existing_canonical_match_status",
    "existing_canonical_record_ids", "existing_canonical_match_basis",
    "citation_deduplication_status", "preliminary_scope_signals",
    "title_abstract_screening_decision", "title_abstract_screening_reason",
    "title_abstract_next_action", "title_abstract_screening_scope", "screened_on",
    "screened_by", "is_final_decision", "audit_required", "review_status",
]
AUDIT_FIELDS = [
    "citation_candidate_id", "candidate_openalex_work_id", "title", "publication_year",
    "candidate_doi", "discovered_from_seed_ids", "discovery_directions",
    "existing_canonical_match_status", "title_abstract_screening_decision",
    "title_abstract_screening_reason", "supervisor_decision", "supervisor_reason_or_override",
    "supervisor_initials", "audit_date", "allowed_supervisor_decisions", "audit_status",
]
QUEUE_FIELDS = ["priority_tier", "priority_label", "priority_rationale"] + CANDIDATE_FIELDS
PRISMA_FIELDS = ["stage", "scope", "count", "status", "interpretation_boundary"]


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


def norm_doi(value: str | None) -> str:
    text = (value or "").strip().casefold()
    text = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", text)
    text = re.sub(r"^doi\s*:\s*", "", text)
    return text.rstrip(".,;") if text.startswith("10.") else ""


def norm_title(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "").casefold()
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^\w]+", "", text, flags=re.UNICODE)


def work_id(value: Any) -> str:
    text = str(value or "").rstrip("/")
    return text.rsplit("/", 1)[-1] if text else ""


class DisjointSet:
    """Minimal union-find for safe within-citation work grouping."""

    def __init__(self, items: list[str]) -> None:
        self.parent = {item: item for item in items}

    def find(self, item: str) -> str:
        parent = self.parent[item]
        if parent != item:
            self.parent[item] = self.find(parent)
        return self.parent[item]

    def union(self, left: str, right: str) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def nested(value: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def abstract_text(inverted: Any) -> str:
    if not isinstance(inverted, dict):
        return ""
    words: dict[int, str] = {}
    for word, positions in inverted.items():
        if isinstance(positions, list):
            for pos in positions:
                if isinstance(pos, int) and pos not in words:
                    words[pos] = str(word)
    return " ".join(words[pos] for pos in sorted(words))


def authors(work: dict[str, Any]) -> str:
    return "; ".join(
        str(name)
        for item in work.get("authorships", [])
        if isinstance(item, dict)
        for name in [nested(item, "author", "display_name")]
        if name
    )


def source(work: dict[str, Any]) -> str:
    for key in ("primary_location", "best_oa_location"):
        name = nested(work, key, "source", "display_name")
        if name:
            return str(name)
    for location in work.get("locations", []):
        name = nested(location, "source", "display_name")
        if name:
            return str(name)
    return ""


def get_json(url: str) -> tuple[dict[str, Any] | None, dict[str, str]]:
    event = {"http_status": "", "content_type": "", "final_url": "", "error": ""}
    try:
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=45) as response:  # nosec B310: public OpenAlex API only
            body = response.read(15 * 1024 * 1024 + 1)
            event.update({
                "http_status": str(response.status),
                "content_type": response.headers.get_content_type(),
                "final_url": response.url,
            })
        if len(body) > 15 * 1024 * 1024:
            raise ValueError("response exceeded 15 MiB")
        return json.loads(body.decode("utf-8")), event
    except HTTPError as error:
        event.update({"http_status": str(error.code), "error": str(error)})
    except (URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        event["error"] = str(error)
    return None, event


def seed_query(doi: str) -> tuple[dict[str, Any] | None, str, dict[str, str]]:
    fields = "id,doi,display_name,publication_year,referenced_works,cited_by_count,authorships,primary_location,open_access"
    url = "https://api.openalex.org/works/" + quote("https://doi.org/" + doi, safe="")
    url += "?select=" + quote(fields, safe=",")
    payload, event = get_json(url)
    time.sleep(OPENALEX_DELAY_SECONDS)
    return payload, url, event


def reference_queries(ids: list[str], raw_queries: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    fields = "id,doi,display_name,publication_year,publication_date,authorships,primary_location,open_access,abstract_inverted_index,cited_by_count,type"
    works: dict[str, dict[str, Any]] = {}
    failed: dict[str, str] = {}
    for start in range(0, len(ids), BATCH_SIZE):
        batch = ids[start : start + BATCH_SIZE]
        url = "https://api.openalex.org/works?filter=openalex_id:" + quote("|".join(batch), safe="|")
        url += f"&per-page={BATCH_SIZE}&select=" + quote(fields, safe=",")
        payload, event = get_json(url)
        raw_queries.append({
            "query_type": "backward_reference_metadata_batch",
            "requested_openalex_work_ids": batch,
            "request_url": url,
            "event": event,
            "payload": payload,
        })
        if payload is None:
            for ident in batch:
                failed[ident] = event["error"] or f"HTTP {event['http_status']}"
        else:
            for work in payload.get("results", []):
                if isinstance(work, dict):
                    works[work_id(work.get("id"))] = work
            for ident in batch:
                if ident not in works:
                    failed[ident] = "not_returned_by_openalex"
        time.sleep(OPENALEX_DELAY_SECONDS)
    return works, failed


def forward_query(seed_work_id: str, raw_queries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int | None, str, dict[str, str]]:
    fields = "id,doi,display_name,publication_year,publication_date,authorships,primary_location,open_access,abstract_inverted_index,cited_by_count,type"
    url = "https://api.openalex.org/works?filter=cites:" + quote(seed_work_id, safe="")
    url += f"&per-page={MAX_FORWARD_PER_SEED}&sort=publication_date:desc&select=" + quote(fields, safe=",")
    payload, event = get_json(url)
    raw_queries.append({
        "query_type": "forward_citing_works",
        "seed_openalex_work_id": seed_work_id,
        "request_url": url,
        "event": event,
        "payload": payload,
    })
    time.sleep(OPENALEX_DELAY_SECONDS)
    if payload is None:
        return [], None, url, event
    raw_total = nested(payload, "meta", "count")
    total = raw_total if isinstance(raw_total, int) else None
    return [work for work in payload.get("results", []) if isinstance(work, dict)], total, url, event


def signals(title: str, abstract: str) -> dict[str, bool]:
    text = f"{title} {abstract}".casefold()
    return {
        "diabetes": bool(re.search(r"\b(?:diabet\w*|prediabet\w*|dysglyc\w*|hyperglyc\w*|glycemi\w*)", text)),
        "prediction": bool(re.search(r"\b(?:predict\w*|prognos\w*|risk[- ]?score|risk[- ]?model|screen\w*|classif\w*|machine learn\w*|diagnos\w*|validation|calibrat\w*)\b", text)),
        "missingness": bool(re.search(r"\b(?:missing\w*|imput\w*|complete[- ]?case|listwise deletion|inverse[- ]?probability|\bipw\b|incomplete predictor\w*|missing predictor\w*|missing covariat\w*)", text)),
        "clinical": bool(re.search(r"\b(?:clinical|patient\w*|health\w*|medical|disease|mortality|survival|hospital|cohort)\b", text)),
        "review": bool(re.search(r"\b(?:systematic review|scoping review|literature review|meta[- ]?analysis|guideline|recommendation\w*|tutorial|commentary|editorial|protocol)\b", text)),
    }


def assess(work_identifier: str, title: str, abstract: str, status: str) -> tuple[str, str, str, str, str]:
    if status == "citation_chain_title_identifier_conflict":
        return (
            "unresolved_duplicate",
            "Exact normalized title collides with another citation-chain record that has a conflicting populated DOI; no automatic merge or eligibility decision is safe.",
            "Supervisor to resolve report/version identity before title/abstract screening or retrieval.",
            "not_screened_identifier_conflict",
            "identifier_conflict",
        )
    if status != "citation_chain_unique_work":
        return (
            "not_new_record",
            "Already represented in the protected canonical queue; this package does not re-screen it.",
            "Retain linkage only; do not retrieve or count as a new record.",
            "not_screened_duplicate_match",
            "not_applicable",
        )
    flag = signals(title, abstract)
    signal_text = ";".join(name for name, present in flag.items() if present) or "no_direct_scope_signal"
    if work_identifier in SCREENING_OVERRIDES:
        decision, reason, action = SCREENING_OVERRIDES[work_identifier]
        return decision, reason, action, "screened_with_documented_agent_override", signal_text
    if flag["review"] and (flag["diabetes"] or flag["missingness"]):
        return (
            "background_only",
            "Title/abstract indicates a review, guideline, tutorial, protocol, or commentary relevant to diabetes prediction or missing-data prediction methods; it is contextual rather than primary evidence.",
            "Retain as background/citation source; do not send to primary full-text retrieval under current criteria.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    if flag["diabetes"] and flag["prediction"]:
        return (
            "full_text_review",
            "Title/abstract indicates diabetes/prediabetes/dysglycemia prediction, risk, classification, diagnostic, or screening work. Full text is needed to verify adult population, original-study status, outcome definition, and model eligibility.",
            "Place in the separate provisional citation-chain full-text queue after audit; do not merge with the original external queue.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    if flag["missingness"] and flag["prediction"]:
        return (
            "full_text_review",
            "Title/abstract indicates missing-data handling in prediction-model development, validation, or performance evaluation. Full text is needed to verify CCA/MI/IPW relevance and prediction-model focus.",
            "Place in the separate provisional citation-chain full-text queue after audit; do not merge with the original external queue.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    if (flag["diabetes"] or flag["missingness"]) and (flag["prediction"] or flag["clinical"]):
        return (
            "background_only",
            "Title/abstract has a partial diabetes or missing-data/prediction signal but does not clearly meet both elements of a primary stream at title/abstract level.",
            "Retain as a labelled contextual/citation source; supervisor may override.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    return (
        "exclude",
        "Title/abstract does not show a direct adult dysglycemia prediction/screening objective or missing-predictor prediction-method focus under the two-stream scope.",
        "Do not retrieve as primary evidence; retain the raw citation edge and permit audit override.",
        "screened_title_abstract_agent_first_pass",
        signal_text,
    )


def candidate_from_work(
    candidate_id: str,
    work: dict[str, Any],
    member_ids: list[str],
    linked_edges: list[dict[str, str]],
    internal_dedup_basis: str,
    title_identifier_conflict: str,
) -> dict[str, str]:
    abstract = abstract_text(work.get("abstract_inverted_index"))
    oa = work.get("open_access") if isinstance(work.get("open_access"), dict) else {}
    return {
        "citation_candidate_id": candidate_id,
        "candidate_openalex_work_id": work_id(work.get("id")),
        "candidate_openalex_work_url": str(work.get("id") or ""),
        "citation_chain_member_openalex_work_ids": ";".join(member_ids),
        "citation_chain_member_count": str(len(member_ids)),
        "citation_chain_internal_dedup_basis": internal_dedup_basis,
        "citation_chain_title_identifier_conflict": title_identifier_conflict,
        "candidate_doi": norm_doi(str(work.get("doi") or "")),
        "title": str(work.get("display_name") or ""),
        "authors": authors(work),
        "publication_year": str(work.get("publication_year") or ""),
        "publication_date": str(work.get("publication_date") or ""),
        "journal_or_source": source(work),
        "document_type": str(work.get("type") or ""),
        "open_access_status": str(oa.get("oa_status") or ""),
        "open_access_url": str(oa.get("oa_url") or ""),
        "cited_by_count": str(work.get("cited_by_count") or ""),
        "abstract_available": "yes" if abstract else "no",
        "abstract": abstract,
        "discovered_from_seed_ids": ";".join(sorted({edge["seed_screening_record_id"] for edge in linked_edges})),
        "discovery_directions": ";".join(sorted({edge["direction"] for edge in linked_edges})),
        "citation_edge_count": str(len(linked_edges)),
        "existing_canonical_match_status": "",
        "existing_canonical_record_ids": "",
        "existing_canonical_match_basis": "",
        "citation_deduplication_status": "",
        "preliminary_scope_signals": "",
        "title_abstract_screening_decision": "",
        "title_abstract_screening_reason": "",
        "title_abstract_next_action": "",
        "title_abstract_screening_scope": "",
        "screened_on": REVIEW_DATE,
        "screened_by": REVIEWER,
        "is_final_decision": "no",
        "audit_required": "yes",
        "review_status": REVIEW_STATUS,
    }


def retrieval_priority(row: dict[str, str]) -> tuple[str, str, str]:
    """Set a retrieval order only; this is not an eligibility decision."""
    title = row["title"].casefold()
    signal_set = set(row["preliminary_scope_signals"].split(";"))
    if row["title_abstract_screening_scope"] == "screened_with_documented_agent_override":
        return (
            "P2",
            "agent_override_scope_confirmation",
            "Agent semantic review identified direct methodological relevance beyond the keyword gate; confirm scope before any lawful retrieval.",
        )
    if row["abstract_available"] == "no":
        return (
            "P2",
            "metadata_unclear_direct_match",
            "Title is directly relevant but OpenAlex has no reconstructed abstract; confirm metadata and eligibility before lawful retrieval.",
        )
    if "diabetes" in signal_set and "prediction" in signal_set:
        return (
            "P1",
            "direct_dysglycemia_prediction",
            "Title/abstract directly describes a diabetes, prediabetes, or dysglycemia prediction/screening candidate.",
        )
    if "missingness" in signal_set and "prediction" in signal_set:
        return (
            "P1",
            "direct_missing_predictor_method",
            "Title/abstract directly describes missing-data handling in a prediction-model workflow.",
        )
    if "imputation" in title or "missing" in title or "prediction" in title:
        return (
            "P2",
            "transferable_method_or_adjacent_prediction",
            "Potentially transferable method or adjacent diabetes prediction candidate; scope needs full-text confirmation.",
        )
    return (
        "P3",
        "scope_confirmation_required",
        "Title/abstract uncertainty requires audit before any retrieval priority is acted on.",
    )


def readme(seed_rows: list[dict[str, str]], candidates: list[dict[str, str]], edges: list[dict[str, str]]) -> str:
    decisions = Counter(row["title_abstract_screening_decision"] for row in candidates)
    statuses = Counter(row["citation_deduplication_status"] for row in candidates)
    new_count = statuses["citation_chain_unique_work"]
    cap_hits = [row["seed_screening_record_id"] for row in seed_rows if row["forward_citing_truncated"] == "yes"]
    return f"""# Limited Provisional OpenAlex Citation Chaining

**Run:** `{RUN_ID}`  
**Snapshot date:** {REVIEW_DATE}  
**Status:** `{REVIEW_STATUS}`

## Boundary

This is a bounded supplementary citation-chaining exercise using the public
OpenAlex Works API, not a replacement for the prespecified database searches.
It is an agent first pass, not independent double screening. New decisions are
not final and remain pending user or supervisor audit.

The package does not modify raw exports, the protected 1,611-record canonical
queue, historical PubMed ledgers, or prior full-text packages. New findings use
local `C` identifiers and stay separate until formal audit/reconciliation.

## Scope

- {len(seed_rows)} provisional core seeds: direct dysglycemia-model examples and
  missing-predictor prediction-method foundations.
- Backward links: all `referenced_works` exposed by OpenAlex for these bounded
  seeds at this snapshot; unavailable metadata remains logged as an edge.
- Forward links: at most {MAX_FORWARD_PER_SEED} works per seed, requested in
  descending publication-date order. This is incomplete for any seed exceeding
  that cap; its full OpenAlex reported total is in `citation_seed_ledger.csv`.
- Screening: one agent-assisted title/abstract pass for each unique candidate
  work not already represented in the protected canonical queue. No new full
  text was retrieved by this run.

## Counts

| Item | Count |
| --- | ---: |
| Raw citation edges | {len(edges)} |
| Unique candidate works with returned metadata | {len(candidates)} |
| Already represented in canonical queue | {statuses['already_present_existing_canonical']} |
| New citation-chain candidates screened | {new_count} |
| New records awaiting duplicate resolution | {statuses['citation_chain_title_identifier_conflict']} |
| New `full_text_review` | {decisions['full_text_review']} |
| New `background_only` | {decisions['background_only']} |
| New `exclude` | {decisions['exclude']} |

Forward cap reached for: {", ".join(cap_hits) if cap_hits else "none"}.

## Files

- `citation_seed_ledger.csv`: seed scope and OpenAlex citation-link counts.
- `citation_edges_raw.csv`: all discovered seed-to-work links.
- `openalex_seed_metadata_raw.json` and `openalex_citation_queries_raw.json`:
  archived API snapshots for the derived run.
- `citation_candidate_screening_ledger.csv`: candidate metadata, canonical-match
  linkage, and provisional title/abstract dispositions.
- `citation_chain_full_text_review_queue.csv`: separate, priority-labelled queue
  for the new provisional full-text-review candidates; it does not trigger retrieval.
- `citation_candidate_audit_sheet.csv`: worksheet for all newly screened items.
- `prisma_citation_chaining_provisional_accounting.csv`: separate non-final
  accounting; do not merge it into a final PRISMA flow before audit.

## Limits

This package establishes neither exhaustive citation coverage nor final study
inclusion, a final PRISMA count, a final gap statement, nor any conclusion about
CCA, MI, or IPW. The `full_text_review` rows are a separate provisional retrieval
queue only after their title/abstract decisions have been audited.
"""


def prisma(seed_rows: list[dict[str, str]], candidates: list[dict[str, str]], edges: list[dict[str, str]]) -> list[dict[str, str]]:
    decisions = Counter(row["title_abstract_screening_decision"] for row in candidates)
    status = Counter(row["citation_deduplication_status"] for row in candidates)
    forward_edges = sum(row["direction"] == "forward_citing" for row in edges)
    backward_edges = sum(row["direction"] == "backward_reference" for row in edges)
    cap_hits = sum(row["forward_citing_truncated"] == "yes" for row in seed_rows)
    return [
        {"stage": "citation_chaining", "scope": "Provisional core seeds queried through OpenAlex Works API", "count": str(len(seed_rows)), "status": "bounded supplementary discovery; pending audit", "interpretation_boundary": "Seed eligibility is itself provisional."},
        {"stage": "citation_chaining", "scope": "Backward reference edges discovered", "count": str(backward_edges), "status": "metadata snapshot", "interpretation_boundary": "All exposed OpenAlex references for the bounded seed set; metadata failures remain logged."},
        {"stage": "citation_chaining", "scope": "Forward citing edges retrieved", "count": str(forward_edges), "status": "metadata snapshot, bounded", "interpretation_boundary": f"Maximum {MAX_FORWARD_PER_SEED} per seed; {cap_hits} seed(s) exceeded the cap, so forward chaining is not exhaustive."},
        {"stage": "deduplication", "scope": "Unique candidate reports with returned metadata", "count": str(len(candidates)), "status": "derived provisional linkage", "interpretation_boundary": "Collapsed by OpenAlex work ID, normalized DOI, then exact normalized title without identifier conflict; not a replacement for formal cross-source deduplication."},
        {"stage": "deduplication", "scope": "Citation candidates already represented in canonical queue", "count": str(status['already_present_existing_canonical']), "status": "not re-screened", "interpretation_boundary": "Matched by normalized DOI or exact normalized title; no original decision changed."},
        {"stage": "deduplication", "scope": "New citation candidates with title/DOI identity conflict", "count": str(status['citation_chain_title_identifier_conflict']), "status": "unresolved duplicate; not screened", "interpretation_boundary": "Retained separately because exact normalized titles conflict on populated DOI; supervisor reconciliation is required."},
        {"stage": "screening", "scope": "New citation-chain candidates title/abstract screened", "count": str(status['citation_chain_unique_work']), "status": "agent first pass; pending audit", "interpretation_boundary": "No eligibility conclusion or full-text retrieval was made."},
        {"stage": "screening", "scope": "New citation-chain candidates provisionally sent to full-text review", "count": str(decisions['full_text_review']), "status": "not retrieved; pending audit", "interpretation_boundary": "Separate provisional queue only."},
        {"stage": "screening", "scope": "New citation-chain candidates retained background only", "count": str(decisions['background_only']), "status": "not final", "interpretation_boundary": "Contextual sources only under current criteria."},
        {"stage": "screening", "scope": "New citation-chain candidates provisionally excluded", "count": str(decisions['exclude']), "status": "not final", "interpretation_boundary": "Explicit reason retained; supervisor may override."},
    ]


def run(output_dir: Path, overwrite: bool) -> None:
    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        if not overwrite:
            raise FileExistsError(f"Refusing to overwrite non-empty output directory: {output_dir}")
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)

    full_text_rows = read_csv(FULL_TEXT_LEDGER)
    full_text_by_id = {row["screening_record_id"]: row for row in full_text_rows}
    canonical_rows = read_csv(CANONICAL_QUEUE)
    if len(canonical_rows) != 1611 or len({row["screening_record_id"] for row in canonical_rows}) != 1611:
        raise ValueError("Expected 1,611 unique protected canonical-queue records.")
    canonical_doi: dict[str, set[str]] = defaultdict(set)
    canonical_title: dict[str, set[str]] = defaultdict(set)
    for row in canonical_rows:
        if doi := norm_doi(row.get("doi")):
            canonical_doi[doi].add(row["screening_record_id"])
        if title := norm_title(row.get("title")):
            canonical_title[title].add(row["screening_record_id"])

    raw_seed: list[dict[str, Any]] = []
    raw_queries: list[dict[str, Any]] = []
    seed_rows: list[dict[str, str]] = []
    edges: list[dict[str, str]] = []
    metadata: dict[str, dict[str, Any]] = {}

    for seed_id, expected, focus, rationale in SEEDS:
        seed = full_text_by_id.get(seed_id)
        if seed is None or seed.get("provisional_full_text_decision") != expected:
            raise ValueError(f"Unexpected unavailable or nonmatching provisional seed: {seed_id}")
        doi = norm_doi(seed.get("doi"))
        if not doi:
            raise ValueError(f"Citation seed without DOI: {seed_id}")
        payload, url, event = seed_query(doi)
        raw_seed.append({"seed_screening_record_id": seed_id, "request_url": url, "event": event, "payload": payload})
        base = {
            "seed_screening_record_id": seed_id,
            "seed_title": seed["title"],
            "seed_doi": doi,
            "seed_expected_stream": expected,
            "seed_focus": focus,
            "seed_rationale": rationale,
            "forward_cap": str(MAX_FORWARD_PER_SEED),
        }
        if payload is None:
            seed_rows.append({
                **base,
                "openalex_lookup_status": "failed", "openalex_work_id": "", "openalex_work_url": "",
                "openalex_publication_year": "", "openalex_referenced_work_count": "",
                "openalex_cited_by_count": "", "backward_edges_discovered": "0",
                "backward_metadata_returned": "0", "forward_citing_total_reported": "",
                "forward_records_retrieved": "0", "forward_citing_truncated": "unknown",
                "query_note": f"Seed lookup failed: {event['error'] or event['http_status']}",
            })
            continue

        seed_work = work_id(payload.get("id"))
        ref_ids = [work_id(value) for value in payload.get("referenced_works", [])]
        ref_ids = [value for value in ref_ids if value]
        refs, ref_failures = reference_queries(ref_ids, raw_queries)
        metadata.update(refs)
        for rank, candidate in enumerate(ref_ids, start=1):
            work = refs.get(candidate)
            edges.append({
                "citation_edge_id": f"E{len(edges)+1:05d}", "seed_screening_record_id": seed_id,
                "seed_openalex_work_id": seed_work, "direction": "backward_reference",
                "source_rank": str(rank), "candidate_openalex_work_id": candidate,
                "candidate_openalex_work_url": str(work.get("id") if work else f"https://openalex.org/{candidate}"),
                "candidate_metadata_status": "returned" if work else f"not_returned:{ref_failures.get(candidate, 'unknown')}",
                "source_query_type": "OpenAlex referenced_works then batched metadata", "source_query_url": "see openalex_citation_queries_raw.json",
            })
        forwards, forward_total, forward_url, forward_event = forward_query(seed_work, raw_queries)
        for rank, work in enumerate(forwards, start=1):
            candidate = work_id(work.get("id"))
            if candidate:
                metadata[candidate] = work
                edges.append({
                    "citation_edge_id": f"E{len(edges)+1:05d}", "seed_screening_record_id": seed_id,
                    "seed_openalex_work_id": seed_work, "direction": "forward_citing",
                    "source_rank": str(rank), "candidate_openalex_work_id": candidate,
                    "candidate_openalex_work_url": str(work.get("id") or ""), "candidate_metadata_status": "returned",
                    "source_query_type": "OpenAlex filter=cites, publication_date descending, capped", "source_query_url": forward_url,
                })
        truncated = "unknown" if forward_total is None else ("yes" if forward_total > len(forwards) else "no")
        seed_rows.append({
            **base,
            "openalex_lookup_status": "success", "openalex_work_id": seed_work,
            "openalex_work_url": str(payload.get("id") or ""),
            "openalex_publication_year": str(payload.get("publication_year") or ""),
            "openalex_referenced_work_count": str(len(ref_ids)),
            "openalex_cited_by_count": str(payload.get("cited_by_count") or ""),
            "backward_edges_discovered": str(len(ref_ids)), "backward_metadata_returned": str(len(refs)),
            "forward_citing_total_reported": "" if forward_total is None else str(forward_total),
            "forward_records_retrieved": str(len(forwards)), "forward_citing_truncated": truncated,
            "query_note": (f"Forward query failed: {forward_event['error'] or forward_event['http_status']}" if forward_total is None and forward_event["error"] else "OpenAlex metadata snapshot only."),
        })

    edges_by_work: dict[str, list[dict[str, str]]] = defaultdict(list)
    for edge in edges:
        if edge["candidate_metadata_status"] == "returned":
            edges_by_work[edge["candidate_openalex_work_id"]].append(edge)

    # OpenAlex can maintain more than one work ID for versions of the same report.
    # Collapse DOI matches first, then exact normalized-title matches only when
    # populated DOI values do not conflict. A title collision with differing DOI
    # values is deliberately retained as an unresolved duplicate rather than
    # merged automatically.
    returned_ids = sorted(edges_by_work)
    grouping = DisjointSet(returned_ids)
    ids_by_doi: dict[str, list[str]] = defaultdict(list)
    ids_by_title: dict[str, list[str]] = defaultdict(list)
    for identifier in returned_ids:
        work = metadata[identifier]
        if value := norm_doi(str(work.get("doi") or "")):
            ids_by_doi[value].append(identifier)
        if value := norm_title(str(work.get("display_name") or "")):
            ids_by_title[value].append(identifier)
    for identifiers in ids_by_doi.values():
        for identifier in identifiers[1:]:
            grouping.union(identifiers[0], identifier)
    title_identifier_conflict_ids: set[str] = set()
    for identifiers in ids_by_title.values():
        populated_dois = {
            norm_doi(str(metadata[identifier].get("doi") or ""))
            for identifier in identifiers
            if norm_doi(str(metadata[identifier].get("doi") or ""))
        }
        if len(populated_dois) <= 1:
            for identifier in identifiers[1:]:
                grouping.union(identifiers[0], identifier)
        elif len(identifiers) > 1:
            title_identifier_conflict_ids.update(identifiers)
    component_ids: dict[str, list[str]] = defaultdict(list)
    for identifier in returned_ids:
        component_ids[grouping.find(identifier)].append(identifier)

    def representative(member_ids: list[str]) -> str:
        def rank(identifier: str) -> tuple[int, int, int, str]:
            work = metadata[identifier]
            has_doi = bool(norm_doi(str(work.get("doi") or "")))
            has_abstract = bool(abstract_text(work.get("abstract_inverted_index")))
            cited = work.get("cited_by_count")
            citation_count = int(cited) if isinstance(cited, int) else 0
            return (0 if has_doi else 1, 0 if has_abstract else 1, -citation_count, identifier)
        return min(member_ids, key=rank)

    candidates: list[dict[str, str]] = []
    for number, member_ids in enumerate(sorted(component_ids.values(), key=lambda values: sorted(values)[0]), start=1):
        member_ids = sorted(member_ids)
        identifier = representative(member_ids)
        linked_edges = [edge for member in member_ids for edge in edges_by_work[member]]
        member_titles = {norm_title(str(metadata[member].get("display_name") or "")) for member in member_ids}
        member_dois = {norm_doi(str(metadata[member].get("doi") or "")) for member in member_ids}
        member_dois.discard("")
        if len(member_ids) == 1:
            internal_basis = "openalex_work_id"
        elif len(member_dois) == 1 and len(member_titles) > 1:
            internal_basis = "normalized_doi"
        else:
            internal_basis = "exact_normalized_title_without_identifier_conflict"
        title_conflict = "yes" if any(member in title_identifier_conflict_ids for member in member_ids) else "no"
        row = candidate_from_work(
            f"C{number:04d}", metadata[identifier], member_ids, linked_edges, internal_basis, title_conflict
        )
        doi_match = canonical_doi.get(row["candidate_doi"], set()) if row["candidate_doi"] else set()
        title_match = canonical_title.get(norm_title(row["title"]), set()) if row["title"] else set()
        existing = sorted(doi_match | title_match)
        if existing:
            row["existing_canonical_match_status"] = "yes"
            row["existing_canonical_record_ids"] = ";".join(existing)
            row["existing_canonical_match_basis"] = "normalized_doi" if doi_match else "exact_normalized_title"
            row["citation_deduplication_status"] = "already_present_existing_canonical"
        else:
            row["existing_canonical_match_status"] = "no"
            row["citation_deduplication_status"] = (
                "citation_chain_title_identifier_conflict"
                if title_conflict == "yes"
                else "citation_chain_unique_work"
            )
        assessment_identifier = next(
            (member for member in member_ids if member in SCREENING_OVERRIDES), identifier
        )
        decision, reason, action, scope, signal_text = assess(
            assessment_identifier, row["title"], row["abstract"], row["citation_deduplication_status"]
        )
        row["preliminary_scope_signals"] = signal_text
        row["title_abstract_screening_decision"] = decision
        row["title_abstract_screening_reason"] = reason
        row["title_abstract_next_action"] = action
        row["title_abstract_screening_scope"] = scope
        candidates.append(row)

    sort_order = {"full_text_review": 0, "background_only": 1, "exclude": 2, "unresolved_duplicate": 3, "not_new_record": 4}
    candidates.sort(key=lambda row: (sort_order.get(row["title_abstract_screening_decision"], 9), row["candidate_openalex_work_id"]))
    audits = [
        {
            "citation_candidate_id": row["citation_candidate_id"],
            "candidate_openalex_work_id": row["candidate_openalex_work_id"], "title": row["title"],
            "publication_year": row["publication_year"], "candidate_doi": row["candidate_doi"],
            "discovered_from_seed_ids": row["discovered_from_seed_ids"], "discovery_directions": row["discovery_directions"],
            "existing_canonical_match_status": row["existing_canonical_match_status"],
            "title_abstract_screening_decision": row["title_abstract_screening_decision"],
            "title_abstract_screening_reason": row["title_abstract_screening_reason"],
            "supervisor_decision": "", "supervisor_reason_or_override": "", "supervisor_initials": "", "audit_date": "",
            "allowed_supervisor_decisions": "confirm | override | needs_discussion", "audit_status": "pending",
        }
        for row in candidates if row["citation_deduplication_status"] in {
            "citation_chain_unique_work", "citation_chain_title_identifier_conflict"
        }
    ]
    full_text_queue = []
    for row in candidates:
        if row["title_abstract_screening_decision"] != "full_text_review":
            continue
        tier, label, rationale = retrieval_priority(row)
        full_text_queue.append({
            "priority_tier": tier,
            "priority_label": label,
            "priority_rationale": rationale,
            **row,
        })
    full_text_queue.sort(key=lambda row: (row["priority_tier"], row["citation_candidate_id"]))

    write_csv(output_dir / "citation_seed_ledger.csv", SEED_FIELDS, seed_rows)
    write_csv(output_dir / "citation_edges_raw.csv", EDGE_FIELDS, edges)
    write_csv(output_dir / "citation_candidate_screening_ledger.csv", CANDIDATE_FIELDS, candidates)
    write_csv(output_dir / "citation_candidate_audit_sheet.csv", AUDIT_FIELDS, audits)
    write_csv(output_dir / "citation_chain_full_text_review_queue.csv", QUEUE_FIELDS, full_text_queue)
    prisma_rows = prisma(seed_rows, candidates, edges)
    write_csv(output_dir / "prisma_citation_chaining_provisional_accounting.csv", PRISMA_FIELDS, prisma_rows)
    (output_dir / "openalex_seed_metadata_raw.json").write_text(json.dumps(raw_seed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "openalex_citation_queries_raw.json").write_text(json.dumps(raw_queries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "README.md").write_text(readme(seed_rows, candidates, edges), encoding="utf-8")

    output_names = sorted(path.name for path in output_dir.iterdir() if path.is_file())
    manifest = {
        "run_id": RUN_ID, "created_at_utc": utc_now(), "review_date": REVIEW_DATE,
        "status": REVIEW_STATUS, "reviewer": REVIEWER,
        "information_source": "OpenAlex Works API public bibliographic metadata",
        "seed_record_ids": [seed[0] for seed in SEEDS], "forward_citing_cap_per_seed": MAX_FORWARD_PER_SEED,
        "raw_exports_modified": False, "historical_pubmed_ledger_modified": False,
        "existing_canonical_queue_modified": False, "full_text_retrieval_performed": False,
        "independent_second_reviewer_claimed": False,
        "source_input_sha256": {"provisional_external_full_text_ledger": sha256(FULL_TEXT_LEDGER), "protected_canonical_queue": sha256(CANONICAL_QUEUE)},
        "raw_citation_edges_discovered": len(edges), "unique_candidate_metadata_records": len(candidates),
        "candidate_deduplication_counts": dict(sorted(Counter(row["citation_deduplication_status"] for row in candidates).items())),
        "candidate_screening_counts": dict(sorted(Counter(row["title_abstract_screening_decision"] for row in candidates).items())),
        "forward_cap_reached_for_seed_ids": [row["seed_screening_record_id"] for row in seed_rows if row["forward_citing_truncated"] == "yes"],
        "outputs": output_names,
        "output_sha256": {name: sha256(output_dir / name) for name in output_names if name != "manifest.json"},
        "non_finality": [
            "Bounded supplementary metadata citation chaining, not exhaustive citation searching.",
            "All new title/abstract decisions are agent provisional and require user/supervisor audit.",
            "No new full-text eligibility, retrieval disposition, CHARMS extraction, or PROBAST appraisal was performed.",
        ],
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Built {output_dir}")
    print(f"Raw citation edges: {len(edges)}")
    print(f"Unique candidate works with metadata: {len(candidates)}")
    print("Screening decisions:", dict(sorted(Counter(row["title_abstract_screening_decision"] for row in candidates).items())))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--overwrite-derived", action="store_true", help="replace a disposable derived output directory")
    args = parser.parse_args()
    run(args.output_dir, args.overwrite_derived)


if __name__ == "__main__":
    main()
