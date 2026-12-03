#!/usr/bin/env python3
"""Build a non-destructive, provisional full-text review package.

This script deliberately does *not* modify raw search exports, the historical
PubMed ledgers, retrieval ledgers, or the extracted-text package.  Its manual
annotations are an agent first-pass assessment only; all decisions remain
subject to user/supervisor audit.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "20261004_cross_source_provisional_full_text_review"
REVIEW_DATE = "2026-10-04"
REVIEW_STATUS = (
    "agent_provisional_full_text_assessment_pending_user_or_supervisor_audit"
)
AUDITOR = "GPT-5.6 Terra agent (not an independent second reviewer)"

EXTRACTION_DIR = (
    ROOT
    / "docs"
    / "literature_review"
    / "full_text_screening"
    / "20261004_cross_source_legal_full_text_extraction"
)
RETRIEVAL_DIR = (
    ROOT
    / "docs"
    / "literature_review"
    / "full_text_retrieval"
    / "20261004_cross_source_all_candidates_legal_retrieval"
)
DEFAULT_OUTPUT_DIR = (
    ROOT
    / "docs"
    / "literature_review"
    / "full_text_screening"
    / RUN_ID
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def quote(value: str | None) -> str:
    return value or "not reported in accessible full text"


def assessment(
    decision: str,
    stream: str,
    reason_code: str,
    rationale: str,
    evidence: str,
    *,
    population: str = "not extracted because the record is not provisionally included",
    outcome: str = "not extracted because the record is not provisionally included",
    missingness: str = "not extracted because the record is not provisionally included",
    model_validation: str = "not extracted because the record is not provisionally included",
    next_action: str = "Supervisor/user audit of the provisional decision",
    publication_status: str = "journal or conference record; verify bibliographic metadata during audit",
    probast_candidate: str = "no",
    related_record: str = "",
) -> dict[str, str]:
    return {
        "provisional_full_text_decision": decision,
        "evidence_stream": stream,
        "reason_code": reason_code,
        "provisional_reason": rationale,
        "full_text_evidence_location": evidence,
        "population_or_data_source": population,
        "outcome": outcome,
        "missing_predictor_strategy": missingness,
        "model_and_validation": model_validation,
        "next_action": next_action,
        "publication_status_note": publication_status,
        "probast_candidate": probast_candidate,
        "related_record": related_record,
    }


# These annotations were made from the named, provenance-checked extracted text
# files.  The decision vocabulary is intentionally separate from historical
# ledgers: ``unresolved_eligibility`` means full text exists but does not support
# a safe first-pass eligibility conclusion.
ASSESSMENTS: dict[str, dict[str, str]] = {
    "M00653": assessment(
        "unresolved_eligibility",
        "none",
        "outcome_and_predictor_timing_not_reproducibly_reported",
        "The article labels its task diabetes screening, but does not state a reproducible diabetes case definition or whether HbA1c/fasting glucose are outcome-defining measures, predictors, or both. This prevents a safe first-pass determination of target outcome and leakage risk.",
        "M00653 extracted text lines 499-507 and 549-560 (datasets and performance); no explicit case definition located in the extracted text.",
        next_action="Supervisor to decide eligibility after checking the source PDF tables/supplements for outcome construction and predictor timing.",
    ),
    "M00656": assessment(
        "include_applied",
        "applied",
        "adult_prediabetes_prediction_model",
        "Adult male KNHANES study develops and evaluates a prediabetes classifier with a held-out test set and reports predictor-data exclusions.",
        "M00656 extracted text lines 280-300 (population/split) and 341-360 (target and preprocessing).",
        population="KNHANES 2022; men aged >=30 years; final analytic n=1,527.",
        outcome="HE_DM_HbA1c target coded normal versus prediabetes; exact clinical coding should be checked against source documentation.",
        missingness="Columns with >70% missingness were removed; resulting 297 predictors were described as having no missing values. No CCA/MI/IPW comparison.",
        model_validation="HyperTab-LIME compared with baseline models; stratified 70/15/15 random training/validation/hold-out split; reported hold-out AUC in article abstract.",
        probast_candidate="yes",
    ),
    "M00657": assessment(
        "include_applied",
        "applied",
        "adult_hba1c_defined_diabetes_prediabetes_screening_model",
        "Adult NHANES study develops logistic-regression and XGBoost screening models using physical-activity-monitor features and HbA1c-defined diabetes/prediabetes targets.",
        "M00657 extracted text lines 160-180 (eligibility/complete monitoring), 185-219 (targets), and 301-309 (models).",
        population="NHANES 2011-2014; adults >=18 years with available HbA1c and complete seven-day physical-activity monitoring; n=7,532 of 19,931 available records reported.",
        outcome="Primary diabetes target HbA1c >=6.5%; secondary target includes prediabetes HbA1c >=5.7%.",
        missingness="Eligibility required complete seven-day monitor data and HbA1c; additional predictors were intentionally excluded for at-home use. No MI/IPW comparison.",
        model_validation="XGBoost and logistic regression; training/test split with 5-fold cross-validation for feature thresholds; test AUROC reported.",
        probast_candidate="yes",
    ),
    "M00659": assessment(
        "include_applied",
        "applied",
        "adult_nhanes_undiagnosed_diabetes_model_with_temporal_validation",
        "Adult NHANES study models undiagnosed type 2 diabetes using scalable nutritional, behavioural, socioeconomic, and demographic predictors, with internal and later-cycle validation.",
        "M00659 extracted text lines 209-240 (population/outcome), 273-315 (MICE and validation), and 335-347 (benchmarking).",
        population="NHANES 2007-2016; men and non-pregnant women aged >=20 years; analytic n=16,429.",
        outcome="Undiagnosed type 2 diabetes defined by no prior diagnosis plus HbA1c >=6.5%, FPG >=126 mg/dL, or 2-hour OGTT >=200 mg/dL; diagnosed diabetes and prediabetes were removed.",
        missingness="Variables with >=30% missingness removed; remaining predictors imputed with MICE using type-appropriate models.",
        model_validation="Logistic regression, ANN, and random forest with resampling variants; 2007-2012 development/internal split and NHANES 2013-2016 temporal external validation; AUROC and threshold metrics, with an adapted ADA risk-test benchmark.",
        probast_candidate="yes",
    ),
    "M00720": assessment(
        "background_only",
        "background",
        "imputation_accuracy_not_prediction_model_performance",
        "Useful general imputation analogue, but its primary evaluations are imputation accuracy and run time on mixed datasets rather than clinical prediction-model development, validation, or performance.",
        "M00720 extracted text lines 9-20 and 60-71 (objective and outcomes).",
        next_action="Retain only as background on CCA/MI assumptions and imputation-measure choice; do not treat as primary methodological evidence.",
    ),
    "M00775": assessment(
        "unresolved_eligibility",
        "none",
        "adult_population_and_outcome_definition_unclear",
        "The study is a diabetes-risk classifier, but the accessible text does not establish that all surveyed university participants are adults and uses prior/known high fasting glucose as the response without a conventional diagnostic case definition.",
        "M00775 extracted text lines 157-172 (university survey) and 197-248 (age categories and response construction).",
        next_action="Supervisor to resolve adult-population eligibility and whether the high-glucose response is a sufficiently defined dysglycemia screening outcome.",
    ),
    "M00779": assessment(
        "include_applied",
        "applied",
        "adult_nhanes_diabetes_model_with_external_validation",
        "Adult NHANES diabetes model evaluates discrimination, calibration, and fairness and uses a large BRFSS dataset for external validation.",
        "M00779 extracted text lines 89-117 (development/validation cohorts and outcome definitions).",
        population="NHANES 2015-2020 adults >=18 years with complete predictors/outcome (n=15,685); BRFSS 2020-2022 external cohort n=1,285,783.",
        outcome="NHANES diabetes: HbA1c >=6.5%, FPG >=126 mg/dL, self-reported diagnosis, or medication; BRFSS external outcome: self-reported diagnosis.",
        missingness="Complete-information eligibility; no MI/IPW comparison reported.",
        model_validation="XGBoost and baseline models; internal and external validation, calibration and subgroup/fairness analyses. Outcome ascertainment differs between development and external datasets.",
        probast_candidate="yes",
    ),
    "M00838": assessment(
        "background_only",
        "background",
        "non_prespecified_propensity_adjusted_missingness_aware_method",
        "The joint imputation/prediction architecture is relevant as a missingness-aware analogue, but it does not directly evaluate the prespecified CCA, MI, or IPW strategies required for the methodological primary stream.",
        "M00838 extracted text lines 7-18 (joint propensity-adjusted imputation/prediction and MIMIC/eICU evaluation).",
        next_action="Retain as a clearly labelled missingness-aware architecture analogue, not core evidence for CCA/MI/IPW comparison.",
    ),
    "M00898": assessment(
        "include_methodological",
        "methodological",
        "missing_predictor_imputation_comparison_with_prediction_task",
        "Empirical healthcare prediction-method study discusses complete-case analysis and evaluates feature selection for imputation against MICE-based approaches in an infant-mortality prediction setting.",
        "M00898 extracted text lines 5-20, 31-33, and 388-438 (CCA/MICE and prediction-related comparison).",
        population="Public healthcare survey data for infant mortality prediction; not dysglycemia-specific.",
        outcome="Infant mortality prediction.",
        missingness="Complete-case analysis discussed; compares feature-selection imputation methods with MICE variants under missingness.",
        model_validation="Prediction-performance comparison in an empirical healthcare dataset; use only for transferable methodological principles.",
    ),
    "M01073": assessment(
        "include_methodological",
        "methodological",
        "multiple_imputation_in_longitudinal_prediction",
        "Longitudinal prediction study explicitly uses MICE-style multiple imputation in model development and evaluates out-of-sample prediction separately from imputed training data.",
        "M01073 extracted text lines 250-283, 359-364, and 611-684 (MI, test-data handling, and bootstrap evaluation).",
        population="80 people with multiple sclerosis using smartphone measures; non-dysglycemia methodological analogue.",
        outcome="Longitudinal disease-severity scores.",
        missingness="Multiple imputation (15 imputed datasets) for missing training predictors; test performance evaluated on observed test data.",
        model_validation="GEE ensemble, held-out people and 1,000 bootstrap experiments; directly informative for imputation-within-development versus prediction-time missingness.",
    ),
    "M01143": assessment(
        "background_only",
        "background",
        "missingness_aware_architecture_without_prespecified_comparator",
        "MUSE-Net compares Gaussian-process and mean-imputation variants for EHR prediction, but does not directly evaluate CCA, MI/MICE, or IPW as its primary methodological contrast.",
        "M01143 extracted text lines 63-65, 2025, and 2361-2395 (imputation variants and prediction evaluation).",
        next_action="Retain as a missingness-aware deep-learning background analogue only.",
    ),
    "M01183": assessment(
        "include_methodological",
        "methodological",
        "mice_based_imputation_in_mortality_prediction",
        "ICU mortality-prediction study applies a chained-equation-based imputation procedure and reports model-performance evaluation; it is transferable methodological evidence, not dysglycemia evidence.",
        "M01183 extracted text lines 11-22, 301-364, and 720-774 (imputation and validation).",
        population="ICU benchmark dataset; non-dysglycemia.",
        outcome="ICU mortality.",
        missingness="Features above 20% missingness removed; remaining values processed with the study's single-centre aggregation of chained-equation imputations.",
        model_validation="Stacked neural ensemble; shuffled 5-fold cross-validation and 80/20 hold-out evaluation.",
    ),
    "M01184": assessment(
        "include_methodological",
        "methodological",
        "mice_and_autoencoder_imputation_with_downstream_prediction",
        "Clinical EHR study directly compares MICE, simple, k-nearest-neighbour, and autoencoder imputation approaches and assesses downstream CKD prediction/calibration.",
        "M01184 extracted text lines 315-341 and 407-512 (cohort, MICE comparators, and predictive performance).",
        population="CURE-CKD EHR registry; adults with CKD; non-dysglycemia.",
        outcome="Rapid kidney-function decline / CKD prediction.",
        missingness="MICE, simple, KNN, and autoencoder-based imputation evaluated under MCAR/MAR/MNAR-style experiments.",
        model_validation="Downstream random-forest and logistic-regression prediction performance/calibration across imputation methods.",
    ),
    "M01276": assessment(
        "include_applied",
        "applied",
        "adult_nhanes_diabetes_model_with_predictive_mean_matching",
        "Adult NHANES diabetes-risk model uses LASSO selection, discrimination/calibration/DCA, and predictive mean matching for low-level covariate missingness.",
        "M01276 extracted text lines 170-192 (population), 318-337 (model and imputation), and 340-345 (outcome prevalence).",
        population="NHANES 1999-2020; adults >=18 years; final n=23,288 after extensive missing-MMII exclusions.",
        outcome="Prevalent diabetes under the article's ADA-based definition; source PDF should be checked for all diagnostic components during audit.",
        missingness="83,837 initially eligible participants excluded for missing metal-mixture index; <5% remaining covariate missingness imputed with predictive mean matching.",
        model_validation="LASSO with 10-fold cross-validation; ROC/AUC, calibration plots, and decision-curve analysis; no temporal/external validation reported.",
        probast_candidate="yes",
    ),
    "M01281": assessment(
        "include_applied",
        "applied",
        "adult_prediabetes_progression_model_with_temporal_external_validation",
        "Adult prediabetes cohort study uses MICE in development and reports temporal and geographic external validation for incident T2DM prediction.",
        "M01281 extracted text lines 139-171, 192-241, and 297-347 (cohorts, MICE, and validation).",
        population="Adults with prediabetes from a Beijing health-checkup cohort (training 2012-2018; testing 2019-2021) and Henan external cohort; n=15,228/9,700/2,681 reported.",
        outcome="Incident T2DM during follow-up, identified using the article's ADA criteria.",
        missingness="Variables >40% missingness excluded; retained variables MICE-imputed (20 datasets, 10 iterations) with pooled model estimates.",
        model_validation="Four survival-prediction models with five-fold tuning; temporal test and geographic external validation; C-index, Brier/calibration, time-dependent AUC, and subgroup analysis.",
        probast_candidate="yes",
    ),
    "M01309": assessment(
        "unresolved_eligibility",
        "none",
        "adult_population_and_prediabetes_definition_not_reproducibly_reported",
        "The article calls the target 'risk for prediabetes' and uses an NHANES sample, but no reproducible outcome definition or adult-only selection criterion was located in the accessible text.",
        "M01309 extracted text lines 93-104, 124-137, and 239-248 (dataset, modelling, and imputation).",
        next_action="Supervisor to determine whether the underlying source variable and population meet adult dysglycemia eligibility before inclusion.",
    ),
    "M01311": assessment(
        "include_applied",
        "applied",
        "adult_diabetes_risk_model_with_mice_comparison",
        "Adult dental-EHR study develops diabetes-risk classifiers, documents missingness thresholds, compares MICE and PPCA on an MCAR experiment, and evaluates a held-out validation set.",
        "M01311 extracted text lines 126-147, 181-225, and 250-300 (population, imputation, models, and performance).",
        population="Integrated medical-dental EHR; people aged 21-89 years; 5,319 cases and 36,224 controls before validation partitioning.",
        outcome="Diabetes high-risk versus low-risk classifications based on EHR diagnosis coding; exact reference-standard details should be checked in audit.",
        missingness="Features >50% missing and records >30% missing excluded; MICE and PPCA tested after 30% artificial MCAR missingness, with PPCA selected; no imputation in validation set.",
        model_validation="Logistic regression, MLP, SVM, and random forest; 10-fold training/test procedures and separated external evaluation subset; AUC and threshold metrics reported.",
        probast_candidate="yes",
    ),
    "M01313": assessment(
        "include_applied",
        "applied",
        "adult_t2d_model_with_bidirectional_external_validation",
        "NHANES/China study develops diagnostic T2D models using liver enzymes, MICE, and bidirectional cross-dataset external validation.",
        "M01313 extracted text lines 133-157 and 171-228 (population, outcome, missingness, and validation).",
        population="NHANES 2011-2018 adults >=20 years (n=15,528) and a Northeast China health-examination cohort (n=4,952).",
        outcome="T2D defined using FPG, OGTT, HbA1c >=6.5%, medication/insulin use; China cohort omits OGTT in the stated definition.",
        missingness="Missing liver enzymes excluded; predictors >15% missing removed; remaining <=15% missing predictors MICE-imputed with 10 iterations.",
        model_validation="Eight ML algorithms; NHANES internal 7:3 split plus China external validation, then reverse development/validation; AUC, calibration intercept/slope, Brier score, and DCA.",
        probast_candidate="yes",
    ),
    "M01314": assessment(
        "include_methodological",
        "methodological",
        "mice_comparison_in_clinical_prediction_pipeline",
        "Cardiovascular prediction-method study compares four imputation techniques, including MICE, within ML/resampling/feature-selection pipelines and evaluates classification performance.",
        "M01314 extracted text lines 26-29, 45-51, and 98-103 (imputation comparison and prediction evaluation).",
        population="Clinical cardiovascular dataset; non-dysglycemia.",
        outcome="Cardiovascular disease prediction.",
        missingness="Four imputation approaches, including MICE, compared alongside resampling and feature selection.",
        model_validation="Multiple ML models with 10-fold cross-validation; methodological evidence is confounded by simultaneously changing resampling and feature-selection components.",
    ),
    "M01315": assessment(
        "include_applied",
        "applied",
        "adult_incident_ifg_prediction_model",
        "Large adult Chinese health-checkup cohort develops impaired-fasting-glucose prediction models and reports validation, including named external datasets.",
        "M01315 extracted text lines 129-164 and 187-254 (cohort, outcome, and model construction); lines 60-72 (reported validation results).",
        population="China Rich Healthcare Group database; adults >=20 years with at least two examinations; final analytic sample n=211,833 after baseline exclusions.",
        outcome="Incident impaired fasting glucose, FPG 6.1-6.9 mmol/L under the cited 2017 Chinese guideline.",
        missingness="Participants without key baseline data or baseline FPG excluded; no MI/IPW strategy reported in accessible methods.",
        model_validation="Full, stepwise, fractional-polynomial, and LASSO risk models; random development/validation split and reported Shunde Hospital and NHANES validation. Audit should verify external-cohort outcome harmonisation.",
        probast_candidate="yes",
    ),
    "M01376": assessment(
        "include_applied",
        "applied",
        "adult_multicountry_diabetes_prediction_with_imputation",
        "Multicountry adult LMIC study develops diabetes-detection models using biomarkers/anthropometrics, imputation, train/test splitting, cross-validation, and performance measures.",
        "M01376 extracted text lines 93-106, 354-412, and 1528-1539 (data sources, imputation/modelling, and performance reporting).",
        population="Adults >=18 years across SAGE, STEPS, LASI, and IFLS datasets from multiple LMIC settings; country-specific analytic sizes should be verified in source tables.",
        outcome="Diagnosed diabetes, predominantly self-reported according to the article; ascertainment varies across surveys.",
        missingness="Covariate missing values imputed; exact imputation model and number of datasets should be verified during audit.",
        model_validation="Country-specific training/test split (80/20), LASSO/cross-validation, and diabetes-detection performance metrics; no clearly independent temporal validation reported.",
        probast_candidate="yes",
    ),
    "M01443": assessment(
        "include_methodological",
        "methodological",
        "multiple_imputation_cross_validation_prediction_rules",
        "Direct methodological study of calibration, cross-validation, pooling predictions versus coefficients, and missing predictors in binary prediction rules.",
        "M01443 extracted text lines 20-44, 183-232, and 712-748 (objective, validation algorithm, and conclusions).",
        population="Simulation plus cardiac-resynchronisation and chronic-lymphocytic-leukaemia prognostic examples; non-dysglycemia.",
        outcome="Binary/prognostic outcomes in illustrative datasets.",
        missingness="Multiple imputation/MICE; explicitly distinguishes imputation for model estimation from outcome-withheld validation and compares prediction averaging with Rubin-style coefficient pooling.",
        model_validation="Cross-validation and simulation with calibration/Brier-style predictive assessment.",
    ),
    "M01444": assessment(
        "include_methodological",
        "methodological",
        "lasso_multiple_imputation_internal_validation",
        "Prediction-method study evaluates how MICE should be incorporated within lasso model construction and bootstrap internal validation.",
        "M01444 extracted text lines 7-27, 210-225, and 288-366 (objective, MICE, and bootstrap validation).",
        population="Chronic Respiratory Questionnaire prognostic example plus simulation; non-dysglycemia.",
        outcome="Six-month dyspnea / continuous prognostic outcome.",
        missingness="MICE (10 datasets) with type-specific imputation models; validation strategies differ in whether imputation is redone.",
        model_validation="Lasso and bootstrap internal validation of optimism, discrimination/calibration; directly transferable to resampling workflow design.",
    ),
    "M01445": assessment(
        "include_methodological",
        "methodological",
        "multiple_imputation_vs_complete_records_in_prognostic_model_building",
        "Methods paper combines fractional-polynomial prognostic model development with MI, simulations, and a trauma-registry illustration contrasting complete records with imputed data.",
        "M01445 extracted text lines 8-19, 133-165, and 591-644 (scope, MI assumptions, and prognostic illustration).",
        population="Simulation and five trauma registries; non-dysglycemia.",
        outcome="Massive transfusion prognostic outcome in the illustration.",
        missingness="MI/MICE-style approaches versus complete records, with explicit MAR and compatibility considerations.",
        model_validation="Simulation/model-selection performance and an externally validated prognostic illustration.",
    ),
    "M01449": assessment(
        "unresolved_eligibility",
        "none",
        "preprint_publication_status_not_prespecified",
        "The arXiv manuscript is directly relevant and compares CCA, MICE variants, missForest, and kNN for clinical prediction, but the protocol does not explicitly state whether non-peer-reviewed methodological preprints are eligible.",
        "M01449 extracted text lines 16-40 and 228-315 (methods, comparators, and validation).",
        publication_status="arXiv preprint; not verified as peer reviewed in this review package.",
        next_action="Supervisor to prospectively decide preprint eligibility before this study is counted as primary methodological evidence.",
    ),
    "M01452": assessment(
        "include_methodological",
        "methodological",
        "multiple_imputation_lasso_variable_selection_tutorial",
        "Tutorial with an applied prediction example explicitly compares three LASSO-with-MI strategies and discusses complete-case analysis, training/test splits, and cross-validation.",
        "M01452 extracted text lines 76-81, 179-279, and 1179-1254 (scope, CCA/MI framework, and conclusions).",
        population="Psychological applied example; non-dysglycemia.",
        outcome="Recent depression-severity prediction in the example.",
        missingness="Multiple imputation coupled to LASSO; contrasts with listwise deletion and addresses pooling/selection uncertainty.",
        model_validation="Training/test split and 10-fold cross-validation guidance; use as methodological implementation evidence, not disease-specific evidence.",
    ),
    "M01458": assessment(
        "include_methodological",
        "methodological",
        "multiple_imputation_vs_complete_case_for_interaction_model_development",
        "Method study compares MI-based interaction-model development strategies with complete-case analysis and discusses model compatibility.",
        "M01458 extracted text lines 5-25, 286-352, and 419-444 (objective, procedures, and CCA comparison).",
        population="Medical/epidemiological applied data; non-dysglycemia.",
        outcome="Ordinal prediction outcome in the study example.",
        missingness="Multiple imputation approaches (multivariate-normal and chained-equation variants) compared with complete-case analysis.",
        model_validation="Model-building comparison; directly relevant to interactions/nonlinearity and model selection under MI.",
    ),
    "M01469": assessment(
        "include_methodological",
        "methodological",
        "model_selection_under_multiple_imputation",
        "Simulation and clinical-example study compares MI-aware lasso/backward-selection strategies and evaluates AUC/Brier performance under external validation.",
        "M01469 extracted text lines 18-38, 257-276, and 369-413 (scope, MICE, and validation).",
        population="Simulation plus tuberculous-meningitis clinical-trial example; non-dysglycemia.",
        outcome="Binary prognostic/mortality outcome.",
        missingness="MICE with predictive mean matching/logistic imputation; compares selection and recalibration approaches under MAR.",
        model_validation="External-simulation validation and enhanced bootstrap internal validation; AUC and Brier score reported.",
    ),
    "M01477": assessment(
        "include_methodological",
        "methodological",
        "missing_predictor_joint_model_for_t2d_treatment_prediction",
        "Direct missing-predictor prediction-method study applies a Bayesian Dirichlet-process mixture model to type 2 diabetes treatment-response prediction and contrasts the limitations of complete cases/MICE for deployment.",
        "M01477 extracted text lines 21-50, 85-152, and 364-383 (method, context, and data split).",
        population="CPRD people with type 2 diabetes; development/validation datasets for second-line therapy selection.",
        outcome="Predicted HbA1c change / individualized treatment response at 6 or 12 months.",
        missingness="Joint Bayesian model for incomplete predictors; explicitly motivated against complete-case-only prediction and conventional MICE deployment limitations.",
        model_validation="Development/validation split and external validation described; provides prediction distributions for missing-predictor deployment.",
    ),
    "M01480": assessment(
        "exclude",
        "none",
        "duplicate_preprint_of_included_report",
        "This preprint is an earlier report of the same Dirichlet-process-mixture type 2 diabetes treatment-prediction work represented by the peer-reviewed M01477 record; retain provenance but avoid double counting.",
        "M01480 title/DOI and M01477 title/DOI; both describe the same model, T2D therapy setting, and authorship lineage.",
        related_record="M01477",
        publication_status="medRxiv preprint superseded by the peer-reviewed report M01477 for this provisional synthesis.",
    ),
    "M01481": assessment(
        "unresolved_eligibility",
        "none",
        "preprint_publication_status_not_prespecified",
        "The arXiv manuscript directly addresses missing data in clinical-prediction-model sample-size planning, but its non-peer-reviewed status requires a prospective protocol decision.",
        "M01481 extracted text lines 2-18 and 36-42 (clinical prediction-model sample-size simulation, CCA/MICE comparators, and calibration outcomes).",
        publication_status="arXiv preprint; not verified as peer reviewed in this review package.",
        next_action="Supervisor to decide whether methodological preprints are eligible before use as primary evidence.",
    ),
    "M01522": assessment(
        "include_methodological",
        "methodological",
        "real_time_missing_predictor_imputation_for_prediction",
        "Direct clinical-prediction study compares mean imputation with joint-modelling imputation for real-time missing predictor values and evaluates calibration/discrimination/decision curves.",
        "M01522 extracted text lines 29-50, 131-177, 207-294, and 398-476 (objective, comparators, and results).",
        population="Cardiovascular prediction cohorts; non-dysglycemia.",
        outcome="Cardiovascular disease/coronary-death risk.",
        missingness="Mean imputation versus joint-modelling imputation, with MICE used in a preliminary data-preparation step and scenarios for external imputation/prediction models.",
        model_validation="LOOCV and separate-cohort simulations; evaluates MSE, C-statistic, calibration-in-the-large, calibration slope, and DCA.",
    ),
    "M01533": assessment(
        "include_methodological",
        "methodological",
        "mice_in_prognostic_model_development_and_validation",
        "Clinical prognostic-model study explicitly incorporates MICE in model development, bootstrap internal validation, and external validation.",
        "M01533 extracted text lines 8-57, 189-215, and 396-519 (objective, MICE, and validation).",
        population="Multiple-myeloma clinical-trial datasets; non-dysglycemia.",
        outcome="Overall survival.",
        missingness="MICE with 10 datasets and Rubin's rules; complete cases reported as a sensitivity/reference subset.",
        model_validation="Penalized Cox model; bootstrap internal and external test-dataset validation with discrimination and calibration assessment.",
    ),
    "M01546": assessment(
        "include_methodological",
        "methodological",
        "deployment_acceptability_of_real_time_imputation",
        "Implementation vignette study assesses clinician acceptance and limitations of joint-modelling imputation for missing predictors in a cardiovascular clinical decision-support prediction system.",
        "M01546 extracted text lines 43-60, 124-165, and 445-465 (design and scope).",
        population="Clinicians using a cardiovascular clinical decision-support system; non-dysglycemia.",
        outcome="Use of an existing cardiovascular risk prediction model, not a new clinical-outcome model comparison.",
        missingness="Real-time joint-modelling imputation of missing patient predictors; contrasts deployment constraints with conventional MI.",
        model_validation="User-acceptance vignette, not a comparative predictive-performance trial; included only for implementation/deployment evidence.",
    ),
    "M00694": assessment(
        "include_methodological",
        "methodological",
        "multiple_imputation_complete_case_and_model_selection_in_risk_prediction",
        "Methodological simulation and colorectal-risk-prediction study compares complete-case, imputation-selection, and model-averaging approaches in the presence of missing data.",
        "M00694 extracted text lines 11-45, 111-152, 325-338, and 854-900 (risk-prediction setting and comparators).",
        population="Simulation plus colorectal-neoplasia surveillance/risk-prediction data; non-dysglycemia.",
        outcome="Colorectal neoplasia risk prediction.",
        missingness="Complete-case analysis, single imputation, multiple imputation with Rubin's rules, bootstrap imputation, and model selection/averaging compared.",
        model_validation="Simulation and independent training/validation risk-model application; primary focus includes post-selection inference, so transferability to pure prediction performance requires caution.",
    ),
    "M01017": assessment(
        "background_only",
        "background",
        "imputation_uncertainty_without_direct_prediction_evaluation",
        "The paper compares MICE and modern imputers for imputation uncertainty/calibration across tabular datasets, but does not directly evaluate a clinical prediction-model development or validation workflow.",
        "M01017 extracted text lines 20-38, 465-478, and 552-600 (scope and data).",
        next_action="Retain as background on uncertainty/calibration of imputation, not as primary prediction-method evidence.",
    ),
    "M01125": assessment(
        "background_only",
        "background",
        "missingness_aware_prediction_without_cca_mi_ipw_comparison",
        "Sepsis prediction is relevant as a missingness-aware ML analogue, but the primary comparison is an uncertainty model using median imputation rather than the prespecified CCA, MI, or IPW strategies.",
        "M01125 extracted text lines 10-31, 103-148, and 244-327 (approach and comparison).",
        next_action="Retain as a background implementation analogue only.",
    ),
    "M01176": assessment(
        "exclude",
        "none",
        "non_clinical_spatiotemporal_prediction_outside_scope",
        "The study predicts incomplete image/radar sequences and does not provide applied dysglycemia evidence or a directly transferable CCA/MI/IPW clinical-prediction comparison.",
        "M01176 extracted text lines 25 and 859-1153 (incomplete-data architecture and image/radar evaluation).",
    ),
    "M01244": assessment(
        "exclude",
        "none",
        "non_dysglycemia_infant_prediction_and_duplicate_report",
        "Infant brain-development prediction is outside the applied stream and does not directly evaluate CCA/MI/IPW; it is also a conference version of the related M01022 work.",
        "M01244 extracted text lines 72-81 and M01022 extracted text lines 79-82.",
        related_record="M01022",
    ),
    "M01272": assessment(
        "include_applied",
        "applied",
        "adult_nhanes_insulin_resistance_prediction_model",
        "Adult NHANES study develops and temporally validates insulin-resistance prediction models; insulin resistance is retained as a closely related glycemic outcome.",
        "M01272 extracted text lines 19-33, 137-171, 261-283, and 466-507 (design, MI, and validation).",
        population="NHANES adults >=18 years; 1999-2010 development n=14,931 and 2011-2020 validation n=13,646 reported; final overall analytic n=28,577.",
        outcome="Insulin resistance defined by HOMA-IR >=2.73, calculated from fasting glucose and insulin.",
        missingness="Multiple imputation for missing variables; no CCA/IPW comparator reported.",
        model_validation="Optimal-subset and full logistic regression models; later NHANES cycles for temporal validation; AUC, Brier, calibration and DCA reported.",
        probast_candidate="yes",
    ),
    "M01345": assessment(
        "unresolved_eligibility",
        "none",
        "adult_population_and_reference_standard_unclear",
        "The model uses PIMA and a hospital dataset with polynomial-regression imputation, but the accessible text does not clearly establish adult eligibility or a reproducible diabetes reference standard for all included datasets.",
        "M01345 extracted text lines 315-347 (datasets/preprocessing), 859-879 (validation), and 1104-1110 (limitations).",
        next_action="Supervisor to resolve dataset population/reference standards before a decision; do not count as applied evidence yet.",
    ),
    "M01411": assessment(
        "background_only",
        "background",
        "association_study_with_direct_missing_data_sensitivity_analyses",
        "This is an association study rather than a prediction-model study, but it uses complete-case analysis with MICE and IPW sensitivity analyses for incident T2DM and is retained as a labelled missing-data analogue.",
        "M01411 extracted text lines 205-208 and 485-491 (MICE/IPW and complete-case sensitivity analyses).",
        next_action="Use only as a missing-data sensitivity-analysis analogue; do not treat as primary applied prediction evidence.",
    ),
    "M00661": assessment(
        "background_only",
        "background",
        "cross_sectional_association_not_prediction_model",
        "NHANES association study of albumin-corrected anion gap and prevalent prediabetes/diabetes; no prediction-model objective identified.",
        "M00661 title and extracted-text review digest identify a cross-sectional association analysis.",
    ),
    "M00677": assessment(
        "exclude",
        "none",
        "non_glycemic_prediction_without_missing_data_method_focus",
        "Oral/pharyngeal cancer survival prediction is outside the applied stream and no direct CCA/MI/IPW prediction-method evaluation was identified.",
        "M00677 title and extracted text identify cancer-survival prediction.",
    ),
    "M00680": assessment(
        "exclude",
        "none",
        "non_glycemic_prediction_without_missing_data_method_focus",
        "Post-treatment urinary/sexual/bowel-function prediction is outside the applied stream and does not provide direct CCA/MI/IPW methodological evidence.",
        "M00680 title and extracted text identify longitudinal post-treatment function prediction.",
    ),
    "M00686": assessment(
        "exclude",
        "none",
        "pediatric_non_glycemic_prediction_outside_scope",
        "Preterm-infant bronchopulmonary-dysplasia prediction is outside the adult applied stream and no direct eligible missing-data methods comparison was identified.",
        "M00686 title and extracted text identify pediatric bronchopulmonary-dysplasia prediction.",
    ),
    "M00701": assessment(
        "exclude",
        "none",
        "non_glycemic_prediction_without_missing_data_method_focus",
        "Coronary-artery-disease prediction is outside the applied stream and does not provide the prespecified missing-predictor comparison.",
        "M00701 title and extracted text identify coronary-artery-disease prediction.",
    ),
    "M00713": assessment(
        "exclude",
        "none",
        "non_glycemic_obstetric_prediction_without_missing_data_method_focus",
        "Obstetric sphincter-injury risk prediction is outside the applied stream and no direct eligible missing-data method evaluation was identified.",
        "M00713 title and extracted text identify obstetric risk prediction.",
    ),
    "M00755": assessment(
        "exclude",
        "none",
        "non_glycemic_prediction_without_missing_data_method_focus",
        "Lung-nodule prediction/calculator study is outside the applied stream and no direct CCA/MI/IPW method comparison was identified.",
        "M00755 title and extracted text identify lung-nodule prediction.",
    ),
    "M00756": assessment(
        "background_only",
        "background",
        "non_glycemic_ml_analogue",
        "Heart-failure ML work may provide general ML context but is not dysglycemia evidence and no primary CCA/MI/IPW prediction-method comparison was identified.",
        "M00756 title and extracted text identify heart-failure ML analytics.",
    ),
    "M01021": assessment(
        "exclude",
        "none",
        "non_glycemic_prediction_without_missing_data_method_focus",
        "Kawasaki-disease IVIG-resistance prediction is outside the applied stream and no direct eligible missing-data methods comparison was identified.",
        "M01021 title and extracted text identify Kawasaki-disease prediction.",
    ),
    "M01022": assessment(
        "exclude",
        "none",
        "non_dysglycemia_infant_prediction_outside_scope",
        "Infant brain-development prediction is outside the adult dysglycemia stream and does not directly evaluate CCA/MI/IPW; a conference version is separately represented by M01244.",
        "M01022 extracted text lines 79-82 and 123-146.",
        related_record="M01244",
    ),
    "M01142": assessment(
        "background_only",
        "background",
        "non_glycemic_ckd_prediction_analogue",
        "CKD prediction is outside the applied stream; retain only as a possible broad ML/missing-data analogue pending any future focused methods extraction.",
        "M01142 title and extracted text identify CKD prediction.",
    ),
    "M01359": assessment(
        "background_only",
        "background",
        "metabolic_syndrome_composite_not_dysglycemia_outcome",
        "The model predicts undiagnosed metabolic syndrome rather than dysglycemia/diabetes itself. Its MICE and screening workflow are retained as a labelled contextual analogue.",
        "M01359 extracted text lines 320-340, 393-476 (population, MetS outcome, modelling, and MICE).",
        next_action="Retain as background only unless the supervisor broadens the applied outcome criterion to metabolic syndrome.",
    ),
    "M01384": assessment(
        "unresolved_eligibility",
        "none",
        "reference_standard_and_adult_population_not_reproducibly_reported",
        "The PIMA-based diabetes classifier is potentially relevant, but the accessible article does not sufficiently document the source population, reference standard, or missing-data procedure for an adult applied-study decision.",
        "M01384 extracted text lines 50-63, 142-152, and 755-757 (dataset, workflow, and acknowledged limited population).",
        next_action="Supervisor to assess source-dataset eligibility/reference standard and whether this report is a sufficiently described original applied study.",
    ),
    "M01471": assessment(
        "exclude",
        "none",
        "non_glycemic_prediction_without_missing_data_method_focus",
        "Severe obstructive-sleep-apnea prediction is outside the applied stream and does not provide direct CCA/MI/IPW methodological evidence.",
        "M01471 title and extracted text identify sleep-apnea prediction.",
    ),
    "M01529": assessment(
        "exclude",
        "none",
        "non_glycemic_prediction_without_missing_data_method_focus",
        "Urothelial-carcinoma surgical-risk stratification is outside the applied stream and no direct eligible missing-data method comparison was identified.",
        "M01529 title and extracted text identify cancer surgical-risk stratification.",
    ),
}


# CHARMS-style fields are intentionally concise and traceable.  They are a
# first-pass extraction, not a substitute for a supervisor's source-level check.
CHARMS: dict[str, dict[str, str]] = {
    "M00656": {
        "setting_and_data_source": "Korean National Health and Nutrition Examination Survey (KNHANES) 2022.",
        "participants": "Men aged >=30; n=1,527 after exclusions.",
        "outcome_definition_and_hba1c_role": "Normal versus prediabetes from HE_DM_HbA1c; HbA1c is the target source variable.",
        "candidate_predictors": "623 initial variables; 297 retained after removing irrelevant and high-missingness columns; mRMR feature selection.",
        "missing_data_handling": "Columns >70% missing removed; retained analytic dataset described as no missing values.",
        "model_development": "HyperTab-LIME and comparator classifiers; feature-number selection.",
        "validation_and_performance": "Stratified 70/15/15 development/validation/hold-out design; abstract reports validation AUC 0.8429.",
        "first_pass_relevance_and_cautions": "Applied prediabetes evidence; male-only sample, broad predictor pool, and target-variable definition require audit.",
    },
    "M00657": {
        "setting_and_data_source": "NHANES 2011-2014 physical-activity-monitor component.",
        "participants": "Adults >=18 with HbA1c and complete seven-day monitor data; n=7,532 reported.",
        "outcome_definition_and_hba1c_role": "HbA1c >=6.5% for diabetes; >=5.7% for diabetes-or-prediabetes secondary target; HbA1c is outcome/reference standard.",
        "candidate_predictors": "Age plus 22 engineered physical-activity-monitor signal features.",
        "missing_data_handling": "Complete-monitor and HbA1c eligibility; only high-quality monitoring hours included; no MI/IPW comparison.",
        "model_development": "Logistic regression and XGBoost.",
        "validation_and_performance": "Train/test workflow, cross-validation for feature thresholds; article reports test ROC-AUC values.",
        "first_pass_relevance_and_cautions": "Direct at-home screening analogue; selection on complete monitor data limits coverage/generalizability.",
    },
    "M00659": {
        "setting_and_data_source": "NHANES 2007-2016 pooled cycles.",
        "participants": "Men and non-pregnant women >=20; n=16,429.",
        "outcome_definition_and_hba1c_role": "Undiagnosed T2D: no diagnosis plus HbA1c >=6.5%, FPG >=126 mg/dL, or 2-hour OGTT >=200 mg/dL; HbA1c is one reference-standard component.",
        "candidate_predictors": "139 nutritional/dietary, behavioural, socioeconomic, and demographic predictors; serum biomarkers excluded for scalable screening.",
        "missing_data_handling": "Variables >=30% missing removed; remaining values MICE-imputed with variable-type-specific models.",
        "model_development": "Logistic regression, ANN, and random forest, each with original/oversampling/ROSE/SMOTE variants.",
        "validation_and_performance": "2007-2012 development/internal split; 2013-2016 temporal validation; AUROC and threshold metrics plus modified ADA risk-test benchmark.",
        "first_pass_relevance_and_cautions": "Strong direct NHANES/HbA1c-temporal-validation example; assess survey design, imputation nesting, and resampling protocol in audit.",
    },
    "M00779": {
        "setting_and_data_source": "NHANES 2015-2020 development; BRFSS 2020-2022 external validation.",
        "participants": "NHANES adults >=18 with complete data n=15,685; BRFSS n=1,285,783.",
        "outcome_definition_and_hba1c_role": "NHANES diabetes includes HbA1c >=6.5%, FPG, diagnosis, or medication; BRFSS validation uses self-reported diagnosis only.",
        "candidate_predictors": "Eight non-biomarker variables common to both datasets.",
        "missing_data_handling": "Complete-information eligibility; no MI/IPW comparison.",
        "model_development": "XGBoost plus baselines and fairness analyses.",
        "validation_and_performance": "Internal validation and large external BRFSS evaluation; reports discrimination and calibration.",
        "first_pass_relevance_and_cautions": "Useful external-validation example; outcome and measurement shift across datasets must not be conflated with pure transportability.",
    },
    "M01276": {
        "setting_and_data_source": "NHANES 1999-2020.",
        "participants": "Adults >=18; final n=23,288 after large missing-MMII exclusion.",
        "outcome_definition_and_hba1c_role": "Prevalent diabetes under article's ADA-based definition; detailed components to be verified; HbA1c role not fully extracted.",
        "candidate_predictors": "Metal-mixture inflammatory index, clinical/demographic/lifestyle predictors; LASSO-selected panel.",
        "missing_data_handling": "Missing MMII caused major exclusions; remaining covariate missingness <5% imputed with predictive mean matching.",
        "model_development": "LASSO nomogram.",
        "validation_and_performance": "10-fold cross-validation, ROC/AUC, calibration, DCA; no temporal/external validation found.",
        "first_pass_relevance_and_cautions": "NHANES diabetes/missingness example; substantial selection due to unavailable exposure merits careful bias assessment.",
    },
    "M01281": {
        "setting_and_data_source": "Chinese health-checkup cohorts: Beijing development/temporal test and Henan external validation.",
        "participants": "Adults with prediabetes; training n=15,228, temporal test n=9,700, external n=2,681.",
        "outcome_definition_and_hba1c_role": "Incident T2DM during follow-up under ADA criteria; HbA1c availability noted as incomplete in limitations.",
        "candidate_predictors": "34 retained candidates, reduced to selected clinical/laboratory variables including FBG, age and BMI.",
        "missing_data_handling": "Variables >40% missing removed; MICE 20 datasets/10 iterations; pooled estimates.",
        "model_development": "Four survival-model candidates with LASSO and cross-validation-based tuning.",
        "validation_and_performance": "Temporal test and geographic external validation; C-index, Brier/calibration, time-dependent AUC, DCA and subgroups.",
        "first_pass_relevance_and_cautions": "Closest prospective/temporal analogue; audit missing-outcome exclusions, predictor timing, and imputation/validation nesting.",
    },
    "M01311": {
        "setting_and_data_source": "Integrated medical-dental EHR.",
        "participants": "People aged 21-89; 5,319 cases and 36,224 controls reported before validation partitioning.",
        "outcome_definition_and_hba1c_role": "High-risk diabetes classification from EHR diagnosis coding; HbA1c is not the stated reference standard.",
        "candidate_predictors": "Medical and dental features after missingness-driven feature deletion/selection.",
        "missing_data_handling": "Features >50% missing and records >30% missing removed; MICE versus PPCA evaluated on artificial MCAR data, PPCA selected; validation data left unimputed.",
        "model_development": "LR, MLP, SVM, and RF with varied case-control ratios.",
        "validation_and_performance": "10-fold training/test procedures plus held-out validation subset; AUC and classification metrics.",
        "first_pass_relevance_and_cautions": "Direct diabetes/missingness example but design is vulnerable to case-control sampling, artificial-MCAR selection, and deployment mismatch.",
    },
    "M01313": {
        "setting_and_data_source": "NHANES 2011-2018 and Northeast China health-examination cohort.",
        "participants": "Adults >=20; NHANES n=15,528 and China n=4,952 after exclusions.",
        "outcome_definition_and_hba1c_role": "T2D: FPG/OGTT/HbA1c >=6.5%/medication in NHANES; China definition reports FPG/HbA1c/diagnosis/medication; HbA1c is outcome component.",
        "candidate_predictors": "Demographics, anthropometrics, cardiometabolic variables, NAFLD, and ALT/AST/GGT.",
        "missing_data_handling": "Missing liver enzymes excluded; predictors >15% missing removed; retained incomplete variables MICE-imputed (10 iterations).",
        "model_development": "Eight ML algorithms with grid search and five-fold tuning.",
        "validation_and_performance": "NHANES 7:3 internal split plus China external validation, then reverse direction; AUC, Brier, calibration, DCA.",
        "first_pass_relevance_and_cautions": "Direct dysglycemia/multiple-imputation/external-validation example; audit whether preprocessing/imputation was fit within development partitions.",
    },
    "M01315": {
        "setting_and_data_source": "China Rich Healthcare Group retrospective health-checkup cohort, with named external validation datasets.",
        "participants": "Adults >=20; final n=211,833 after exclusions.",
        "outcome_definition_and_hba1c_role": "Incident IFG, FPG 6.1-6.9 mmol/L; HbA1c not the stated outcome definition.",
        "candidate_predictors": "Baseline demographics, lifestyle, family history, anthropometrics, blood pressure, FPG and laboratory measures.",
        "missing_data_handling": "Participants lacking key baseline data/FPG excluded; no MI/IPW stated in accessible methods.",
        "model_development": "Full, stepwise, MFP and LASSO logistic risk models/nomograms.",
        "validation_and_performance": "Random development/validation split plus reported Shunde Hospital and NHANES validation; AUROC and calibration methods reported.",
        "first_pass_relevance_and_cautions": "Prospective IFG analogue; audit external outcome harmonisation and impact of complete-data eligibility.",
    },
    "M01376": {
        "setting_and_data_source": "WHO SAGE/STEPS, LASI, and IFLS adult surveys across LMICs.",
        "participants": "Adults >=18 from multiple countries; country-specific samples require table-level verification.",
        "outcome_definition_and_hba1c_role": "Diagnosed diabetes, mainly self-report; HbA1c is not the stated outcome reference standard.",
        "candidate_predictors": "Biomarkers and anthropometric indices, including FPG/TyG-type measures.",
        "missing_data_handling": "Covariate missingness imputed; source-level audit needed for imputation model and count.",
        "model_development": "Country-specific LASSO-based models with class-balancing procedures.",
        "validation_and_performance": "80/20 train/test splits and cross-validation; accuracy, sensitivity, specificity and other detection measures reported.",
        "first_pass_relevance_and_cautions": "Relevant adult diabetes prediction/missingness context; heterogenous self-report outcomes and survey methods limit direct transportability.",
    },
    "M01272": {
        "setting_and_data_source": "NHANES 1999-2020.",
        "participants": "Adults >=18; 1999-2010 development and 2011-2020 temporal validation; total analytic n=28,577.",
        "outcome_definition_and_hba1c_role": "HOMA-IR >=2.73 from fasting glucose and insulin; HbA1c not the outcome.",
        "candidate_predictors": "Routine clinical variables; final optimal subset includes HDL, LDL, albumin, globulin, glucose, BMI and waist (per article summary).",
        "missing_data_handling": "Multiple imputation for missing variables; no CCA/IPW comparator.",
        "model_development": "Optimal-subset and full logistic regression models.",
        "validation_and_performance": "Later NHANES cycles for temporal validation; AUC, Brier, calibration and DCA reported.",
        "first_pass_relevance_and_cautions": "Closely related glycemic-outcome analogue; outcome construction incorporates glucose, so circularity/predictor overlap must be appraised.",
    },
}


PROBAST: dict[str, dict[str, str]] = {
    "M00656": {
        "participants": "unclear",
        "predictors": "high",
        "outcome": "unclear",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "high",
        "applicability_predictors": "high",
        "applicability_outcome": "unclear",
        "rationale": "Male-only survey subset; very broad predictor set and outcome-source variable need leakage audit; high-missingness columns removed before random split; target coding not clinically restated.",
    },
    "M00657": {
        "participants": "high",
        "predictors": "low",
        "outcome": "low",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "unclear",
        "applicability_predictors": "high",
        "applicability_outcome": "low",
        "rationale": "Complete seven-day monitor/HbA1c selection may restrict deployment coverage; age/PAM predictors are plausibly pre-outcome and HbA1c target is clear; random-split/feature-threshold process needs leakage check.",
    },
    "M00659": {
        "participants": "unclear",
        "predictors": "low",
        "outcome": "low",
        "analysis": "unclear",
        "overall_risk_of_bias": "unclear",
        "applicability_participants": "low",
        "applicability_predictors": "low",
        "applicability_outcome": "low",
        "rationale": "Clear adult NHANES outcome and temporal validation; audit needs to verify survey-design handling, imputation/resampling nesting, and the effect of excluding high-missingness variables.",
    },
    "M00779": {
        "participants": "high",
        "predictors": "low",
        "outcome": "high",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "low",
        "applicability_predictors": "low",
        "applicability_outcome": "high",
        "rationale": "Development requires complete records; external BRFSS outcome is self-reported whereas NHANES outcome includes laboratory criteria; this is a substantial outcome/measurement shift and analysis needs careful interpretation.",
    },
    "M01276": {
        "participants": "high",
        "predictors": "unclear",
        "outcome": "unclear",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "low",
        "applicability_predictors": "high",
        "applicability_outcome": "unclear",
        "rationale": "A very large proportion was excluded for unavailable metal-mixture data; model is cross-sectional with internal cross-validation only; detailed diabetes case definition/predictor timing require audit.",
    },
    "M01281": {
        "participants": "unclear",
        "predictors": "low",
        "outcome": "unclear",
        "analysis": "unclear",
        "overall_risk_of_bias": "unclear",
        "applicability_participants": "high",
        "applicability_predictors": "unclear",
        "applicability_outcome": "low",
        "rationale": "Strengths are temporal and geographic validation plus MICE; audit needs to assess exclusion for unavailable follow-up glycemic data, clinic-population applicability, and whether imputation/model selection were fully nested.",
    },
    "M01311": {
        "participants": "high",
        "predictors": "high",
        "outcome": "unclear",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "high",
        "applicability_predictors": "high",
        "applicability_outcome": "unclear",
        "rationale": "EHR case-control design, substantial feature/record deletion, artificial MCAR imputation comparison, and no validation-set imputation create selection and deployment-risk concerns.",
    },
    "M01313": {
        "participants": "unclear",
        "predictors": "unclear",
        "outcome": "low",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "unclear",
        "applicability_predictors": "high",
        "applicability_outcome": "low",
        "rationale": "Outcome is explicit and bidirectional validation is a strength; missing liver enzymes/predictors are excluded and preprocessing appears described before split, requiring an audit for leakage and applicability of liver-enzyme predictors.",
    },
    "M01315": {
        "participants": "unclear",
        "predictors": "low",
        "outcome": "low",
        "analysis": "unclear",
        "overall_risk_of_bias": "unclear",
        "applicability_participants": "high",
        "applicability_predictors": "unclear",
        "applicability_outcome": "unclear",
        "rationale": "Large longitudinal cohort and incident-IFG outcome are strengths; complete-baseline eligibility and named external validations need source-level verification, including outcome harmonisation with NHANES.",
    },
    "M01376": {
        "participants": "high",
        "predictors": "unclear",
        "outcome": "high",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "high",
        "applicability_predictors": "high",
        "applicability_outcome": "high",
        "rationale": "Heterogeneous surveys/countries and self-reported diabetes outcomes are not directly comparable with HbA1c-based NHANES screening; imputation/reporting and validation details need audit.",
    },
    "M01272": {
        "participants": "unclear",
        "predictors": "high",
        "outcome": "high",
        "analysis": "high",
        "overall_risk_of_bias": "high",
        "applicability_participants": "low",
        "applicability_predictors": "high",
        "applicability_outcome": "high",
        "rationale": "The HOMA-IR outcome is constructed from fasting glucose/insulin while glucose appears among model predictors, creating a circularity/measurement-overlap concern; it is retained only as a closely related glycemic-outcome analogue.",
    },
}


METHODS: dict[str, dict[str, str]] = {
    "M00898": {
        "method_family": "Feature-selection imputation versus MICE/complete-case concepts.",
        "comparators_and_assumptions": "CCA discussed; MICE variants compared in an empirical healthcare prediction setting; missing-mechanism limitations acknowledged.",
        "prediction_context": "Infant mortality prediction.",
        "performance_or_validation_focus": "Prediction performance after imputation; feature-selection criterion intended to reduce biased imputation.",
        "transferability_note": "Transferable for recognising that imputation-feature choice can affect downstream prediction; not a dysglycemia study.",
    },
    "M01073": {
        "method_family": "MICE-style multiple imputation with longitudinal GEE prediction ensemble.",
        "comparators_and_assumptions": "MI applied to training data; observed test data used to avoid test-time imputation contamination; MAR assumption stated.",
        "prediction_context": "Smartphone-based longitudinal multiple-sclerosis severity prediction.",
        "performance_or_validation_focus": "Out-of-sample prediction, LOOCV and 1,000 bootstrap experiments; imputation-number sensitivity.",
        "transferability_note": "Useful distinction between development-time MI and prediction-time missingness/coverage.",
    },
    "M01183": {
        "method_family": "Chained-equation-derived single-centre imputation in mortality ML.",
        "comparators_and_assumptions": "High-missingness features removed; chained imputation then aggregation; no clean CCA-vs-MI causal comparison.",
        "prediction_context": "ICU mortality prediction.",
        "performance_or_validation_focus": "5-fold CV and hold-out classification metrics.",
        "transferability_note": "Use as limited workflow analogue; custom SICE aggregation is not standard MI pooling.",
    },
    "M01184": {
        "method_family": "MICE, simple/KNN, and autoencoder imputation.",
        "comparators_and_assumptions": "Compares methods under MCAR/MAR/MNAR-style simulations and in an EHR cohort.",
        "prediction_context": "CKD rapid-decline prediction.",
        "performance_or_validation_focus": "Downstream PR-AUC/ROC-AUC/calibration and imputation-error metrics.",
        "transferability_note": "Directly useful for the proposition that imputation quality and predictive performance need separate evaluation.",
    },
    "M01314": {
        "method_family": "MICE and three other imputation approaches integrated with ML pipeline choices.",
        "comparators_and_assumptions": "Four imputation, three resampling, and three feature-selection techniques; joint changes confound isolated causal attribution.",
        "prediction_context": "Cardiovascular disease classification.",
        "performance_or_validation_focus": "10-fold cross-validation classification performance.",
        "transferability_note": "A pipeline interaction analogue, not a clean estimate of MICE effect.",
    },
    "M01443": {
        "method_family": "Multiple imputation, cross-validation, and pooling strategy for prediction rules.",
        "comparators_and_assumptions": "Prediction averaging versus Rubin-style coefficient pooling; outcome-withheld validation folds.",
        "prediction_context": "Binary/prognostic prediction examples and simulation.",
        "performance_or_validation_focus": "Calibration, prediction variation, cross-validated accuracy/Brier-type measures.",
        "transferability_note": "Core methodological guidance for nesting imputation within resampling and defining deployment predictions.",
    },
    "M01444": {
        "method_family": "LASSO with MICE and bootstrap validation.",
        "comparators_and_assumptions": "Different ways to embed MI in lasso model construction/validation; 10 imputed datasets.",
        "prediction_context": "Clinical prognostic model example and simulation.",
        "performance_or_validation_focus": "Optimism, MSE/discrimination/calibration, bootstrap validation.",
        "transferability_note": "Core guidance to repeat all relevant modelling steps inside validation resamples.",
    },
    "M01445": {
        "method_family": "Fractional-polynomial model building with MI versus complete records.",
        "comparators_and_assumptions": "MAR and imputation/analysis-model compatibility; simulations plus trauma example.",
        "prediction_context": "Prognostic prediction.",
        "performance_or_validation_focus": "Model-selection error/power and external validation illustration.",
        "transferability_note": "Relevant where nonlinear terms/interactions are considered after MI.",
    },
    "M01452": {
        "method_family": "Three LASSO-with-MI implementation strategies.",
        "comparators_and_assumptions": "Listwise deletion background; separate, stacked, and MI-LASSO approaches with MAR caveats.",
        "prediction_context": "Depression-severity predictive example.",
        "performance_or_validation_focus": "Training/test and 10-fold CV discussion; model-selection/pooling behaviour.",
        "transferability_note": "Useful implementation tutorial, but a single applied example does not establish a universal best method.",
    },
    "M01458": {
        "method_family": "Interaction-model development with MI versus CCA.",
        "comparators_and_assumptions": "Multivariate-normal/FCS MI strategies compared to complete-case model; MAR and compatibility discussed.",
        "prediction_context": "Ordinal clinical prediction/model development.",
        "performance_or_validation_focus": "Selected terms/models under imputed versus complete data.",
        "transferability_note": "Useful for interaction/selection decisions, not direct temporal-screening evidence.",
    },
    "M01469": {
        "method_family": "MI-aware lasso/backward model-selection strategies.",
        "comparators_and_assumptions": "MICE under MAR; bootstrap and original-imputed-data selection strategies; penalty/recalibration options.",
        "prediction_context": "Binary prognostic model simulation and clinical example.",
        "performance_or_validation_focus": "AUC, Brier, external simulation and enhanced bootstrap validation.",
        "transferability_note": "Core model-selection evidence for MI-based prediction models.",
    },
    "M01477": {
        "method_family": "Bayesian Dirichlet-process mixture joint model for incomplete predictors.",
        "comparators_and_assumptions": "Addresses MCAR/MAR; contrasts practical limits of CCA/MICE at prediction time rather than estimating an IPW effect.",
        "prediction_context": "T2D treatment-response/counterfactual prediction.",
        "performance_or_validation_focus": "Development/validation datasets and prediction uncertainty with missing predictors.",
        "transferability_note": "Direct diabetes missing-predictor/deployment evidence, but treatment-selection setting differs from screening.",
    },
    "M01522": {
        "method_family": "Real-time mean imputation versus joint-modelling imputation.",
        "comparators_and_assumptions": "Prediction-time predictor missingness; uses local/external imputation-model scenarios and supplementary MICE preparation.",
        "prediction_context": "Cardiovascular absolute-risk prediction.",
        "performance_or_validation_focus": "LOOCV/separate-cohort simulations; C-statistic, calibration and DCA.",
        "transferability_note": "Core deployment-focused analogue; reinforces that an imputation model must be transportable too.",
    },
    "M01533": {
        "method_family": "MICE plus penalized Cox prognostic modelling.",
        "comparators_and_assumptions": "MICE/Rubin pooling; complete-case subset reported; no full CCA-vs-MI experiment.",
        "prediction_context": "Overall-survival prognosis.",
        "performance_or_validation_focus": "Bootstrap internal and external validation with imputation included.",
        "transferability_note": "Useful end-to-end exemplar for nesting MI in survival-model validation.",
    },
    "M01546": {
        "method_family": "Real-time joint-modelling imputation implementation/acceptability.",
        "comparators_and_assumptions": "Focuses on clinician acceptance and uncertainty communication rather than comparative model performance.",
        "prediction_context": "Cardiovascular clinical decision support.",
        "performance_or_validation_focus": "Vignette-based clinical realism, comfort, and added-value ratings.",
        "transferability_note": "Important implementation boundary: technically valid imputation may not be accepted for treatment decisions.",
    },
    "M00694": {
        "method_family": "CCA, single/multiple imputation, bootstrap imputation, and post-selection model averaging.",
        "comparators_and_assumptions": "Simulation compares CCA and imputation-selection estimators; prediction application uses risk-model development/validation.",
        "prediction_context": "Colorectal neoplasia risk prediction.",
        "performance_or_validation_focus": "MSE, confidence intervals, model selection, independent validation application.",
        "transferability_note": "Useful for selection uncertainty; some conclusions target inference rather than solely individual prediction.",
    },
}


def build_ledger(
    extraction_rows: list[dict[str, str]], retrieval_by_id: dict[str, dict[str, str]]
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for extracted in extraction_rows:
        record_id = extracted["screening_record_id"]
        if record_id not in ASSESSMENTS:
            raise ValueError(f"No manual assessment declared for {record_id}")
        retrieval = retrieval_by_id[record_id]
        annotation = ASSESSMENTS[record_id]
        rows.append(
            {
                "screening_record_id": record_id,
                "priority_tier": extracted["priority_tier"],
                "screening_batch": extracted["screening_batch"],
                "source_databases": retrieval["source_databases"],
                "search_ids": retrieval["search_ids"],
                "title": extracted["title"],
                "authors": retrieval["authors"],
                "year": retrieval["year"],
                "journal": retrieval["journal"],
                "doi": extracted["doi"],
                "pmid": extracted["pmid"],
                "retrieval_status": extracted["retrieval_status"],
                "verified_full_text_type": extracted["verified_full_text_type"],
                "source_full_text_file": extracted["source_full_text_file"],
                "source_full_text_sha256": extracted["source_full_text_sha256"],
                "legal_basis": extracted["legal_basis"],
                "license": extracted["license"],
                "extracted_text_file": extracted["extracted_text_file"],
                "extracted_character_count": extracted["extracted_character_count"],
                **annotation,
                "assessment_date": REVIEW_DATE,
                "assessed_by": AUDITOR,
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def build_unresolved_access_ledger(
    retrieval_rows: list[dict[str, str]], assessed_ids: set[str]
) -> list[dict[str, str]]:
    verified_statuses = {
        "legal_full_text_available_from_prior_run",
        "legal_full_text_downloaded",
    }
    rows: list[dict[str, str]] = []
    for item in retrieval_rows:
        if item["retrieval_status"] in verified_statuses:
            if item["screening_record_id"] not in assessed_ids:
                raise ValueError(
                    "Verified retrieval item absent from extraction assessment: "
                    f"{item['screening_record_id']}"
                )
            continue
        status = item["retrieval_status"]
        if status == "legal_full_text_candidate_not_verified":
            access_reason = (
                "A provenance-vetted public candidate did not pass PDF/XML validation; "
                "this is not an exclusion."
            )
        elif status == "no_additional_legal_full_text_identified":
            access_reason = (
                "No usable full text was identified through permitted OpenAlex OA, declared "
                "repository-PDF, or official PMC dataset routes; this is not an exclusion."
            )
        else:
            raise ValueError(f"Unexpected nonverified retrieval status: {status}")
        rows.append(
            {
                "retrieval_order": item["retrieval_order"],
                "screening_record_id": item["screening_record_id"],
                "priority_tier": item["priority_tier"],
                "screening_batch": item["screening_batch"],
                "source_databases": item["source_databases"],
                "search_ids": item["search_ids"],
                "title": item["title"],
                "authors": item["authors"],
                "year": item["year"],
                "journal": item["journal"],
                "doi": item["doi"],
                "pmid": item["pmid"],
                "title_abstract_decision": item["assistant_decision"],
                "retrieval_status": status,
                "legal_pdf_candidates_discovered": item["legal_pdf_candidates_discovered"],
                "legal_xml_candidates_discovered": item["legal_xml_candidates_discovered"],
                "legal_download_attempts": item["legal_download_attempts"],
                "access_disposition": "unresolved_access",
                "eligibility_disposition": "not_assessed_no_verified_full_text",
                "access_reason": access_reason,
                "permitted_routes_checked": (
                    "OpenAlex OA locations; declared repository PDF links; official PMC "
                    "ESearch-to-Cloud-S3 Article Dataset pipeline"
                ),
                "next_action": (
                    "Keep unresolved. Consider lawful library-mediated access only if authorised; "
                    "do not reclassify as excluded solely for access."
                ),
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def build_charms_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        record_id = row["screening_record_id"]
        if row["provisional_full_text_decision"] != "include_applied":
            continue
        if record_id not in CHARMS:
            raise ValueError(f"Missing CHARMS mapping for {record_id}")
        rows.append(
            {
                "screening_record_id": record_id,
                "citation": f"{row['authors']} ({row['year']}). {row['title']}. {row['journal']}.",
                "doi": row["doi"],
                **CHARMS[record_id],
                "source_evidence": row["full_text_evidence_location"],
                "extraction_status": "first_pass_provisional",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def build_probast_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        record_id = row["screening_record_id"]
        if row["provisional_full_text_decision"] != "include_applied":
            continue
        if record_id not in PROBAST:
            raise ValueError(f"Missing PROBAST mapping for {record_id}")
        rows.append(
            {
                "screening_record_id": record_id,
                "title": row["title"],
                "doi": row["doi"],
                **PROBAST[record_id],
                "appraisal_scope": "PROBAST-style first-pass signalling, not a final validated appraisal",
                "evidence_location": row["full_text_evidence_location"],
                "appraised_by": AUDITOR,
                "appraisal_date": REVIEW_DATE,
                "is_final_appraisal": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def build_methods_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        record_id = row["screening_record_id"]
        if row["provisional_full_text_decision"] != "include_methodological":
            continue
        if record_id not in METHODS:
            raise ValueError(f"Missing methodological mapping for {record_id}")
        rows.append(
            {
                "screening_record_id": record_id,
                "citation": f"{row['authors']} ({row['year']}). {row['title']}. {row['journal']}.",
                "doi": row["doi"],
                **METHODS[record_id],
                "source_evidence": row["full_text_evidence_location"],
                "extraction_status": "first_pass_provisional",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def build_audit_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        rows.append(
            {
                "screening_record_id": row["screening_record_id"],
                "priority_tier": row["priority_tier"],
                "title": row["title"],
                "provisional_full_text_decision": row["provisional_full_text_decision"],
                "reason_code": row["reason_code"],
                "provisional_reason": row["provisional_reason"],
                "source_evidence_location": row["full_text_evidence_location"],
                "supervisor_decision": "",
                "supervisor_reason_or_override": "",
                "supervisor_initials": "",
                "audit_date": "",
                "allowed_supervisor_decisions": "confirm | override | needs_discussion",
                "audit_status": "pending",
            }
        )
    return rows


def build_prisma_rows(
    ledger_rows: list[dict[str, str]], unresolved_access_rows: list[dict[str, str]]
) -> list[dict[str, str]]:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    retrieval_status = Counter(row["retrieval_status"] for row in unresolved_access_rows)
    return [
        {
            "stage": "identification",
            "scope": "PubMed raw search results",
            "count": "712",
            "status": "historical, immutable export",
            "interpretation_boundary": "Includes 60 duplicate PubMed search hits; not a cross-source unique-record count.",
        },
        {
            "stage": "identification",
            "scope": "Scopus raw search results (S01+S02)",
            "count": "352",
            "status": "archived raw export",
            "interpretation_boundary": "43 + 309 records.",
        },
        {
            "stage": "identification",
            "scope": "IEEE Xplore raw search results (I01+I02)",
            "count": "516",
            "status": "archived raw export",
            "interpretation_boundary": "31 + 485 records.",
        },
        {
            "stage": "identification",
            "scope": "OpenAlex archived records (O01+O02+O03)",
            "count": "379",
            "status": "archived raw export",
            "interpretation_boundary": "127 + 52 + 200 archived records.",
        },
        {
            "stage": "identification_boundary",
            "scope": "OpenAlex O03 reported but unarchived records",
            "count": "23",
            "status": "not acquired, not deduplicated, not screened",
            "interpretation_boundary": "Documented 200-record retrieval cap; not an exclusion or zero-result claim.",
        },
        {
            "stage": "deduplication",
            "scope": "Cross-source input after within-PubMed PMID deduplication",
            "count": "1899",
            "status": "derived input",
            "interpretation_boundary": "652 PubMed unique records plus 1,247 archived external source records.",
        },
        {
            "stage": "deduplication",
            "scope": "Canonical groups after deterministic DOI merging and manual duplicate review",
            "count": "1611",
            "status": "provisional pending duplicate-decision audit",
            "interpretation_boundary": "Initial deterministic grouping yielded 1,620; manual review reduced nine more groups. One duplicate audit conflict remains flagged elsewhere.",
        },
        {
            "stage": "screening",
            "scope": "External title/abstract records screened",
            "count": "959",
            "status": "assisted first pass; pending audit",
            "interpretation_boundary": "250 full-text review, 314 background only, 395 excluded; none are final decisions.",
        },
        {
            "stage": "screening",
            "scope": "Inherited PubMed canonical groups",
            "count": "652",
            "status": "historical assisted screening/full-text ledger",
            "interpretation_boundary": "385 background-only, 154 exclude, 109 provisional include, 4 access-unresolved; not re-adjudicated by this package.",
        },
        {
            "stage": "retrieval",
            "scope": "External candidates for full-text review",
            "count": "250",
            "status": "legal retrieval complete",
            "interpretation_boundary": "Title/abstract full-text-review queue; not an inclusion count.",
        },
        {
            "stage": "retrieval",
            "scope": "Verified legal full texts extracted and provisionally assessed",
            "count": str(len(ledger_rows)),
            "status": "agent first-pass assessment; pending audit",
            "interpretation_boundary": "9 prior verified files plus 48 newly downloaded verified PDF/XML files.",
        },
        {
            "stage": "retrieval",
            "scope": "External candidates unresolved because legal full text was unavailable/unverified",
            "count": str(len(unresolved_access_rows)),
            "status": "unresolved access, not excluded",
            "interpretation_boundary": f"{retrieval_status['legal_full_text_candidate_not_verified']} candidate-not-verified plus {retrieval_status['no_additional_legal_full_text_identified']} no-additional-legal-full-text records.",
        },
        {
            "stage": "eligibility",
            "scope": "External verified full texts provisionally included: applied stream",
            "count": str(decisions["include_applied"]),
            "status": "not final",
            "interpretation_boundary": "Subject to source-level and supervisor audit; do not call final included studies.",
        },
        {
            "stage": "eligibility",
            "scope": "External verified full texts provisionally included: methodological stream",
            "count": str(decisions["include_methodological"]),
            "status": "not final",
            "interpretation_boundary": "Subject to source-level and supervisor audit; methodological stream is not PROBAST-appraised.",
        },
        {
            "stage": "eligibility",
            "scope": "External verified full texts unresolved eligibility",
            "count": str(decisions["unresolved_eligibility"]),
            "status": "needs audit/clarification",
            "interpretation_boundary": "Full text is available, but population, outcome, duplicate, or publication-status criteria could not be safely resolved.",
        },
        {
            "stage": "eligibility",
            "scope": "External verified full texts retained background only",
            "count": str(decisions["background_only"]),
            "status": "not final",
            "interpretation_boundary": "Contextual/methodological analogue, not primary evidence under current criteria.",
        },
        {
            "stage": "eligibility",
            "scope": "External verified full texts provisionally excluded",
            "count": str(decisions["exclude"]),
            "status": "not final",
            "interpretation_boundary": "Explicit full-text reason is in the eligibility ledger; supervisor may override.",
        },
    ]


def markdown_report(
    ledger_rows: list[dict[str, str]],
    unresolved_access_rows: list[dict[str, str]],
    charms_rows: list[dict[str, str]],
    methods_rows: list[dict[str, str]],
    probast_rows: list[dict[str, str]],
) -> str:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    access = Counter(row["retrieval_status"] for row in unresolved_access_rows)
    return f"""# Provisional Full-Text Eligibility Review

