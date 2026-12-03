#!/usr/bin/env python3
"""Build derived citation-chain and integrated provisional SLR review artifacts.

The script reads immutable/pre-existing source packages and writes new derived
packages only. It never alters raw exports, historical PubMed records, citation
metadata, legal-retrieval ledgers, extracted text, or the canonical queue.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


REVIEW_DATE = "2026-10-05"
REVIEWER = "GPT-5.6 Terra agent (not an independent second reviewer)"
REVIEW_STATUS = "agent_provisional_full_text_assessment_pending_user_or_supervisor_audit"
CORE_STATUS = "agent_provisional_core_locked_for_bounded_delta_check_pending_user_or_supervisor_audit"
CITATION_RUN_ID = "20261005_citation_chain_provisional_full_text_review"
INTEGRATED_RUN_ID = "20261005_integrated_provisional_review_core"

LITERATURE = ROOT / "docs" / "literature_review"
CITATION_EXTRACTION_DIR = (
    LITERATURE
    / "full_text_screening"
    / "20261004_citation_chain_agent_audited_legal_full_text_extraction"
)
CITATION_RETRIEVAL_DIR = (
    LITERATURE
    / "full_text_retrieval"
    / "20261004_citation_chain_agent_audited_legal_retrieval"
)
EXTERNAL_REVIEW_DIR = (
    LITERATURE
    / "full_text_screening"
    / "20261004_cross_source_provisional_full_text_review"
)
HISTORICAL_PUBMED_LOG = LITERATURE / "full_text_screening_log.csv"
PUBMED_QUEUE = LITERATURE / "pubmed_screening_queue_20260909_initial_title_abstract_screened.csv"
INITIAL_CITATION_DIR = (
    LITERATURE
    / "citation_chaining"
    / "20261004_limited_provisional_openalex_citation_chaining"
)
DEFAULT_CITATION_OUTPUT = LITERATURE / "full_text_screening" / CITATION_RUN_ID
DEFAULT_INTEGRATED_OUTPUT = LITERATURE / "full_text_screening" / INTEGRATED_RUN_ID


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


def assess(
    decision: str,
    stream: str,
    code: str,
    rationale: str,
    evidence: str,
    population: str,
    outcome: str,
    missingness: str,
    model: str,
    *,
    next_action: str = "Supervisor/user audit of the provisional decision.",
    publication: str = "Peer-reviewed journal article; verify bibliographic metadata during audit.",
    probast: str = "no",
    related: str = "",
) -> dict[str, str]:
    return {
        "provisional_full_text_decision": decision,
        "evidence_stream": stream,
        "reason_code": code,
        "provisional_reason": rationale,
        "full_text_evidence_location": evidence,
        "population_or_data_source": population,
        "outcome": outcome,
        "missing_predictor_strategy": missingness,
        "model_and_validation": model,
        "next_action": next_action,
        "publication_status_note": publication,
        "probast_candidate": probast,
        "related_record": related,
    }


# Source-anchored first-pass annotations. These are deliberately declared in
# one auditable mapping and are never written back to source retrieval/text logs.
ASSESSMENTS: dict[str, dict[str, str]] = {}

ASSESSMENTS.update(
    {
        "C0035": assess(
            "include_methodological",
            "methodological",
            "multiple_imputation_bootstrap_variable_selection_prognostic_model",
            "Original prognostic-model study directly evaluates multiple imputation, bootstrapping, and their combination for variable selection, discrimination, and calibration with incomplete data.",
            "C0035 extracted text lines 25-45 (objective/results), 224-250 (MI/bootstrap procedures), and 261-291 (internal validation and performance).",
            "Merged prospective low-back-pain cohorts from three RCTs; 628 patients.",
            "Chronic low-back pain/persistent symptoms during follow-up.",
            "Outcome and prognostic-variable missingness ranged from 0% to 48.1%; 100 multiply imputed datasets were combined with bootstrap selection.",
            "Backward logistic regression; MI-only, bootstrap-only, and combined strategies compared with bootstrap-corrected c-index and calibration slope.",
        ),
        "C0036": assess(
            "include_applied",
            "applied",
            "adult_undiagnosed_t2d_risk_score_with_external_validation",
            "Adult population-based Chinese study develops a non-laboratory score for undiagnosed type 2 diabetes and evaluates it in prospective and cross-sectional external populations.",
            "C0036 extracted text lines 20-42 (objective, outcome, and validation performance), 137-180 (development population and complete-data exclusions), and 316-372 (model construction and validation).",
            "China National Diabetes and Metabolic Disorders Study adults aged 20-74 (n=41,809 after exclusions); Qingdao validation cohorts aged 35-74.",
            "Previously undiagnosed T2D: FPG >=7.0 mmol/L or 2-hour plasma glucose >=11.1 mmol/L among people without known diabetes; HbA1c is not the reference component.",
            "Participants with missing demographics, glycaemia, anthropometry, blood pressure, family history, or education were excluded; no MI/IPW comparison.",
            "Forward-stepwise logistic-regression score using age, sex, waist, BMI, systolic blood pressure, and family history; prospective and cross-sectional validation report AUC/sensitivity/specificity.",
            probast="yes",
        ),
        "C0061": assess(
            "include_methodological",
            "methodological",
            "multiple_imputation_weighted_elastic_net_variable_selection",
            "Methodological article develops and simulates an MI-weighted elastic-net approach for variable selection and prediction with incomplete covariates.",
            "C0061 extracted text lines 68-74 (abstract), 114-203 (CCA/MI rationale and proposed method), and 330-426 (simulation and validation description).",
            "Simulation studies plus an ex-vivo endothelial-function application; non-dysglycemia.",
            "Median effective dose and maximum-effect prediction in the applied illustration.",
            "Multiple imputation under MCAR/MAR framing; stacked MI data and observation weighting are compared with MI-SPLS and elastic-net alternatives.",
            "Numerical simulations assess selection/prediction behavior; transferability is to MI-aware variable-selection workflow rather than dysglycemia effect estimation.",
        ),
        "C0076": assess(
            "include_methodological",
            "methodological",
            "complete_case_mice_bootstrap_prognostic_model_comparison",
            "Original prognostic-model study directly compares complete-case analysis, MICE, bootstrapping, and MI-plus-bootstrap for model composition, discrimination, and calibration.",
            "C0076 extracted text lines 7-24 (abstract), 215-260 (CCA/MICE/bootstrap comparison), and 261-291 (internal validation and performance measures).",
            "Dutch Shoulder Study cohort of 587 general-practice shoulder-pain patients.",
            "Persistent shoulder disability and persistent shoulder pain at three months.",
            "Complete-case analysis versus five MICE datasets using predictive mean matching; outcome included in the imputation procedure; combined MI/bootstrap model selection evaluated.",
            "Backward-selection models with 200/500 bootstrap procedures; optimism-corrected discrimination and calibration examined.",
        ),
        "C0143": assess(
            "include_methodological",
            "methodological",
            "methodological_review_imputation_variable_selection",
            "Peer-reviewed methodological review synthesizes imputation-based variable-selection strategies, including complete-case limitations, stacking, and bootstrap-with-imputation; retain explicitly as secondary methodological guidance rather than primary applied evidence.",
            "C0143 extracted text lines 64-72 (abstract), 108-149 (scope, CCA/IPW/MI strategies), and 254-300 (missing-data assumptions and MI description).",
            "Methodological review with generic regression examples; non-dysglycemia.",
            "Not a single applied outcome; focuses on regression/prediction variable selection.",
            "Reviews MCAR/MAR/MNAR assumptions, complete-case limitations, IPW, likelihood approaches, and three imputation-based selection strategies.",
            "No independent primary model-validation study; use as contextual methodological synthesis and audit the review-versus-primary-evidence boundary.",
            publication="Peer-reviewed methodological review; retained as secondary RQ4 guidance, not primary applied evidence.",
        ),
        "C0182": assess(
            "include_applied",
            "applied",
            "adult_brfss_t2d_classifier_complete_case",
            "Peer-reviewed adult BRFSS study develops and tests several type 2 diabetes classifiers, reports performance, and documents complete-record exclusion.",
            "C0182 extracted text lines 39-68 (objective/methods/results), 100-167 (population, outcome, complete-record eligibility, split, and SMOTE), and 184-196 (test performance).",
            "2014 BRFSS noninstitutionalised US adults; people younger than 30, pregnant people with diabetes, people with prediabetes, and records with selected missing values were excluded; n=138,146.",
            "Self-reported clinician-told diabetes, operationalised as T2D for people older than 30; HbA1c is not used.",
            "Any selected predictor coded don't know/refused/missing led to exclusion; no MI/IPW comparison.",
            "Random two-thirds/one-third hold-out; SMOTE in training; SVM, decision tree, logistic regression, random forest, neural network, and Naive Bayes compared with AUC/accuracy/sensitivity/specificity.",
            probast="yes",
        ),
        "C0213": assess(
            "include_applied",
            "applied",
            "adult_longitudinal_ehr_t2d_prediction_complete_case",
            "Adult Korean EHR study predicts next-year normal/prediabetes/diabetes status using current-year data and reports complete-record handling and internal testing/cross-validation.",
            "C0213 extracted text lines 35-55 (objective/features), 217-252 (data source, adults, selection, and missing-value exclusion), 281-364 (features/models), and 664-672 (limitations).",
            "Private Korean medical-institute EHR from 2013-2018; people aged 18-108 with at least two consecutive annual examinations and no baseline diabetes/hyperlipidaemia/hypertension/related medication selected.",
            "Next-year normal, prediabetes, or diabetes class; the article states FPG alone defines these classes, while current-year FPG and HbA1c are predictors.",
            "Rows with null feature values were excluded because of dataset size; no MI/IPW comparison.",
            "Feature selection followed preprocessing; random train/test evaluation and 10-fold CV for LR, RF, SVM, XGBoost, and ensembles. Repeated annual records and preprocessing/selection timing need audit.",
            probast="yes",
        ),
        "C0218": assess(
            "unresolved_eligibility",
            "none",
            "pima_source_population_and_reference_standard_insufficiently_reported",
            "The paper develops diabetes classifiers and median-imputes zero-coded values, but its accessible report does not reproducibly establish the original Pima source population's adult eligibility or diabetes reference standard. It therefore cannot safely enter the applied stream at first pass.",
            "C0218 extracted text lines 42-55 (objective/results), 139-156 (Pima description, outcome label, and median imputation), and 90-115 (prediction-model context).",
            "Not extracted because eligibility is unresolved.",
            "Not extracted because eligibility is unresolved.",
            "Median imputation of zero-coded values is described, but source-population/reference-standard criteria remain unresolved.",
            "Classifier comparison is reported, but does not resolve eligibility-critical source-dataset documentation.",
            next_action="Supervisor to verify the original Pima cohort age/eligibility and diagnostic reference standard, then decide applied-stream eligibility.",
            publication="Peer-reviewed journal article; source-dataset eligibility/reference standard remains unresolved.",
        ),
        "C0240": assess(
            "include_applied",
            "applied",
            "elderly_incident_t2d_prediction_complete_case",
            "Adult Chinese cohort develops and tests two-year incident type 2 diabetes models with a clearly described baseline/follow-up design and complete-laboratory-data eligibility.",
            "C0240 extracted text lines 41-64 (abstract), 127-187 (cohort, exclusions, and predictors), 259-268 (outcome), and 389-421 (training/test/model evaluation).",
            "Free health-screening project in Wuhan; adults older than 65; 127,031 retained after exclusions from 388,420 baseline participants.",
            "Incident T2D during 2019-2020: clinician-reported diagnosis or FPG >=126 mg/dL; HbA1c is not used.",
            "People with missing laboratory values were excluded before modelling; no MI/IPW comparison.",
            "Random 80/20 training/test split, LASSO feature selection, under-sampling, and LR/DT/RF/XGBoost comparison; reports AUC/sensitivity/specificity/accuracy.",
            probast="yes",
        ),
        "C0243": assess(
            "include_applied",
            "applied",
            "elderly_prediabetes_progression_prediction_complete_case",
            "Adult Chinese cohort develops one- and two-year models for progression from baseline prediabetes to diabetes and reports train/test performance.",
            "C0243 extracted text lines 41-62 (abstract), 95-130 (population, outcome, and selected predictors), 135-160 (split/tuning/evaluation), and 170-184 (complete information and events).",
            "Wuhan free health-screening service; adults older than 65 with baseline prediabetes; 12,009 complete-information participants reported.",
            "Follow-up diabetes defined by FPG >=7.0 mmol/L or self-reported clinician diagnosis; HbA1c is not used.",
            "Missing outcome/loss to follow-up were excluded; analytic participants were described as complete on included fields; no MI/IPW comparison.",
            "Random 4:1 train/test split and 10-fold CV hyperparameter optimisation for LR/DT/RF/XGBoost; ROC, sensitivity, specificity, accuracy, and F1 reported.",
            probast="yes",
        ),
        "C0252": assess(
            "include_applied",
            "applied",
            "adult_prospective_t2d_prediction_genetic_metabolomic_complete_case",
            "Population-based Korean prospective cohort predicts incident type 2 diabetes over roughly eight years and compares clinical, genetic, and metabolomic prediction sets.",
            "C0252 extracted text lines 12-36 (abstract/results), 183-215 (cohort, adult age range, baseline diabetes/missing-data exclusions), and 349-426 (modelling and nested cross-validation).",
            "KoGES Ansan-Ansung population-based Korean cohort, ages 40-69; 1,425 retained after baseline diabetes and missing-information exclusions.",
            "Incident T2D during follow-up; baseline diabetes excluded using self-report/medication/FPG/2-hour glucose/HbA1c criteria. HbA1c is a baseline clinical predictor in some models.",
            "Participants without diagnosis, serum glucose, HbA1c, genotype, metabolite, or other covariate information were excluded; genotype imputation is described separately; no predictor MI/CCA comparison.",
            "Logistic regression and random forest with bootstrapped/nested cross-validation; AUC and incremental value of gPRS/metabolites reported.",
            probast="yes",
        ),
        "C0269": assess(
            "include_applied",
            "applied",
            "adult_cross_sectional_t2d_screening_random_forest_interpolation",
            "Large adult Chinese physical-examination study develops diabetes-screening classifiers, documents exclusion for high missingness and random-forest interpolation, and reports held-out performance.",
            "C0269 extracted text lines 23-37 (abstract), 123-165 (adult cohort, missingness processing, predictors, and outcome), and 167-246 (split, models, and evaluation).",
            "Xinjiang national physical-examination data from 2020; adults >=18; 4,075,431 retained after exclusions from 9,333,091 enrolled participants.",
            "Contemporaneous T2D defined by 2-hour glucose >=11.1 mmol/L, fasting glucose >=7.0 mmol/L, or reported diabetes/antidiabetic medication; HbA1c is not used.",
            "People with >20% baseline/laboratory missingness were excluded; remaining values underwent random-forest interpolation before modelling; no MI/IPW comparison.",
            "Random 70/30 hold-out and grid tuning across CART/LightGBM/RF/XGBoost/MLP/TabNet/LR; reports ROC/AUC and classification metrics. FBG appears both outcome-defining and predictive, requiring leakage audit.",
            probast="yes",
        ),
    }
)

CITATION_CHARMS: dict[str, dict[str, str]] = {
    "C0036": {
        "setting_and_data_source": "China National Diabetes and Metabolic Disorders Study (2007-2008) for development; Qingdao prospective and cross-sectional surveys for validation.",
        "participants": "Development adults 20-74, n=41,809 after exclusions; Qingdao validation adults 35-74.",
        "outcome_definition_and_hba1c_role": "Undiagnosed T2D: FPG >=7.0 mmol/L or 2-hour PG >=11.1 mmol/L without known diabetes. HbA1c is not used in the reference standard.",
        "candidate_predictors": "Age, sex, waist circumference, BMI, systolic blood pressure, and family history of diabetes.",
        "missing_data_handling": "Complete-data eligibility excludes missing demographics, glucose, anthropometry, blood pressure, family history, or education; no MI/IPW comparator.",
        "model_development": "Forward-stepwise multivariable logistic regression converted to an integer non-laboratory risk score.",
        "validation_and_performance": "Prospective and cross-sectional external validation; AUC 0.725 and 0.702 respectively, with threshold sensitivity/specificity.",
        "first_pass_relevance_and_cautions": "External validation is a strength; complete-case exclusions, prospective attrition, and non-HbA1c target limit direct comparability.",
    },
    "C0182": {
        "setting_and_data_source": "2014 US Behavioral Risk Factor Surveillance System (BRFSS).",
        "participants": "Adults older than 30, non-pregnant and not prediabetic; n=138,146 after selected-variable complete-record exclusion.",
        "outcome_definition_and_hba1c_role": "Self-reported clinician-told diabetes, used as T2D after age restriction. HbA1c is not used.",
        "candidate_predictors": "27 survey variables: demographics, BMI, lifestyle, healthcare/check-up, comorbidity/disability, and socioeconomic factors.",
        "missing_data_handling": "Records with selected missing/don't-know/refused response excluded; no MI/IPW comparison.",
        "model_development": "SVM, decision tree, logistic regression, random forest, neural network, and Naive Bayes; SMOTE in training data.",
        "validation_and_performance": "Random two-thirds training/one-third test split; test AUC range 0.7182-0.7949 plus accuracy/sensitivity/specificity.",
        "first_pass_relevance_and_cautions": "Adult survey classifier; self-reported prevalent target, potential post-diagnosis predictors, complete-case selection, and no calibration/temporal validation need audit.",
    },
    "C0213": {
        "setting_and_data_source": "Private Korean Hanaro Medical Foundation EHR, 2013-2018.",
        "participants": "People aged 18-108 with at least two annual examinations; baseline diabetes/hyperlipidaemia/hypertension/related medication excluded; source reports 253,395 subjects before experiment selection.",
        "outcome_definition_and_hba1c_role": "Next-year normal/prediabetes/diabetes class, stated as FPG-defined. Current-year FPG and HbA1c are predictors, creating a timing/near-threshold audit issue.",
        "candidate_predictors": "FPG, HbA1c, triglycerides, BMI, gamma-GTP, age, uric acid, sex, smoking, drinking, activity, and family history.",
        "missing_data_handling": "Rows with null feature values excluded; no MI/IPW comparison.",
        "model_development": "ANOVA/chi-square/RFE selection; LR, RF, SVM, XGBoost, and ensemble classifiers.",
        "validation_and_performance": "Internal train/test and 10-fold CV/grid search; accuracy, precision, recall, and F1 reported; no independent external dataset.",
        "first_pass_relevance_and_cautions": "Forward EHR prediction example, but subject-level repeated records, preprocessing/selection before splitting, outcome definition, and biomarker timing require audit.",
    },
    "C0240": {
        "setting_and_data_source": "Wuhan, China free health-screening programme, baseline 2018 with 2019-2020 follow-up.",
        "participants": "Adults older than 65 from 17 districts; n=127,031 retained after prevalent diabetes, loss to follow-up, duplicate, missing-laboratory, and outlier exclusions.",
        "outcome_definition_and_hba1c_role": "Incident T2D at follow-up: clinician diagnosis or FPG >=126 mg/dL. HbA1c is not used.",
        "candidate_predictors": "Questionnaire, anthropometric, and laboratory measures; 21 LASSO-selected features including baseline FPG, education, exercise, sex, and waist circumference.",
        "missing_data_handling": "Missing laboratory values led to exclusion; no MI/IPW comparison.",
        "model_development": "LR, decision tree, random forest, and XGBoost; random under-sampling and SHAP interpretation.",
        "validation_and_performance": "Random 80/20 split; AUC/sensitivity/specificity/accuracy. XGBoost AUC 0.7805 reported.",
        "first_pass_relevance_and_cautions": "Incident outcome is useful, but elderly-only complete-case cohort, baseline glycaemic predictor, random split, and absent calibration/temporal validation require audit.",
    },
    "C0243": {
        "setting_and_data_source": "Wuhan, China free health-screening programme, 2018 baseline and annual 2019/2020 follow-up.",
        "participants": "Adults older than 65 with baseline prediabetes; 12,009 complete-information participants reported.",
        "outcome_definition_and_hba1c_role": "Progression to diabetes at one/two years: FPG >=7.0 mmol/L or self-reported clinician diagnosis. HbA1c is not used.",
        "candidate_predictors": "Eight LASSO-selected baseline features: education, BMI, waist circumference, FPG, total cholesterol, triglycerides, HDL-C, and ALT.",
        "missing_data_handling": "Missing outcome/loss to follow-up excluded; analytic cohort reported complete on included fields; no MI/IPW comparison.",
        "model_development": "LR, decision tree, random forest, and XGBoost with 10-fold CV/Bayesian hyperparameter optimisation.",
        "validation_and_performance": "Random 4:1 training/test split; ROC, sensitivity, specificity, accuracy, and F1. XGBoost ROC 0.6742 (2019) and 0.6707 (2020) reported.",
        "first_pass_relevance_and_cautions": "Prospective prediabetes-progression analogue; selected elderly/complete-follow-up subset, baseline FPG, random split, and no calibration/external validation constrain transportability.",
    },
    "C0252": {
        "setting_and_data_source": "KoGES Ansan-Ansung population-based Korean prospective cohort, with gPRS construction using additional KoGES subcohorts.",
        "participants": "Adults aged 40-69; 1,425 retained after baseline diabetes/missing-information exclusions; mean follow-up 8.3 years.",
        "outcome_definition_and_hba1c_role": "Incident T2D; baseline diabetes excluded using self-report/medication/FPG/2-hour glucose/HbA1c criteria. HbA1c is a baseline predictor in some models.",
        "candidate_predictors": "Demographic/clinical variables, gPRS, and selected serum metabolites; clinical models include baseline glucose/HbA1c and cardiometabolic factors.",
        "missing_data_handling": "Complete-information restriction for phenotype/genotype/metabolite/covariates; genotype imputation described; no MI/CCA/IPW predictor comparison.",
        "model_development": "Logistic regression and random forest; Boruta metabolite selection and genetic-score construction.",
        "validation_and_performance": "Repeated 10-fold/nested CV and bootstrapped comparisons; RF AUC 0.844/0.876/0.883 for escalating predictor sets reported.",
        "first_pass_relevance_and_cautions": "Longitudinal adult study, but small selected multi-omic subset and high-cost predictors limit screening deployment and require audit for selection/overfitting handling.",
    },
    "C0269": {
        "setting_and_data_source": "Xinjiang, China national physical-examination dataset, 2020.",
        "participants": "Adults >=18; 4,075,431 retained from 9,333,091 enrolled after age and missingness exclusions.",
        "outcome_definition_and_hba1c_role": "Contemporaneous T2D based on 2-hour glucose, fasting glucose, self-reported diabetes, or antidiabetic medication. HbA1c is not used.",
        "candidate_predictors": "20 questionnaire, routine-examination, and laboratory features; includes fasting blood glucose, which also defines the contemporaneous outcome.",
        "missing_data_handling": "Participants with >20% baseline/laboratory missingness excluded; residual values random-forest interpolated before modelling; no MI/IPW comparison.",
        "model_development": "CART, LightGBM, RF, XGBoost, MLP, TabNet, and logistic-regression scorecard.",
        "validation_and_performance": "Random 70/30 hold-out and grid tuning; classification metrics, ROC/AUC and KS. XGBoost AUC 0.9122 reported.",
        "first_pass_relevance_and_cautions": "Very large screening dataset, but outcome/predictor glucose overlap creates severe diagnostic-leakage risk; imputation timing and calibration must be audited.",
    },
    "C0302": {
        "setting_and_data_source": "South Korean NHIS-NSC development cohort; Japanese JMDC and UK Biobank external validation cohorts.",
        "participants": "Adults >=20 with health check-ups; development n=973,303 before exclusions, with Japanese and UK external populations reported.",
        "outcome_definition_and_hba1c_role": "Five-year incident T2D identified in development cohort by ICD-10 E11-E14 after excluding prevalent diabetes/medication and baseline FPG >=126 mg/dL. HbA1c is not a stated outcome component.",
        "candidate_predictors": "18 routine demographic, socioeconomic, lifestyle, blood-pressure, biochemical, and comorbidity variables including baseline fasting glucose.",
        "missing_data_handling": "MICE used to reconstruct missing data; implementation/nesting details and cross-cohort harmonisation require audit.",
        "model_development": "LR, AdaBoost, XGBoost, GBM, LightGBM, RF, and stacking/voting ensembles; SMOTE within training stated.",
        "validation_and_performance": "Stratified 80/20 held-out Korean test set, five-fold CV, then Japanese/UK external validation. AUROC/balanced accuracy and mortality association reported.",
        "first_pass_relevance_and_cautions": "Closest multinational incident-T2D/MICE/external-validation example; claims outcome and unclear MICE-before-split sequencing need rigorous audit.",
    },
    "C0307": {
        "setting_and_data_source": "NHANES 2007-2018.",
        "participants": "Non-pregnant adults; n=29,509 after exclusion of entries with missing values.",
        "outcome_definition_and_hba1c_role": "Self-reported doctor-told diabetes (yes/borderline), presented as T2DM; HbA1c is not used.",
        "candidate_predictors": "71 demographic, anthropometric, diet, physical-activity, and lifestyle variables.",
        "missing_data_handling": "Complete-case sample after exclusion of missing values; no MI/IPW comparator.",
        "model_development": "Logistic regression, SVM, random forest, XGBoost, and CatBoost with grid-search tuning.",
        "validation_and_performance": "80/20 train/test split plus 10-fold CV; demographic survey weights and accuracy/sensitivity/specificity/PPV/NPV/AUC reported; no calibration result located.",
        "first_pass_relevance_and_cautions": "Direct NHANES lifestyle screening analogue, but self-reported prevalent outcome, complete-case restriction, cross-sectional design, and weak sensitivity merit high-priority audit.",
    },
}

CITATION_METHODS: dict[str, dict[str, str]] = {
    "C0035": {
        "method_family": "Multiple imputation plus bootstrap variable selection in prognostic modelling.",
        "comparators_and_assumptions": "MI only, bootstrap only, and two MI-plus-bootstrap nesting strategies; missing outcome/predictor data and model-selection uncertainty considered.",
        "prediction_context": "Low-back-pain chronicity prognostic model.",
        "performance_or_validation_focus": "Variable inclusion frequency, bootstrap-corrected c-index, and calibration slope.",
        "transferability_note": "Directly informs the need to propagate imputation and sampling uncertainty through selection and internal validation.",
    },
    "C0061": {
        "method_family": "MI-weighted elastic net and MI-SPLS for variable selection.",
        "comparators_and_assumptions": "Stacked MI weighted by observed information compared with competing penalised/sparse approaches; MI framed under MCAR/MAR assumptions.",
        "prediction_context": "Simulation and endothelial dose-response/effect prediction.",
        "performance_or_validation_focus": "Simulation-based selection and prediction performance rather than temporal clinical validation.",
        "transferability_note": "Useful for MI-aware penalised variable selection; it is not evidence that a specific method is best for dysglycemia screening.",
    },
    "C0076": {
        "method_family": "CCA, MICE, bootstrapping, and combined MI-bootstrap prognostic model selection.",
        "comparators_and_assumptions": "CCA versus five-dataset predictive-mean-matching MICE, bootstrap selection, and nested MI-bootstrap; outcome included in imputation.",
        "prediction_context": "Shoulder-pain prognosis.",
        "performance_or_validation_focus": "Model composition/stability, optimism-corrected c-index, calibration slope, and explained variation.",
        "transferability_note": "Core evidence that missing-data handling and resampling jointly affect selected predictors and performance estimates.",
    },
    "C0143": {
        "method_family": "Secondary methodological review of imputation-based variable selection.",
        "comparators_and_assumptions": "Synthesises CCA limits, IPW/likelihood alternatives, and three MI-selection strategies under MCAR/MAR/MNAR framing.",
        "prediction_context": "Generic regression and prediction-variable selection.",
        "performance_or_validation_focus": "Conceptual/methodological synthesis rather than a new comparative performance dataset.",
        "transferability_note": "Use as a secondary map of choices and assumptions; verify primary sources before drawing method-performance conclusions.",
    },
    "C0294": {
        "method_family": "Prediction-time submodel approximation for missing risk factors.",
        "comparators_and_assumptions": "Preconditioning-based submodels compared with one-step-sweep and fixed chained-equation/imputation approaches under population-heterogeneity simulations.",
        "prediction_context": "Emergency-department acute-heart-failure discharge prediction implementation.",
        "performance_or_validation_focus": "Simulation robustness and feasibility of real-time risk calculation with absent predictors.",
        "transferability_note": "Supports considering reduced/submodel prediction pathways alongside imputation when deployment predictors are missing.",
    },
    "C0299": {
        "method_family": "Complete-case versus MI regression/model averaging with incomplete data.",
        "comparators_and_assumptions": "CCA and MI with Rubin-style pooling; multiple regression versus model averaging; source-data missingness mechanism not fully established.",
        "prediction_context": "Hospital diabetes-data regression predicting plasma glucose concentration.",
        "performance_or_validation_focus": "k-fold CV plus MSE/RMSE/MAE comparisons.",
        "transferability_note": "A limited empirical model-building analogue; do not generalise its model-averaging result to binary screening performance without audit.",
    },
    "C0104": {
        "method_family": "Guidance for pooling MI estimates, predictions, and performance measures in prognostic modelling.",
        "comparators_and_assumptions": "Rubin-style pooling, transformations, and robust alternatives for coefficients, survival predictions, discrimination, and calibration under proper MI.",
        "prediction_context": "Generic prognostic/survival modelling.",
        "performance_or_validation_focus": "How to combine post-MI model-performance and prediction quantities rather than a new clinical comparator trial.",
        "transferability_note": "Core reporting/analysis guidance for MI-based prediction workflows; use as secondary methodological evidence.",
    },
    "C0241": {
        "method_family": "CCA, MICE, and substantive-model-compatible FCS for cause-specific Cox prediction.",
        "comparators_and_assumptions": "Simulation compares CCA, approximate MICE, and SMC-FCS, including outcome-dependent missingness and imputation/substantive-model compatibility.",
        "prediction_context": "Competing-risk cumulative-incidence prediction after stem-cell transplantation.",
        "performance_or_validation_focus": "Bias/coverage of coefficients and predicted cumulative incidence in simulations plus an illustrative cohort.",
        "transferability_note": "Directly relevant to aligning imputation models with survival/competing-risk prediction models; disease setting is non-dysglycemia.",
    },
}

CITATION_PROBAST: dict[str, dict[str, str]] = {
    "C0036": {
        "participants": "high", "predictors": "low", "outcome": "low", "analysis": "high",
        "overall_risk_of_bias": "high", "applicability_participants": "unclear", "applicability_predictors": "low", "applicability_outcome": "unclear",
        "rationale": "Population sampling and non-laboratory predictors are strengths, but development/validation require complete data, prospective validation has nonattendance, and stepwise score derivation/optimism handling need audit. FPG/2-hour glucose rather than HbA1c defines the target.",
    },
    "C0182": {
        "participants": "high", "predictors": "high", "outcome": "high", "analysis": "high",
        "overall_risk_of_bias": "high", "applicability_participants": "low", "applicability_predictors": "high", "applicability_outcome": "high",
        "rationale": "Complete-record selected BRFSS subset, cross-sectional self-reported prevalent outcome, healthcare/comorbidity predictors that may be post-diagnosis, random hold-out/SMOTE, and absent calibration create substantial bias/applicability concerns.",
    },
    "C0213": {
        "participants": "high", "predictors": "high", "outcome": "unclear", "analysis": "high",
        "overall_risk_of_bias": "high", "applicability_participants": "high", "applicability_predictors": "high", "applicability_outcome": "unclear",
        "rationale": "Selected private-institute repeated-record cohort with null-row deletion; current FPG/HbA1c predict next-year FPG-defined class, and preprocessing/feature selection may precede splitting. Unit-of-analysis and external-validation limits need audit.",
    },
    "C0240": {
        "participants": "high", "predictors": "unclear", "outcome": "low", "analysis": "high",
        "overall_risk_of_bias": "high", "applicability_participants": "high", "applicability_predictors": "unclear", "applicability_outcome": "unclear",
        "rationale": "Elderly-only health-check cohort loses participants for missing laboratory values/follow-up; baseline FPG is prominent, random split/under-sampling and feature-selection nesting require audit, and calibration is not reported.",
    },
    "C0243": {
        "participants": "high", "predictors": "unclear", "outcome": "low", "analysis": "high",
        "overall_risk_of_bias": "high", "applicability_participants": "high", "applicability_predictors": "unclear", "applicability_outcome": "unclear",
        "rationale": "Restricted to older complete-information prediabetic participants who remained under follow-up; baseline FPG is a selected predictor, random split/LASSO/tuning nesting and no calibration/external validation need audit.",
    },
    "C0252": {
        "participants": "high", "predictors": "high", "outcome": "low", "analysis": "unclear",
        "overall_risk_of_bias": "high", "applicability_participants": "high", "applicability_predictors": "high", "applicability_outcome": "low",
        "rationale": "A small complete-information multi-omic subset is selected from a larger cohort; expensive gPRS/metabolites and baseline glycaemia limit deployment. Prospective outcome is clear, but selection and nested optimisation need audit.",
    },
    "C0269": {
        "participants": "high", "predictors": "high", "outcome": "high", "analysis": "high",
        "overall_risk_of_bias": "high", "applicability_participants": "unclear", "applicability_predictors": "high", "applicability_outcome": "high",
        "rationale": "Contemporaneous FBG helps define T2D and is a leading model predictor, producing direct outcome-predictor overlap. High-missingness exclusions, interpolation before described splitting, random hold-out, and no calibration further raise bias concerns.",
    },
    "C0302": {
        "participants": "unclear", "predictors": "low", "outcome": "unclear", "analysis": "unclear",
        "overall_risk_of_bias": "unclear", "applicability_participants": "low", "applicability_predictors": "low", "applicability_outcome": "unclear",
        "rationale": "Large multi-country cohorts and external validation are strengths. MICE appears described before split, but claims-based/harmonised outcome definitions, SMOTE/tuning details, and calibration reporting need audit before a firm rating.",
    },
    "C0307": {
        "participants": "high", "predictors": "low", "outcome": "high", "analysis": "high",
        "overall_risk_of_bias": "high", "applicability_participants": "low", "applicability_predictors": "low", "applicability_outcome": "high",
        "rationale": "Direct adult NHANES/lifestyle setting is applicable, but complete-case restriction, cross-sectional self-reported diabetes outcome, random split/feature processing, and absent calibration result in high bias and outcome-applicability concerns.",
    },
}

ASSESSMENTS.update(
    {
        "C0270": assess(
            "exclude",
            "none",
            "pancreatic_tissue_microarray_classifier_not_population_screening_model",
            "The report classifies diabetes status in a small pancreatic-cadaver microarray dataset rather than developing a living adult population screening/prediction model, and does not evaluate a prespecified missing-predictor strategy.",
            "C0270 extracted text lines 37-52 (aim/classifier results), 236-300 (pancreatic-donor samples/data source), and 1203-1217 (cross-validation).",
            "Not extracted because the record is outside the applied stream.",
            "Not extracted because the record is outside the applied stream.",
            "No eligible missing-predictor method evaluation located.",
            "Tissue-expression classifier; not a population screening/prediction model.",
            next_action="Retain provenance for supervisor override only; do not treat tissue-expression classification as primary applied evidence under the population-screening scope.",
        ),
        "C0280": assess(
            "exclude",
            "none",
            "treatment_effect_selection_not_dysglycemia_screening_or_missing_predictor_comparison",
            "This is a treatment-selection/heterogeneous-treatment-effect algorithm among people with established diabetes, not a dysglycemia screening/prediction model or direct CCA/MI/IPW missing-predictor comparison.",
            "C0280 extracted text lines 18-42 (objective and validation), 112-160 (treated population/outcome), and 179-192 (predictor set and missingness table).",
            "Not extracted because the record is outside the applied stream.",
            "Not extracted because the record is outside the applied stream.",
            "No direct missing-predictor comparison meeting the methodological stream criteria.",
            "Treatment-effect selection/validation, not dysglycemia screening.",
            next_action="Do not count as primary evidence; the treatment-selection setting may be cited only if the supervisor broadens the thesis context.",
        ),
        "C0294": assess(
            "include_methodological",
            "methodological",
            "prediction_time_missing_risk_factor_submodel_vs_imputation",
            "Original prediction-method study compares a proposed submodel approximation with existing submodel and imputation approaches for real-time missing risk factors, using simulation and a clinical implementation illustration.",
            "C0294 extracted text lines 14-30 (abstract), 71-111 (prediction-time missing-risk-factor framing/comparators), and 112-144 (proposed method and simulation/application scope).",
            "Simulation plus emergency-department acute-heart-failure implementation of the STRATIFY model; non-dysglycemia.",
            "Safe discharge/acute-heart-failure clinical prediction outcome in the illustration.",
            "Prediction-time missing risk factors; preconditioning submodels compared with one-step-sweep and fixed chained-equation/imputation approaches under heterogeneous scenarios.",
            "Comprehensive simulations plus EHR implementation application; relevance is deployment-time handling of absent predictors rather than a direct CCA/MI/IPW estimand.",
        ),
        "C0299": assess(
            "include_methodological",
            "methodological",
            "complete_case_multiple_imputation_model_averaging_prediction_comparison",
            "Empirical methodological study explicitly compares complete-case and multiple-imputed model-building approaches with cross-validation in a hospital diabetes dataset.",
            "C0299 extracted text lines 39-54 (abstract), 154-181 (data/outcome), and 178-221 (CCA, MI, pooling, and cross-validation).",
            "Hospital Besar Alor Setar diabetes dataset; participant count and source-selection details require audit.",
            "Plasma/blood glucose concentration in a regression prediction exercise, not a diabetes-incidence screening outcome.",
            "Complete-case analysis versus multiple imputation with Rubin-style pooling; 90% incomplete training and 10% complete testing partition described.",
            "k-fold cross-validation and MSE/RMSE/MAE comparisons of multiple regression and model averaging; useful as a limited model-building analogue.",
        ),
        "C0302": assess(
            "include_applied",
            "applied",
            "adult_multinational_incident_t2d_mice_external_validation",
            "Large adult Korean development cohort with Japanese and UK external cohorts develops five-year incident type 2 diabetes models, uses MICE, and reports internal and external validation.",
            "C0302 extracted text lines 25-44 (abstract), 172-253 (cohorts, eligibility, MICE, split, and predictors), and 270-317 (model development/internal validation).",
            "Adults >=20 in South Korean NHIS-NSC development cohort; Japanese JMDC and UK Biobank external validation cohorts.",
            "Five-year incident T2D, identified in the Korean development cohort through ICD-10 E11-E14 claims after excluding prior diabetes/medication and baseline FPG >=126 mg/dL; cross-cohort outcome harmonisation requires audit.",
            "MICE used to reconstruct missing data before the described training/test split; exact imputation model, number of imputations, and nesting require audit.",
            "Stratified 80/20 hold-out, five-fold CV/tuning, SMOTE in training, and independent Japanese/UK external validation; reports AUROC/balanced accuracy and other metrics.",
            probast="yes",
        ),
        "C0307": assess(
            "include_applied",
            "applied",
            "adult_nhanes_lifestyle_diabetes_classifier_complete_case",
            "Peer-reviewed NHANES study compares five machine-learning classifiers for adult self-reported diabetes using lifestyle/anthropometric variables and describes complete-case selection and survey weights.",
            "C0307 extracted text lines 45-100 (abstract), 162-206 (NHANES population, complete-case sample, outcome, and algorithms), and 276-305 (weights, train/test/CV, and metrics).",
            "Non-pregnant NHANES adults, 2007-2018; 29,509 complete records after excluding entries with missing values.",
            "Self-reported doctor-told diabetes (yes or borderline), presented as T2DM; HbA1c is not used.",
            "Complete-case eligibility after exclusion of missing values; no MI/IPW comparison.",
            "80/20 train/test split, 10-fold CV/grid search, demographic survey weights, and accuracy/sensitivity/specificity/PPV/NPV/AUC; calibration is not reported in extracted methods.",
            probast="yes",
        ),
        "C0330": assess(
            "exclude",
            "none",
            "treatment_effect_validation_not_dysglycemia_screening_or_missing_predictor_method",
            "External validation/recalibration of a drug-treatment selection algorithm predicts differential HbA1c response in people with established diabetes, outside the screening/incident-dysglycemia stream and without a direct missing-predictor method comparison.",
            "C0330 extracted text lines 46-66 (objective/results), 241-293 (treated cohort and complete-case outcome/predictor handling), and 294-309 (predictors/missingness statement).",
            "Not extracted because the record is outside the applied stream.",
            "Not extracted because the record is outside the applied stream.",
            "No direct missing-predictor method comparison meeting the methodological stream criteria.",
            "Treatment-effect validation/recalibration, not dysglycemia screening.",
            next_action="Do not count as primary evidence under current scope; retain only as provenance if the supervisor broadens the treatment-selection context.",
        ),
        "C0104": assess(
            "include_methodological",
            "methodological",
            "multiple_imputation_pooling_guidance_prognostic_modelling",
            "Methodological guidance article directly addresses how to combine coefficients, predictions, discrimination, and calibration measures after MI in prognostic modelling.",
            "C0104 extracted text lines 23-41 (abstract), 63-140 (MI/prognostic-model problem), and 245-267 (parameter-specific pooling guidance).",
            "Methodological guidance with reviewed prognostic-model examples; non-dysglycemia.",
            "Generic prognostic outcomes, with a focus on censored survival examples.",
            "Multiple imputation, Rubin-style pooling, transformations, and robust approaches to performance/prediction measures; complete-case limitations are contextual rather than directly compared in a single experiment.",
            "Guidance for combining calibration, discrimination, survival predictions, and model parameters after MI; retain as RQ4 guidance, not a primary applied study.",
            publication="Peer-reviewed methodological guidance/review; retained as secondary RQ4 guidance, not primary applied evidence.",
        ),
        "C0241": assess(
            "include_methodological",
            "methodological",
            "complete_case_mice_smc_fcs_competing_risk_prediction_simulation",
            "Simulation and applied methodological study compares complete-case analysis, MICE, and substantive-model-compatible FCS for competing-risk estimation and predicted cumulative incidence.",
            "C0241 extracted text lines 13-25 (abstract), 52-102 (CCA/MI/SMC-FCS rationale and aims), and 103-119 (illustrative incomplete-predictor cohort).",
            "Simulation plus allogeneic haematopoietic-stem-cell-transplantation cohort; non-dysglycemia.",
            "Competing risks of relapse and non-relapse mortality, including predicted cumulative incidence functions.",
            "Complete-case analysis versus MICE and SMC-FCS for missing baseline covariates; evaluates compatibility of imputation and cause-specific Cox models.",
            "Large simulations examine regression estimates and prediction; applied illustration quantifies severe complete-case loss. Directly transferable to survival-prediction missing-covariate decisions.",
        ),
        "C0283": assess(
            "background_only",
            "background",
            "rare_disease_bayesian_recalibration_missing_biomarker_analogue",
            "MODY rare-disease model development/recalibration provides a Bayesian missing-biomarker analogue, but it does not directly evaluate CCA, MI, IPW, or the applied adult dysglycemia-screening stream specified here.",
            "C0283 extracted text lines 18-36 (methods/results), 107-128 (missing biomarker/outcome approach), and 205-236 (young-onset study population).",
            "Not extracted because the record is retained only as contextual background.",
            "Not extracted because the record is retained only as contextual background.",
            "Missing biomarker/outcome handling is an indirect Bayesian analogue rather than a direct CCA/MI/IPW comparison.",
            "Rare-disease MODY model recalibration, not general adult dysglycemia screening.",
            next_action="Retain as labelled background methodology; do not count as primary applied or CCA/MI/IPW methodological evidence under current protocol.",
        ),
        "C0298": assess(
            "unresolved_eligibility",
            "none",
            "preprint_status_and_dataset_eligibility_requires_policy_confirmation",
            "The Research Square report is a v1 preprint and uses three heterogeneous public diabetes datasets. Its peer-review eligibility and source-population/reference-standard documentation need a prospective supervisor decision before it can be counted as applied evidence.",
            "C0298 source header/abstract (posted 13 November 2024, DOI ending /v1) and extracted-text lines 29-41 (three public datasets and missing-value workflow); source text contains control-byte extraction artefacts, so the original PDF requires audit.",
            "Not extracted because preprint policy and dataset eligibility are unresolved.",
            "Not extracted because preprint policy and dataset eligibility are unresolved.",
            "A missing-value workflow is described, but no safe inclusion decision can be made before a prospective preprint-policy and source-dataset audit.",
            "Hybrid ML optimisation on three public datasets; source dataset eligibility/reference standard needs verification.",
            next_action="Supervisor to confirm protocol treatment of applied-stream preprints and verify each dataset's population/reference standard before eligibility is decided.",
            publication="Research Square preprint (DOI 10.21203/rs.3.rs-5258610/v1); no peer-reviewed counterpart verified in this package.",
        ),
    }
)


def prepare_output_dir(path: Path, overwrite: bool) -> None:
    if path.exists() and any(path.iterdir()):
        if not overwrite:
            raise FileExistsError(
                f"Refusing to overwrite non-empty derived output directory: {path}. "
                "Use --overwrite-derived only for a disposable derived run."
            )
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=False)


def require_fields(row: dict[str, str], fields: list[str], source: str) -> None:
    missing = [field for field in fields if field not in row]
    if missing:
        raise ValueError(f"{source} lacks fields: {missing}")


def build_citation_ledger(
    extraction_rows: list[dict[str, str]], retrieval_rows: list[dict[str, str]]
) -> list[dict[str, str]]:
    retrieval_by_id = {row["screening_record_id"]: row for row in retrieval_rows}
    if len(retrieval_by_id) != len(retrieval_rows):
        raise ValueError("Duplicate citation screening_record_id in retrieval ledger")
    extracted_ids = {row["screening_record_id"] for row in extraction_rows}
    if extracted_ids != set(ASSESSMENTS):
        raise ValueError(
            "Assessment mapping must exactly match extracted citation texts; "
            f"missing={sorted(extracted_ids - set(ASSESSMENTS))}; "
            f"extra={sorted(set(ASSESSMENTS) - extracted_ids)}"
        )
    rows: list[dict[str, str]] = []
    for extracted in extraction_rows:
        record_id = extracted["screening_record_id"]
        retrieval = retrieval_by_id.get(record_id)
        if retrieval is None:
            raise ValueError(f"Extracted citation text lacks retrieval row: {record_id}")
        annotation = ASSESSMENTS[record_id]
        rows.append(
            {
                "provenance_origin": "citation_chain",
                "integrated_queue_id": retrieval["integrated_queue_id"],
                "citation_candidate_id": extracted["citation_candidate_id"],
                "identity_group_id": extracted["identity_group_id"],
                "screening_record_id": record_id,
                "priority_tier": extracted["priority_tier"],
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
                "review_digest_file": extracted["review_digest_file"],
                "extracted_character_count": extracted["extracted_character_count"],
                **annotation,
                "assessment_date": REVIEW_DATE,
                "assessed_by": REVIEWER,
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def build_citation_unresolved(
    retrieval_rows: list[dict[str, str]], assessed_ids: set[str]
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in retrieval_rows:
        status = row["retrieval_status"]
        record_id = row["screening_record_id"]
        if status == "legal_full_text_downloaded":
            if record_id not in assessed_ids:
                raise ValueError(f"Verified retrieval not assessed: {record_id}")
            continue
        if status == "legal_full_text_candidate_not_verified":
            reason = "A public candidate did not pass PDF/XML validation; this is not an exclusion."
        elif status == "no_additional_legal_full_text_identified":
            reason = (
                "No usable full text was identified through permitted OpenAlex OA, declared "
                "repository-PDF, or official PMC dataset routes; this is not an exclusion."
            )
        else:
            raise ValueError(f"Unexpected citation retrieval status: {status}")
        rows.append(
            {
                "provenance_origin": "citation_chain",
                "integrated_queue_id": row["integrated_queue_id"],
                "screening_record_id": record_id,
                "citation_candidate_id": row["citation_candidate_id"],
                "identity_group_id": row["identity_group_id"],
                "retrieval_order": row["retrieval_order"],
                "priority_tier": row["priority_tier"],
                "source_databases": row["source_databases"],
                "search_ids": row["search_ids"],
                "title": row["title"],
                "authors": row["authors"],
                "year": row["year"],
                "journal": row["journal"],
                "doi": row["doi"],
                "pmid": row["pmid"],
                "title_abstract_decision": row["title_abstract_decision"],
                "retrieval_status": status,
                "legal_pdf_candidates_discovered": row["legal_pdf_candidates_discovered"],
                "legal_xml_candidates_discovered": row["legal_xml_candidates_discovered"],
                "legal_download_attempts": row["legal_download_attempts"],
                "access_disposition": "unresolved_access",
                "eligibility_disposition": "not_assessed_no_verified_full_text",
                "access_reason": reason,
                "permitted_routes_checked": "OpenAlex OA locations; declared repository PDF links; official PMC ESearch-to-Cloud-S3 Article Dataset pipeline",
                "next_action": "Keep unresolved. Consider lawful library-mediated access only if authorised; do not reclassify as excluded solely for access.",
                "is_final_decision": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def citation_charms_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        if row["provisional_full_text_decision"] != "include_applied":
            continue
        record_id = row["screening_record_id"]
        detail = CITATION_CHARMS.get(record_id)
        if detail is None:
            raise ValueError(f"Missing CHARMS annotations for {record_id}")
        rows.append(
            {
                "screening_record_id": record_id,
                "citation": f"{row['authors']} ({row['year']}). {row['title']}. {row['journal']}.",
                "doi": row["doi"],
                **detail,
                "source_evidence": row["full_text_evidence_location"],
                "extraction_status": "first_pass_provisional",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def citation_method_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        if row["provisional_full_text_decision"] != "include_methodological":
            continue
        record_id = row["screening_record_id"]
        detail = CITATION_METHODS.get(record_id)
        if detail is None:
            raise ValueError(f"Missing methodological annotations for {record_id}")
        rows.append(
            {
                "screening_record_id": record_id,
                "citation": f"{row['authors']} ({row['year']}). {row['title']}. {row['journal']}.",
                "doi": row["doi"],
                **detail,
                "source_evidence": row["full_text_evidence_location"],
                "extraction_status": "first_pass_provisional",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def citation_probast_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        if row["provisional_full_text_decision"] != "include_applied":
            continue
        record_id = row["screening_record_id"]
        detail = CITATION_PROBAST.get(record_id)
        if detail is None:
            raise ValueError(f"Missing PROBAST-style annotations for {record_id}")
        rows.append(
            {
                "screening_record_id": record_id,
                "title": row["title"],
                "doi": row["doi"],
                **detail,
                "appraisal_scope": "PROBAST-style first-pass signalling, not a final validated appraisal",
                "evidence_location": row["full_text_evidence_location"],
                "appraised_by": REVIEWER,
                "appraisal_date": REVIEW_DATE,
                "is_final_appraisal": "no",
                "audit_required": "yes",
                "review_status": REVIEW_STATUS,
            }
        )
    return rows


def citation_supervisor_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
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
        for row in ledger_rows
    ]


def citation_prisma_rows(
    ledger_rows: list[dict[str, str]], unresolved_rows: list[dict[str, str]]
) -> list[dict[str, str]]:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    access = Counter(row["retrieval_status"] for row in unresolved_rows)
    return [
        {
            "stage": "citation_chaining",
            "scope": "Original bounded OpenAlex citation-chain candidates sent to derived legal retrieval",
            "count": "40",
            "status": "separate provisional queue; identity-reconciled before retrieval",
            "interpretation_boundary": "38 original full-text-review candidates plus C0069 and C0283 derived after identity reconciliation; not part of the protected 1,611-record queue.",
        },
        {
            "stage": "retrieval",
            "scope": "Citation-chain candidates with verified legal full text extracted and assessed",
            "count": str(len(ledger_rows)),
            "status": "agent first-pass assessment; pending audit",
            "interpretation_boundary": "Legal full-text verification does not itself establish eligibility.",
        },
        {
            "stage": "retrieval",
            "scope": "Citation-chain candidates unresolved because legal full text was unavailable/unverified",
            "count": str(len(unresolved_rows)),
            "status": "unresolved access, not excluded",
            "interpretation_boundary": f"{access['legal_full_text_candidate_not_verified']} candidate-not-verified plus {access['no_additional_legal_full_text_identified']} no-additional-legal-full-text records.",
        },
        {
            "stage": "eligibility",
            "scope": "Citation-chain verified texts provisionally included: applied stream",
            "count": str(decisions["include_applied"]),
            "status": "not final",
            "interpretation_boundary": "Subject to source-level and supervisor audit; do not call final included studies.",
        },
        {
            "stage": "eligibility",
            "scope": "Citation-chain verified texts provisionally included: methodological stream",
            "count": str(decisions["include_methodological"]),
            "status": "not final",
            "interpretation_boundary": "Methodological stream is not PROBAST-appraised; secondary guidance is explicitly labelled.",
        },
        {
            "stage": "eligibility",
            "scope": "Citation-chain verified texts unresolved eligibility",
            "count": str(decisions["unresolved_eligibility"]),
            "status": "needs audit/clarification",
            "interpretation_boundary": "Text is available, but an eligibility-critical source population/reference standard or publication-status issue remains unresolved.",
        },
        {
            "stage": "eligibility",
            "scope": "Citation-chain verified texts retained background only",
            "count": str(decisions["background_only"]),
            "status": "not final",
            "interpretation_boundary": "Contextual methodological analogue, not primary evidence under the current criteria.",
        },
        {
            "stage": "eligibility",
            "scope": "Citation-chain verified texts provisionally excluded",
            "count": str(decisions["exclude"]),
            "status": "not final",
            "interpretation_boundary": "Explicit full-text reason retained; supervisor may override.",
        },
    ]


def citation_readme(ledger_rows: list[dict[str, str]], unresolved_rows: list[dict[str, str]]) -> str:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    access = Counter(row["retrieval_status"] for row in unresolved_rows)
    return f"""# Citation-Chain Provisional Full-Text Eligibility Review

