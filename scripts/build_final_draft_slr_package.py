#!/usr/bin/env python3
"""Build the review-ready final-draft SLR package from protected source artifacts.

The builder does not change raw exports, protected PubMed ledgers, previous
derived packages, NHANES inputs, or Word files. It applies the authorised
stopping rule in a new derived decision layer: a full-text-review record without
documented available full text is `unresolved_access`, not included or excluded.

The result is deliberately a *draft-final lock pending supervisor approval*.
It is an internally consistent agent synthesis, not independent dual screening,
independent extraction, or a final supervisor decision.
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


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


RUN_ID = "20261005_slr_draft_final_ready_for_supervisor_review"
REVIEW_DATE = "2026-10-05"
ASSESSOR = "GPT-5.6 Terra agent (not an independent second reviewer)"
LOCK_STATUS = "draft_final_locked_pending_supervisor_approval"
LITERATURE = ROOT / "docs" / "literature_review"
INTEGRATED = LITERATURE / "full_text_screening" / "20261005_integrated_provisional_review_core"
DELTA_RETRIEVAL = LITERATURE / "full_text_retrieval" / "20261005_delta_legal_full_text_retrieval"
DELTA_EXTRACTION = LITERATURE / "full_text_screening" / "20261005_delta_legal_full_text_extraction"
DELTA_SCREENING = LITERATURE / "citation_chaining" / "20261005_bounded_provisional_core_openalex_delta_check"
AUDIT_DIR = LITERATURE / "audit_packages" / "20261004_agent_audit_identity_reconciliation_revision_02"
HISTORICAL_LOG = LITERATURE / "full_text_screening_log.csv"
PUBMED_QUEUE = LITERATURE / "pubmed_screening_queue_20260909_initial_title_abstract_screened.csv"
DEFAULT_OUTPUT_DIR = LITERATURE / "final_draft_review" / RUN_ID


DECISION_FIELDS = [
    "final_record_id", "provenance_origin", "source_package", "source_record_id", "source_decision",
    "historical_or_prior_decision", "draft_final_decision", "evidence_stream", "title", "authors", "year",
    "journal", "doi", "pmid", "documented_full_text_status", "retrieval_status",
    "full_text_evidence_location", "source_full_text_sha256", "reason_code", "explicit_reason",
    "stopping_rule_applied", "provisional_core_membership", "delta_post_lock_record", "decision_lock_status",
    "independent_second_reviewer_claimed", "supervisor_audit_priority", "audit_required", "review_status",
]

APPLIED_CHARMS_FIELDS = [
    "final_record_id", "provenance_origin", "source_record_id", "citation", "doi", "setting_and_data_source",
    "participants", "outcome_definition_and_hba1c_role", "candidate_predictors", "missing_data_handling",
    "model_development", "validation_and_performance", "first_pass_relevance_and_cautions", "source_evidence",
    "extraction_status", "audit_required", "review_status",
]

METHOD_FIELDS = [
    "final_record_id", "provenance_origin", "source_record_id", "citation", "doi", "method_family",
    "comparators_and_assumptions", "prediction_context", "performance_or_validation_focus",
    "transferability_note", "source_evidence", "extraction_status", "audit_required", "review_status",
]

PROBAST_FIELDS = [
    "final_record_id", "provenance_origin", "source_record_id", "title", "doi", "participants", "predictors",
    "outcome", "analysis", "overall_risk_of_bias", "applicability_participants", "applicability_predictors",
    "applicability_outcome", "rationale", "appraisal_scope", "evidence_location", "appraised_by",
    "appraisal_date", "is_final_appraisal", "audit_required", "review_status",
]

SUPERVISOR_FIELDS = [
    "final_record_id", "draft_final_decision", "evidence_stream", "title", "doi", "explicit_reason",
    "documented_full_text_status", "full_text_evidence_location", "supervisor_audit_priority",
    "supervisor_decision", "supervisor_reason_or_override", "supervisor_initials", "audit_date",
    "allowed_supervisor_decisions", "audit_status",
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


def citation(title: str, year: str, journal: str) -> str:
    return ". ".join(part.strip(" .") for part in (title, f"({year})" if year else "", journal) if part).strip() + "."


def historical_full_text_available(access_status: str) -> bool:
    """Conservative availability classification using the protected historical log."""
    status = access_status.strip().lower()
    return (
        status == "open_access"
        or status.startswith("pmc full text")
        or status.startswith("pmc author manuscript")
        or status == "publisher full text"
    )


def historic_final_decision(source_decision: str, access_status: str) -> tuple[str, str, bool]:
    if not historical_full_text_available(access_status):
        return (
            "unresolved_access",
            "documented_full_text_unavailable_stopping_rule",
            True,
        )
    mapping = {
        "include": "include_applied",
        "include_applied": "include_applied",
        "include_methodological": "include_methodological",
        "background_only": "background_only",
        "exclude": "exclude",
        "unresolved_full_text": "unresolved_access",
    }
    return mapping[source_decision], "carried_forward_after_documented_full_text_check", False


def evidence_stream_for_decision(decision: str) -> str:
    if decision == "include_applied":
        return "applied"
    if decision == "include_methodological":
        return "methodological"
    return "none"


def priority_for(row: dict[str, str]) -> str:
    if row["draft_final_decision"] == "unresolved_eligibility":
        return "P1_confirm_scope_or_override"
    if row["draft_final_decision"] == "unresolved_access":
        return "P2_confirm_stopping_rule"
    if row["draft_final_decision"] == "exclude":
        return "P1_confirm_exclusion_reason"
    if row["draft_final_decision"] == "include_applied":
        return "P1_confirm_eligibility_and_PROBAST"
    if row["draft_final_decision"] == "include_methodological":
        return "P2_confirm_methodological_transferability"
    return "P3_confirm_background_disposition"


def matching_pubmed_metadata(rows: list[dict[str, str]]) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    by_pmid = {row["pmid"]: row for row in rows if row.get("pmid")}
    by_initial = {row["initial_record_id"]: row for row in rows if row.get("initial_record_id")}
    return by_pmid, by_initial


def delta_manual_decisions() -> dict[str, dict[str, str]]:
    """Full-text eligibility locks for the twelve legally verified delta texts."""
    return {
        "D0005": {
            "decision": "exclude", "stream": "none", "reason_code": "publication_status_preprint_not_peer_reviewed",
            "reason": "The full text identifies itself as a Research Square Article posted 25 September 2026. The applied-stream protocol requires an original peer-reviewed journal or conference study; this preprint does not meet that requirement.",
            "evidence": "D0005 extracted text pp. 1–2 (Research Square article/posted date; title and abstract).",
        },
        "D0011": {
            "decision": "unresolved_eligibility", "stream": "none", "reason_code": "data_source_population_and_outcome_not_reproducibly_described",
            "reason": "Although the paper reports a diabetes classifier, its methods describe ‘accessible public clinical datasets and/or hospital-based EHRs’ without naming a reproducible dataset, sample, recruitment frame, or fixed diabetes reference standard. Adult-population and original-study eligibility cannot be safely confirmed.",
            "evidence": "D0011 extracted text pp. 1–3 (abstract; methods section 2.1–2.2).",
        },
        "D0018": {
            "decision": "include_applied", "stream": "applied", "reason_code": "adult_longitudinal_t2d_screening_model_with_mean_imputation",
            "reason": "Peer-reviewed original research uses three annual physical-examination records from adults aged 21–97 to evaluate a T2D classification/screening model, reports mean imputation and cross-validated performance. The source must be interpreted with the documented concern that FBG/HbA1c are both outcome-defining measures and listed sequence features.",
            "evidence": "D0018 extracted text pp. 1, 3–5 (design, age range, outcome label, features, mean imputation, validation).",
        },
        "D0021": {
            "decision": "include_applied", "stream": "applied", "reason_code": "adult_incident_t2d_cohort_model_with_median_imputation",
            "reason": "Peer-reviewed original research analyzes diabetes-free MASHAD cohort participants, defines incident T2D at follow-up, uses median imputation in a pipeline, and reports discrimination plus calibration on a held-out test set.",
            "evidence": "D0021 extracted text pp. 1–4 (MASHAD cohort, incident outcome, preprocessing pipeline, validation/calibration).",
        },
        "D0022": {
            "decision": "unresolved_eligibility", "stream": "none", "reason_code": "adult_population_and_dataset_provenance_not_confirmed",
            "reason": "The two Kaggle datasets are not described with a reproducible participant frame sufficient to establish the protocol’s adult-human-population criterion; Dataset 2 explicitly spans ages 0–80 and includes outcome-proximal HbA1c/glucose predictors. The paper is retained for supervisor adjudication rather than classified as applied evidence.",
            "evidence": "D0022 extracted text pp. 7–8, 10, 17–18 (cross-validation, dataset descriptions, age range, HbA1c/glucose variables).",
        },
        "D0026": {
            "decision": "include_applied", "stream": "applied", "reason_code": "adult_hba1c_defined_incident_t2d_model_with_native_missingness",
            "reason": "Peer-reviewed original adult EHR cohort study predicts one-year progression from HbA1c-defined prediabetes to HbA1c-defined T2D, retains missing predictor records without imputation, and reports cross-validated discrimination and calibration assessments.",
            "evidence": "D0026 extracted text pp. 1–3 (adult cohort, HbA1c outcome, missing-data strategy, model training/evaluation).",
        },
        "D0029": {
            "decision": "unresolved_eligibility", "stream": "none", "reason_code": "adult_scope_and_contemporaneous_outcome_predictor_timing_require_adjudication",
            "reason": "The study is a cross-sectional detection model whose cohort starts at age 16, and FBG is both a training-set T2D diagnostic criterion and the dominant final predictor; the test-set outcome definition also differs because it relies on postprandial glucose. Supervisor adjudication is needed on adult-scope eligibility and whether this belongs in the applied screening stream despite contemporaneous diagnostic leakage risk.",
            "evidence": "D0029 extracted text pp. 1–4 and statistical-analysis section (age ≥16, outcome definitions, FBG predictor, complete-case handling, test design).",
        },
        "D0037": {
            "decision": "include_methodological", "stream": "methodological", "reason_code": "mi_vs_complete_case_survival_prediction_methodology",
            "reason": "Peer-reviewed methodological work compares complete-case analysis and multiple-imputation variants for incomplete prognostic biomarkers in Weibull mixture-cure modeling, reporting bias and interval coverage. It is a transferable methodological analogue, not applied dysglycemia evidence.",
            "evidence": "D0037 extracted text p. 1 and introduction/methods (MI, complete case, simulation, bias and coverage).",
        },
        "D0039": {
            "decision": "include_methodological", "stream": "methodological", "reason_code": "mi_vs_complete_case_ordinal_covariate_survival_methodology",
            "reason": "Peer-reviewed simulation compares complete-case analysis with MICE variants for missing ordinal covariates in Cox-model analysis across MCAR/MAR/MNAR scenarios. It informs assumptions and finite-sample limitations for missing predictors, but is not dysglycemia evidence.",
            "evidence": "D0039 extracted text pp. 1–2 (simulation design, MICE variants, CCA, bias/MSE/coverage results).",
        },
        "D0041": {
            "decision": "include_applied", "stream": "applied", "reason_code": "adult_hba1c_reference_screening_evaluation_with_mean_imputation",
            "reason": "Peer-reviewed original community study evaluates capillary glucose and a diabetes risk score against HbA1c-defined diabetes/prediabetes in 6,868 adults aged 60 years or older, reporting mean imputation and ROC discrimination. It is cross-sectional and lacks validation, so it is a screening analogue rather than temporal prediction evidence.",
            "evidence": "D0041 extracted text pp. 1–4 (adult population, HbA1c reference outcome, mean imputation, ROC results).",
        },
        "D0048": {
            "decision": "include_applied", "stream": "applied", "reason_code": "adult_hba1c_defined_temporal_ehr_progression_model_with_missing_indicators",
            "reason": "Peer-reviewed original EHR cohort study identifies adult HbA1c-defined prediabetes onset, predicts one-year diabetes progression, applies training-cohort median imputation with missingness indicators/unknown categories, and evaluates a later temporal cohort with discrimination and calibration.",
            "evidence": "D0048 extracted text pp. 1–2 and methods/results (adult HbA1c onset, predictor window, missingness handling, 2018–2020 versus 2021–2022 temporal test, calibration).",
        },
        "D0049": {
            "decision": "exclude", "stream": "none", "reason_code": "publication_status_preprint_not_peer_reviewed",
            "reason": "The full text is labelled a medRxiv preprint and explicitly states that it has not been certified by peer review. The applied-stream protocol requires a peer-reviewed journal or conference study.",
            "evidence": "D0049 extracted text pp. 1–2 and 8 (medRxiv preprint/not peer reviewed notice).",
        },
    }


def delta_applied_rows() -> dict[str, dict[str, str]]:
    return {
        "D0018": {
            "setting_and_data_source": "Health Management Center, Beijing Hospital, China; 2021–2024 annual physical examinations.",
            "participants": "16,653 people; 16,774 sequences with three consecutive annual examinations; reported age range 21–97.",
            "outcome_definition_and_hba1c_role": "Third-year T2D label if FBG ≥7.0 mmol/L or HbA1c ≥6.5%; FBG and HbA1c also appear among longitudinal feature indicators, requiring timing/leakage audit.",
            "candidate_predictors": "33 demographic, lifestyle, examination and laboratory indicators over three years, including FBG, HbA1c, lipids, anthropometry and blood counts.",
            "missing_data_handling": "Mean imputation using an individual’s other-year value or overall indicator mean; abnormal values handled similarly. Timing relative to folds is not reported.",
            "model_development": "MFFNet feature-fusion neural network; class-weighted binary cross-entropy; five-fold stratified cross-validation.",
            "validation_and_performance": "Cross-validation only; reported sensitivity 0.8766, specificity 0.7082, NPV 0.9799 and PR-AUC 0.4322. No temporal/external validation.",
            "first_pass_relevance_and_cautions": "Applied longitudinal screening model with explicit missing-data handling, but probable contemporaneous outcome-predictor overlap means performance cannot be read as leakage-free future-risk prediction.",
        },
        "D0021": {
            "setting_and_data_source": "MASHAD prospective cohort, Mashhad, Iran (2010–2020).",
            "participants": "6,093 diabetes-free participants at baseline; 347 incident T2D cases reported in the held-out test set context.",
            "outcome_definition_and_hba1c_role": "Incident T2D during follow-up, FBG ≥126 mg/dL or glucose-lowering treatment; exact onset/censoring time was not modeled. HbA1c was not described as a model target/predictor.",
            "candidate_predictors": "Hematological and renal markers (e.g., RBC, WBC, RDW, GFR, uric acid) plus metabolic syndrome, BMI, age and clinical variables.",
            "missing_data_handling": "Median SimpleImputer for continuous features, embedded with preprocessing in a scikit-learn pipeline independently within cross-validation folds.",
            "model_development": "Logistic regression and ML algorithms; 70:30 split, grid-search five-fold tuning and ten-fold CV on training data; Random Forest selected.",
            "validation_and_performance": "Held-out random test set; Random Forest ROC-AUC 0.73, Brier 0.138, calibration intercept 0.223 and slope 1.16. No external/temporal validation.",
            "first_pass_relevance_and_cautions": "Direct incident-T2D/median-imputation example. Follow-up time and censoring were not modeled, and the random split is not temporal validation.",
        },
        "D0026": {
            "setting_and_data_source": "Corewell Health multi-site EHR, southeast Michigan, USA; 2008–2023.",
            "participants": "11,809 adults with HbA1c 5.7%–6.4% for two consecutive years, no prior T2D/metformin use, BMI at baseline and HbA1c in the following year.",
            "outcome_definition_and_hba1c_role": "New-onset T2D, HbA1c ≥6.5% in the year after baseline; HbA1c is both index/outcome measurement and a clinical predictor history, with stated one-year outcome ordering.",
            "candidate_predictors": "76 clinical, medication, laboratory, social and behavioural determinants, including structured fields and NLP-derived SBDH features.",
            "missing_data_handling": "No imputation; records with missing predictors retained for tree-based algorithms said to handle sparse/missing data. Missingness amount/model-specific implementation needs audit.",
            "model_development": "XGBoost, LightGBM, CatBoost, Decision Tree and Random Forest; grid tuning, class-weighting/undersampling alternatives and stratified ten-fold CV.",
            "validation_and_performance": "Cross-validation only; CatBoost average AUC 0.78; calibration curves and Brier scores reported in supplements. No temporal/external validation.",
            "first_pass_relevance_and_cautions": "Strongly relevant adult HbA1c-progression model, but validation is internal CV and missingness/undersampling effects on deployed prediction coverage need audit.",
        },
        "D0041": {
            "setting_and_data_source": "Community screening in Qiyang City, Hunan, China, April–September 2022.",
            "participants": "6,868 community residents aged ≥60 years; diagnosed diabetes and incomplete/incorrect data excluded.",
            "outcome_definition_and_hba1c_role": "Diabetes/prediabetes defined against point-of-care HbA1c; HbA1c is the diagnostic reference rather than a reported predictor.",
            "candidate_predictors": "Fasting or random capillary blood glucose, Chinese Diabetes Risk Score and their combination.",
            "missing_data_handling": "Mean imputation for missing height, weight, waist circumference and systolic blood pressure during sensitivity analysis.",
            "model_development": "Logistic regression and ROC evaluation of screening strategies in one cross-sectional cohort.",
            "validation_and_performance": "Same-sample ROC evaluation: diabetes AUCs 0.756 (FCBG), 0.570 (CDRS) and 0.773 (FCBG+CDRS); no temporal/external validation.",
            "first_pass_relevance_and_cautions": "HbA1c-reference screening analogue with reported imputation, but it evaluates diagnostic strategies in a selected older cohort rather than a validated future-risk model.",
        },
        "D0048": {
            "setting_and_data_source": "MedStar Health EHR, 10 hospitals and >300 outpatient facilities in the US mid-Atlantic region, 2017–2023.",
            "participants": "14,436 adults with first-ever HbA1c 5.7%–6.4% after stringent phenotype/follow-up exclusions from 74,054 prediabetes-onset candidates.",
            "outcome_definition_and_hba1c_role": "One-year diabetes progression following HbA1c-defined prediabetes onset; index HbA1c is an index/predictor feature and outcome is deliberately later in time.",
            "candidate_predictors": "Pre-index routine EHR features: HbA1c, BMI, blood pressure, lipids, ALT, medication history, lifestyle and healthcare-use variables.",
            "missing_data_handling": "Training-cohort median imputation plus continuous-feature missingness indicators; unknown category for categorical features and zero-fill counts for no documented encounters.",
            "model_development": "XGBoost; five-fold CV within 2018–2020 training cohort; 2,000 bootstrap CIs.",
            "validation_and_performance": "Temporal held-out 2021–2022 test cohort; AUC 0.8159; Brier score, expected calibration error and calibration curves reported.",
            "first_pass_relevance_and_cautions": "Closest new temporal HbA1c-progressor/missingness example. Restrictive phenotype and missing-follow-up exclusions may affect selection, coverage and transportability.",
        },
    }


def delta_method_rows() -> dict[str, dict[str, str]]:
    return {
        "D0037": {
            "method_family": "Compatible multiple imputation for Weibull proportional-hazards mixture-cure prognostic models with penalized likelihood.",
            "comparators_and_assumptions": "Complete case versus ECD/cECD/CS MI specifications; evaluates compatibility of imputation and analysis models and event-rate/sparsity effects.",
            "prediction_context": "Simulation plus motivating breast-cancer prognostic biomarker cohort.",
            "performance_or_validation_focus": "Bias and interval coverage; MI with penalization reduced bias and improved coverage versus complete case in studied scenarios.",
            "transferability_note": "Supports imputation-model compatibility and preserving validation/modeling uncertainty; not a diabetes study and not an IPW comparison.",
        },
        "D0039": {
            "method_family": "MICE methods for missing ordinal covariates in Cox proportional-hazards analysis.",
            "comparators_and_assumptions": "CCA versus MICE POLR, POLYREG, PMM, random forest and joint model across MCAR/MAR/MNAR, 10%–50% missingness and sample sizes 500–5,000.",
            "prediction_context": "Simulation based on complete lung-cancer registry cases; time-to-event analysis analogue.",
            "performance_or_validation_focus": "Bias, MSE, 95% CI width and coverage; performance varied by sample size, missingness and ordinal-category prevalence; no universal MI advantage over CCA.",
            "transferability_note": "Useful caution about ordinal predictors and finite samples; it informs assumptions rather than a direct diabetes prediction effect.",
        },
    }


def delta_probast_rows() -> dict[str, dict[str, str]]:
    return {
        "D0018": {"participants": "unclear", "predictors": "high", "outcome": "high", "analysis": "high", "overall_risk_of_bias": "high", "applicability_participants": "unclear", "applicability_predictors": "high", "applicability_outcome": "high", "rationale": "Single-centre sequences and selection of three consecutive exams; outcome-defining FBG/HbA1c are included among sequence features; mean imputation timing and CV-only validation need audit."},
        "D0021": {"participants": "unclear", "predictors": "low", "outcome": "unclear", "analysis": "high", "overall_risk_of_bias": "high", "applicability_participants": "unclear", "applicability_predictors": "low", "applicability_outcome": "unclear", "rationale": "Prospective cohort and pipeline-imputation are strengths, but incident status ignores exact onset/censoring and a random held-out split does not establish temporal transportability."},
        "D0026": {"participants": "high", "predictors": "unclear", "outcome": "low", "analysis": "high", "overall_risk_of_bias": "high", "applicability_participants": "high", "applicability_predictors": "unclear", "applicability_outcome": "low", "rationale": "Requires repeated HbA1c and next-year measurement, likely selecting care-engaged patients; no imputation detail despite retained missing data; CV/undersampling can distort probability calibration and no external/temporal validation is provided."},
        "D0041": {"participants": "high", "predictors": "low", "outcome": "low", "analysis": "high", "overall_risk_of_bias": "high", "applicability_participants": "high", "applicability_predictors": "low", "applicability_outcome": "low", "rationale": "Volunteer single-city cohort aged ≥60 and exclusions for incomplete data restrict applicability; mean imputation and same-sample ROC evaluation without model validation create high analysis risk."},
        "D0048": {"participants": "high", "predictors": "low", "outcome": "low", "analysis": "unclear", "overall_risk_of_bias": "unclear", "applicability_participants": "high", "applicability_predictors": "low", "applicability_outcome": "low", "rationale": "Clear temporal split, calibration and training-cohort imputation are strengths; stringent onset phenotyping and exclusion for missing follow-up may select a care-engaged subset, and full source-level audit should verify predictor/outcome windows and all preprocessing nesting."},
    }


def source_paths() -> dict[str, Path]:
    return {
        "active_protocol": LITERATURE / "protocol_slr.md",
        "workspace_readme": ROOT / "README.md",
        "research_status": ROOT / "docs" / "status_progres_penelitian.md",
        "historical_full_text_ledger": HISTORICAL_LOG,
        "pubmed_metadata_queue": PUBMED_QUEUE,
        "integrated_eligibility_ledger": INTEGRATED / "integrated_full_text_eligibility_ledger.csv",
        "integrated_unresolved_access": INTEGRATED / "integrated_unresolved_access_ledger.csv",
        "integrated_applied_charms": INTEGRATED / "integrated_provisional_applied_charms_matrix.csv",
        "integrated_method_matrix": INTEGRATED / "integrated_provisional_methodological_evidence_matrix.csv",
        "integrated_probast": INTEGRATED / "integrated_provisional_probast_appraisal.csv",
        "provisional_core_lock": INTEGRATED / "provisional_core_lock_ledger.csv",
        "citation_full_text_eligibility_ledger": LITERATURE / "full_text_screening" / "20261005_citation_chain_provisional_full_text_review" / "provisional_full_text_eligibility_ledger.csv",
        "delta_screening_ledger": DELTA_SCREENING / "delta_candidate_screening_ledger.csv",
        "delta_retrieval_ledger": DELTA_RETRIEVAL / "legal_full_text_retrieval_ledger.csv",
        "delta_extraction_ledger": DELTA_EXTRACTION / "delta_full_text_extraction_ledger.csv",
        "external_title_abstract_audit": AUDIT_DIR / "external_batches_01_to_20_agent_audit_reconciliation.csv",
        "citation_title_abstract_audit": AUDIT_DIR / "citation_chain_agent_audit_reconciliation.csv",
        "citation_reconciled_legal_retrieval_queue": AUDIT_DIR / "citation_chain_legal_retrieval_queue.csv",
        "historical_documentation_audit": AUDIT_DIR / "historical_pubmed_full_text_documentation_audit.csv",
        "external_full_text_documentation_audit": AUDIT_DIR / "external_full_text_agent_audit_reconciliation.csv",
        "prior_audit_reconciliation_summary": AUDIT_DIR / "audit_reconciliation_summary.json",
    }


def make_historical_decisions(pubmed_by_pmid: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for source in read_csv(HISTORICAL_LOG):
        meta = pubmed_by_pmid.get(source.get("pmid", ""), {})
        decision, reason_code, stopped = historic_final_decision(source["full_text_decision"], source["access_status"])
        explicit_reason = source["reason"]
        if stopped:
            explicit_reason = (
                f"Stopping rule applied in this derived final-draft layer: the protected historical log records ‘{source['access_status']}’, not documented available full text. "
                f"The raw historical decision ‘{source['full_text_decision']}’ is preserved unchanged; it is not used as an inclusion/exclusion here."
            )
        rows.append(
            {
                "final_record_id": f"HIST-{source['record_id']}",
                "provenance_origin": "historical_pubmed",
                "source_package": "protected_full_text_screening_log",
                "source_record_id": source["record_id"],
                "source_decision": source["full_text_decision"],
                "historical_or_prior_decision": source["full_text_decision"],
                "draft_final_decision": decision,
                "evidence_stream": evidence_stream_for_decision(decision),
                "title": meta.get("title", source["record_id"]),
                "authors": "Not re-extracted in protected historical ledger.",
                "year": meta.get("year", ""),
                "journal": meta.get("journal", ""),
                "doi": source.get("doi", "") or meta.get("doi", ""),
                "pmid": source.get("pmid", ""),
                "documented_full_text_status": "documented_full_text_available" if not stopped else "no_documented_available_full_text",
                "retrieval_status": source["access_status"],
                "full_text_evidence_location": f"protected full_text_screening_log.csv row {source['record_id']}",
                "source_full_text_sha256": "",
                "reason_code": reason_code,
                "explicit_reason": explicit_reason,
                "stopping_rule_applied": "yes" if stopped else "no",
                "provisional_core_membership": "yes" if source["full_text_decision"].startswith("include") or source["full_text_decision"] == "include" else "no",
                "delta_post_lock_record": "no",
                "decision_lock_status": LOCK_STATUS,
                "independent_second_reviewer_claimed": "no",
                "supervisor_audit_priority": "",
                "audit_required": "yes",
                "review_status": "historical_decision_carried_forward_in_derived_draft_final_pending_supervisor_audit",
            }
        )
    return rows


def make_integrated_decisions() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    assessed: list[dict[str, str]] = []
    for source in read_csv(INTEGRATED / "integrated_full_text_eligibility_ledger.csv"):
        decision = source["provisional_full_text_decision"]
        assessed.append(
            {
                "final_record_id": f"INT-{source['provenance_origin']}-{source['source_record_id']}",
                "provenance_origin": source["provenance_origin"],
                "source_package": source["source_package"],
                "source_record_id": source["source_record_id"],
                "source_decision": decision,
                "historical_or_prior_decision": decision,
                "draft_final_decision": decision,
                "evidence_stream": evidence_stream_for_decision(decision),
                "title": source["title"],
                "authors": source["authors"],
                "year": source["year"],
                "journal": source["journal"],
                "doi": source["doi"],
                "pmid": source["pmid"],
                "documented_full_text_status": "verified_legal_full_text_available",
                "retrieval_status": source["retrieval_status"],
                "full_text_evidence_location": source["full_text_evidence_location"],
                "source_full_text_sha256": source["source_full_text_sha256"],
                "reason_code": source["reason_code"],
                "explicit_reason": source["provisional_reason"],
                "stopping_rule_applied": "no",
                "provisional_core_membership": "yes" if decision.startswith("include_") else "no",
                "delta_post_lock_record": "no",
                "decision_lock_status": LOCK_STATUS,
                "independent_second_reviewer_claimed": "no",
                "supervisor_audit_priority": "",
                "audit_required": "yes",
                "review_status": "agent_full_text_assessment_promoted_to_draft_final_pending_supervisor_audit",
            }
        )
    unresolved: list[dict[str, str]] = []
    for source in read_csv(INTEGRATED / "integrated_unresolved_access_ledger.csv"):
        unresolved.append(
            {
                "final_record_id": f"UNRES-{source['provenance_origin']}-{source['source_record_id']}",
                "provenance_origin": source["provenance_origin"],
                "source_package": source["source_package"],
                "source_record_id": source["source_record_id"],
                "source_decision": source["title_abstract_decision"],
                "historical_or_prior_decision": source["title_abstract_decision"],
                "draft_final_decision": "unresolved_access",
                "evidence_stream": "none",
                "title": source["title"],
                "authors": source["authors"],
                "year": source["year"],
                "journal": source["journal"],
                "doi": source["doi"],
                "pmid": source["pmid"],
                "documented_full_text_status": "no_verified_legal_full_text",
                "retrieval_status": source["retrieval_status"],
                "full_text_evidence_location": "", "source_full_text_sha256": "",
                "reason_code": "unresolved_access_after_documented_legal_routes",
                "explicit_reason": source["access_reason"],
                "stopping_rule_applied": "yes",
                "provisional_core_membership": "no", "delta_post_lock_record": "no",
                "decision_lock_status": LOCK_STATUS, "independent_second_reviewer_claimed": "no",
                "supervisor_audit_priority": "", "audit_required": "yes",
                "review_status": "unresolved_access_stopping_rule_draft_final_pending_supervisor_audit",
            }
        )
    return assessed, unresolved


def make_delta_decisions() -> list[dict[str, str]]:
    manual = delta_manual_decisions()
    extraction = {row["delta_candidate_id"]: row for row in read_csv(DELTA_EXTRACTION / "delta_full_text_extraction_ledger.csv")}
    source_screen = {row["delta_candidate_id"]: row for row in read_csv(DELTA_SCREENING / "delta_candidate_screening_ledger.csv")}
    result: list[dict[str, str]] = []
    for source in read_csv(DELTA_RETRIEVAL / "legal_full_text_retrieval_ledger.csv"):
        identifier = source["delta_candidate_id"]
        verified = source["retrieval_status"] in {
            "legal_full_text_downloaded", "legal_full_text_recovered_from_interrupted_authorised_round",
        }
        if verified:
            outcome = manual[identifier]
            decision = outcome["decision"]
            reason_code = outcome["reason_code"]
            explicit_reason = outcome["reason"]
            evidence = outcome["evidence"]
            source_hash = source["verified_full_text_sha256"]
            full_text_status = "verified_legal_full_text_available"
            stopping = "no"
        else:
            decision = "unresolved_access"
            reason_code = "unresolved_access_after_one_documented_legal_round"
            explicit_reason = (
                f"The authorised one-round legal retrieval ended with ‘{source['retrieval_status']}’. "
                "Under the stopping rule this record remains unresolved_access, not included or excluded."
            )
            evidence = "20261005_delta_legal_full_text_retrieval/legal_full_text_retrieval_ledger.csv row " + identifier
            source_hash = ""
            full_text_status = "no_verified_legal_full_text"
            stopping = "yes"
        title_screen = source_screen[identifier]
        result.append(
            {
                "final_record_id": f"DELTA-{identifier}", "provenance_origin": "bounded_provisional_core_delta",
                "source_package": "20261005_bounded_provisional_core_openalex_delta_check",
                "source_record_id": identifier, "source_decision": source["title_abstract_decision"],
                "historical_or_prior_decision": source["title_abstract_decision"], "draft_final_decision": decision,
                "evidence_stream": evidence_stream_for_decision(decision), "title": source["title"],
                "authors": source["authors"], "year": source["year"], "journal": source["journal"],
                "doi": source["doi"], "pmid": source["pmid"], "documented_full_text_status": full_text_status,
                "retrieval_status": source["retrieval_status"], "full_text_evidence_location": evidence,
                "source_full_text_sha256": source_hash, "reason_code": reason_code, "explicit_reason": explicit_reason,
                "stopping_rule_applied": stopping, "provisional_core_membership": "no", "delta_post_lock_record": "yes",
                "decision_lock_status": LOCK_STATUS, "independent_second_reviewer_claimed": "no",
                "supervisor_audit_priority": "", "audit_required": "yes",
                "review_status": "delta_full_text_decision_draft_final_pending_supervisor_audit",
            }
        )
    if len(result) != 23 or len(extraction) != 12 or len(manual) != 12:
        raise ValueError("Delta inputs do not satisfy the expected 23 retrieval / 12 extraction / 12 manual-decision boundary")
    return result


def enrich_priorities(rows: list[dict[str, str]]) -> None:
    for row in rows:
        row["supervisor_audit_priority"] = priority_for(row)


def core_transition(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    lookup: dict[tuple[str, str], dict[str, str]] = {(row["provenance_origin"], row["source_record_id"]): row for row in rows}
    output: list[dict[str, str]] = []
    for source in read_csv(INTEGRATED / "provisional_core_lock_ledger.csv"):
        key = (source["provenance_origin"], source["source_record_id"])
        target = lookup.get(key)
        if target is None:
            raise ValueError(f"No final-draft mapping for provisional core record {key}")
        output.append(
            {
                "core_record_id": source["core_record_id"], "provenance_origin": source["provenance_origin"],
                "source_record_id": source["source_record_id"], "provisional_core_decision": source["source_decision"],
                "draft_final_decision": target["draft_final_decision"], "final_record_id": target["final_record_id"],
                "transition_reason": (
                    "Retained in full-text-supported draft-final evidence set."
                    if target["draft_final_decision"].startswith("include_")
                    else "Moved from provisional-core inclusion to unresolved_access because the historical log does not document available full text; stopping rule applied only in this derived layer."
                ),
                "scope_boundary": "The original 153-record core lock remains an immutable derived scope snapshot; this file does not amend it.",
                "audit_required": "yes", "review_status": LOCK_STATUS,
            }
        )
    return output


def historic_applied_charms(row: dict[str, str], source: dict[str, str], meta: dict[str, str]) -> dict[str, str]:
    return {
        "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
        "citation": citation(row["title"], row["year"], row["journal"]), "doi": row["doi"],
        "setting_and_data_source": source["data_source_and_sample"], "participants": source["data_source_and_sample"],
        "outcome_definition_and_hba1c_role": source["outcome"],
        "candidate_predictors": "Not re-extracted in the protected historical ledger; source-level CHARMS extraction needs supervisor confirmation.",
        "missing_data_handling": source["missing_data_strategy"], "model_development": source["study_design"],
        "validation_and_performance": source["reason"],
        "first_pass_relevance_and_cautions": "Historical ledger-level abstraction retained after documented full-text availability check; not a new source-level extraction.",
        "source_evidence": row["full_text_evidence_location"], "extraction_status": "historical_ledger_level_partial_extraction",
        "audit_required": "yes", "review_status": LOCK_STATUS,
    }


def historic_method_matrix(row: dict[str, str], source: dict[str, str]) -> dict[str, str]:
    return {
        "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
        "citation": citation(row["title"], row["year"], row["journal"]), "doi": row["doi"],
        "method_family": source["missing_data_strategy"] or "Not re-extracted; see historical reason.",
        "comparators_and_assumptions": source["reason"], "prediction_context": source["study_design"],
        "performance_or_validation_focus": source["outcome"],
        "transferability_note": "Historical ledger-level abstraction; supervisor should verify estimand, missingness mechanism and comparator implementation from source full text.",
        "source_evidence": row["full_text_evidence_location"], "extraction_status": "historical_ledger_level_partial_extraction",
        "audit_required": "yes", "review_status": LOCK_STATUS,
    }


def applied_charms(rows: list[dict[str, str]], historic_raw: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    source_rows = read_csv(INTEGRATED / "integrated_provisional_applied_charms_matrix.csv")
    existing = {row["source_record_id"]: row for row in source_rows}
    existing.update({row["screening_record_id"]: row for row in source_rows if row.get("screening_record_id")})
    details = delta_applied_rows()
    output: list[dict[str, str]] = []
    for row in rows:
        if row["draft_final_decision"] != "include_applied":
            continue
        if row["provenance_origin"] == "historical_pubmed":
            output.append(historic_applied_charms(row, historic_raw[row["source_record_id"]], {}))
        elif row["provenance_origin"] == "bounded_provisional_core_delta":
            detail = details[row["source_record_id"]]
            output.append(
                {
                    "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
                    "citation": citation(row["title"], row["year"], row["journal"]), "doi": row["doi"], **detail,
                    "source_evidence": row["full_text_evidence_location"], "extraction_status": "new_delta_hash_verified_full_text_extraction",
                    "audit_required": "yes", "review_status": LOCK_STATUS,
                }
            )
        else:
            old = existing.get(row["source_record_id"])
            if old is None:
                raise ValueError(f"No integrated CHARMS row for {row['source_record_id']}")
            output.append(
                {
                    "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
                    "citation": old["citation"], "doi": old["doi"], "setting_and_data_source": old["setting_and_data_source"],
                    "participants": old["participants"], "outcome_definition_and_hba1c_role": old["outcome_definition_and_hba1c_role"],
                    "candidate_predictors": old["candidate_predictors"], "missing_data_handling": old["missing_data_handling"],
                    "model_development": old["model_development"], "validation_and_performance": old["validation_and_performance"],
                    "first_pass_relevance_and_cautions": old["first_pass_relevance_and_cautions"], "source_evidence": old["source_evidence"],
                    "extraction_status": "integrated_agent_first_pass_carried_to_draft_final", "audit_required": "yes", "review_status": LOCK_STATUS,
                }
            )
    return output


def method_matrix(rows: list[dict[str, str]], historic_raw: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    source_rows = read_csv(INTEGRATED / "integrated_provisional_methodological_evidence_matrix.csv")
    existing = {row["source_record_id"]: row for row in source_rows}
    existing.update({row["screening_record_id"]: row for row in source_rows if row.get("screening_record_id")})
    details = delta_method_rows()
    output: list[dict[str, str]] = []
    for row in rows:
        if row["draft_final_decision"] != "include_methodological":
            continue
        if row["provenance_origin"] == "historical_pubmed":
            output.append(historic_method_matrix(row, historic_raw[row["source_record_id"]]))
        elif row["provenance_origin"] == "bounded_provisional_core_delta":
            detail = details[row["source_record_id"]]
            output.append(
                {
                    "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
                    "citation": citation(row["title"], row["year"], row["journal"]), "doi": row["doi"], **detail,
                    "source_evidence": row["full_text_evidence_location"], "extraction_status": "new_delta_hash_verified_full_text_extraction",
                    "audit_required": "yes", "review_status": LOCK_STATUS,
                }
            )
        else:
            old = existing.get(row["source_record_id"])
            if old is None:
                raise ValueError(f"No integrated method row for {row['source_record_id']}")
            output.append(
                {
                    "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
                    "citation": old["citation"], "doi": old["doi"], "method_family": old["method_family"],
                    "comparators_and_assumptions": old["comparators_and_assumptions"], "prediction_context": old["prediction_context"],
                    "performance_or_validation_focus": old["performance_or_validation_focus"], "transferability_note": old["transferability_note"],
                    "source_evidence": old["source_evidence"], "extraction_status": "integrated_agent_first_pass_carried_to_draft_final",
                    "audit_required": "yes", "review_status": LOCK_STATUS,
                }
            )
    return output


def probast_matrix(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    source_rows = read_csv(INTEGRATED / "integrated_provisional_probast_appraisal.csv")
    existing = {row["source_record_id"]: row for row in source_rows}
    existing.update({row["screening_record_id"]: row for row in source_rows if row.get("screening_record_id")})
    delta = delta_probast_rows()
    output: list[dict[str, str]] = []
    for row in rows:
        if row["draft_final_decision"] != "include_applied":
            continue
        if row["provenance_origin"] == "historical_pubmed":
            output.append(
                {
                    "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
                    "title": row["title"], "doi": row["doi"], "participants": "not_appraised", "predictors": "not_appraised", "outcome": "not_appraised", "analysis": "not_appraised", "overall_risk_of_bias": "not_appraised", "applicability_participants": "not_appraised", "applicability_predictors": "not_appraised", "applicability_outcome": "not_appraised",
                    "rationale": "Historical source was not re-extracted for source-level PROBAST in this package. The protected ledger supports a partial CHARMS abstraction only; supervisor/source audit is required before a PROBAST judgement.",
                    "appraisal_scope": "PROBAST deferred because source-level appraisal was not repeated", "evidence_location": row["full_text_evidence_location"],
                    "appraised_by": ASSESSOR, "appraisal_date": REVIEW_DATE, "is_final_appraisal": "no", "audit_required": "yes", "review_status": LOCK_STATUS,
                }
            )
        elif row["provenance_origin"] == "bounded_provisional_core_delta":
            value = delta[row["source_record_id"]]
            output.append(
                {
                    "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"], "title": row["title"], "doi": row["doi"], **value,
                    "appraisal_scope": "PROBAST-style draft-final signalling, not a final validated appraisal", "evidence_location": row["full_text_evidence_location"],
                    "appraised_by": ASSESSOR, "appraisal_date": REVIEW_DATE, "is_final_appraisal": "no", "audit_required": "yes", "review_status": LOCK_STATUS,
                }
            )
        else:
            old = existing.get(row["source_record_id"])
            if old is None:
                raise ValueError(f"No integrated PROBAST row for {row['source_record_id']}")
            output.append(
                {
                    "final_record_id": row["final_record_id"], "provenance_origin": row["provenance_origin"], "source_record_id": row["source_record_id"],
                    "title": old["title"], "doi": old["doi"], "participants": old["participants"], "predictors": old["predictors"], "outcome": old["outcome"], "analysis": old["analysis"], "overall_risk_of_bias": old["overall_risk_of_bias"],
                    "applicability_participants": old["applicability_participants"], "applicability_predictors": old["applicability_predictors"], "applicability_outcome": old["applicability_outcome"], "rationale": old["rationale"],
                    "appraisal_scope": "Integrated PROBAST-style first-pass carried to draft-final; not a final validated appraisal", "evidence_location": old["evidence_location"],
                    "appraised_by": old["appraised_by"], "appraisal_date": old["appraisal_date"], "is_final_appraisal": "no", "audit_required": "yes", "review_status": LOCK_STATUS,
                }
            )
    return output


def supervisor_sheet(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "final_record_id": row["final_record_id"], "draft_final_decision": row["draft_final_decision"],
            "evidence_stream": row["evidence_stream"], "title": row["title"], "doi": row["doi"], "explicit_reason": row["explicit_reason"],
            "documented_full_text_status": row["documented_full_text_status"], "full_text_evidence_location": row["full_text_evidence_location"],
            "supervisor_audit_priority": row["supervisor_audit_priority"], "supervisor_decision": "", "supervisor_reason_or_override": "", "supervisor_initials": "", "audit_date": "",
            "allowed_supervisor_decisions": "confirm | override | needs_discussion", "audit_status": "pending",
        }
        for row in rows
    ]


AUDIT_COVERAGE_FIELDS = [
    "audit_scope", "source_artifact", "expected_boundary", "observed_boundary", "result",
    "detail", "independent_second_reviewer_claimed", "supervisor_audit_required",
]


def audit_coverage_rows(
    rows: list[dict[str, str]],
    transitions: list[dict[str, str]],
    charms: list[dict[str, str]],
    methods: list[dict[str, str]],
    probast: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Document and test the complete decision lineage used by this draft lock.

    The earlier reconciliation package checks provenance/documentation consistency;
    this function does not recast it as independent substantive review. It makes
    that coverage explicit alongside the new bounded-delta and final-layer checks.
    """
    external_audit = read_csv(AUDIT_DIR / "external_batches_01_to_20_agent_audit_reconciliation.csv")
    citation_audit = read_csv(AUDIT_DIR / "citation_chain_agent_audit_reconciliation.csv")
    citation_queue = read_csv(AUDIT_DIR / "citation_chain_legal_retrieval_queue.csv")
    historical_audit = read_csv(AUDIT_DIR / "historical_pubmed_full_text_documentation_audit.csv")
    external_full_text_audit = read_csv(AUDIT_DIR / "external_full_text_agent_audit_reconciliation.csv")
    citation_full_text = read_csv(
        LITERATURE / "full_text_screening" / "20261005_citation_chain_provisional_full_text_review" / "provisional_full_text_eligibility_ledger.csv"
    )
    integrated = read_csv(INTEGRATED / "integrated_full_text_eligibility_ledger.csv")
    integrated_unresolved = read_csv(INTEGRATED / "integrated_unresolved_access_ledger.csv")
    delta_screening = read_csv(DELTA_SCREENING / "delta_candidate_screening_ledger.csv")
    delta_retrieval = read_csv(DELTA_RETRIEVAL / "legal_full_text_retrieval_ledger.csv")
    delta_extraction = read_csv(DELTA_EXTRACTION / "delta_full_text_extraction_ledger.csv")

    def item(scope: str, artifact: str, expected: str, observed: str, passed: bool, detail: str) -> dict[str, str]:
        return {
            "audit_scope": scope,
            "source_artifact": artifact,
            "expected_boundary": expected,
            "observed_boundary": observed,
            "result": "pass" if passed else "fail",
            "detail": detail,
            "independent_second_reviewer_claimed": "no",
            "supervisor_audit_required": "yes",
        }

    ext_retained = sum(row["reconciliation_result"] == "retain_original_agent_provisional_decision" for row in external_audit)
    citation_rows_with_result = sum(bool(row["agent_audit_result"]) for row in citation_audit)
    historical_documented = sum(
        row["reason_present"] == "yes" and row["agent_audit_result"] == "historical_decision_documented_pending_supervisor_audit"
        for row in historical_audit
    )
    external_ft_consistent = sum(
        row["source_file_exists"] == "yes"
        and row["source_sha256_matches_ledger"] == "yes"
        and row["reason_and_evidence_anchor_present"] == "yes"
        and row["agent_audit_result"] == "source_hash_and_documentation_consistent"
        for row in external_full_text_audit
    )
    citation_ft_consistent = 0
    for row in citation_full_text:
        source_path = Path(row["source_full_text_file"])
        if source_path.is_file() and sha256(source_path) == row["source_full_text_sha256"]:
            citation_ft_consistent += 1
    integrated_counts = Counter(row["provisional_full_text_decision"] for row in integrated)
    delta_new = [row for row in delta_screening if row["prior_representation_status"] == "delta_unique_candidate"]
    delta_ft_queue = [row for row in delta_new if row["title_abstract_screening_decision"] == "full_text_review"]
    retrieval_counts = Counter(row["retrieval_status"] for row in delta_retrieval)
    verified_delta = sum(
        row["retrieval_status"] in {"legal_full_text_downloaded", "legal_full_text_recovered_from_interrupted_authorised_round"}
        for row in delta_retrieval
    )
    extraction_ok = sum(row["extraction_status"] == "extracted_pdf_text" for row in delta_extraction)
    delta_extraction_hash_consistent = 0
    for row in delta_extraction:
        source_path = Path(row["source_full_text_file"])
        if source_path.is_file() and sha256(source_path) == row["source_full_text_sha256"]:
            delta_extraction_hash_consistent += 1
    final_counts = Counter(row["draft_final_decision"] for row in rows)
    core_retained = sum(row["draft_final_decision"].startswith("include_") for row in transitions)
    core_access_unresolved = sum(row["draft_final_decision"] == "unresolved_access" for row in transitions)
    all_final_no_second_reviewer = all(row["independent_second_reviewer_claimed"] == "no" for row in rows)

    return [
        item(
            "external_title_abstract_documentation_consistency",
            "external_batches_01_to_20_agent_audit_reconciliation.csv",
            "959 external records; all retain their original provisional decision after documentation/queue consistency review",
            f"{len(external_audit)} rows; {ext_retained} retain-original rows",
            len(external_audit) == 959 and ext_retained == 959,
            "This is a same-agent documentation/derived-queue consistency audit, not independent re-screening.",
        ),
        item(
            "citation_title_abstract_and_identity_documentation_consistency",
            "citation_chain_agent_audit_reconciliation.csv and citation_chain_legal_retrieval_queue.csv",
            "361 candidate rows with a documented audit result; 40 reconciled work-level full-text candidates in the legal-retrieval queue",
            f"{len(citation_audit)} candidate rows; {citation_rows_with_result} with audit result; {len(citation_queue)} work-level retrieval-queue rows",
            len(citation_audit) == 361 and citation_rows_with_result == 361 and len(citation_queue) == 40,
            "This confirms documentation/rule/identity consistency only; it does not establish independent eligibility adjudication.",
        ),
        item(
            "historical_pubmed_documentation_consistency",
            "historical_pubmed_full_text_documentation_audit.csv",
            "139 protected historical full-text-log rows with reason documented",
            f"{len(historical_audit)} rows; {historical_documented} with documented reason/status",
            len(historical_audit) == 139 and historical_documented == 139,
            "Historical ledger remains read-only. This final-draft layer applies a new access stopping rule without overwriting it.",
        ),
        item(
            "external_verified_full_text_provenance_consistency",
            "external_full_text_agent_audit_reconciliation.csv",
            "57 verified legal external full texts with existing file, matching SHA-256, and reason/evidence anchor",
            f"{len(external_full_text_audit)} rows; {external_ft_consistent} source-hash/documentation-consistent rows",
            len(external_full_text_audit) == 57 and external_ft_consistent == 57,
            "Prior agent audit confirms hash/provenance documentation, not an independent source-level eligibility review.",
        ),
        item(
            "citation_verified_full_text_provenance_consistency",
            "20261005_citation_chain_provisional_full_text_review/provisional_full_text_eligibility_ledger.csv",
            "23 verified legal citation-chain texts whose current source file hashes match the cited ledger",
            f"{len(citation_full_text)} assessed rows; {citation_ft_consistent} existing source files with matching SHA-256",
            len(citation_full_text) == 23 and citation_ft_consistent == 23,
            "This direct hash check verifies current source-file provenance for the citation-chain assessment; it does not constitute an independent eligibility review.",
        ),
        item(
            "integrated_external_and_original_citation_full_text_decisions",
            "integrated_full_text_eligibility_ledger.csv and integrated_unresolved_access_ledger.csv",
            "80 assessed verified legal texts: 20 applied, 24 methodological, 9 unresolved eligibility, 11 background, 16 excluded; 210 unresolved access",
            f"{len(integrated)} assessed: {dict(sorted(integrated_counts.items()))}; {len(integrated_unresolved)} unresolved-access rows",
            len(integrated) == 80
            and dict(integrated_counts) == {"include_applied": 20, "include_methodological": 24, "unresolved_eligibility": 9, "background_only": 11, "exclude": 16}
            and len(integrated_unresolved) == 210,
            "The final layer carries these agent-provisional decisions forward exactly; it does not redefine past retrieval outcomes.",
        ),
        item(
            "bounded_delta_screening_scope",
            "delta_candidate_screening_ledger.csv",
            "60 distinct works: 55 new unique candidates and 5 prior representations; 23 new full-text-review candidates",
            f"{len(delta_screening)} works; {len(delta_new)} new unique; {len(delta_ft_queue)} full-text-review",
            len(delta_screening) == 60 and len(delta_new) == 55 and len(delta_ft_queue) == 23,
            "The delta remains supplementary/non-exhaustive and capped; no additional citation chaining was performed.",
        ),
        item(
            "bounded_delta_one_round_legal_retrieval",
            "legal_full_text_retrieval_ledger.csv",
            "23 queued records; 12 verified legal full texts and 11 unresolved access after the documented stopping rule",
            f"{len(delta_retrieval)} rows; {dict(sorted(retrieval_counts.items()))}; {verified_delta} verified",
            len(delta_retrieval) == 23 and verified_delta == 12 and len(delta_retrieval) - verified_delta == 11,
            "Eight verified PDFs are explicitly flagged as rehashed recoveries from an interrupted run of the same authorised legal round; supervisor provenance review remains required.",
        ),
        item(
            "bounded_delta_hash_verified_text_extraction",
            "delta_full_text_extraction_ledger.csv",
            "12 verified PDF inputs; each hash-checked and text extracted",
            f"{len(delta_extraction)} rows; {extraction_ok} extracted_pdf_text; {delta_extraction_hash_consistent} current source hashes match",
            len(delta_extraction) == 12 and extraction_ok == 12 and delta_extraction_hash_consistent == 12,
            "Extraction is derived only and does not itself make an eligibility decision.",
        ),
        item(
            "draft_final_decision_accounting",
            "final_draft_decision_ledger.csv",
            "452 full-text-review-layer records; 70 applied, 59 methodological, 12 eligibility-unresolved, 17 background, 23 excluded, 271 access-unresolved",
            f"{len(rows)} rows; {dict(sorted(final_counts.items()))}",
            len(rows) == 452
            and dict(final_counts) == {"include_applied": 70, "include_methodological": 59, "unresolved_eligibility": 12, "background_only": 17, "exclude": 23, "unresolved_access": 271},
            "Every inclusion is checked separately to have documented available full text; the count is a draft-final evidence set, not a supervisor-final count.",
        ),
        item(
            "provisional_core_scope_lock_transition",
            "provisional_core_to_final_draft_transition.csv",
            "153 preserved source-core records; 122 retain a full-text-supported inclusion and 31 historical prior inclusions move to unresolved access under the derived stopping rule",
            f"{len(transitions)} rows; {core_retained} retained inclusion; {core_access_unresolved} unresolved access",
            len(transitions) == 153 and core_retained == 122 and core_access_unresolved == 31,
            "The original 153-record core lock is never edited. The transition is a transparent derived decision layer only.",
        ),
        item(
            "draft_final_evidence_matrices",
            "final_draft_applied_CHARMS_matrix.csv; final_draft_methodological_evidence_matrix.csv; final_draft_probast_appraisal.csv",
            "70 applied CHARMS rows, 59 methodological rows, 70 PROBAST rows; 45 historical applied rows marked not_appraised",
            f"{len(charms)} CHARMS; {len(methods)} methodological; {len(probast)} PROBAST; {sum(row['overall_risk_of_bias'] == 'not_appraised' for row in probast)} not-appraised historical rows",
            len(charms) == 70 and len(methods) == 59 and len(probast) == 70 and sum(row["overall_risk_of_bias"] == "not_appraised" for row in probast) == 45,
            "PROBAST remains draft signalling. Historical rows are not assigned fabricated ratings without new source-level extraction.",
        ),
        item(
            "reviewer_independence_boundary",
            "final_draft_decision_ledger.csv",
            "All final-draft rows explicitly deny an independent-second-review claim",
            f"{len(rows)} rows; all_no_independent_second_reviewer={all_final_no_second_reviewer}",
            all_final_no_second_reviewer,
            "All decisions and all audit artifacts retain supervisor-audit requirements.",
        ),
    ]


