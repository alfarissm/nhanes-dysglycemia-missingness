#!/usr/bin/env python3
"""Run one bounded, metadata-only OpenAlex delta check after the core lock.

Scope is intentionally narrow: exactly the rows in the locked delta-seed ledger,
one forward-citation hop, a cap of five most-recent citations per seed, no recursive
chaining, no broad database search, and no full-text retrieval. All outputs are
derived and agent-provisional; inputs remain unchanged.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


REVIEW_DATE = "2026-10-05"
RUN_ID = "20261005_bounded_provisional_core_openalex_delta_check"
REVIEWER = "GPT-5.6 Terra agent (not an independent second reviewer)"
REVIEW_STATUS = "agent_provisional_bounded_delta_title_abstract_screening_pending_user_or_supervisor_audit"
USER_AGENT = "OpenCode thesis SLR one-time bounded provisional-core delta check"
MAX_FORWARD_PER_SEED = 5
REQUEST_DELAY_SECONDS = 0.15

LITERATURE = ROOT / "docs" / "literature_review"
CORE_DIR = LITERATURE / "full_text_screening" / "20261005_integrated_provisional_review_core"
SEED_LEDGER = CORE_DIR / "provisional_core_delta_seed_ledger.csv"
DELTA_PLAN = CORE_DIR / "bounded_delta_check_plan.md"
CANONICAL_QUEUE = (
    LITERATURE
    / "screening_progress"
    / "20261004_cross_source_manual_review_revision_01_batch_20"
    / "cross_source_screening_queue.csv"
)
INITIAL_CITATION_LEDGER = (
    LITERATURE
    / "citation_chaining"
    / "20261004_limited_provisional_openalex_citation_chaining"
    / "citation_candidate_screening_ledger.csv"
)
DEFAULT_OUTPUT = LITERATURE / "citation_chaining" / RUN_ID


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def normalized_doi(value: str | None) -> str:
    text = (value or "").strip().casefold()
    text = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", text)
    text = re.sub(r"^doi\s*:\s*", "", text)
    return text.rstrip(".,;") if text.startswith("10.") else ""


def normalized_title(value: str | None) -> str:
    return re.sub(r"[^\w]+", "", (value or "").casefold())


def nested(value: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def openalex_id(value: Any) -> str:
    return str(value or "").rstrip("/").rsplit("/", 1)[-1]


def abstract_text(inverted: Any) -> str:
    if not isinstance(inverted, dict):
        return ""
    words: dict[int, str] = {}
    for word, locations in inverted.items():
        if isinstance(locations, list):
            for location in locations:
                if isinstance(location, int) and location not in words:
                    words[location] = str(word)
    return " ".join(words[index] for index in sorted(words))


def author_names(work: dict[str, Any]) -> str:
    return "; ".join(
        str(name)
        for item in work.get("authorships", [])
        if isinstance(item, dict)
        for name in [nested(item, "author", "display_name")]
        if name
    )


def source_name(work: dict[str, Any]) -> str:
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
            event.update(
                {
                    "http_status": str(response.status),
                    "content_type": response.headers.get_content_type(),
                    "final_url": response.url,
                }
            )
        if len(body) > 15 * 1024 * 1024:
            raise ValueError("response exceeded 15 MiB")
        payload = json.loads(body.decode("utf-8"))
        return payload if isinstance(payload, dict) else None, event
    except HTTPError as error:
        event.update({"http_status": str(error.code), "error": str(error)})
    except (URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        event["error"] = str(error)
    return None, event


def query_seed(doi: str, raw_queries: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, dict[str, str]]:
    fields = "id,doi,display_name,publication_year,cited_by_count,authorships,primary_location,open_access"
    url = "https://api.openalex.org/works/" + quote("https://doi.org/" + doi, safe="")
    url += "?select=" + quote(fields, safe=",")
    payload, event = get_json(url)
    raw_queries.append({"query_type": "delta_seed_lookup", "doi": doi, "request_url": url, "event": event, "payload": payload})
    time.sleep(REQUEST_DELAY_SECONDS)
    return payload, event


def query_forward(seed_work_id: str, raw_queries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int | None, dict[str, str]]:
    fields = "id,doi,display_name,publication_year,publication_date,authorships,primary_location,best_oa_location,open_access,abstract_inverted_index,cited_by_count,type"
    url = "https://api.openalex.org/works?filter=cites:" + quote(seed_work_id, safe="")
    url += f"&per-page={MAX_FORWARD_PER_SEED}&sort=publication_date:desc&select=" + quote(fields, safe=",")
    payload, event = get_json(url)
    raw_queries.append({"query_type": "forward_citing_works", "seed_openalex_work_id": seed_work_id, "request_url": url, "event": event, "payload": payload})
    time.sleep(REQUEST_DELAY_SECONDS)
    if payload is None:
        return [], None, event
    total = nested(payload, "meta", "count")
    return [row for row in payload.get("results", []) if isinstance(row, dict)], total if isinstance(total, int) else None, event


def prepare_output_dir(path: Path, overwrite: bool) -> None:
    if path.exists() and any(path.iterdir()):
        if not overwrite:
            raise FileExistsError(
                f"Refusing to overwrite non-empty derived output directory: {path}. "
                "Use --overwrite-derived only for a disposable derived run."
            )
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=False)


def scope_signals(title: str, abstract: str) -> dict[str, bool]:
    text = f"{title} {abstract}".casefold()
    return {
        "diabetes": bool(re.search(r"\b(?:diabet\w*|prediabet\w*|dysglyc\w*|hyperglyc\w*|glycemi\w*)", text)),
        "prediction": bool(re.search(r"\b(?:predict\w*|prognos\w*|risk[- ]?score|risk[- ]?model|screen\w*|classif\w*|machine learn\w*|diagnos\w*|validation|calibrat\w*)\b", text)),
        "missingness": bool(re.search(r"\b(?:missing\w*|imput\w*|complete[- ]?case|listwise deletion|inverse[- ]?probability|\bipw\b|incomplete predictor\w*|missing predictor\w*|missing covariat\w*)", text)),
        "review": bool(re.search(r"\b(?:systematic review|scoping review|literature review|meta[- ]?analysis|guideline|recommendation\w*|tutorial|commentary|editorial|protocol)\b", text)),
    }


# Documented source-level overrides after inspecting the archived OpenAlex
# title/abstract metadata. These correct clear review, non-dysglycemia, and
# non-prediction false positives from the intentionally sensitive keyword gate.
SCREENING_OVERRIDES: dict[str, tuple[str, str, str]] = {
    "W7214636233": (
        "background_only",
        "The title and abstract explicitly identify a technical/systematic review of AI for diabetes detection rather than a new primary prediction-model study or direct missing-predictor comparison.",
        "Retain as background/citation material only; do not retrieve under this metadata-only delta protocol.",
    ),
    "W7207636707": (
        "exclude",
        "The model differentiates diabetic nephropathy from diabetic retinopathy among people with established type 2 diabetes, not dysglycemia screening/prediction or a direct missing-predictor method study.",
        "Do not retrieve as primary evidence; retain raw metadata/edge for audit override.",
    ),
    "W7172324260": (
        "exclude",
        "This is an autism-screening method. Diabetes appears only in an external cross-domain validation reference and is not the target population/outcome.",
        "Do not retrieve as primary evidence; retain raw metadata/edge for audit override.",
    ),
    "W7170063852": (
        "background_only",
        "The article proposes visual analytics for inspecting multiple-imputation workflows, not development/validation of a prediction model or a direct prediction-method comparison.",
        "Retain as contextual imputation-process guidance only; do not retrieve under this delta protocol.",
    ),
    "W7168182843": (
        "background_only",
        "The title and abstract identify a narrative review of emerging prediabetes/insulin-resistance biomarkers, not a new prediction-model study.",
        "Retain as background/citation material only; do not retrieve under this metadata-only delta protocol.",
    ),
    "W7133509267": (
        "background_only",
        "The abstract explicitly describes a PRISMA-guided rapid review of AutoML diabetes-risk studies, not a new primary model or missing-data comparator.",
        "Retain as background/citation material only; do not retrieve under this metadata-only delta protocol.",
    ),
    "W7117472231": (
        "background_only",
        "The abstract explicitly describes a review of digital-twin applications in diabetes prediction/management, not a new primary prediction-model study.",
        "Retain as background/citation material only; do not retrieve under this metadata-only delta protocol.",
    ),
    "W4413836234": (
        "background_only",
        "The title identifies a review of machine-learning techniques for diabetes mellitus rather than original prediction-model evidence.",
        "Retain as background/citation material only; do not retrieve under this metadata-only delta protocol.",
    ),
    "W4407079219": (
        "exclude",
        "Despite imputation and penalised regression terms, the abstract concerns macroeconomic food-security prediction rather than clinical/dysglycemia prediction or a transferable clinical missing-predictor method study.",
        "Do not retrieve as primary evidence; retain raw metadata/edge for audit override.",
    ),
    "W7204774037": (
        "background_only",
        "The Thai-language abstract describes generic non-communicable-disease screening in older adults, with diabetes one contextual condition but no separately established dysglycemia prediction target in the metadata.",
        "Retain as contextual screening material only; supervisor may override after source review.",
    ),
    "W7165797429": (
        "background_only",
        "This is a systematic review of small, imbalanced, and noisy healthcare datasets, relevant to general modelling context but not a direct dysglycemia or missing-predictor study.",
        "Retain as contextual methodological material only; do not retrieve under this delta protocol.",
    ),
    "W7130644745": (
        "background_only",
        "This is a narrative/integrative review of AI for early disease detection across conditions, not a direct dysglycemia or missing-predictor primary study.",
        "Retain as contextual methodological material only; do not retrieve under this delta protocol.",
    ),
    "W4409201521": (
        "background_only",
        "This is a systematic review/critical appraisal of sarcoma prognostic models, not a direct missing-predictor or dysglycemia primary study.",
        "Retain as contextual model-appraisal material only; do not retrieve under this delta protocol.",
    ),
}


def title_abstract_assessment(work_id: str, title: str, abstract: str) -> tuple[str, str, str, str, str]:
    flags = scope_signals(title, abstract)
    signal_text = ";".join(name for name, present in flags.items() if present) or "no_direct_scope_signal"
    if work_id in SCREENING_OVERRIDES:
        decision, rationale, action = SCREENING_OVERRIDES[work_id]
        return decision, rationale, action, "screened_with_documented_agent_override", signal_text
    if flags["review"] and (flags["diabetes"] or flags["missingness"]):
        return (
            "background_only",
            "Title/abstract indicates review, guideline, tutorial, protocol, commentary, or editorial material relevant to diabetes prediction or missing-data prediction methods; retain only as context.",
            "Retain as a labelled background/citation source; do not retrieve under this one-time metadata-only delta protocol.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    if flags["diabetes"] and flags["prediction"]:
        return (
            "full_text_review",
            "Title/abstract indicates diabetes/prediabetes/dysglycemia prediction, screening, risk, classification, diagnosis, or validation work. Full text would be needed to verify population, original-study status, outcome construction, and model eligibility.",
            "Do not retrieve automatically. Keep as a delta full-text-review candidate pending supervisor audit and separately authorised lawful retrieval.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    if flags["missingness"] and flags["prediction"]:
        return (
            "full_text_review",
            "Title/abstract indicates missing-data handling in prediction-model development, validation, calibration, or performance evaluation. Full text would be needed to verify CCA/MI/IPW relevance and prediction focus.",
            "Do not retrieve automatically. Keep as a delta full-text-review candidate pending supervisor audit and separately authorised lawful retrieval.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    if (flags["diabetes"] or flags["missingness"]) and flags["prediction"]:
        return (
            "background_only",
            "Title/abstract has a partial diabetes or missing-data/prediction signal but does not clearly meet both elements of a primary stream at title/abstract level.",
            "Retain as labelled contextual/citation material; supervisor may override.",
            "screened_title_abstract_agent_first_pass",
            signal_text,
        )
    return (
        "exclude",
        "Title/abstract does not show a direct adult dysglycemia prediction/screening objective or missing-predictor prediction-method focus under the two-stream scope.",
        "Do not retrieve under this one-time metadata-only delta protocol; retain the raw edge and permit audit override.",
        "screened_title_abstract_agent_first_pass",
        signal_text,
    )


def representation_indexes() -> tuple[dict[str, list[str]], dict[str, list[tuple[str, str]]]]:
    doi_index: dict[str, list[str]] = defaultdict(list)
    title_index: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for row in read_csv(CANONICAL_QUEUE):
        record_id = f"canonical:{row['screening_record_id']}"
        doi = normalized_doi(row["doi"])
        title = normalized_title(row["title"])
        if doi:
            doi_index[doi].append(record_id)
        if title:
            title_index[title].append((record_id, doi))
    for row in read_csv(INITIAL_CITATION_LEDGER):
        record_id = f"initial_citation:{row['citation_candidate_id']}"
        doi = normalized_doi(row["candidate_doi"])
        title = normalized_title(row["title"])
        if doi:
            doi_index[doi].append(record_id)
        if title:
            title_index[title].append((record_id, doi))
    return doi_index, title_index


def prior_representation(
    doi: str, title: str, doi_index: dict[str, list[str]], title_index: dict[str, list[tuple[str, str]]]
) -> tuple[str, str, str]:
    clean_doi = normalized_doi(doi)
    clean_title = normalized_title(title)
    doi_matches = sorted(set(doi_index.get(clean_doi, []))) if clean_doi else []
    title_matches = title_index.get(clean_title, []) if clean_title else []
    title_ids = sorted({item[0] for item in title_matches})
    title_dois = {item[1] for item in title_matches if item[1]}
    if doi_matches:
        return "existing_prior_representation_exact_doi", ";".join(doi_matches), "exact_normalized_doi"
    if title_matches and clean_doi and title_dois and clean_doi not in title_dois:
        return "identifier_conflict_requires_audit", ";".join(title_ids), "normalized_title_with_conflicting_populated_doi"
    if title_matches:
        return "existing_prior_representation_title_match", ";".join(title_ids), "normalized_title"
    return "delta_unique_candidate", "", ""


def candidate_row(
    candidate_id: str,
    work: dict[str, Any],
    seed_ids: list[str],
    edge_count: int,
    doi_index: dict[str, list[str]],
    title_index: dict[str, list[tuple[str, str]]],
) -> dict[str, str]:
    work_id = openalex_id(work.get("id"))
    doi = normalized_doi(str(work.get("doi") or ""))
    title = str(work.get("display_name") or "")
    abstract = abstract_text(work.get("abstract_inverted_index"))
    oa = work.get("open_access") if isinstance(work.get("open_access"), dict) else {}
    representation, matches, basis = prior_representation(doi, title, doi_index, title_index)
    if representation.startswith("existing_prior_representation"):
        decision = "not_new_record"
        rationale = "The candidate is already represented in a protected canonical record or the original citation-chain ledger; the delta check does not re-screen or retrieve it."
        action = "Retain linkage only; do not count as a new delta candidate."
        screen_scope = "not_screened_existing_representation"
        signal_text = ";".join(name for name, value in scope_signals(title, abstract).items() if value) or "no_direct_scope_signal"
    elif representation == "identifier_conflict_requires_audit":
        decision = "unresolved_duplicate"
        rationale = "Normalized title collides with a prior populated DOI that conflicts with the delta DOI; no automatic identity merge or eligibility decision is safe."
        action = "Supervisor to reconcile report/version identity before any screening or retrieval decision."
        screen_scope = "not_screened_identifier_conflict"
        signal_text = "identifier_conflict"
    else:
        decision, rationale, action, screen_scope, signal_text = title_abstract_assessment(work_id, title, abstract)
    return {
        "delta_candidate_id": candidate_id,
        "candidate_openalex_work_id": work_id,
        "candidate_openalex_work_url": str(work.get("id") or ""),
        "candidate_doi": doi,
        "title": title,
        "authors": author_names(work),
        "publication_year": str(work.get("publication_year") or ""),
        "publication_date": str(work.get("publication_date") or ""),
        "journal_or_source": source_name(work),
        "document_type": str(work.get("type") or ""),
        "open_access_status": str(oa.get("oa_status") or ""),
        "open_access_url": str(oa.get("oa_url") or ""),
        "cited_by_count": str(work.get("cited_by_count") or ""),
        "abstract_available": "yes" if abstract else "no",
        "abstract": abstract,
        "discovered_from_seed_ids": ";".join(seed_ids),
        "forward_edge_count": str(edge_count),
        "prior_representation_status": representation,
        "prior_representation_record_ids": matches,
        "prior_representation_match_basis": basis,
        "preliminary_scope_signals": signal_text,
        "title_abstract_screening_decision": decision,
        "title_abstract_screening_reason": rationale,
        "title_abstract_next_action": action,
        "title_abstract_screening_scope": screen_scope,
        "full_text_action_in_this_delta": "none_metadata_only_delta_protocol",
        "screened_on": REVIEW_DATE,
        "screened_by": REVIEWER,
        "is_final_decision": "no",
        "audit_required": "yes",
        "review_status": REVIEW_STATUS,
    }


def prisma_rows(
    seed_rows: list[dict[str, str]], candidate_rows: list[dict[str, str]], edge_rows: list[dict[str, str]]
) -> list[dict[str, str]]:
    statuses = Counter(row["prior_representation_status"] for row in candidate_rows)
    decisions = Counter(row["title_abstract_screening_decision"] for row in candidate_rows)
    seed_success = sum(row["openalex_lookup_status"] == "success" for row in seed_rows)
    cap_hits = sum(row["forward_citing_truncated"] == "yes" for row in seed_rows)
    unique = statuses["delta_unique_candidate"]
    return [
        {
            "stage": "core_lock_input",
            "scope": "Locked new original citation-chain reports eligible for the delta check",
            "count": str(len(seed_rows)),
            "status": "fixed before querying",
            "interpretation_boundary": "Exactly the rows from provisional_core_delta_seed_ledger.csv; no historical/external core records or secondary guidance papers were used as seeds.",
        },
        {
            "stage": "metadata_lookup",
            "scope": "Seed DOI records resolved in public OpenAlex",
            "count": str(seed_success),
            "status": "metadata-only",
            "interpretation_boundary": "Failure to resolve a seed is documented in the seed ledger; it is not an eligibility decision.",
        },
        {
            "stage": "citation_delta",
            "scope": "One-hop forward citation edges retrieved",
            "count": str(len(edge_rows)),
            "status": f"maximum {MAX_FORWARD_PER_SEED} most-recent citing works per resolved seed",
            "interpretation_boundary": f"The forward cap was reached/truncated for {cap_hits} seed(s); this is not exhaustive citation chaining.",
        },
        {
            "stage": "citation_delta",
            "scope": "Distinct OpenAlex works after intra-delta deduplication",
            "count": str(len(candidate_rows)),
            "status": "metadata-only",
            "interpretation_boundary": "A work cited by multiple seeds appears once with all seed links retained.",
        },
        {
            "stage": "deduplication",
            "scope": "Prior-represented works (canonical queue or original citation-chain ledger)",
            "count": str(statuses["existing_prior_representation_exact_doi"] + statuses["existing_prior_representation_title_match"]),
            "status": "not re-screened",
            "interpretation_boundary": "Exact DOI first, title fallback second; retained only as linkage rows.",
        },
        {
            "stage": "deduplication",
            "scope": "Identifier conflicts requiring identity audit",
            "count": str(statuses["identifier_conflict_requires_audit"]),
            "status": "unresolved duplicate",
            "interpretation_boundary": "No automatic merge, retrieval, or eligibility decision was made for conflicting populated identifiers.",
        },
        {
            "stage": "screening",
            "scope": "New unique delta candidates title/abstract screened",
            "count": str(unique),
            "status": "agent provisional metadata-only first pass",
            "interpretation_boundary": "No full-text retrieval or full-text eligibility decision is made in this delta check.",
        },
        {
            "stage": "screening",
            "scope": "New unique delta candidates routed to potential full-text review",
            "count": str(decisions["full_text_review"]),
            "status": "pending audit and separately authorised legal retrieval",
            "interpretation_boundary": "This is not inclusion and does not change the locked core.",
        },
        {
            "stage": "screening",
            "scope": "New unique delta candidates retained background only",
            "count": str(decisions["background_only"]),
            "status": "not final",
            "interpretation_boundary": "Contextual/citation material only; supervisor may override.",
        },
        {
            "stage": "screening",
            "scope": "New unique delta candidates provisionally excluded at title/abstract level",
            "count": str(decisions["exclude"]),
            "status": "not final",
            "interpretation_boundary": "Raw metadata and rationale are retained for audit.",
        },
    ]


def supervisor_audit_rows(candidate_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "delta_candidate_id": row["delta_candidate_id"],
            "candidate_openalex_work_id": row["candidate_openalex_work_id"],
            "candidate_doi": row["candidate_doi"],
            "title": row["title"],
            "publication_year": row["publication_year"],
            "journal_or_source": row["journal_or_source"],
            "discovered_from_seed_ids": row["discovered_from_seed_ids"],
            "prior_representation_status": row["prior_representation_status"],
            "title_abstract_screening_decision": row["title_abstract_screening_decision"],
            "title_abstract_screening_reason": row["title_abstract_screening_reason"],
            "metadata_evidence_anchor": (
                f"OpenAlex {row['candidate_openalex_work_url']}; abstract available={row['abstract_available']}"
            ),
            "supervisor_decision": "",
            "supervisor_reason_or_override": "",
            "supervisor_initials": "",
            "audit_date": "",
            "allowed_supervisor_decisions": "confirm | override | needs_discussion",
            "audit_status": "not_applicable_existing_record" if row["title_abstract_screening_decision"] == "not_new_record" else "pending",
        }
        for row in candidate_rows
    ]


def readme(seed_rows: list[dict[str, str]], candidate_rows: list[dict[str, str]], edge_rows: list[dict[str, str]]) -> str:
    statuses = Counter(row["prior_representation_status"] for row in candidate_rows)
    decisions = Counter(row["title_abstract_screening_decision"] for row in candidate_rows)
    cap_hits = [row["source_record_id"] for row in seed_rows if row["forward_citing_truncated"] == "yes"]
    return f"""# One-Time Bounded Provisional-Core OpenAlex Delta Check