**Run:** `{CITATION_RUN_ID}`  
**Date:** {REVIEW_DATE}  
**Status:** `{REVIEW_STATUS}`

## Boundary

This is a first-pass assessment of **{len(ledger_rows)} verified legal citation-chain texts**.
It is not an independent second review and does not alter the protected canonical queue,
historical PubMed ledgers, original citation-chain metadata, identity-reconciliation
records, legal-retrieval ledger, or extracted source texts. All decisions require
supervisor/user substantive audit.

The citation chain is supplementary and incomplete. It originated from a bounded OpenAlex
snapshot (eight initial provisional seeds, forward links capped at 25 per seed), followed
by derived identity reconciliation. It must not be represented as a complete citation search.

## Full-text decisions

| Decision | Records |
| --- | ---: |
| `include_applied` | {decisions['include_applied']} |
| `include_methodological` | {decisions['include_methodological']} |
| `unresolved_eligibility` | {decisions['unresolved_eligibility']} |
| `background_only` | {decisions['background_only']} |
| `exclude` | {decisions['exclude']} |
| **Verified legal full texts assessed** | **{len(ledger_rows)}** |

`unresolved_eligibility` is not an exclusion: it preserves a verified text where
source-population/reference-standard or preprint-policy criteria cannot safely be resolved
in a first pass.