**Run:** `{RUN_ID}`  
**Date:** {REVIEW_DATE}  
**Status:** {REVIEW_STATUS}

## Non-finality and audit boundary

This is an agent first-pass assessment of **57 verified legal full texts**. It is
not an independent second review, does not replace the pending supervisor audit,
and must not be reported as final eligibility, final inclusion, final PROBAST, or
final PRISMA. The package does not modify source exports, prior PubMed ledgers,
the legal retrieval ledger, or extracted source texts.

## Results of this provisional external full-text assessment

| Decision | Records |
| --- | ---: |
| `include_applied` | {decisions['include_applied']} |
| `include_methodological` | {decisions['include_methodological']} |
| `unresolved_eligibility` | {decisions['unresolved_eligibility']} |
| `background_only` | {decisions['background_only']} |
| `exclude` | {decisions['exclude']} |
| **Verified legal full texts assessed** | **{len(ledger_rows)}** |

`unresolved_eligibility` means the text was available but did not allow a safe
first-pass conclusion on an eligibility-critical issue (for example, adult
population, outcome construction, duplicate report, or preprint status). It is
not an access failure and is not an exclusion.

## Unresolved access

| Retrieval status | Records | Disposition |
| --- | ---: | --- |
| `legal_full_text_candidate_not_verified` | {access['legal_full_text_candidate_not_verified']} | unresolved access, not excluded |
| `no_additional_legal_full_text_identified` | {access['no_additional_legal_full_text_identified']} | unresolved access, not excluded |
| **Total** | **{len(unresolved_access_rows)}** | **no eligibility conclusion** |