**Run:** `{RUN_ID}`  
**Snapshot date:** {REVIEW_DATE}  
**Status:** `{REVIEW_STATUS}`

## Locked scope

This is the single post-lock delta check authorised by the derived provisional core
package. It uses exactly **{len(seed_rows)}** newly provisionally included original
citation-chain reports from `provisional_core_delta_seed_ledger.csv`.
The fixed boundary is recorded before execution in the core package's
`bounded_delta_check_plan.md`.

- **Direction:** forward citations only.
- **Depth:** one hop only; no recursion.
- **Cap:** at most **{MAX_FORWARD_PER_SEED}** most-recent citing works per successfully
  resolved seed, sorted by OpenAlex publication date descending.
- **Source:** public OpenAlex bibliographic metadata and reconstructed abstracts only.
- **Explicitly not done:** broad database searching, backward chaining, expansion from
  historical/external core records, full-text retrieval, or full-text eligibility decisions.

This is therefore supplementary and non-exhaustive. Forward results were truncated at the
cap for {len(cap_hits)} seed(s){(': ' + ', '.join(cap_hits)) if cap_hits else ''}.

## Results

| Item | Count |
| --- | ---: |
| One-hop forward citation edges | {len(edge_rows)} |
| Distinct works after intra-delta deduplication | {len(candidate_rows)} |
| Already represented in prior canonical/citation records | {statuses['existing_prior_representation_exact_doi'] + statuses['existing_prior_representation_title_match']} |
| Identifier conflicts retained unresolved | {statuses['identifier_conflict_requires_audit']} |
| New unique candidates title/abstract screened | {statuses['delta_unique_candidate']} |
| New candidates marked `full_text_review` | {decisions['full_text_review']} |
| New candidates marked `background_only` | {decisions['background_only']} |
| New candidates marked `exclude` | {decisions['exclude']} |