## Unresolved legal access

| Retrieval status | Records | Disposition |
| --- | ---: | --- |
| `legal_full_text_candidate_not_verified` | {access['legal_full_text_candidate_not_verified']} | unresolved access, not excluded |
| `no_additional_legal_full_text_identified` | {access['no_additional_legal_full_text_identified']} | unresolved access, not excluded |
| **Total** | **{len(unresolved_rows)}** | **no eligibility conclusion** |

Only permitted upstream routes were used: OpenAlex locations marked OA, OpenAlex-identified
repositories with declared PDFs, and the official PMC ESearch-to-Cloud-S3 Article Dataset
workflow. No paywall bypass, credentials, or unvetted full-text links were used.

## Files

- `provisional_full_text_eligibility_ledger.csv`: 23 source-hashed report-level assessments.
- `unresolved_access_ledger.csv`: 17 access-limited candidates, none called excluded for access.
- `provisional_applied_charms_matrix.csv`: first-pass extraction for applied reports.
- `provisional_methodological_evidence_matrix.csv`: first-pass extraction for methodological reports.
- `provisional_probast_appraisal.csv`: first-pass signals only, not final PROBAST.
- `supervisor_full_text_audit_sheet.csv`: confirm/override/needs-discussion worksheet.
- `prisma_citation_chain_provisional_accounting.csv`: separate, non-final accounting.