Only permitted routes were used upstream: OpenAlex locations marked OA,
OpenAlex-identified repositories with a declared PDF, and the official
PMC ESearch-to-Cloud-S3 Article Dataset pipeline. No credentials, paywall
bypass, publisher scraping, or unvetted PDF links were used.

## Derived artifacts

- `provisional_full_text_eligibility_ledger.csv` — all 57 document-level
  decisions, source hashes, reasons, and text anchors.
- `unresolved_access_ledger.csv` — all 193 candidates without a verified legal
  full text; none is called excluded.
- `provisional_applied_charms_matrix.csv` — first-pass CHARMS-style extraction
  for {len(charms_rows)} provisional applied studies.
- `provisional_methodological_evidence_matrix.csv` — first-pass methodological
  extraction for {len(methods_rows)} provisional methodological studies.
- `provisional_probast_appraisal.csv` — first-pass PROBAST-style signals for
  {len(probast_rows)} provisional applied studies, not final ratings.
- `supervisor_full_text_audit_sheet.csv` — every full-text decision in a
  confirm/override/needs-discussion format.
- `prisma_2020_provisional_accounting.csv` — transparent accounting, including
  the 23 unarchived OpenAlex O03 hits as a retrieval-cap boundary.

## Audit priorities

1. Resolve the seven `unresolved_eligibility` records before any final inclusion
   count is stated.