`full_text_review` in this package is a metadata-level queue state only. It is neither
an inclusion nor permission for automatic full-text retrieval. Any future legal retrieval
requires supervisor/user audit and a new separately documented derived action.

## Files

- `delta_seed_ledger.csv` — input seed records plus OpenAlex query/cap status.
- `delta_edges.csv` — all retained one-hop forward edges.
- `delta_candidate_screening_ledger.csv` — deduplication linkage and agent-provisional
  title/abstract decisions for all distinct works.
- `delta_supervisor_screening_audit_sheet.csv` — confirm/override/needs-discussion
  worksheet; prior-represented rows are labelled not applicable rather than re-screened.
- `openalex_delta_queries_raw.json` — raw public API responses/event logs.
- `prisma_bounded_delta_provisional_accounting.csv` — bounded flow/accounting.
- `manifest.json` — input/output SHA-256 hashes and explicit safeguards.
"""


def build(output_dir: Path, overwrite: bool) -> None:
    prepare_output_dir(output_dir, overwrite)
    if not DELTA_PLAN.exists():
        raise FileNotFoundError(f"Missing locked delta plan: {DELTA_PLAN}")
    seed_input = read_csv(SEED_LEDGER)
    if len(seed_input) != 15 or any(row["delta_seed_eligible"] != "yes" for row in seed_input):
        raise ValueError("The locked delta seed ledger must contain exactly 15 eligible seeds")
    doi_index, title_index = representation_indexes()
    raw_queries: list[dict[str, Any]] = []
    seed_rows: list[dict[str, str]] = []
    raw_edges: list[dict[str, str]] = []
    work_by_id: dict[str, dict[str, Any]] = {}
    work_seed_ids: dict[str, set[str]] = defaultdict(set)
    work_edge_count: Counter[str] = Counter()
    for seed in seed_input:
        doi = normalized_doi(seed["doi"])
        if not doi:
            raise ValueError(f"Delta seed lacks a valid DOI: {seed['source_record_id']}")
        payload, lookup_event = query_seed(doi, raw_queries)
        seed_work_id = openalex_id(payload.get("id")) if payload else ""
        forward_works: list[dict[str, Any]] = []
        reported_total: int | None = None
        forward_event = {"http_status": "", "content_type": "", "final_url": "", "error": ""}
        if payload and seed_work_id:
            forward_works, reported_total, forward_event = query_forward(seed_work_id, raw_queries)
        lookup_status = "success" if payload and seed_work_id else "failed"
        retrieved_count = len(forward_works)
        truncated = "yes" if reported_total is not None and reported_total > retrieved_count else "no"
        seed_rows.append(
            {
                "core_record_id": seed["core_record_id"],
                "source_record_id": seed["source_record_id"],
                "source_decision": seed["source_decision"],
                "evidence_stream": seed["evidence_stream"],
                "title": seed["title"],
                "doi": doi,
                "core_lock_date": seed["core_lock_date"],
                "openalex_lookup_status": lookup_status,
                "openalex_work_id": seed_work_id,
                "openalex_work_url": str(payload.get("id") or "") if payload else "",
                "openalex_publication_year": str(payload.get("publication_year") or "") if payload else "",
                "openalex_cited_by_count": str(payload.get("cited_by_count") or "") if payload else "",
                "seed_lookup_http_status": lookup_event["http_status"],
                "seed_lookup_error": lookup_event["error"],
                "forward_citing_total_reported": "" if reported_total is None else str(reported_total),
                "forward_records_retrieved": str(retrieved_count),
                "forward_cap": str(MAX_FORWARD_PER_SEED),
                "forward_citing_truncated": truncated,
                "forward_query_http_status": forward_event["http_status"],
                "forward_query_error": forward_event["error"],
                "delta_scope": "one_hop_forward_only_metadata_only_no_full_text_retrieval",
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
        for rank, work in enumerate(forward_works, start=1):
            work_id = openalex_id(work.get("id"))
            if not work_id:
                continue
            work_by_id.setdefault(work_id, work)
            work_seed_ids[work_id].add(seed["source_record_id"])
            work_edge_count[work_id] += 1
            raw_edges.append(
                {
                    "seed_core_record_id": seed["core_record_id"],
                    "seed_screening_record_id": seed["source_record_id"],
                    "seed_doi": doi,
                    "seed_openalex_work_id": seed_work_id,
                    "direction": "forward",
                    "forward_rank_by_publication_date": str(rank),
                    "candidate_openalex_work_id": work_id,
                    "candidate_doi": normalized_doi(str(work.get("doi") or "")),
                    "candidate_title": str(work.get("display_name") or ""),
                    "candidate_publication_date": str(work.get("publication_date") or ""),
                    "candidate_cited_by_count": str(work.get("cited_by_count") or ""),
                }
            )
    sorted_work_ids = sorted(
        work_by_id,
        key=lambda work_id: (
            str(work_by_id[work_id].get("publication_date") or ""),
            str(work_by_id[work_id].get("display_name") or "").casefold(),
            work_id,
        ),
        reverse=True,
    )
    candidate_id_by_work = {work_id: f"D{index:04d}" for index, work_id in enumerate(sorted_work_ids, start=1)}
    candidate_rows = [
        candidate_row(
            candidate_id_by_work[work_id],
            work_by_id[work_id],
            sorted(work_seed_ids[work_id]),
            work_edge_count[work_id],
            doi_index,
            title_index,
        )
        for work_id in sorted_work_ids
    ]
    edge_rows = [
        {"delta_candidate_id": candidate_id_by_work[row["candidate_openalex_work_id"]], **row}
        for row in raw_edges
    ]
    accounting = prisma_rows(seed_rows, candidate_rows, edge_rows)
    supervisor = supervisor_audit_rows(candidate_rows)
    if len(seed_rows) != 15:
        raise ValueError("Seed-query count validation failed")
    if any(row["full_text_action_in_this_delta"] != "none_metadata_only_delta_protocol" for row in candidate_rows):
        raise ValueError("Delta protocol unexpectedly proposed full-text action")
    write_csv(output_dir / "delta_seed_ledger.csv", list(seed_rows[0]), seed_rows)
    edge_fields = ["delta_candidate_id", *list(raw_edges[0])] if raw_edges else ["delta_candidate_id"]
    write_csv(output_dir / "delta_edges.csv", edge_fields, edge_rows)
    candidate_fields = list(candidate_rows[0]) if candidate_rows else ["delta_candidate_id"]
    write_csv(output_dir / "delta_candidate_screening_ledger.csv", candidate_fields, candidate_rows)
    write_csv(output_dir / "delta_supervisor_screening_audit_sheet.csv", list(supervisor[0]), supervisor)
    write_csv(output_dir / "prisma_bounded_delta_provisional_accounting.csv", list(accounting[0]), accounting)
    (output_dir / "openalex_delta_queries_raw.json").write_text(
        json.dumps(raw_queries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "README.md").write_text(readme(seed_rows, candidate_rows, edge_rows), encoding="utf-8")
    files = sorted(path.name for path in output_dir.iterdir() if path.is_file())
    manifest = {
        "run_id": RUN_ID,
        "created_at_utc": utc_now(),
        "review_date": REVIEW_DATE,
        "status": REVIEW_STATUS,
        "reviewer": REVIEWER,
        "independent_second_reviewer_claimed": False,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "canonical_queue_modified": False,
        "full_text_retrieval_performed": False,
        "new_broad_database_search_performed": False,
        "recursive_citation_chaining_performed": False,
        "delta_scope": {
            "seed_source": str(SEED_LEDGER.relative_to(ROOT)),
            "seed_count": len(seed_rows),
            "direction": "forward only",
            "depth": 1,
            "max_forward_per_seed": MAX_FORWARD_PER_SEED,
            "sort": "publication_date descending",
            "metadata_source": "OpenAlex public API",
            "automatic_full_text_retrieval": False,
        },
        "source_input_sha256": {
            "locked_delta_seed_ledger": sha256(SEED_LEDGER),
            "locked_delta_plan": sha256(DELTA_PLAN),
            "canonical_queue": sha256(CANONICAL_QUEUE),
            "initial_citation_screening_ledger": sha256(INITIAL_CITATION_LEDGER),
        },
        "result_counts": {
            "forward_edges": len(edge_rows),
            "distinct_works": len(candidate_rows),
            "prior_representation_status": dict(sorted(Counter(row["prior_representation_status"] for row in candidate_rows).items())),
            "title_abstract_decisions": dict(sorted(Counter(row["title_abstract_screening_decision"] for row in candidate_rows).items())),
        },
        "outputs": files,
        "output_sha256": {name: sha256(output_dir / name) for name in files},
        "non_finality": [
            "Title/abstract decisions are agent provisional and require audit.",
            "Full-text review queue status is not inclusion and authorises no retrieval.",
            "The cap and forward-only design mean the delta is supplementary and non-exhaustive.",
        ],
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--overwrite-derived", action="store_true")
    args = parser.parse_args()
    build(args.output_dir.resolve(), args.overwrite_derived)
    print(f"Built bounded delta package: {args.output_dir.resolve()}")


if __name__ == "__main__":
    main()