## Priority audit points

1. Verify C0218 (Pima source cohort/reference standard) and C0298 (preprint policy and
   dataset documentation) before any count is stated as included.
2. Audit diagnostic leakage/timing, especially C0213 and C0269.
3. Audit complete-case exclusions, repeated-record handling, imputation nesting,
   calibration, and external-outcome harmonisation in applied rows.
4. Keep the 17 access-limited candidates unresolved unless lawful full text becomes
   available and receives a new derived assessment.
"""


def citation_narrative(ledger_rows: list[dict[str, str]], unresolved_rows: list[dict[str, str]]) -> str:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    return f"""# Provisional Narrative Synthesis — Citation-Chain Full Texts

**Scope:** This narrative covers only the {len(ledger_rows)} legally verified citation-chain
texts assessed in `{CITATION_RUN_ID}`. It does not re-adjudicate original database-search
records or the historical PubMed ledger.

## Status boundary

- {decisions['include_applied']} applied and {decisions['include_methodological']} methodological
  reports are agent-provisional includes, not final studies.
- {decisions['unresolved_eligibility']} verified texts require eligibility audit and
  {len(unresolved_rows)} candidates remain access-unresolved.
- Citation chaining was bounded and is not exhaustive; none of these observations is a
  final absence claim.

## Applied-stream observations