2. Verify all source-level outcome/predictor timing and deployment assumptions
   for the provisional applied studies, especially rows signalled as high or
   unclear in the PROBAST-style file.
3. Reconcile this package with the pending audit of 959 external title/abstract
   decisions and the documented manual duplicate review. Any override must be
   a new revision artifact, never an edit of protected source ledgers.
4. Keep all 193 access-limited records unresolved unless lawful full text becomes
   available and is assessed.
"""


def narrative_synthesis(
    ledger_rows: list[dict[str, str]],
    unresolved_access_rows: list[dict[str, str]],
) -> str:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    return f"""# Provisional Narrative Synthesis — External Verified Full Texts

**Scope:** This synthesis covers only the `{len(ledger_rows)}` externally
identified records with verified legal full text that underwent an agent
first-pass assessment in `{RUN_ID}`. It is not a final systematic-review
synthesis and does not re-adjudicate the historical PubMed ledger.

## Status boundary

- `{decisions['include_applied']}` applied and `{decisions['include_methodological']}`
  methodological records are **provisional** includes, pending supervisor audit.
- `{decisions['unresolved_eligibility']}` full texts remain eligibility-unresolved;
  `{len(unresolved_access_rows)}` additional external candidates remain unresolved
  because legal full text was unavailable or could not be validated.