def prisma_rows(counts: Counter[str], historic_rows: list[dict[str, str]], integrated_rows: list[dict[str, str]], integrated_unresolved: list[dict[str, str]], delta_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    documented_historic = sum(row["documented_full_text_status"] == "documented_full_text_available" for row in historic_rows)
    return [
        {"stage": "identification", "scope": "PubMed raw search hits", "count": "712", "status": "immutable historical export", "interpretation_boundary": "Includes duplicate search hits; not additive with other raw sources."},
        {"stage": "identification", "scope": "Archived external database records (Scopus, IEEE Xplore, OpenAlex)", "count": "1247", "status": "immutable archived export", "interpretation_boundary": "OpenAlex O03 retains a 200/223 acquisition boundary."},
        {"stage": "identification", "scope": "Original bounded citation-chain metadata candidates", "count": "361", "status": "supplementary derived metadata", "interpretation_boundary": "Separate capped citation snapshot; not an exhaustive source."},
        {"stage": "identification", "scope": "Post-lock bounded delta distinct works", "count": "60", "status": "supplementary derived metadata", "interpretation_boundary": "One hop, 15 seeds, maximum five recent citing works/seed; 13 caps reached."},
        {"stage": "screening", "scope": "External title/abstract records", "count": "959", "status": "agent-provisional documentation-consistency audited", "interpretation_boundary": "250 full-text review; 314 background-only; 395 excluded at title/abstract."},
        {"stage": "screening", "scope": "Original citation-chain unique works", "count": "306", "status": "agent-provisional documentation-consistency audited", "interpretation_boundary": "40 reconciled full-text-review candidates; supplementary only."},
        {"stage": "screening", "scope": "New bounded-delta candidates title/abstract screened", "count": "55", "status": "agent-provisional documentation-consistency audited", "interpretation_boundary": "23 full-text review; 14 background-only; 18 excluded; no further chaining authorised."},
        {"stage": "full_text", "scope": "Historical PubMed full-text-screening-log records", "count": str(len(historic_rows)), "status": "protected historical ledger read only", "interpretation_boundary": f"{documented_historic} record documented as full text available; {len(historic_rows) - documented_historic} moved to unresolved_access by current stopping rule without editing historical rows."},
        {"stage": "full_text", "scope": "External plus original citation-chain full-text-review candidates", "count": str(len(integrated_rows) + len(integrated_unresolved)), "status": "completed legal retrieval in prior derived packages", "interpretation_boundary": f"{len(integrated_rows)} verified legal texts assessed; {len(integrated_unresolved)} remain unresolved_access."},
        {"stage": "full_text", "scope": "Bounded-delta full-text-review candidates", "count": str(len(delta_rows)), "status": "one authorised legal retrieval round completed", "interpretation_boundary": f"{sum(r['documented_full_text_status'] == 'verified_legal_full_text_available' for r in delta_rows)} verified legal texts extracted; {sum(r['draft_final_decision'] == 'unresolved_access' for r in delta_rows)} remain unresolved_access."},
        {"stage": "eligibility", "scope": "Draft-final included applied studies", "count": str(counts["include_applied"]), "status": LOCK_STATUS, "interpretation_boundary": "Full-text-supported derived decision; every row remains subject to supervisor confirmation and relevant PROBAST audit."},
        {"stage": "eligibility", "scope": "Draft-final included methodological studies", "count": str(counts["include_methodological"]), "status": LOCK_STATUS, "interpretation_boundary": "Transferability judgments remain subject to supervisor confirmation; methodological records are not PROBAST-appraised."},
        {"stage": "eligibility", "scope": "Draft-final unresolved eligibility", "count": str(counts["unresolved_eligibility"]), "status": "needs substantive supervisor adjudication", "interpretation_boundary": "Full text exists but adult/source/outcome/timing eligibility cannot be safely locked by the agent."},
        {"stage": "eligibility", "scope": "Draft-final background-only records", "count": str(counts["background_only"]), "status": LOCK_STATUS, "interpretation_boundary": "Retained for context, not counted as included evidence."},
        {"stage": "eligibility", "scope": "Draft-final exclusions based on available full text", "count": str(counts["exclude"]), "status": LOCK_STATUS, "interpretation_boundary": "All exclusion reasons are explicit in the final decision ledger and require supervisor confirmation."},
        {"stage": "access", "scope": "Draft-final unresolved access", "count": str(counts["unresolved_access"]), "status": "stopping rule applied", "interpretation_boundary": "No inaccessible full-text-review record is included or excluded for lack of access; no further access pursuit is authorised in this package."},
        {"stage": "eligibility", "scope": "All full-text-review records in final-draft decision layer", "count": str(sum(counts.values())), "status": LOCK_STATUS, "interpretation_boundary": "Historical, external/citation, and bounded-delta layers are reconciled without modifying their source artifacts."},
    ]


def narrative(counts: Counter[str]) -> str:
    return f"""# Sintesis naratif SLR — draf akhir siap review

**Status:** `{LOCK_STATUS}`  
**Penilai:** {ASSESSOR}  
**Batas penting:** ini adalah sintesis agen berbasis artefak full text yang tersedia, **bukan** independent second review, adjudikasi pembimbing, atau klaim evidence base yang exhaustif.

## Basis bukti draf-final

Lapisan keputusan turunan ini mencatat **{counts['include_applied']}** studi applied dan **{counts['include_methodological']}** studi metodologis yang didukung full text yang terdokumentasi. Terdapat **{counts['unresolved_eligibility']}** teks yang masih tidak dapat diputuskan kelayakannya, **{counts['unresolved_access']}** record `unresolved_access`, **{counts['exclude']}** exclusion berbasis teks yang tersedia, dan **{counts['background_only']}** record konteks. Angka tersebut bukan angka final yang disetujui pembimbing.

Provisional core 153 record tetap dipertahankan sebagai batas scope historis yang tidak diubah. Dari 50 row historical yang tidak memiliki full text tersedia secara terdokumentasi, 31 adalah prior inclusion dan dipindahkan menjadi `unresolved_access`; perubahan ini hanya ada pada ledger turunan dan menerapkan stopping rule pengguna, bukan mengedit ledger historis. Tujuh studi dari delta pasca-lock masuk evidence set draf-final setelah satu retrieval legal yang terdokumentasi.

## Bukti untuk CCA, MI, dan IPW

1. **Tidak ada pemenang universal.** Bukti metodologis mencakup CCA, MI/MICE, strategi imputasi lain, indikator missingness, dan pada sebagian studi pembobotan, tetapi mekanisme missingness, estimand, model, dan validasi berbeda. Hasilnya tidak dapat dipool untuk menyatakan bahwa CCA, MI, atau IPW selalu unggul.
2. **CCA/complete-record selection dapat mengubah siapa yang memperoleh prediksi.** Contoh applied memperlihatkan eliminasi peserta dengan predictor hilang (misalnya D0029), seleksi dengan data pemeriksaan lengkap, atau pembatasan repeated measurement/follow-up. Konsekuensinya bukan hanya perubahan AUROC, tetapi juga perubahan prediction coverage dan representativitas; coverage harus menjadi outcome pelaporan tesis.
3. **MI harus kompatibel dengan model dan divalidasi di dalam workflow.** D0037 membandingkan CCA dan MI pada prognostic mixture-cure model dan menunjukkan bahwa kompatibilitas model imputasi–analisis serta penalisation dapat memengaruhi bias/coverage. D0039 menunjukkan bahwa ukuran sampel, prevalensi kategori ordinal, dan mekanisme missingness dapat mengubah performa MI dan bahwa MI tidak memberi keunggulan sistematis dalam semua skenario. Keduanya adalah analog metodologis, bukan pembuktian langsung untuk NHANES dysglycemia.
4. **Strategi praktis yang ditemukan sangat heterogen.** D0021 memakai median imputation dalam pipeline CV; D0041 memakai mean imputation; D0048 memakai median dari training cohort + missingness indicator/kategori unknown; D0026 mempertahankan data hilang untuk model tree; D0018 memakai mean imputation. Strategi-strategi ini tidak membandingkan CCA, MI, dan IPW pada cohort/outcome/validation yang sama.
5. **IPW belum mendapat pembuktian applied yang langsung pada pertanyaan tesis.** Bukti metodologis mendukung spesifikasi model observasi dan pemeriksaan positivity/diagnostik bobot, tetapi set yang dinilai tidak memperlihatkan perbandingan head-to-head CCA–MI–IPW untuk model skrining disglikemia adult NHANES-like dengan seluruh metrik target. Karena itu, IPW dalam tesis harus dilaporkan sebagai strategi observasi tersendiri—dengan model completion, distribusi bobot, ESS, positivity, dan coverage—bukan sebagai substitusi otomatis untuk MI.

## Missing predictors, temporal validation, dan leakage

- **Missing predictors:** draf bukti mendukung pelaporan jumlah/pola missingness per predictor, mekanisme yang diasumsikan, unit fitting imputasi, aturan pemilihan fitur, dan coverage prediksi untuk setiap strategi. Menghapus baris atau variabel bukan strategi netral: ia dapat membatasi population deployment.
- **Validasi temporal:** beberapa studi lebih dekat dengan rancangan tesis. D0048 memisahkan development 2018–2020 dan test 2021–2022, menggunakan outcome progresi diabetes satu tahun dan melaporkan kalibrasi; M00659 dan M01281 pada matriks existing juga memberi contoh validasi later-cycle/temporal. Namun banyak model baru hanya memakai random split atau k-fold CV (D0021, D0026, D0041), sehingga tidak dapat dianggap validasi temporal.
- **Timing dan outcome leakage:** D0018 memasukkan FBG/HbA1c dalam urutan fitur ketika label tahun ketiga juga didefinisikan oleh FBG/HbA1c. D0029 menggunakan FBG sebagai kriteria outcome training dan sebagai prediktor paling dominan, dengan pergeseran definisi outcome pada test set. Kedua studi tidak boleh dibaca sebagai bukti kuat performance prediagnostik tanpa audit waktu predictor–outcome. D0048 lebih selaras dengan desain temporal karena predictor diposisikan sebelum outcome satu tahun, tetapi seleksi onset/follow-up tetap perlu diperiksa.

## Gap yang didukung untuk skripsi

Dalam evidence set yang dapat dinilai ini, tidak ditemukan studi yang secara langsung membandingkan **CCA, MI, dan IPW** dalam satu desain model skrining dysglycemia dewasa bergaya NHANES dengan outcome HbA1c yang dipra-spesifikasi, pemisahan waktu predictor–outcome, **validasi temporal**, **discrimination, calibration, serta prediction coverage**. Pernyataan ini terbatas pada sumber/record yang telah dinilai dan tidak menyatakan bahwa tidak ada studi demikian di seluruh literatur.

Gap tersebut mendukung desain skripsi: pertahankan outcome HbA1c sebagai outcome/reference standard dan bukan predictor; kunci window development/temporal test; jalankan CCA, MI, dan IPW pada panel predictor dan estimand yang sama; sarangkan imputation/tuning/feature selection/weighting di development; lalu laporkan coverage, AUROC, calibration/Brier, threshold metrics, ketidakpastian, subgroup, dan diagnostik bobot IPW.

## Keterbatasan yang harus ditulis

1. OpenAlex O03 hanya mengarsipkan 200 dari 223 hasil yang dilaporkan.
2. Citation chaining adalah supplementary dan capped; delta one-hop mencapai cap pada 13 dari 15 seed, sehingga non-exhaustive.
3. Tidak ada independent duplicate screening, extraction, atau PROBAST; semua penilaian agen menunggu pembimbing.
4. Stopping rule menghasilkan {counts['unresolved_access']} record `unresolved_access`; mereka tidak boleh dihitung sebagai exclusion atau inclusion.
5. Sejumlah CHARMS historical adalah abstraksi ledger dan 45 applied historical belum menerima source-level PROBAST baru; jangan menyebutnya appraisal final.
6. Delapan PDF delta dipulihkan secara hash-verified dari staging run legal yang terputus dan ditandai khusus di retrieval ledger; provenance/rute harus dikonfirmasi pembimbing.
7. D0005 dan D0049 dikeluarkan karena preprint di bawah kriteria peer-review protocol; D0011, D0022, dan D0029 memerlukan adjudikasi kelayakan eksplisit.
"""


def approval_items() -> str:
    return """# Persetujuan pembimbing yang masih diperlukan

Tidak ada item di bawah yang boleh dianggap telah disetujui hanya karena paket ini dibuat oleh agen.

1. **Aturan final dan angka draf.** Setujui atau ubah stopping rule turunan yang memindahkan 31 inclusion historis tanpa full text terdokumentasi menjadi `unresolved_access`. Provisional core 153 tetap utuh sebagai snapshot; evidence set draf-final tidak menggantikannya diam-diam.
2. **Semua keputusan kelayakan.** Tinjau `supervisor_final_decision_audit_sheet.csv`, terutama seluruh inclusion, exclusion, dan `unresolved_eligibility`; tidak ada duplicate independent review yang diklaim.
3. **Tiga teks eligibility-unresolved delta.** Putuskan D0011 (data source/outcome tak reproduksibel), D0022 (provenance dataset/usia dan outcome-proximal predictor), serta D0029 (usia ≥16, FBG sebagai outcome/predictor dan outcome shift).
4. **Dua preprint.** Konfirmasi penerapan ketat kriteria peer-reviewed untuk D0005 dan D0049, atau secara eksplisit amandemen protocol bila preprint ingin diretain.
5. **Leakage dan timing.** Audit D0018 dan D0029 sebelum digunakan sebagai bukti performance prediktif; audit juga apakah D0048 benar-benar menjaga semua predictor sebelum index/outcome.
6. **Akses delta.** Konfirmasi bahwa satu retrieval legal yang didokumentasikan (12 full text, 11 `unresolved_access`) cukup; jangan membuka retrieval/chaining baru tanpa otorisasi baru. Delapan PDF yang dipulihkan dari staging legal terputus perlu verifikasi provenance oleh pembimbing.
7. **CHARMS dan PROBAST.** Konfirmasi ekstraksi source-level untuk 26 applied non-historical dan lakukan/otorisasi appraisal source-level untuk 45 applied historical yang hanya berstatus `not_appraised` di file PROBAST. Metodologis dinilai atas transferability, bukan diberi PROBAST.
8. **PRISMA dan narasi.** Setujui wording non-exhaustive, O03 200/223 boundary, citation caps, `unresolved_access` terpisah, dan klaim gap yang dibatasi set yang dinilai.
9. **Tidak ada perubahan sumber.** Konfirmasi bahwa raw exports, protected historical ledgers, old packages, NHANES, dan Word memang tetap tidak diubah; paket ini hanya artefak turunan.
"""


def consistency_summary(
    rows: list[dict[str, str]],
    counts: Counter[str],
    source_hashes: dict[str, str],
    audit_coverage: list[dict[str, str]],
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    core = [row for row in rows if row["provisional_core_membership"] == "yes"]
    includes = [row for row in rows if row["draft_final_decision"].startswith("include_")]
    violations = [row["final_record_id"] for row in includes if row["documented_full_text_status"] not in {"documented_full_text_available", "verified_legal_full_text_available"}]
    checks = [
        {"check": "unique_final_record_ids", "result": "pass" if len({r['final_record_id'] for r in rows}) == len(rows) else "fail", "detail": f"{len(rows)} decision rows."},
        {"check": "expected_full_text_review_decision_rows", "result": "pass" if len(rows) == 452 else "fail", "detail": "139 historical + 80 assessed external/citation + 210 unresolved external/citation + 23 delta."},
        {"check": "included_rows_have_documented_full_text", "result": "pass" if not violations else "fail", "detail": "No included row lacks a documented available full text." if not violations else ", ".join(violations)},
        {"check": "provisional_core_transition_rows", "result": "pass" if len(core) == 153 else "fail", "detail": f"{len(core)} source records map to the preserved 153-record core."},
        {"check": "draft_final_decision_total", "result": "pass" if sum(counts.values()) == 452 else "fail", "detail": json.dumps(dict(sorted(counts.items())), ensure_ascii=False)},
        {"check": "source_audit_coverage", "result": "pass" if all(row["result"] == "pass" for row in audit_coverage) else "fail", "detail": f"{len(audit_coverage)} documented lineage/audit coverage checks; all must pass before draft lock."},
        {"check": "new_database_search_or_citation_chaining", "result": "pass", "detail": "No new database search or citation chaining performed by this builder."},
        {"check": "independent_second_review_claim", "result": "pass", "detail": "No independent second-review claim made; all rows carry supervisor-audit requirement."},
    ]
    summary = {
        "run_id": RUN_ID, "created_at_utc": utc_now(), "status": LOCK_STATUS, "assessor": ASSESSOR,
        "full_text_review_decision_rows": len(rows), "decision_counts": dict(sorted(counts.items())), "provisional_core_records": len(core),
        "included_rows": len(includes), "included_rows_without_documented_full_text": violations,
        "checks": checks, "source_audit_coverage": audit_coverage, "source_sha256": source_hashes,
        "raw_exports_modified": False, "historical_pubmed_ledger_modified": False, "new_database_search_performed": False,
        "new_citation_chaining_performed": False, "independent_second_reviewer_claimed": False,
    }
    return checks, summary


def write_manifest(output_dir: Path, summary: dict[str, Any]) -> None:
    files = [
        {"path": str(path.relative_to(output_dir)), "sha256": sha256(path), "bytes": path.stat().st_size}
        for path in sorted(output_dir.rglob("*"))
        if path.is_file() and path.name != "manifest.json"
    ]
    (output_dir / "manifest.json").write_text(json.dumps({**summary, "files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def readme(counts: Counter[str]) -> str:
    return f"""# SLR draft-final siap review pembimbing

**Run:** `{RUN_ID}`  
**Tanggal:** {REVIEW_DATE}  
**Status:** `{LOCK_STATUS}`

## Keputusan draf-final

| Disposisi | Jumlah |
| --- | ---: |
| `include_applied` | {counts['include_applied']} |
| `include_methodological` | {counts['include_methodological']} |
| `unresolved_eligibility` | {counts['unresolved_eligibility']} |
| `background_only` | {counts['background_only']} |
| `exclude` | {counts['exclude']} |
| `unresolved_access` | {counts['unresolved_access']} |
| **Total full-text-review layer** | {sum(counts.values())} |

## Batas penggunaan

- Paket ini **bukan** independent second review dan belum merupakan keputusan supervisor.
- Raw exports, ledger PubMed historis, paket lama, NHANES, dan Word tidak diubah.
- 153-record provisional core lama dipertahankan sebagai scope snapshot. Dari 50 row historical tanpa full text terdokumentasi, 31 prior inclusion dipindahkan ke `unresolved_access` pada artefak turunan saja; ledger sumber tidak diubah.
- Satu retrieval legal delta telah selesai: 12 full text diverifikasi dan 11 tetap `unresolved_access`. Tidak ada search database atau citation chaining baru.
- `unresolved_access` tidak dihitung sebagai include atau exclusion.

## File utama

- `final_draft_decision_ledger.csv` — seluruh 452 record pada layer full-text review dan alasan eksplisit.
- `included_draft_final_registry.csv`, `excluded_draft_final_registry.csv`, `unresolved_draft_final_registry.csv` — daftar disposition.
- `final_draft_applied_CHARMS_matrix.csv` — 70 inclusion applied; 45 row historical ditandai partial ledger-level abstraction.
- `final_draft_methodological_evidence_matrix.csv` — 59 inclusion metodologis.
- `final_draft_probast_appraisal.csv` — PROBAST-style signposting untuk 25 applied yang diekstrak; 45 historical diberi `not_appraised`, bukan skor palsu.
- `final_draft_prisma_2020_accounting.csv` — accounting dengan `unresolved_access` terpisah.
- `narrative_synthesis_draft_final.md` — sintesis siap dipakai sebagai draf skripsi dengan batas klaim eksplisit.
- `supervisor_approval_items.md` dan `supervisor_final_decision_audit_sheet.csv` — keputusan yang masih memerlukan persetujuan.
- `source_audit_coverage.csv`, `final_consistency_checks.csv`, `final_consistency_audit_summary.json`, dan `manifest.json` — audit/jejak reproduksibilitas, termasuk cakupan historical, external, citation-chain, dan delta.
"""


def run(output_dir: Path = DEFAULT_OUTPUT_DIR, overwrite: bool = False) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Output directory already exists: {output_dir}")
        shutil.rmtree(output_dir)
    inputs = source_paths()
    missing = [str(path) for path in inputs.values() if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing required source artifacts:\n" + "\n".join(missing))
    source_hashes = {name: sha256(path) for name, path in inputs.items()}
    pubmed_by_pmid, _ = matching_pubmed_metadata(read_csv(PUBMED_QUEUE))
    historic_raw = {row["record_id"]: row for row in read_csv(HISTORICAL_LOG)}
    historical = make_historical_decisions(pubmed_by_pmid)
    integrated, integrated_unresolved = make_integrated_decisions()
    delta = make_delta_decisions()
    rows = historical + integrated + integrated_unresolved + delta
    enrich_priorities(rows)
    rows.sort(key=lambda row: (row["provenance_origin"], row["source_record_id"]))
    counts: Counter[str] = Counter(row["draft_final_decision"] for row in rows)
    transitions = core_transition(rows)
    charms = applied_charms(rows, historic_raw)
    methods = method_matrix(rows, historic_raw)
    probast = probast_matrix(rows)
    if len(historical) != 139 or len(integrated) != 80 or len(integrated_unresolved) != 210 or len(delta) != 23:
        raise ValueError("Unexpected source decision counts")
    expected = {"include_applied": 70, "include_methodological": 59, "unresolved_eligibility": 12, "background_only": 17, "exclude": 23, "unresolved_access": 271}
    if dict(counts) != expected:
        raise ValueError(f"Unexpected final-draft decision counts: {dict(counts)}")
    if len(transitions) != 153 or len(charms) != 70 or len(methods) != 59 or len(probast) != 70:
        raise ValueError("Unexpected matrix or transition counts")
    audit_coverage = audit_coverage_rows(rows, transitions, charms, methods, probast)
    if any(row["result"] != "pass" for row in audit_coverage):
        failures = "; ".join(row["audit_scope"] for row in audit_coverage if row["result"] != "pass")
        raise ValueError(f"A source-audit coverage check failed: {failures}")
    checks, consistency = consistency_summary(rows, counts, source_hashes, audit_coverage)
    if any(row["result"] != "pass" for row in checks):
        raise ValueError("A final consistency check failed")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        write_csv(stage_dir / "final_draft_decision_ledger.csv", DECISION_FIELDS, rows)
        write_csv(stage_dir / "included_draft_final_registry.csv", DECISION_FIELDS, [row for row in rows if row["draft_final_decision"].startswith("include_")])
        write_csv(stage_dir / "excluded_draft_final_registry.csv", DECISION_FIELDS, [row for row in rows if row["draft_final_decision"] == "exclude"])
        write_csv(stage_dir / "unresolved_draft_final_registry.csv", DECISION_FIELDS, [row for row in rows if row["draft_final_decision"].startswith("unresolved_")])
        write_csv(stage_dir / "background_only_draft_final_registry.csv", DECISION_FIELDS, [row for row in rows if row["draft_final_decision"] == "background_only"])
        write_csv(stage_dir / "provisional_core_to_final_draft_transition.csv", list(transitions[0]), transitions)
        write_csv(stage_dir / "delta_final_disposition.csv", DECISION_FIELDS, [row for row in rows if row["delta_post_lock_record"] == "yes"])
        write_csv(stage_dir / "final_draft_applied_CHARMS_matrix.csv", APPLIED_CHARMS_FIELDS, charms)
        write_csv(stage_dir / "final_draft_methodological_evidence_matrix.csv", METHOD_FIELDS, methods)
        write_csv(stage_dir / "final_draft_probast_appraisal.csv", PROBAST_FIELDS, probast)
        write_csv(stage_dir / "supervisor_final_decision_audit_sheet.csv", SUPERVISOR_FIELDS, supervisor_sheet(rows))
        prisma = prisma_rows(counts, historical, integrated, integrated_unresolved, delta)
        write_csv(stage_dir / "final_draft_prisma_2020_accounting.csv", list(prisma[0]), prisma)
        write_csv(stage_dir / "final_consistency_checks.csv", ["check", "result", "detail"], checks)
        write_csv(stage_dir / "source_audit_coverage.csv", AUDIT_COVERAGE_FIELDS, audit_coverage)
        (stage_dir / "final_consistency_audit_summary.json").write_text(json.dumps(consistency, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage_dir / "narrative_synthesis_draft_final.md").write_text(narrative(counts), encoding="utf-8")
        (stage_dir / "supervisor_approval_items.md").write_text(approval_items(), encoding="utf-8")
        (stage_dir / "README.md").write_text(readme(counts), encoding="utf-8")
        (stage_dir / "decision_policy.md").write_text(
            "# Kebijakan keputusan final-draft\n\n"
            "1. Semua raw export, ledger historis, dan paket terdahulu tetap read-only.\n"
            "2. Setiap record yang sudah masuk full-text-review tetapi tidak memiliki full text yang tersedia secara terdokumentasi pada rute legal/log historis ditetapkan `unresolved_access`, bukan include/exclude.\n"
            "3. `unresolved_eligibility` dipakai hanya bila full text tersedia tetapi desain/populasi/outcome/timing tidak cukup untuk menerapkan kriteria secara aman.\n"
            "4. Applied inclusion harus original peer-reviewed journal/conference, dewasa, memiliki model dysglycemia/prediabetes/diabetes screening/prediction, dataset jelas, dan setidaknya informasi performance/missingness/validation yang relevan.\n"
            "5. Methodological inclusion harus menguji CCA/MI/IPW atau strategi missing-predictor yang relevan dengan prediction/validation/performance.\n"
            "6. Semua keputusan bersifat draft-final, dibuat satu agen, dan memerlukan adjudikasi pembimbing.\n",
            encoding="utf-8",
        )
        write_manifest(stage_dir, consistency)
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