1. **Most added applied studies handle missingness through selection, not a direct strategy
   comparison.** C0036, C0182, C0213, C0240, C0243, C0252, C0269, C0302, and C0307
   report performance after complete-record restrictions, random-forest interpolation, or
   MICE. None directly estimates CCA versus MI versus IPW in one adult dysglycemia model.
2. **Temporal and external validation remains uneven.** C0036 has prospective and
   cross-sectional external validation; C0252 is prospective with cross-validation; C0302
   includes Japanese and UK external cohorts. Several other studies use random split/CV only.
3. **Outcome/predictor timing is a recurring appraisal issue.** C0269 uses fasting glucose in
   both the contemporaneous diagnostic outcome and predictors. C0213 uses current glycaemic
   biomarkers to forecast a next-year FPG-defined class. C0307 and C0182 use self-reported
   prevalent diabetes. These are contextual comparators, not leakage-free HbA1c evidence.

## Methodological-stream observations

1. **MI and resampling/model selection must be integrated.** C0035 and C0076 directly compare
   MI, CCA, and bootstrap-based selection. C0061, C0143, C0104, and C0241 extend this to
   penalisation, pooling, and survival/competing-risk prediction.
2. **Prediction-time missingness needs a deployment plan.** C0294 compares a submodel approach
   with imputation-oriented approaches when an individual lacks risk factors at real-time
   prediction. This supports reporting prediction coverage and reduced-panel pathways.