- The `23` OpenAlex O03 hits beyond the archived 200-record cap remain unacquired,
  undeduplicated, and unscreened. They must not be presented as excluded.

## Applied-stream observations (provisional)

1. **Most models are diagnostic/cross-sectional rather than temporal screening
   models.** The assessed subset contains NHANES and survey-based classifiers
   for prevalent or undiagnosed diabetes/prediabetes (for example M00657,
   M00659, M00779, M01276, M01313) alongside prospective/incident outcomes
   (M01281 and M01315). The latter are more comparable to a temporal prediction
   aim, but they are different populations and outcomes.
2. **HbA1c commonly appears as an outcome/reference component, not a shared
   deployment strategy.** M00657 defines targets directly with HbA1c; M00659,
   M00779, and M01313 include HbA1c among diagnostic criteria. This does not
   establish comparability of predictor panels, target-time windows, or clinical
   intended use.
3. **Missing-data handling is heterogeneous and often selection-based.** Examples
   include complete-monitor/complete-record eligibility (M00657, M00779),
   exclusion of high-missingness variables or records (M00656, M00659, M01276,
   M01311, M01313, M01315), MICE (M00659, M01281, M01313, M01272), and predictive
   mean matching (M01276). The methods differ in target population retained and
   cannot be treated as exchangeable estimates of a missing-data effect.
