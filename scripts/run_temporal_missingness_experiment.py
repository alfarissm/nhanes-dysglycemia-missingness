"""Run the locked CCA, MI, IPW, and reduced-model temporal comparison."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer
from sklearn.linear_model import BayesianRidge, LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score, roc_curve
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COHORT_PATH = PROJECT_ROOT / "data" / "processed" / "nhanes_analytic_cohort_v0_1.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "results" / "temporal_missingness_v0_1"
PREDICTORS = [
    "age_years",
    "sex_code",
    "race_ethnicity_code",
    "education_code",
    "income_to_poverty_ratio",
    "bmi",
    "waist_cm",
    "systolic_bp_mean",
    "diastolic_bp_mean",
    "hypertension_history_code",
    "ever_smoked_code",
]
NUMERIC_PREDICTORS = [
    "age_years",
    "income_to_poverty_ratio",
    "bmi",
    "waist_cm",
    "systolic_bp_mean",
    "diastolic_bp_mean",
]
CATEGORICAL_PREDICTORS = [
    "sex_code",
    "race_ethnicity_code",
    "education_code",
    "hypertension_history_code",
    "ever_smoked_code",
]
IPW_AUXILIARY_PREDICTORS = ["age_years", "sex_code", "race_ethnicity_code"]
REDUCED_PREDICTORS = [
    "age_years",
    "sex_code",
    "race_ethnicity_code",
    "education_code",
    "hypertension_history_code",
    "ever_smoked_code",
]
DEFAULT_TARGET = "dysglycemia_hba1c_5_7"
TARGET = DEFAULT_TARGET
SENSITIVITY_TARGET = 0.80
ExperimentProgressCallback = Callable[[str, int], None]


def report_experiment_progress(
    progress_callback: ExperimentProgressCallback | None,
    description: str,
    advance: int = 1,
) -> None:
    """Send one or more completed work units to an optional progress reporter."""
    if progress_callback is not None:
        progress_callback(description, advance)


def experiment_progress_total(n_imputations: int, n_folds: int) -> int:
    """Return the exact number of progress units emitted by ``run_experiment``."""
    return n_folds * (2 * n_imputations + 4) + 3 * n_imputations + 30


@contextmanager
def experiment_terminal_progress(
    n_imputations: int,
    n_folds: int,
    *,
    description: str = "Analisis temporal",
):
    """Provide a tqdm callback for CLI runs, with a readable fallback."""
    total = experiment_progress_total(n_imputations, n_folds)
    try:
        from tqdm.auto import tqdm
    except ImportError:
        completed = 0
        last_description = ""
        print("tqdm tidak tersedia; progres akan ditampilkan sebagai teks.")

        def progress_callback(message: str, advance: int = 1) -> None:
            nonlocal completed, last_description
            completed += advance
            if message != last_description or completed == total:
                print(f"[{completed}/{total}] {message}")
            last_description = message

        yield progress_callback
    else:
        with tqdm(total=total, desc=description, unit="langkah") as progress_bar:

            def progress_callback(message: str, advance: int = 1) -> None:
                progress_bar.set_postfix_str(message)
                progress_bar.update(advance)

            yield progress_callback


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort-path", type=Path, default=DEFAULT_COHORT_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--n-imputations", type=int, default=20)
    parser.add_argument("--n-folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=20260915)
    parser.add_argument(
        "--target",
        choices=["dysglycemia_hba1c_5_7", "diabetes_hba1c_6_5"],
        default=DEFAULT_TARGET,
    )
    parser.add_argument(
        "--strict-pregnancy",
        action="store_true",
        help="Exclude females age 20-44 without an explicit nonpregnant status.",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Use two imputations and two folds for a smoke test only.",
    )
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def complete_case_mask(frame: pd.DataFrame, predictors: list[str]) -> pd.Series:
    return frame[predictors].notna().all(axis=1)


def apply_strict_pregnancy_filter(frame: pd.DataFrame) -> pd.DataFrame:
    required_columns = {"sex_code", "age_years", "pregnancy_status_code"}
    missing_columns = sorted(required_columns - set(frame.columns))
    if missing_columns:
        raise ValueError(f"Strict pregnancy filter needs: {missing_columns}")
    pregnancy_target = frame["sex_code"].eq(2) & frame["age_years"].between(20, 44)
    retained = ~pregnancy_target | frame["pregnancy_status_code"].eq(2)
    return frame.loc[retained].copy()


def predictor_types(predictors: list[str]) -> tuple[list[str], list[str]]:
    numeric = [column for column in predictors if column in NUMERIC_PREDICTORS]
    categorical = [column for column in predictors if column in CATEGORICAL_PREDICTORS]
    unknown = sorted(set(predictors) - set(numeric) - set(categorical))
    if unknown:
        raise ValueError(f"Unknown predictor types: {unknown}")
    return numeric, categorical


def make_preprocessor(predictors: list[str]) -> ColumnTransformer:
    numeric, categorical = predictor_types(predictors)
    transformers = []
    if numeric:
        transformers.append(("numeric", StandardScaler(), numeric))
    if categorical:
        transformers.append(
            ("categorical", OneHotEncoder(handle_unknown="ignore"), categorical)
        )
    return ColumnTransformer(transformers, remainder="drop")


def make_prediction_model(
    predictors: list[str],
    hyperparameters: dict[str, float],
    seed: int,
) -> Pipeline:
    return Pipeline(
        [
            ("preprocess", make_preprocessor(predictors)),
            (
                "model",
                LogisticRegression(
                    penalty="elasticnet",
                    solver="saga",
                    l1_ratio=hyperparameters["l1_ratio"],
                    C=hyperparameters["C"],
                    max_iter=5000,
                    tol=1e-3,
                    random_state=seed,
                ),
            ),
        ]
    )


def tune_shared_hyperparameters(
    development: pd.DataFrame,
    n_folds: int,
    seed: int,
    progress_callback: ExperimentProgressCallback | None = None,
) -> tuple[dict[str, float], float]:
    complete_development = development.loc[complete_case_mask(development, PREDICTORS)].copy()
    y = complete_development[TARGET].astype(int)
    cv = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=seed)
    base_model = make_prediction_model(PREDICTORS, {"C": 1.0, "l1_ratio": 0.5}, seed)
    search = GridSearchCV(
        estimator=base_model,
        param_grid={"model__C": [0.01, 0.1, 1.0, 10.0], "model__l1_ratio": [0.1, 0.5, 0.9]},
        scoring="roc_auc",
        cv=cv,
        n_jobs=-1,
        refit=True,
    )
    search.fit(complete_development[PREDICTORS], y)
    report_experiment_progress(
        progress_callback,
        f"Tuning elastic-net selesai ({len(search.cv_results_['params']) * n_folds} fit CV)",
    )
    return (
        {
            "C": float(search.best_params_["model__C"]),
            "l1_ratio": float(search.best_params_["model__l1_ratio"]),
        },
        float(search.best_score_),
    )


def fit_cca_model(
    development: pd.DataFrame,
    predictors: list[str],
    hyperparameters: dict[str, float],
    seed: int,
) -> Pipeline:
    complete = complete_case_mask(development, predictors)
    model = make_prediction_model(predictors, hyperparameters, seed)
    model.fit(development.loc[complete, predictors], development.loc[complete, TARGET].astype(int))
    return model


def predict_complete_case_model(
    model: Pipeline,
    frame: pd.DataFrame,
    predictors: list[str],
) -> np.ndarray:
    predictions = np.full(len(frame), np.nan)
    complete = complete_case_mask(frame, predictors)
    predictions[complete.to_numpy()] = model.predict_proba(frame.loc[complete, predictors])[:, 1]
    return predictions


def fit_completion_model(development: pd.DataFrame, seed: int) -> Pipeline:
    completion = complete_case_mask(development, PREDICTORS).astype(int)
    model = Pipeline(
        [
            ("preprocess", make_preprocessor(IPW_AUXILIARY_PREDICTORS)),
            (
                "model",
                LogisticRegression(
                    penalty="l2",
                    solver="lbfgs",
                    max_iter=2000,
                    random_state=seed,
                ),
            ),
        ]
    )
    model.fit(development[IPW_AUXILIARY_PREDICTORS], completion)
    return model


def completion_weights(
    completion_model: Pipeline,
    frame: pd.DataFrame,
    development_completion_rate: float,
) -> np.ndarray:
    probabilities = completion_model.predict_proba(frame[IPW_AUXILIARY_PREDICTORS])[:, 1]
    probabilities = np.clip(probabilities, 1e-6, 1.0)
    return development_completion_rate / probabilities


def trim_complete_case_weights(
    weights: np.ndarray,
    complete: pd.Series,
    bounds: tuple[float, float] | None = None,
) -> tuple[np.ndarray, tuple[float, float]]:
    complete_values = weights[complete.to_numpy()]
    if bounds is None:
        bounds = tuple(float(value) for value in np.quantile(complete_values, [0.01, 0.99]))
    output = weights.copy()
    output[complete.to_numpy()] = np.clip(complete_values, bounds[0], bounds[1])
    return output, bounds


def fit_ipw_model(
    development: pd.DataFrame,
    hyperparameters: dict[str, float],
    seed: int,
    trim: bool = False,
) -> tuple[Pipeline, Pipeline, np.ndarray, tuple[float, float] | None]:
    complete = complete_case_mask(development, PREDICTORS)
    completion_model = fit_completion_model(development, seed)
    weights = completion_weights(completion_model, development, float(complete.mean()))
    trim_bounds = None
    if trim:
        weights, trim_bounds = trim_complete_case_weights(weights, complete)
    model = make_prediction_model(PREDICTORS, hyperparameters, seed)
    model.fit(
        development.loc[complete, PREDICTORS],
        development.loc[complete, TARGET].astype(int),
        model__sample_weight=weights[complete.to_numpy()],
    )
    return model, completion_model, weights, trim_bounds


def imputation_bounds(development: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    lower_bounds = []
    upper_bounds = []
    categorical_values: dict[str, np.ndarray] = {}
    for predictor in PREDICTORS:
        observed = development[predictor].dropna()
        if observed.empty:
            raise ValueError(f"No observed development values for {predictor}")
        lower_bounds.append(float(observed.min()))
        upper_bounds.append(float(observed.max()))
        if predictor in CATEGORICAL_PREDICTORS:
            categorical_values[predictor] = np.sort(observed.unique().astype(float))
    return np.asarray(lower_bounds), np.asarray(upper_bounds), categorical_values


def postprocess_imputed(
    values: np.ndarray,
    categorical_values: dict[str, np.ndarray],
) -> pd.DataFrame:
    frame = pd.DataFrame(values, columns=PREDICTORS)
    for predictor, valid_values in categorical_values.items():
        raw_values = frame[predictor].to_numpy()
        nearest_index = np.abs(raw_values[:, None] - valid_values[None, :]).argmin(axis=1)
        frame[predictor] = valid_values[nearest_index]
    return frame


def fit_mi_ensemble(
    development: pd.DataFrame,
    hyperparameters: dict[str, float],
    n_imputations: int,
    seed: int,
    progress_callback: ExperimentProgressCallback | None = None,
    progress_label: str = "MI",
) -> list[tuple[IterativeImputer, Pipeline, dict[str, np.ndarray]]]:
    lower_bounds, upper_bounds, categorical_values = imputation_bounds(development)
    ensemble = []
    for imputation_index in range(n_imputations):
        imputer = IterativeImputer(
            estimator=BayesianRidge(),
            max_iter=20,
            sample_posterior=True,
            random_state=seed + imputation_index,
            min_value=lower_bounds,
            max_value=upper_bounds,
            skip_complete=True,
        )
        imputer.fit(development[PREDICTORS])
        imputed_development = postprocess_imputed(
            imputer.transform(development[PREDICTORS]), categorical_values
        )
        model = make_prediction_model(PREDICTORS, hyperparameters, seed + imputation_index)
        model.fit(imputed_development, development[TARGET].astype(int))
        ensemble.append((imputer, model, categorical_values))
        report_experiment_progress(
            progress_callback,
            f"{progress_label}: imputasi {imputation_index + 1}/{n_imputations}",
        )
    return ensemble


def predict_mi_ensemble(
    ensemble: list[tuple[IterativeImputer, Pipeline, dict[str, np.ndarray]]],
    frame: pd.DataFrame,
    progress_callback: ExperimentProgressCallback | None = None,
    progress_label: str = "Prediksi MI",
) -> np.ndarray:
    probabilities = []
    for imputation_index, (imputer, model, categorical_values) in enumerate(ensemble, start=1):
        imputed = postprocess_imputed(imputer.transform(frame[PREDICTORS]), categorical_values)
        probabilities.append(model.predict_proba(imputed)[:, 1])
        report_experiment_progress(
            progress_callback,
            f"{progress_label}: imputasi {imputation_index}/{len(ensemble)}",
        )
    return np.mean(np.vstack(probabilities), axis=0)


def oof_predictions(
    development: pd.DataFrame,
    hyperparameters: dict[str, float],
    n_imputations: int,
    n_folds: int,
    seed: int,
    progress_callback: ExperimentProgressCallback | None = None,
) -> dict[str, np.ndarray]:
    y = development[TARGET].astype(int).to_numpy()
    folds = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=seed)
    predictions = {
        "cca": np.full(len(development), np.nan),
        "mi": np.full(len(development), np.nan),
        "ipw": np.full(len(development), np.nan),
        "ipw_trimmed": np.full(len(development), np.nan),
        "reduced": np.full(len(development), np.nan),
    }
    for fold_index, (train_index, validation_index) in enumerate(folds.split(development, y)):
        train = development.iloc[train_index].reset_index(drop=True)
        validation = development.iloc[validation_index].reset_index(drop=True)

        cca = fit_cca_model(train, PREDICTORS, hyperparameters, seed + fold_index)
        predictions["cca"][validation_index] = predict_complete_case_model(cca, validation, PREDICTORS)
        report_experiment_progress(
            progress_callback, f"OOF fold {fold_index + 1}/{n_folds}: CCA"
        )

        ipw, _, _, _ = fit_ipw_model(train, hyperparameters, seed + 100 + fold_index)
        predictions["ipw"][validation_index] = predict_complete_case_model(ipw, validation, PREDICTORS)
        report_experiment_progress(
            progress_callback, f"OOF fold {fold_index + 1}/{n_folds}: IPW"
        )

        ipw_trimmed, _, _, _ = fit_ipw_model(
            train, hyperparameters, seed + 150 + fold_index, trim=True
        )
        predictions["ipw_trimmed"][validation_index] = predict_complete_case_model(
            ipw_trimmed, validation, PREDICTORS
        )
        report_experiment_progress(
            progress_callback, f"OOF fold {fold_index + 1}/{n_folds}: IPW-trimmed"
        )

        reduced = fit_cca_model(train, REDUCED_PREDICTORS, hyperparameters, seed + 200 + fold_index)
        predictions["reduced"][validation_index] = predict_complete_case_model(
            reduced, validation, REDUCED_PREDICTORS
        )
        report_experiment_progress(
            progress_callback, f"OOF fold {fold_index + 1}/{n_folds}: reduced"
        )

        mi = fit_mi_ensemble(
            train,
            hyperparameters,
            n_imputations=n_imputations,
            seed=seed + 1000 + fold_index * n_imputations,
            progress_callback=progress_callback,
            progress_label=f"OOF fold {fold_index + 1}/{n_folds}: MI",
        )
        predictions["mi"][validation_index] = predict_mi_ensemble(
            mi,
            validation,
            progress_callback=progress_callback,
            progress_label=f"OOF fold {fold_index + 1}/{n_folds}: prediksi MI",
        )
    return predictions


def select_threshold(y: np.ndarray, predictions: np.ndarray) -> tuple[float, float, int]:
    observed = np.isfinite(predictions)
    y_observed = y[observed]
    p_observed = predictions[observed]
    _, true_positive_rate, thresholds = roc_curve(y_observed, p_observed)
    eligible = np.flatnonzero(true_positive_rate >= SENSITIVITY_TARGET)
    eligible = eligible[np.isfinite(thresholds[eligible])]
    if not len(eligible):
        raise ValueError("No finite threshold reaches the prespecified sensitivity target")
    selected_index = eligible[np.argmax(thresholds[eligible])]
    return float(thresholds[selected_index]), float(true_positive_rate[selected_index]), int(observed.sum())


def safe_ratio(numerator: float, denominator: float) -> float:
    return float(numerator / denominator) if denominator else float("nan")


def calibration_values(y: np.ndarray, predictions: np.ndarray, weights: np.ndarray | None) -> tuple[float, float]:
    clipped = np.clip(predictions, 1e-6, 1 - 1e-6)
    log_odds = np.log(clipped / (1 - clipped)).reshape(-1, 1)
    calibration_model = LogisticRegression(penalty=None, solver="lbfgs", max_iter=2000)
    calibration_model.fit(log_odds, y, sample_weight=weights)
    return float(calibration_model.intercept_[0]), float(calibration_model.coef_[0, 0])


def metric_values(
    y: np.ndarray,
    predictions: np.ndarray,
    threshold: float,
    weights: np.ndarray | None = None,
) -> dict[str, float]:
    predicted_positive = predictions >= threshold
    if weights is None:
        weights = np.ones(len(y), dtype=float)
    true_positive = float(weights[(y == 1) & predicted_positive].sum())
    false_positive = float(weights[(y == 0) & predicted_positive].sum())
    true_negative = float(weights[(y == 0) & ~predicted_positive].sum())
    false_negative = float(weights[(y == 1) & ~predicted_positive].sum())
    has_both_outcome_classes = len(np.unique(y)) == 2
    calibration_intercept, calibration_slope = (
        calibration_values(y, predictions, weights)
        if has_both_outcome_classes
        else (float("nan"), float("nan"))
    )
    return {
        "participants": int(len(y)),
        "weighted_participants": float(weights.sum()),
        "events": float(weights[y == 1].sum()),
        "event_rate": safe_ratio(float(weights[y == 1].sum()), float(weights.sum())),
        "auroc": float(roc_auc_score(y, predictions, sample_weight=weights))
        if has_both_outcome_classes
        else float("nan"),
        "auprc": float(average_precision_score(y, predictions, sample_weight=weights))
        if has_both_outcome_classes
        else float("nan"),
        "brier_score": float(brier_score_loss(y, predictions, sample_weight=weights)),
        "calibration_intercept": calibration_intercept,
        "calibration_slope": calibration_slope,
        "sensitivity": safe_ratio(true_positive, true_positive + false_negative),
        "specificity": safe_ratio(true_negative, true_negative + false_positive),
        "ppv": safe_ratio(true_positive, true_positive + false_positive),
        "npv": safe_ratio(true_negative, true_negative + false_negative),
    }


def evaluate_predictions(
    frame: pd.DataFrame,
    split: str,
    strategy: str,
    predictions: np.ndarray,
    threshold: float,
    ipw_weights: np.ndarray | None = None,
) -> list[dict[str, object]]:
    y = frame[TARGET].astype(int).to_numpy()
    scored = np.isfinite(predictions)
    common_complete = complete_case_mask(frame, PREDICTORS).to_numpy()
    records = []
    populations = [("strategy_scored", scored, None)]
    if not np.all(~common_complete | scored):
        raise ValueError(f"{strategy} cannot score every common complete case")
    populations.append(("common_complete_case", common_complete, None))
    if strategy.startswith("ipw") and ipw_weights is not None:
        populations.append((f"{strategy}_weighted_scored", scored, ipw_weights[scored]))

    for population, mask, weights in populations:
        values = metric_values(y[mask], predictions[mask], threshold, weights)
        values.update(
            {
                "analysis_split": split,
                "strategy": strategy,
                "evaluation_population": population,
                "threshold": threshold,
                "eligible_participants": int(len(frame)),
                "scored_participants": int(mask.sum()),
                "coverage": float(mask.mean()),
            }
        )
        records.append(values)
    return records


def subgroup_masks(frame: pd.DataFrame) -> dict[str, pd.Series]:
    age_groups = pd.cut(
        frame["age_years"],
        bins=[19, 39, 59, np.inf],
        labels=["20_39", "40_59", "60_plus"],
    )
    masks = {}
    for group_name, series in {
        "age_group": age_groups.astype("string"),
        "sex_code": frame["sex_code"].astype("Int64").astype("string"),
        "race_ethnicity_code": frame["race_ethnicity_code"].astype("Int64").astype("string"),
    }.items():
        for value in series.dropna().unique():
            masks[f"{group_name}:{value}"] = series.eq(value)
    return masks


def evaluate_subgroups(
    frame: pd.DataFrame,
    split: str,
    strategy: str,
    predictions: np.ndarray,
    threshold: float,
) -> list[dict[str, object]]:
    y = frame[TARGET].astype(int).to_numpy()
    scored = np.isfinite(predictions)
    records = []
    for subgroup, subgroup_mask in subgroup_masks(frame).items():
        mask = subgroup_mask.to_numpy() & scored
        if not mask.any():
            continue
        group_name, group_value = subgroup.split(":", maxsplit=1)
        values = metric_values(y[mask], predictions[mask], threshold)
        values.update(
            {
                "analysis_split": split,
                "strategy": strategy,
                "subgroup": group_name,
                "subgroup_value": group_value,
                "eligible_participants": int(subgroup_mask.sum()),
                "scored_participants": int(mask.sum()),
                "coverage": float(mask.sum() / subgroup_mask.sum()),
            }
        )
        records.append(values)
    return records


def run_experiment(
    args: argparse.Namespace,
    progress_callback: ExperimentProgressCallback | None = None,
) -> Path:
    global TARGET
    TARGET = args.target
    cohort_path = args.cohort_path.resolve()
    output_dir = args.output_dir.resolve()
    if args.output_dir == DEFAULT_OUTPUT_DIR:
        suffixes = []
        if args.target != DEFAULT_TARGET:
            suffixes.append(args.target)
        if args.strict_pregnancy:
            suffixes.append("strict_pregnancy")
        if args.quick:
            suffixes.append("quick")
        if suffixes:
            output_dir = output_dir.with_name(f"{output_dir.name}_{'_'.join(suffixes)}")
    if output_dir.exists() and not args.overwrite:
        raise FileExistsError(f"Output directory exists: {output_dir}. Use --overwrite to replace it.")
    if args.quick:
        args.n_imputations = 2
        args.n_folds = 2
    if args.n_imputations < 2:
        raise ValueError("At least two imputations are required for MI")
    if args.n_folds < 2:
        raise ValueError("At least two folds are required")

    cohort = pd.read_csv(cohort_path)
    required_columns = set(PREDICTORS + [TARGET, "analysis_split", "participant_id"])
    missing_columns = sorted(required_columns - set(cohort.columns))
    if missing_columns:
        raise ValueError(f"Cohort is missing required columns: {missing_columns}")
    if cohort[TARGET].isna().any():
        raise ValueError("The analysis cohort must have an observed primary outcome")
    if args.strict_pregnancy:
        cohort = apply_strict_pregnancy_filter(cohort)

    development = cohort.loc[cohort["analysis_split"] == "development"].reset_index(drop=True)
    validation = cohort.loc[cohort["analysis_split"] == "locking_validation"].reset_index(drop=True)
    temporal_test = cohort.loc[
        cohort["analysis_split"] == "exploratory_temporal_test"
    ].reset_index(drop=True)
    if min(len(development), len(validation), len(temporal_test)) == 0:
        raise ValueError("Each locked temporal split must contain participants")
    report_experiment_progress(progress_callback, "Cohort dimuat dan split temporal terkunci")

    hyperparameters, tuning_auroc = tune_shared_hyperparameters(
        development, args.n_folds, args.seed, progress_callback=progress_callback
    )
    oof = oof_predictions(
        development,
        hyperparameters,
        n_imputations=args.n_imputations,
        n_folds=args.n_folds,
        seed=args.seed,
        progress_callback=progress_callback,
    )
    y_development = development[TARGET].astype(int).to_numpy()
    thresholds = {}
    threshold_records = []
    for strategy, predictions in oof.items():
        threshold, achieved_sensitivity, participants = select_threshold(y_development, predictions)
        thresholds[strategy] = threshold
        threshold_records.append(
            {
                "strategy": strategy,
                "threshold": threshold,
                "oof_sensitivity": achieved_sensitivity,
                "oof_participants": participants,
                "target_sensitivity": SENSITIVITY_TARGET,
            }
        )
        report_experiment_progress(
            progress_callback, f"Menetapkan threshold OOF: {strategy}"
        )

    cca_model = fit_cca_model(development, PREDICTORS, hyperparameters, args.seed)
    report_experiment_progress(progress_callback, "Melatih model final: CCA")
    ipw_model, completion_model, development_ipw_weights, _ = fit_ipw_model(
        development, hyperparameters, args.seed + 100
    )
    report_experiment_progress(progress_callback, "Melatih model final: IPW")
    ipw_trimmed_model, trimmed_completion_model, development_ipw_trimmed_weights, ipw_trim_bounds = fit_ipw_model(
        development, hyperparameters, args.seed + 150, trim=True
    )
    report_experiment_progress(progress_callback, "Melatih model final: IPW-trimmed")
    mi_ensemble = fit_mi_ensemble(
        development,
        hyperparameters,
        n_imputations=args.n_imputations,
        seed=args.seed + 1000,
        progress_callback=progress_callback,
        progress_label="Melatih model final: MI",
    )
    reduced_model = fit_cca_model(development, REDUCED_PREDICTORS, hyperparameters, args.seed + 200)
    report_experiment_progress(progress_callback, "Melatih model final: reduced")

    output_dir.mkdir(parents=True, exist_ok=True)
    metric_records = []
    subgroup_records = []
    for split_name, split_frame in (
        ("locking_validation", validation),
        ("exploratory_temporal_test", temporal_test),
    ):
        cca_predictions = predict_complete_case_model(cca_model, split_frame, PREDICTORS)
        report_experiment_progress(progress_callback, f"Prediksi {split_name}: CCA")
        mi_predictions = predict_mi_ensemble(
            mi_ensemble,
            split_frame,
            progress_callback=progress_callback,
            progress_label=f"Prediksi {split_name}: MI",
        )
        ipw_predictions = predict_complete_case_model(ipw_model, split_frame, PREDICTORS)
        report_experiment_progress(progress_callback, f"Prediksi {split_name}: IPW")
        ipw_trimmed_predictions = predict_complete_case_model(
            ipw_trimmed_model, split_frame, PREDICTORS
        )
        report_experiment_progress(progress_callback, f"Prediksi {split_name}: IPW-trimmed")
        reduced_predictions = predict_complete_case_model(
            reduced_model, split_frame, REDUCED_PREDICTORS
        )
        report_experiment_progress(progress_callback, f"Prediksi {split_name}: reduced")
        split_predictions = {
            "cca": cca_predictions,
            "mi": mi_predictions,
            "ipw": ipw_predictions,
            "ipw_trimmed": ipw_trimmed_predictions,
            "reduced": reduced_predictions,
        }
        ipw_weights = completion_weights(
            completion_model,
            split_frame,
            float(complete_case_mask(development, PREDICTORS).mean()),
        )
        ipw_trimmed_raw_weights = completion_weights(
            trimmed_completion_model,
            split_frame,
            float(complete_case_mask(development, PREDICTORS).mean()),
        )
        ipw_trimmed_weights, _ = trim_complete_case_weights(
            ipw_trimmed_raw_weights,
            complete_case_mask(split_frame, PREDICTORS),
            ipw_trim_bounds,
        )
        prediction_output = split_frame[
            ["participant_id", "survey_cycle", "analysis_split", TARGET, "complete_case_primary_panel"]
        ].copy()
        for strategy, prediction in split_predictions.items():
            prediction_output[f"prediction_{strategy}"] = prediction
            metric_records.extend(
                evaluate_predictions(
                    split_frame,
                    split_name,
                    strategy,
                    prediction,
                    thresholds[strategy],
                    ipw_weights
                    if strategy == "ipw"
                    else ipw_trimmed_weights
                    if strategy == "ipw_trimmed"
                    else None,
                )
            )
            subgroup_records.extend(
                evaluate_subgroups(
                    split_frame,
                    split_name,
                    strategy,
                    prediction,
                    thresholds[strategy],
                )
            )
            report_experiment_progress(
                progress_callback, f"Evaluasi {split_name}: {strategy}"
            )
        prediction_output["ipw_stabilized_weight"] = np.where(
            complete_case_mask(split_frame, PREDICTORS), ipw_weights, np.nan
        )
        prediction_output["ipw_trimmed_weight"] = np.where(
            complete_case_mask(split_frame, PREDICTORS), ipw_trimmed_weights, np.nan
        )
        prediction_output.to_csv(output_dir / f"predictions_{split_name}.csv", index=False)

    pd.DataFrame(metric_records).to_csv(output_dir / "temporal_metrics.csv", index=False)
    pd.DataFrame(subgroup_records).to_csv(output_dir / "subgroup_metrics.csv", index=False)
    pd.DataFrame(threshold_records).to_csv(output_dir / "thresholds_from_development_oof.csv", index=False)
    manifest = {
        "protocol_version": "analysis_v0.2",
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "cohort_path": str(cohort_path),
        "quick_smoke_test": bool(args.quick),
        "target": TARGET,
        "strict_pregnancy_sensitivity": bool(args.strict_pregnancy),
        "predictors": PREDICTORS,
        "reduced_predictors": REDUCED_PREDICTORS,
        "ipw_auxiliary_predictors": IPW_AUXILIARY_PREDICTORS,
        "n_imputations": args.n_imputations,
        "n_folds": args.n_folds,
        "seed": args.seed,
        "hyperparameters": hyperparameters,
        "development_tuning_auroc": tuning_auroc,
        "thresholds": thresholds,
        "development_complete_case_rate": float(complete_case_mask(development, PREDICTORS).mean()),
        "development_ipw_weight_summary": {
            "minimum": float(np.min(development_ipw_weights[complete_case_mask(development, PREDICTORS).to_numpy()])),
            "maximum": float(np.max(development_ipw_weights[complete_case_mask(development, PREDICTORS).to_numpy()])),
            "mean": float(np.mean(development_ipw_weights[complete_case_mask(development, PREDICTORS).to_numpy()])),
        },
        "development_ipw_trimmed_weight_summary": {
            "minimum": float(np.min(development_ipw_trimmed_weights[complete_case_mask(development, PREDICTORS).to_numpy()])),
            "maximum": float(np.max(development_ipw_trimmed_weights[complete_case_mask(development, PREDICTORS).to_numpy()])),
            "mean": float(np.mean(development_ipw_trimmed_weights[complete_case_mask(development, PREDICTORS).to_numpy()])),
            "trim_bounds": list(ipw_trim_bounds) if ipw_trim_bounds else None,
        },
        "temporal_test_note": (
            "Exploratory temporal evaluation; no tuning decisions may be derived from this period."
        ),
    }
    (output_dir / "run_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    report_experiment_progress(progress_callback, "Artefak hasil ditulis")
    return output_dir


def main() -> None:
    args = parse_args()
    effective_n_imputations = 2 if args.quick else args.n_imputations
    effective_n_folds = 2 if args.quick else args.n_folds
    with experiment_terminal_progress(effective_n_imputations, effective_n_folds) as progress_callback:
        output_dir = run_experiment(args, progress_callback=progress_callback)
    print(output_dir)


if __name__ == "__main__":
    main()