3. **No universal method ranking follows.** C0299 is a limited glucose-regression/model-averaging
   analogue; different mechanisms, outcomes, models, and metrics prevent a general CCA/MI/IPW
   superiority claim.

## Scoped provisional gap statement

Within this assessed subset, no report simultaneously provides a direct CCA-MI-IPW comparison
for an adult NHANES-like, HbA1c-defined dysglycemia screening model under temporal validation
while reporting discrimination, calibration, and retained prediction coverage. This is provisional
and remains subject to audit and unresolved records.
"""


def citation_manifest(output_dir: Path, ledger_rows: list[dict[str, str]], unresolved_rows: list[dict[str, str]]) -> dict[str, Any]:
    inputs = {
        "citation_extraction_ledger": CITATION_EXTRACTION_DIR / "full_text_extraction_ledger.csv",
        "citation_retrieval_ledger": CITATION_RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv",
        "citation_extraction_manifest": CITATION_EXTRACTION_DIR / "manifest.json",
        "citation_retrieval_manifest": CITATION_RETRIEVAL_DIR / "manifest.json",
    }
    files = sorted(path.name for path in output_dir.iterdir() if path.is_file())
    return {
        "run_id": CITATION_RUN_ID,
        "created_at_utc": utc_now(),
        "review_date": REVIEW_DATE,
        "status": REVIEW_STATUS,
        "reviewer": REVIEWER,
        "independent_second_reviewer_claimed": False,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "citation_source_ledger_modified": False,
        "source_input_sha256": {name: sha256(path) for name, path in inputs.items()},
        "verified_legal_full_texts_assessed": len(ledger_rows),
        "full_text_decision_counts": dict(sorted(Counter(row["provisional_full_text_decision"] for row in ledger_rows).items())),
        "unresolved_access_records": len(unresolved_rows),
        "unresolved_access_status_counts": dict(sorted(Counter(row["retrieval_status"] for row in unresolved_rows).items())),
        "outputs": files,
        "output_sha256": {name: sha256(output_dir / name) for name in files if name != "manifest.json"},
        "non_finality": [
            "All decisions, extraction, and PROBAST-style signals are agent provisional.",
            "Citation chaining is bounded supplementary discovery, not exhaustive searching.",
            "Unresolved legal-access records are not exclusions.",
        ],
    }


def output_citation_package(output_dir: Path, overwrite: bool) -> dict[str, list[dict[str, str]]]:
    prepare_output_dir(output_dir, overwrite)
    extraction_rows = read_csv(CITATION_EXTRACTION_DIR / "full_text_extraction_ledger.csv")
    retrieval_rows = read_csv(CITATION_RETRIEVAL_DIR / "legal_full_text_retrieval_ledger.csv")
    if len(extraction_rows) != 23 or len(retrieval_rows) != 40:
        raise ValueError("Unexpected citation extraction/retrieval source count")
    ledger_rows = build_citation_ledger(extraction_rows, retrieval_rows)
    unresolved_rows = build_citation_unresolved(retrieval_rows, {row["screening_record_id"] for row in ledger_rows})
    charms = citation_charms_rows(ledger_rows)
    methods = citation_method_rows(ledger_rows)
    probast = citation_probast_rows(ledger_rows)
    supervisor = citation_supervisor_rows(ledger_rows)
    prisma = citation_prisma_rows(ledger_rows, unresolved_rows)
    expected = {
        "include_applied": 9,
        "include_methodological": 8,
        "unresolved_eligibility": 2,
        "background_only": 1,
        "exclude": 3,
    }
    if dict(Counter(row["provisional_full_text_decision"] for row in ledger_rows)) != expected:
        raise ValueError("Citation decision count validation failed")
    if len(unresolved_rows) != 17 or len(charms) != 9 or len(methods) != 8 or len(probast) != 9:
        raise ValueError("Citation derived-matrix count validation failed")
    write_csv(output_dir / "provisional_full_text_eligibility_ledger.csv", list(ledger_rows[0]), ledger_rows)
    write_csv(output_dir / "unresolved_access_ledger.csv", list(unresolved_rows[0]), unresolved_rows)
    write_csv(output_dir / "provisional_applied_charms_matrix.csv", list(charms[0]), charms)
    write_csv(output_dir / "provisional_methodological_evidence_matrix.csv", list(methods[0]), methods)
    write_csv(output_dir / "provisional_probast_appraisal.csv", list(probast[0]), probast)
    write_csv(output_dir / "supervisor_full_text_audit_sheet.csv", list(supervisor[0]), supervisor)
    write_csv(output_dir / "prisma_citation_chain_provisional_accounting.csv", list(prisma[0]), prisma)
    (output_dir / "README.md").write_text(citation_readme(ledger_rows, unresolved_rows), encoding="utf-8")
    (output_dir / "provisional_narrative_synthesis.md").write_text(citation_narrative(ledger_rows, unresolved_rows), encoding="utf-8")
    (output_dir / "manifest.json").write_text(
        json.dumps(citation_manifest(output_dir, ledger_rows, unresolved_rows), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"ledger": ledger_rows, "unresolved": unresolved_rows, "charms": charms, "methods": methods, "probast": probast}


INTEGRATED_ELIGIBILITY_FIELDS = [
    "provenance_origin", "source_package", "integrated_queue_id", "source_record_id", "priority_tier",
    "source_databases", "search_ids", "title", "authors", "year", "journal", "doi", "pmid",
    "retrieval_status", "verified_full_text_type", "source_full_text_file", "source_full_text_sha256",
    "legal_basis", "license", "extracted_text_file", "extracted_character_count",
    "provisional_full_text_decision", "evidence_stream", "reason_code", "provisional_reason",
    "full_text_evidence_location", "population_or_data_source", "outcome", "missing_predictor_strategy",
    "model_and_validation", "next_action", "publication_status_note", "probast_candidate", "related_record",
    "assessment_date", "assessed_by", "is_final_decision", "audit_required", "review_status",
]

INTEGRATED_UNRESOLVED_FIELDS = [
    "provenance_origin", "source_package", "integrated_queue_id", "source_record_id", "retrieval_order",
    "priority_tier", "source_databases", "search_ids", "title", "authors", "year", "journal", "doi", "pmid",
    "title_abstract_decision", "retrieval_status", "legal_pdf_candidates_discovered", "legal_xml_candidates_discovered",
    "legal_download_attempts", "access_disposition", "eligibility_disposition", "access_reason",
    "permitted_routes_checked", "next_action", "is_final_decision", "audit_required", "review_status",
]


def normalise_eligibility_row(
    row: dict[str, str], origin: str, package: str, integrated_queue_id: str = ""
) -> dict[str, str]:
    copied = {field: row.get(field, "") for field in INTEGRATED_ELIGIBILITY_FIELDS}
    copied.update(
        {
            "provenance_origin": origin,
            "source_package": package,
            "integrated_queue_id": integrated_queue_id or row.get("integrated_queue_id", ""),
            "source_record_id": row["screening_record_id"],
        }
    )
    return copied


def normalise_unresolved_row(
    row: dict[str, str], origin: str, package: str, integrated_queue_id: str = ""
) -> dict[str, str]:
    copied = {field: row.get(field, "") for field in INTEGRATED_UNRESOLVED_FIELDS}
    copied.update(
        {
            "provenance_origin": origin,
            "source_package": package,
            "integrated_queue_id": integrated_queue_id or row.get("integrated_queue_id", ""),
            "source_record_id": row["screening_record_id"],
        }
    )
    return copied


def prefix_matrix_rows(
    rows: list[dict[str, str]], origin: str, package: str
) -> list[dict[str, str]]:
    return [
        {
            "provenance_origin": origin,
            "source_package": package,
            "source_record_id": row["screening_record_id"],
            **row,
        }
        for row in rows
    ]


def integrated_supervisor_rows(ledger_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "provenance_origin": row["provenance_origin"],
            "source_package": row["source_package"],
            "source_record_id": row["source_record_id"],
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
        for row in ledger_rows
    ]


def historical_core_rows() -> list[dict[str, str]]:
    historical = read_csv(HISTORICAL_PUBMED_LOG)
    pubmed = read_csv(PUBMED_QUEUE)
    metadata: dict[str, dict[str, str]] = {}
    for row in pubmed:
        for key in (row["record_id"], row["initial_record_id"]):
            if key:
                metadata.setdefault(key, row)
    rows: list[dict[str, str]] = []
    for row in historical:
        decision = row["full_text_decision"]
        if decision not in {"include", "include_applied", "include_methodological"}:
            continue
        meta = metadata.get(row["record_id"])
        if meta is None:
            raise ValueError(f"Historical ledger row lacks PubMed metadata: {row['record_id']}")
        doi = meta["doi"] or row["doi"]
        stream = "methodological" if decision == "include_methodological" else "applied"
        rows.append(
            {
                "core_record_id": f"HIST-{row['record_id']}",
                "provenance_origin": "historical_pubmed",
                "source_package": "protected_full_text_screening_log",
                "source_record_id": row["record_id"],
                "source_decision": "include_applied" if decision == "include" else decision,
                "evidence_stream": stream,
                "title": meta["title"],
                "authors": "Not re-extracted here; see protected PubMed metadata.",
                "year": meta["year"],
                "journal": meta["journal"],
                "doi": doi,
                "pmid": meta["pmid"] or row["pmid"],
                "full_text_evidence_location": f"protected full_text_screening_log.csv row {row['record_id']}",
                "identity_key_type": "normalized_doi" if normalized_doi(doi) else "normalized_title",
                "identity_key": normalized_doi(doi) or normalized_title(meta["title"]),
                "seeded_in_initial_citation_chain": "no",
                "delta_seed_eligible": "no",
                "delta_seed_rationale": "Historical protected inclusion is retained for core accounting but is outside the post-lock delta seed set.",
                "core_lock_date": REVIEW_DATE,
                "is_final_inclusion": "no",
                "audit_required": "yes",
                "review_status": row["review_status"],
            }
        )
    return rows


def agent_core_rows(ledger_rows: list[dict[str, str]], original_seed_ids: set[str]) -> list[dict[str, str]]:
    secondary_guidance = {"C0104", "C0143"}
    rows: list[dict[str, str]] = []
    for row in ledger_rows:
        decision = row["provisional_full_text_decision"]
        if decision not in {"include_applied", "include_methodological"}:
            continue
        record_id = row["source_record_id"]
        eligible_for_delta = row["provenance_origin"] == "citation_chain" and record_id not in secondary_guidance
        rows.append(
            {
                "core_record_id": f"{row['provenance_origin'].upper()}-{record_id}",
                "provenance_origin": row["provenance_origin"],
                "source_package": row["source_package"],
                "source_record_id": record_id,
                "source_decision": decision,
                "evidence_stream": row["evidence_stream"],
                "title": row["title"],
                "authors": row["authors"],
                "year": row["year"],
                "journal": row["journal"],
                "doi": row["doi"],
                "pmid": row["pmid"],
                "full_text_evidence_location": row["full_text_evidence_location"],
                "identity_key_type": "normalized_doi" if normalized_doi(row["doi"]) else "normalized_title",
                "identity_key": normalized_doi(row["doi"]) or normalized_title(row["title"]),
                "seeded_in_initial_citation_chain": "yes" if record_id in original_seed_ids else "no",
                "delta_seed_eligible": "yes" if eligible_for_delta else "no",
                "delta_seed_rationale": (
                    "Newly provisionally included original citation-chain report; eligible for the single bounded post-lock delta check."
                    if eligible_for_delta
                    else (
                        "Secondary methodological guidance is retained in core accounting but deliberately not used as a delta-citation seed."
                        if row["provenance_origin"] == "citation_chain"
                        else "Included in core accounting but outside the permitted post-lock delta seed set."
                    )
                ),
                "core_lock_date": REVIEW_DATE,
                "is_final_inclusion": "no",
                "audit_required": "yes",
                "review_status": row["review_status"],
            }
        )
    return rows


def identity_check_rows(core_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    groups: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in core_rows:
        groups[(row["identity_key_type"], row["identity_key"])].append(row)
    rows: list[dict[str, str]] = []
    for (key_type, key), members in sorted(groups.items()):
        rows.append(
            {
                "identity_key_type": key_type,
                "identity_key": key,
                "core_record_ids": ";".join(sorted(row["core_record_id"] for row in members)),
                "record_count": str(len(members)),
                "identity_disposition": "unique" if len(members) == 1 else "requires_supervisor_duplicate_reconciliation",
                "note": "No automatic merge is made in this derived core lock.",
            }
        )
    duplicates = [row for row in rows if row["record_count"] != "1"]
    if duplicates:
        raise ValueError(f"Provisional core identity collisions: {duplicates}")
    return rows


def integrated_prisma_rows(
    ledger_rows: list[dict[str, str]],
    unresolved_rows: list[dict[str, str]],
    historical_core: list[dict[str, str]],
    agent_core: list[dict[str, str]],
) -> list[dict[str, str]]:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    access = Counter(row["provenance_origin"] for row in unresolved_rows)
    historical_streams = Counter(row["evidence_stream"] for row in historical_core)
    agent_streams = Counter(row["evidence_stream"] for row in agent_core)
    return [
        {"stage": "identification", "scope": "PubMed raw search results", "count": "712", "status": "historical, immutable export", "interpretation_boundary": "Includes duplicate PubMed search hits; not a cross-source unique-record count."},
        {"stage": "identification", "scope": "Archived external database records (Scopus, IEEE Xplore, OpenAlex)", "count": "1247", "status": "archived raw export", "interpretation_boundary": "352 Scopus + 516 IEEE Xplore + 379 archived OpenAlex records; O03 has a documented 23-record nonacquisition boundary."},
        {"stage": "identification", "scope": "Original bounded citation-chain metadata candidates", "count": "361", "status": "supplementary derived metadata", "interpretation_boundary": "Separate from the protected canonical queue; title/identifier conflicts were reconciled only in derived artifacts."},
        {"stage": "retrieval", "scope": "External full-text-review candidates", "count": "250", "status": "legal retrieval completed in prior derived package", "interpretation_boundary": "Separate agent-provisional external queue."},
        {"stage": "retrieval", "scope": "Citation-chain derived full-text-review candidates", "count": "40", "status": "legal retrieval completed in separate derived package", "interpretation_boundary": "38 original candidates plus two identity-reconciled candidates; separate from canonical queue."},
        {"stage": "retrieval", "scope": "Combined external + citation verified legal texts assessed in this integration", "count": str(len(ledger_rows)), "status": "agent first-pass assessment; pending audit", "interpretation_boundary": "57 external + 23 citation-chain texts; not a final inclusion count."},
        {"stage": "retrieval", "scope": "Combined external + citation candidates unresolved for legal access", "count": str(len(unresolved_rows)), "status": "unresolved access, not excluded", "interpretation_boundary": f"{access['external_database']} external + {access['citation_chain']} citation-chain candidates; no eligibility conclusion."},
        {"stage": "eligibility", "scope": "Agent-assessed verified texts provisionally included: applied stream", "count": str(decisions['include_applied']), "status": "not final", "interpretation_boundary": "11 external + 9 citation-chain reports, subject to source-level and supervisor audit."},
        {"stage": "eligibility", "scope": "Agent-assessed verified texts provisionally included: methodological stream", "count": str(decisions['include_methodological']), "status": "not final", "interpretation_boundary": "16 external + 8 citation-chain reports; methodological stream is not PROBAST-appraised."},
        {"stage": "eligibility", "scope": "Agent-assessed verified texts unresolved eligibility", "count": str(decisions['unresolved_eligibility']), "status": "needs audit/clarification", "interpretation_boundary": "7 external + 2 citation-chain texts; not exclusions."},
        {"stage": "eligibility", "scope": "Agent-assessed verified texts retained background only", "count": str(decisions['background_only']), "status": "not final", "interpretation_boundary": "10 external + 1 citation-chain texts."},
        {"stage": "eligibility", "scope": "Agent-assessed verified texts provisionally excluded", "count": str(decisions['exclude']), "status": "not final", "interpretation_boundary": "13 external + 3 citation-chain texts; explicit reasons remain auditable."},
        {"stage": "historical", "scope": "Protected historical PubMed provisional inclusions carried into core accounting", "count": str(len(historical_core)), "status": "not re-adjudicated by this package", "interpretation_boundary": f"{historical_streams['applied']} applied + {historical_streams['methodological']} methodological historical decisions; preserve the protected ledger."},
        {"stage": "core_lock", "scope": "Record-level provisional core at this locked derived snapshot", "count": str(len(historical_core) + len(agent_core)), "status": "not final; scope lock only", "interpretation_boundary": f"{historical_streams['applied'] + agent_streams['applied']} applied + {historical_streams['methodological'] + agent_streams['methodological']} methodological records. The lock permits one bounded delta check only; it is not final PRISMA or final inclusion."},
    ]


def integrated_readme(
    ledger_rows: list[dict[str, str]],
    unresolved_rows: list[dict[str, str]],
    historical_core: list[dict[str, str]],
    agent_core: list[dict[str, str]],
    delta_rows: list[dict[str, str]],
) -> str:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    external_unresolved = sum(row["provenance_origin"] == "external_database" for row in unresolved_rows)
    citation_unresolved = sum(row["provenance_origin"] == "citation_chain" for row in unresolved_rows)
    return f"""# Integrated Provisional SLR Review and Core Lock