4. **Validation is uneven.** M00659 has later-cycle NHANES validation; M01281 has
   temporal and geographic validation; M01313 reports bidirectional NHANES/China
   validation; M01272 uses later NHANES cycles. Other studies use random split or
   cross-validation only. M00779's external dataset also changes outcome
   ascertainment, so it is a distribution/measurement-shift example rather than
   a clean matched-outcome transportability test.

## Methodological-stream observations (provisional)

1. **MI must be integrated with model development and validation.** M01443,
   M01444, M01445, M01452, M01458, M01469, and M01533 specifically show why
   pooling, variable selection, interactions, and resampling cannot be handled
   as a simple post-processing step.
2. **Prediction-time missingness is distinct from development-time missingness.**
   M01477 and M01522 focus on producing predictions for new people with missing
   predictors; M01546 adds evidence that practical acceptability and uncertainty
   communication constrain implementation even when a method is technically
   feasible.
3. **No universal method is established by this subset.** The methodological
   records differ in disease setting, missingness mechanism, model class,
   comparators, and evaluation metric. They support prespecified, scenario-based
   comparisons rather than a blanket claim that MI, CCA, IPW, or a machine-learning
   imputer is universally superior.

## Provisional thesis-relevant gap statement

Within the **assessed external provisional subset only**, no study was identified
that simultaneously and directly compares CCA, MI, and IPW for an adult
NHANES-like, HbA1c-defined dysglycemia screening model under temporal
validation while reporting both performance and retained prediction coverage.
This is a scoped observation, **not a final absence claim**: it remains subject
to the 193 unresolved-access candidates, seven eligibility-unresolved full texts,
unarchived O03 records, citation chaining, and the pending supervisor audit.