**Run:** `{INTEGRATED_RUN_ID}`  
**Date:** {REVIEW_DATE}  
**Status:** `{CORE_STATUS}`

## Scope and non-finality

This derived package integrates, without overwriting, the existing external first-pass
full-text review with the citation-chain first-pass review created on the same date. It
carries protected historical PubMed provisional inclusions into a **record-level accounting
lock only**. It does not edit raw exports, protected PubMed ledgers, citation-chain source
files, legal retrieval ledgers, extracted texts, or the 1,611-record canonical queue.

No result here is a final eligibility decision, final inclusion count, final PROBAST appraisal,
or final PRISMA flow. The same agent performed the first-pass work; no independent
second-review claim is made.

## Integrated legal-full-text assessment

| Decision | External + citation verified texts |
| --- | ---: |
| `include_applied` | {decisions['include_applied']} |
| `include_methodological` | {decisions['include_methodological']} |
| `unresolved_eligibility` | {decisions['unresolved_eligibility']} |
| `background_only` | {decisions['background_only']} |
| `exclude` | {decisions['exclude']} |
| **Assessed verified legal texts** | **{len(ledger_rows)}** |

`{len(unresolved_rows)}` additional candidates are `unresolved_access`
({external_unresolved} external + {citation_unresolved} citation-chain); none is excluded for access.

## Provisional core lock

| Core component | Records |
| --- | ---: |
| Protected historical PubMed provisional inclusions (not re-adjudicated) | {len(historical_core)} |
| Agent-assessed external/citation provisional includes | {len(agent_core)} |
| **Record-level provisional core** | **{len(historical_core) + len(agent_core)}** |
| New original citation-chain reports eligible for the one bounded delta check | {len(delta_rows)} |

The core is a versioned snapshot for delta-check scope control only. It does not supersede
or finalise source ledgers. Secondary methodological reviews/guidance are retained in core
accounting but not used as new citation seeds.

## Artifacts

- `integrated_full_text_eligibility_ledger.csv`: all 80 assessed texts in one normalised schema.
- `integrated_unresolved_access_ledger.csv`: all 210 access-unresolved candidates.
- `integrated_provisional_applied_charms_matrix.csv`: 20 first-pass applied rows.
- `integrated_provisional_methodological_evidence_matrix.csv`: 24 first-pass methodological rows.
- `integrated_provisional_probast_appraisal.csv`: 20 first-pass signals only.
- `integrated_supervisor_full_text_audit_sheet.csv`: 80 confirm/override/needs-discussion rows.
- `provisional_core_lock_ledger.csv` and `provisional_core_identity_check.csv`: locked scope and non-destructive identity check.
- `provisional_core_delta_seed_ledger.csv` and `bounded_delta_check_plan.md`: the only allowed seed set and fixed method boundary for the subsequent bounded delta citation check.
- `integrated_prisma_2020_provisional_accounting.csv` and `provisional_narrative_synthesis.md`: transparent non-final accounting and synthesis.
"""


def integrated_narrative(
    ledger_rows: list[dict[str, str]], unresolved_rows: list[dict[str, str]], core_rows: list[dict[str, str]]
) -> str:
    decisions = Counter(row["provisional_full_text_decision"] for row in ledger_rows)
    streams = Counter(row["evidence_stream"] for row in core_rows)
    return f"""# Integrated Provisional Narrative Synthesis and Core Lock

**Run:** `{INTEGRATED_RUN_ID}`  
**Scope:** 57 external verified legal texts, 23 citation-chain verified legal texts, and
protected historical PubMed inclusions carried only for record-level core accounting.

## Non-finality boundary

This is a derived integration, not a new independent review. The historical PubMed ledger is
not re-adjudicated. External/citation full-text decisions, extraction, PROBAST-style signals,
and counts are agent-provisional pending supervisor/substantive audit. The core lock is only a
reproducible scope boundary for one bounded delta citation check.

## Integrated assessed evidence

- `{decisions['include_applied']}` agent-assessed applied and `{decisions['include_methodological']}` methodological provisional includes;
  `{decisions['unresolved_eligibility']}` verified texts remain eligibility-unresolved.
- `{len(unresolved_rows)}` external/citation candidates remain `unresolved_access`; lack of a lawful verified text is never an exclusion.
- The record-level provisional core contains `{len(core_rows)}` records: `{streams['applied']}` applied and
  `{streams['methodological']}` methodological. This is **not** a final included-study count.

## Synthesis relevant to the thesis design

1. **Direct comparison remains the central gap.** Across assessed external and citation-chain
   applied reports, missingness is most often handled through complete-record selection, deleting
   high-missingness variables/records, one imputer, or interpolation. No assessed report jointly
   evaluates CCA, MI, and IPW for an adult NHANES-like HbA1c-defined screening target under
   temporal validation while reporting prediction coverage, discrimination, and calibration.
2. **Cohort and validation designs are heterogeneous.** The expanded set includes population
   surveys, EHRs, health-check programmes, genomic cohorts, and claims cohorts. C0036/C0302 add
   external-validation examples; C0240/C0243/C0252 add prospective outcomes; C0307 adds direct
   NHANES lifestyle modelling. These cannot be pooled as one missing-data effect.
3. **Outcome leakage and deployment timing need explicit prespecification.** C0269 places FBG in
   both a contemporaneous diagnostic outcome and predictors; C0213 uses current biomarkers for a
   next-year FPG-defined class. These observations reinforce separating index/predictor windows
   from the HbA1c/reference measurement in the thesis protocol.
4. **Methodological evidence supports nested workflows, not a universal winner.** C0035/C0076 show
   that imputation and selection/validation uncertainty should be propagated; C0241 highlights
   imputation/substantive-model compatibility; C0294 addresses prediction-time missing predictors.
   Heterogeneous mechanisms, models, and estimands prevent a blanket method ranking.

## Locked delta-check scope

Only newly provisionally included **original citation-chain reports** not present among the eight
initial citation seeds are listed in `provisional_core_delta_seed_ledger.csv`. Secondary
methodological reviews/guidance are retained in core accounting but deliberately not used as delta
seeds. Historical and external inclusions likewise remain in accounting but do not authorise
expanded chaining. Any delta output is a separate bounded metadata-only artifact and cannot alter
this lock retrospectively.

## Design/reporting implications to preserve

- Predefine outcome, index time, predictor availability, and the HbA1c/reference-test role so diagnostic criteria cannot leak into predictors.
- Report missingness amount/pattern, CCA/MI/IPW specifications, fitting unit, prediction coverage, and exclusions for every strategy.
- Nest imputation, tuning, feature selection, resampling, and weighting in development and validation; report discrimination, calibration, Brier-type performance, threshold utility, uncertainty, and temporal performance.
- Treat IPW as a separately specified observation model with positivity/weight diagnostics, rather than inferring its value from MI-only literature.
"""


def bounded_delta_plan(delta_rows: list[dict[str, str]]) -> str:
    return f"""# Locked Plan for the One-Time Bounded Citation Delta Check

**Locked core run:** `{INTEGRATED_RUN_ID}`  
**Lock date:** {REVIEW_DATE}  
**Status:** agent-provisional scope control; pending supervisor/substantive audit

## Authorised input

The only seeds are the **{len(delta_rows)}** rows in
`provisional_core_delta_seed_ledger.csv`. They are newly provisionally included,
original citation-chain reports. Historical PubMed inclusions, external-database
inclusions, initial eight citation seeds, and secondary methodological reviews/
guidance are explicitly excluded from the delta seed set.

## Fixed query boundary

1. Query public OpenAlex bibliographic metadata only.
2. Resolve each seed by DOI, then request **forward citations only**.
3. Use **one hop only** with no recursive expansion.
4. Request at most **five** most-recent citing works per resolved seed, ordered by
   publication date descending.
5. Archive raw request/response metadata, query status, and any cap/truncation.
6. Deduplicate within the delta by OpenAlex work ID; check exact normalized DOI
   against the protected canonical queue and original citation-chain ledger before
   a title fallback. Conflicting populated identifiers remain unresolved.
7. Apply only an agent-provisional title/abstract routing decision to new unique
   metadata records. `full_text_review` is a queue state, not inclusion.

## Prohibitions

- no new broad database search;
- no backward citation chaining;
- no recursive/second-hop citation chaining;
- no expansion from other core records;
- no automatic full-text retrieval, paywall access, or full-text eligibility
  decision; and
- no modification of the locked core, protected ledgers, source exports, or
  historical decisions.

Any subsequent retrieval or further citation expansion requires a separately
authorised, derived, and audited action. This plan does not establish final
eligibility, final PRISMA accounting, or independent duplicate review.
"""


def integrated_manifest(
    output_dir: Path,
    ledger_rows: list[dict[str, str]],
    unresolved_rows: list[dict[str, str]],
    core_rows: list[dict[str, str]],
    delta_rows: list[dict[str, str]],
    citation_output: Path,
) -> dict[str, Any]:
    inputs = {
        "external_eligibility_ledger": EXTERNAL_REVIEW_DIR / "provisional_full_text_eligibility_ledger.csv",
        "external_unresolved_access_ledger": EXTERNAL_REVIEW_DIR / "unresolved_access_ledger.csv",
        "citation_eligibility_ledger": citation_output / "provisional_full_text_eligibility_ledger.csv",
        "citation_unresolved_access_ledger": citation_output / "unresolved_access_ledger.csv",
        "historical_pubmed_full_text_log": HISTORICAL_PUBMED_LOG,
        "protected_pubmed_queue": PUBMED_QUEUE,
        "initial_citation_chain_manifest": INITIAL_CITATION_DIR / "manifest.json",
    }
    files = sorted(path.name for path in output_dir.iterdir() if path.is_file())
    return {
        "run_id": INTEGRATED_RUN_ID,
        "created_at_utc": utc_now(),
        "review_date": REVIEW_DATE,
        "status": CORE_STATUS,
        "reviewer": REVIEWER,
        "independent_second_reviewer_claimed": False,
        "raw_exports_modified": False,
        "historical_pubmed_ledger_modified": False,
        "canonical_queue_modified": False,
        "citation_source_ledger_modified": False,
        "source_input_sha256": {name: sha256(path) for name, path in inputs.items()},
        "assessed_verified_legal_full_texts": len(ledger_rows),
        "assessed_decision_counts": dict(sorted(Counter(row["provisional_full_text_decision"] for row in ledger_rows).items())),
        "unresolved_access_records": len(unresolved_rows),
        "provisional_core_record_count": len(core_rows),
        "delta_seed_record_count": len(delta_rows),
        "delta_scope": {
            "permitted": "one bounded, metadata-only citation delta check using exactly the rows in provisional_core_delta_seed_ledger.csv",
            "direction": "forward only",
            "depth": 1,
            "max_forward_per_seed": 5,
            "sort": "publication_date descending",
            "excluded": "no new broad database searches, backward/recursive citation chaining, or automatic full-text retrieval",
            "secondary_guidance_not_seeded": ["C0104", "C0143"],
        },
        "outputs": files,
        "output_sha256": {name: sha256(output_dir / name) for name in files if name != "manifest.json"},
        "non_finality": [
            "The core lock is a reproducible scope snapshot, not final eligibility or inclusion.",
            "All substantive decisions require user/supervisor audit; no independent double review is claimed.",
            "Unresolved legal-access records are not exclusions.",
        ],
    }


def output_integrated_package(
    output_dir: Path, overwrite: bool, citation_data: dict[str, list[dict[str, str]]], citation_output: Path
) -> None:
    prepare_output_dir(output_dir, overwrite)
    external_ledger = read_csv(EXTERNAL_REVIEW_DIR / "provisional_full_text_eligibility_ledger.csv")
    external_unresolved = read_csv(EXTERNAL_REVIEW_DIR / "unresolved_access_ledger.csv")
    external_charms = read_csv(EXTERNAL_REVIEW_DIR / "provisional_applied_charms_matrix.csv")
    external_methods = read_csv(EXTERNAL_REVIEW_DIR / "provisional_methodological_evidence_matrix.csv")
    external_probast = read_csv(EXTERNAL_REVIEW_DIR / "provisional_probast_appraisal.csv")
    if len(external_ledger) != 57 or len(external_unresolved) != 193:
        raise ValueError("Unexpected external source-package count")
    integrated_ledger = [
        normalise_eligibility_row(row, "external_database", "20261004_cross_source_provisional_full_text_review")
        for row in external_ledger
    ]
    integrated_ledger += [
        normalise_eligibility_row(row, "citation_chain", CITATION_RUN_ID) for row in citation_data["ledger"]
    ]
    integrated_unresolved = [
        normalise_unresolved_row(row, "external_database", "20261004_cross_source_provisional_full_text_review")
        for row in external_unresolved
    ]
    integrated_unresolved += [
        normalise_unresolved_row(row, "citation_chain", CITATION_RUN_ID) for row in citation_data["unresolved"]
    ]
    if len(integrated_ledger) != 80 or len(integrated_unresolved) != 210:
        raise ValueError("Integrated full-text count mismatch")
    charms = prefix_matrix_rows(external_charms, "external_database", "20261004_cross_source_provisional_full_text_review")
    charms += prefix_matrix_rows(citation_data["charms"], "citation_chain", CITATION_RUN_ID)
    methods = prefix_matrix_rows(external_methods, "external_database", "20261004_cross_source_provisional_full_text_review")
    methods += prefix_matrix_rows(citation_data["methods"], "citation_chain", CITATION_RUN_ID)
    probast = prefix_matrix_rows(external_probast, "external_database", "20261004_cross_source_provisional_full_text_review")
    probast += prefix_matrix_rows(citation_data["probast"], "citation_chain", CITATION_RUN_ID)
    if len(charms) != 20 or len(methods) != 24 or len(probast) != 20:
        raise ValueError("Integrated CHARMS/methodological/PROBAST count mismatch")
    initial_seed_rows = read_csv(INITIAL_CITATION_DIR / "citation_seed_ledger.csv")
    initial_seed_ids = {row["seed_screening_record_id"] for row in initial_seed_rows}
    historical_core = historical_core_rows()
    agent_core = agent_core_rows(integrated_ledger, initial_seed_ids)
    core_rows = historical_core + agent_core
    if len(historical_core) != 109 or len(agent_core) != 44 or len(core_rows) != 153:
        raise ValueError(
            f"Unexpected core count: historical={len(historical_core)}, agent={len(agent_core)}, total={len(core_rows)}"
        )
    identity_rows = identity_check_rows(core_rows)
    delta_rows = [row for row in core_rows if row["delta_seed_eligible"] == "yes"]
    if len(delta_rows) != 15:
        raise ValueError(f"Expected 15 delta seeds, found {len(delta_rows)}")
    expected_decisions = {
        "include_applied": 20,
        "include_methodological": 24,
        "unresolved_eligibility": 9,
        "background_only": 11,
        "exclude": 16,
    }
    if dict(Counter(row["provisional_full_text_decision"] for row in integrated_ledger)) != expected_decisions:
        raise ValueError("Integrated decision count validation failed")
    supervisor = integrated_supervisor_rows(integrated_ledger)
    prisma = integrated_prisma_rows(integrated_ledger, integrated_unresolved, historical_core, agent_core)
    write_csv(output_dir / "integrated_full_text_eligibility_ledger.csv", INTEGRATED_ELIGIBILITY_FIELDS, integrated_ledger)
    write_csv(output_dir / "integrated_unresolved_access_ledger.csv", INTEGRATED_UNRESOLVED_FIELDS, integrated_unresolved)
    write_csv(output_dir / "integrated_provisional_applied_charms_matrix.csv", list(charms[0]), charms)
    write_csv(output_dir / "integrated_provisional_methodological_evidence_matrix.csv", list(methods[0]), methods)
    write_csv(output_dir / "integrated_provisional_probast_appraisal.csv", list(probast[0]), probast)
    write_csv(output_dir / "integrated_supervisor_full_text_audit_sheet.csv", list(supervisor[0]), supervisor)
    write_csv(output_dir / "integrated_prisma_2020_provisional_accounting.csv", list(prisma[0]), prisma)
    write_csv(output_dir / "provisional_core_lock_ledger.csv", list(core_rows[0]), core_rows)
    write_csv(output_dir / "provisional_core_identity_check.csv", list(identity_rows[0]), identity_rows)
    write_csv(output_dir / "provisional_core_delta_seed_ledger.csv", list(delta_rows[0]), delta_rows)
    (output_dir / "README.md").write_text(
        integrated_readme(integrated_ledger, integrated_unresolved, historical_core, agent_core, delta_rows), encoding="utf-8"
    )
    (output_dir / "provisional_narrative_synthesis.md").write_text(
        integrated_narrative(integrated_ledger, integrated_unresolved, core_rows), encoding="utf-8"
    )
    (output_dir / "bounded_delta_check_plan.md").write_text(bounded_delta_plan(delta_rows), encoding="utf-8")
    manifest = integrated_manifest(
        output_dir, integrated_ledger, integrated_unresolved, core_rows, delta_rows, citation_output
    )
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--citation-output-dir", type=Path, default=DEFAULT_CITATION_OUTPUT)
    parser.add_argument("--integrated-output-dir", type=Path, default=DEFAULT_INTEGRATED_OUTPUT)
    parser.add_argument(
        "--overwrite-derived",
        action="store_true",
        help="replace pre-existing disposable derived output directories; never use on supervisor-edited files",
    )
    args = parser.parse_args()
    citation_output = args.citation_output_dir.resolve()
    integrated_output = args.integrated_output_dir.resolve()
    if citation_output == integrated_output:
        raise ValueError("Citation and integrated output directories must differ")
    citation_data = output_citation_package(citation_output, args.overwrite_derived)
    output_integrated_package(integrated_output, args.overwrite_derived, citation_data, citation_output)
    decisions = Counter(row["provisional_full_text_decision"] for row in citation_data["ledger"])
    print(f"Built citation package: {citation_output}")
    print(f"Built integrated package: {integrated_output}")
    print("Citation decision counts:", dict(sorted(decisions.items())))


if __name__ == "__main__":
    main()