## Design implications to verify in the thesis protocol

- Predefine the target outcome, index/feature time, and the role of HbA1c so
  diagnostic reference tests never enter the predictor panel by accident.
- Report the missingness amount/pattern and the population retained by CCA,
  MI, IPW, and any reduced-panel strategy; retained coverage is a deployment
  quantity, not merely a preprocessing detail.
- Fit imputation, variable selection, tuning, and weighting within the relevant
  development/resampling unit to avoid leakage.
- Evaluate temporal performance with discrimination, calibration, Brier-type
  measures, threshold utility, uncertainty, and coverage—not AUROC alone.
- Treat any IPW analysis as dependent on a clearly specified observation model,
  positivity/weight diagnostics, and a target estimand; do not infer its value
  from evidence about MI alone.

## Limitations

The appraisal and extraction are agent-generated first passes; they are not
independent double review. Several PDF texts have imperfect extraction/OCR. The
review has no final inclusion set, no final PRISMA flow, no meta-analysis, and no
pooled effect claim. PROBAST-style ratings are signalling assessments only and
must be audited against the source documents and protocol before use in a thesis.
"""


def make_manifest(
    output_dir: Path,
    ledger_rows: list[dict[str, str]],
    unresolved_access_rows: list[dict[str, str]],
) -> dict[str, Any]:
    input_paths = {
        "extraction_ledger": EXTRACTION_DIR / "full_text_extraction_ledger.csv",
        "retrieval_ledger": RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv",
        "extraction_summary": EXTRACTION_DIR / "extraction_summary.json",
        "retrieval_summary": RETRIEVAL_DIR / "retrieval_summary.json",
    }
    files = sorted(path.name for path in output_dir.iterdir() if path.is_file())
    return {
        "run_id": RUN_ID,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "review_date": REVIEW_DATE,
        "status": REVIEW_STATUS,
        "reviewer": AUDITOR,
        "independent_second_reviewer_claimed": False,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "source_input_sha256": {name: sha256(path) for name, path in input_paths.items()},
        "verified_legal_full_texts_assessed": len(ledger_rows),
        "full_text_decision_counts": dict(
            sorted(Counter(row["provisional_full_text_decision"] for row in ledger_rows).items())
        ),
        "unresolved_access_records": len(unresolved_access_rows),
        "unresolved_access_status_counts": dict(
            sorted(Counter(row["retrieval_status"] for row in unresolved_access_rows).items())
        ),
        "outputs": files,
        "output_sha256": {
            filename: sha256(output_dir / filename)
            for filename in files
            if filename != "manifest.json"
        },
        "non_finality": [
            "All external title/abstract decisions remain provisional pending user/supervisor audit.",
            "Full-text eligibility, CHARMS-style extraction, PROBAST-style appraisal, narrative synthesis, and PRISMA accounting are agent provisional artifacts only.",
            "Unresolved legal-access records are not exclusions.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--overwrite-derived",
        action="store_true",
        help="replace an existing derived output directory; never use this on audited user edits",
    )
    args = parser.parse_args()
    output_dir = args.output_dir.resolve()

    if output_dir.exists() and any(output_dir.iterdir()):
        if not args.overwrite_derived:
            raise SystemExit(
                f"Refusing to overwrite non-empty output directory: {output_dir}. "
                "Use --overwrite-derived only for disposable derived outputs."
            )
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)

    extraction_ledger_path = EXTRACTION_DIR / "full_text_extraction_ledger.csv"
    retrieval_ledger_path = RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv"
    extraction_rows = read_csv(extraction_ledger_path)
    retrieval_rows = read_csv(retrieval_ledger_path)
    retrieval_by_id = {row["screening_record_id"]: row for row in retrieval_rows}

    extracted_ids = {row["screening_record_id"] for row in extraction_rows}
    annotation_ids = set(ASSESSMENTS)
    if extracted_ids != annotation_ids:
        missing = sorted(extracted_ids - annotation_ids)
        extra = sorted(annotation_ids - extracted_ids)
        raise ValueError(
            "Assessment mapping does not exactly match extracted-text ledger. "
            f"missing={missing}; extra={extra}"
        )
    if len(extraction_rows) != 57:
        raise ValueError(f"Expected 57 extracted full texts; found {len(extraction_rows)}")
    if set(retrieval_by_id) != {row["screening_record_id"] for row in retrieval_rows}:
        raise ValueError("Duplicate screening_record_id in retrieval ledger")

    ledger_rows = build_ledger(extraction_rows, retrieval_by_id)
    unresolved_access_rows = build_unresolved_access_ledger(retrieval_rows, extracted_ids)
    if len(unresolved_access_rows) != 193:
        raise ValueError(
            f"Expected 193 unresolved-access records; found {len(unresolved_access_rows)}"
        )
    charms_rows = build_charms_rows(ledger_rows)
    methods_rows = build_methods_rows(ledger_rows)
    probast_rows = build_probast_rows(ledger_rows)
    audit_rows = build_audit_rows(ledger_rows)
    prisma_rows = build_prisma_rows(ledger_rows, unresolved_access_rows)

    ledger_fields = list(ledger_rows[0])
    unresolved_fields = list(unresolved_access_rows[0])
    charms_fields = list(charms_rows[0])
    methods_fields = list(methods_rows[0])
    probast_fields = list(probast_rows[0])
    audit_fields = list(audit_rows[0])
    prisma_fields = list(prisma_rows[0])

    write_csv(output_dir / "provisional_full_text_eligibility_ledger.csv", ledger_rows, ledger_fields)
    write_csv(output_dir / "unresolved_access_ledger.csv", unresolved_access_rows, unresolved_fields)
    write_csv(output_dir / "provisional_applied_charms_matrix.csv", charms_rows, charms_fields)
    write_csv(
        output_dir / "provisional_methodological_evidence_matrix.csv", methods_rows, methods_fields
    )
    write_csv(output_dir / "provisional_probast_appraisal.csv", probast_rows, probast_fields)
    write_csv(output_dir / "supervisor_full_text_audit_sheet.csv", audit_rows, audit_fields)
    write_csv(output_dir / "prisma_2020_provisional_accounting.csv", prisma_rows, prisma_fields)
    (output_dir / "README.md").write_text(
        markdown_report(
            ledger_rows, unresolved_access_rows, charms_rows, methods_rows, probast_rows
        ),
        encoding="utf-8",
    )
    (output_dir / "provisional_narrative_synthesis.md").write_text(
        narrative_synthesis(ledger_rows, unresolved_access_rows), encoding="utf-8"
    )

    manifest = make_manifest(output_dir, ledger_rows, unresolved_access_rows)
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"Built {output_dir}")
    print(f"Verified full texts assessed: {len(ledger_rows)}")
    print(f"Unresolved access records: {len(unresolved_access_rows)}")
    print("Decisions:", dict(sorted(Counter(
        row['provisional_full_text_decision'] for row in ledger_rows
    ).items())))


if __name__ == "__main__":
    main()
