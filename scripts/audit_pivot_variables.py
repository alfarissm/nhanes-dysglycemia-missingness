"""Audit cohort eligibility and predictor availability for the NHANES pivot.

The script does not download or alter source data. Point ``--raw-dir`` to a
directory containing one subdirectory per cycle, each with the official XPT
components named below.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

import pandas as pd


CYCLES = (
    "2011_2012",
    "2013_2014",
    "2015_2016",
    "2017_2020",
    "2021_2023",
)

PERIODS = {
    "2011_2012": "development_2011_2016",
    "2013_2014": "development_2011_2016",
    "2015_2016": "development_2011_2016",
    "2017_2020": "validation_2017_2020",
    "2021_2023": "exploratory_test_2021_2023",
}

PREDICTORS = (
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
)
AuditProgressCallback = Callable[[str, int], None]


def report_audit_progress(
    progress_callback: AuditProgressCallback | None,
    description: str,
    advance: int = 1,
) -> None:
    """Send completed audit work to an optional progress reporter."""
    if progress_callback is not None:
        progress_callback(description, advance)


@contextmanager
def audit_terminal_progress(*, description: str = "Audit NHANES"):
    """Provide a tqdm callback for CLI audit runs, with a readable fallback."""
    total = len(CYCLES) + 1
    try:
        from tqdm.auto import tqdm
    except ImportError:
        completed = 0
        print("tqdm tidak tersedia; progres akan ditampilkan sebagai teks.")

        def progress_callback(message: str, advance: int = 1) -> None:
            nonlocal completed
            completed += advance
            print(f"[{completed}/{total}] {message}")

        yield progress_callback
    else:
        with tqdm(total=total, desc=description, unit="langkah") as progress_bar:

            def progress_callback(message: str, advance: int = 1) -> None:
                progress_bar.set_postfix_str(message)
                progress_bar.update(advance)

            yield progress_callback


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw-dir",
        type=Path,
        required=True,
        help="Directory containing cycle subdirectories and official XPT files.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "docs" / "audit_output",
        help="Directory for generated CSV audit tables.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace files in an existing output directory intentionally.",
    )
    return parser.parse_args()


def read_component(raw_dir: Path, cycle: str, component: str) -> pd.DataFrame:
    path = raw_dir / cycle / f"{component}.XPT"
    if not path.is_file():
        raise FileNotFoundError(f"Missing official source file: {path}")
    return pd.read_sas(path, format="xport", encoding="utf-8")


def require_columns(frame: pd.DataFrame, component: str, columns: list[str]) -> None:
    missing = sorted(set(columns).difference(frame.columns))
    if missing:
        raise ValueError(f"{component} is missing required columns: {', '.join(missing)}")


def blood_pressure_means(frame: pd.DataFrame) -> pd.DataFrame:
    systolic_columns = [
        column for column in frame.columns if column.startswith(("BPXOSY", "BPXSY"))
    ]
    diastolic_columns = [
        column for column in frame.columns if column.startswith(("BPXODI", "BPXDI"))
    ]
    if not systolic_columns or not diastolic_columns:
        raise ValueError("BPXO does not contain systolic and diastolic readings.")

    output = frame[["SEQN"]].copy()
    output["systolic_bp_mean"] = frame[systolic_columns].mean(axis=1)
    output["diastolic_bp_mean"] = frame[diastolic_columns].mean(axis=1)
    return output


def recode_nonresponse(series: pd.Series) -> pd.Series:
    return series.mask(series.isin([7, 9]))


def build_cycle_cohort(raw_dir: Path, cycle: str) -> tuple[pd.DataFrame, dict[str, int]]:
    demographics = read_component(raw_dir, cycle, "DEMO")
    diabetes = read_component(raw_dir, cycle, "DIQ")
    glycohemoglobin = read_component(raw_dir, cycle, "GHB")
    body_measures = read_component(raw_dir, cycle, "BMX")
    blood_pressure = read_component(raw_dir, cycle, "BPXO")
    blood_pressure_questionnaire = read_component(raw_dir, cycle, "BPQ")
    smoking_questionnaire = read_component(raw_dir, cycle, "SMQ")

    require_columns(
        demographics,
        "DEMO",
        ["SEQN", "RIDAGEYR", "RIAGENDR", "RIDRETH3", "DMDEDUC2", "INDFMPIR", "RIDEXPRG"],
    )
    require_columns(diabetes, "DIQ", ["SEQN", "DIQ010"])
    require_columns(glycohemoglobin, "GHB", ["SEQN", "LBXGH"])
    require_columns(body_measures, "BMX", ["SEQN", "BMXBMI", "BMXWAIST"])
    require_columns(blood_pressure_questionnaire, "BPQ", ["SEQN", "BPQ020"])
    require_columns(smoking_questionnaire, "SMQ", ["SEQN", "SMQ020"])

    cohort = demographics[
        [
            "SEQN",
            "RIDAGEYR",
            "RIAGENDR",
            "RIDRETH3",
            "DMDEDUC2",
            "INDFMPIR",
            "RIDEXPRG",
        ]
    ].merge(diabetes[["SEQN", "DIQ010"]], on="SEQN", how="left")
    cohort = cohort.merge(glycohemoglobin[["SEQN", "LBXGH"]], on="SEQN", how="left")
    cohort = cohort.merge(body_measures[["SEQN", "BMXBMI", "BMXWAIST"]], on="SEQN", how="left")
    cohort = cohort.merge(blood_pressure_means(blood_pressure), on="SEQN", how="left")
    cohort = cohort.merge(
        blood_pressure_questionnaire[["SEQN", "BPQ020"]], on="SEQN", how="left"
    )
    cohort = cohort.merge(smoking_questionnaire[["SEQN", "SMQ020"]], on="SEQN", how="left")
    cohort = cohort.rename(
        columns={
            "RIDAGEYR": "age_years",
            "RIAGENDR": "sex_code",
            "RIDRETH3": "race_ethnicity_code",
            "DMDEDUC2": "education_code",
            "INDFMPIR": "income_to_poverty_ratio",
            "RIDEXPRG": "pregnancy_status_code",
            "DIQ010": "reported_diabetes_code",
            "LBXGH": "hba1c_percent",
            "BMXBMI": "bmi",
            "BMXWAIST": "waist_cm",
            "BPQ020": "hypertension_history_code",
            "SMQ020": "ever_smoked_code",
        }
    )
    for column in ("education_code", "hypertension_history_code", "ever_smoked_code"):
        cohort[column] = recode_nonresponse(cohort[column])

    base_eligibility = (
        cohort["age_years"].ge(20)
        & cohort["reported_diabetes_code"].eq(2)
        & cohort["hba1c_percent"].notna()
    )
    known_pregnant = cohort["pregnancy_status_code"].eq(1)
    pregnancy_status_target = cohort["sex_code"].eq(2) & cohort["age_years"].between(20, 44)
    pregnancy_not_determined = pregnancy_status_target & cohort["pregnancy_status_code"].eq(3)
    strict_pregnancy_exclusion = pregnancy_status_target & cohort["pregnancy_status_code"].ne(2)
    eligible = cohort.loc[base_eligibility & ~known_pregnant].copy()
    eligible["survey_cycle"] = cycle
    eligible["period"] = PERIODS[cycle]
    eligible["dysglycemia_hba1c_5_7"] = eligible["hba1c_percent"].ge(5.7).astype("int8")
    eligible["diabetes_hba1c_6_5"] = eligible["hba1c_percent"].ge(6.5).astype("int8")

    counts = {
        "cycle": cycle,
        "base_eligible_before_pregnancy_exclusion": int(base_eligibility.sum()),
        "known_pregnant_excluded": int((base_eligibility & known_pregnant).sum()),
        "pregnancy_not_determined_female_20_44": int(
            (base_eligibility & pregnancy_not_determined).sum()
        ),
        "eligible_after_pregnancy_exclusion": len(eligible),
        "eligible_after_strict_pregnancy_exclusion": int(
            (base_eligibility & ~strict_pregnancy_exclusion).sum()
        ),
    }
    return eligible, counts


def summarize_periods(cohort: pd.DataFrame) -> pd.DataFrame:
    records = []
    for period, frame in cohort.groupby("period", sort=False):
        record: dict[str, object] = {
            "period": period,
            "participants": len(frame),
            "dysglycemia_cases_hba1c_5_7": int(frame["dysglycemia_hba1c_5_7"].sum()),
            "dysglycemia_prevalence_hba1c_5_7": frame["dysglycemia_hba1c_5_7"].mean(),
            "diabetes_cases_hba1c_6_5": int(frame["diabetes_hba1c_6_5"].sum()),
            "diabetes_prevalence_hba1c_6_5": frame["diabetes_hba1c_6_5"].mean(),
        }
        for predictor in PREDICTORS:
            record[f"missing_{predictor}"] = int(frame[predictor].isna().sum())
            record[f"missing_rate_{predictor}"] = frame[predictor].isna().mean()
        record["complete_candidate_predictor_panel"] = int(frame[list(PREDICTORS)].notna().all(axis=1).sum())
        record["complete_candidate_predictor_panel_rate"] = frame[list(PREDICTORS)].notna().all(axis=1).mean()
        records.append(record)
    return pd.DataFrame(records)


def missing_patterns(cohort: pd.DataFrame) -> pd.DataFrame:
    pattern = cohort[list(PREDICTORS)].isna().astype("int8").astype(str).agg("".join, axis=1)
    output = (
        pattern.value_counts()
        .rename_axis("missing_pattern")
        .reset_index(name="participants")
    )
    output["missing_predictors"] = output["missing_pattern"].str.count("1")
    output["participant_rate"] = output["participants"] / len(cohort)
    return output.sort_values(["participants", "missing_pattern"], ascending=[False, True])


def outcome_by_income_missingness(cohort: pd.DataFrame) -> pd.DataFrame:
    records = []
    cohort = cohort.assign(income_missing=cohort["income_to_poverty_ratio"].isna())
    for period, period_frame in cohort.groupby("period", sort=False):
        for income_missing, frame in period_frame.groupby("income_missing", sort=False):
            records.append(
                {
                    "period": period,
                    "income_missing": bool(income_missing),
                    "participants": len(frame),
                    "dysglycemia_cases_hba1c_5_7": int(frame["dysglycemia_hba1c_5_7"].sum()),
                    "dysglycemia_prevalence_hba1c_5_7": frame["dysglycemia_hba1c_5_7"].mean(),
                    "diabetes_cases_hba1c_6_5": int(frame["diabetes_hba1c_6_5"].sum()),
                    "diabetes_prevalence_hba1c_6_5": frame["diabetes_hba1c_6_5"].mean(),
                }
            )
    return pd.DataFrame(records)


def run_audit(
    raw_dir: Path,
    output_dir: Path,
    *,
    overwrite: bool = False,
    progress_callback: AuditProgressCallback | None = None,
) -> Path:
    """Create audit tables without changing the source data."""
    output_dir = output_dir.resolve()
    if output_dir.exists() and not output_dir.is_dir():
        raise FileExistsError(f"Audit output path is not a directory: {output_dir}")
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise FileExistsError(
            f"Audit output directory is not empty: {output_dir}. "
            "Use a new --output-dir or --overwrite to replace it intentionally."
        )

    cohorts = []
    cycle_counts = []
    for cycle in CYCLES:
        cohort, counts = build_cycle_cohort(raw_dir, cycle)
        cohorts.append(cohort)
        cycle_counts.append(counts)
        report_audit_progress(progress_callback, f"Audit siklus {cycle}")

    combined = pd.concat(cohorts, ignore_index=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(cycle_counts).to_csv(output_dir / "pregnancy_exclusion_audit.csv", index=False)
    summarize_periods(combined).to_csv(output_dir / "period_feasibility.csv", index=False)
    missing_patterns(combined).to_csv(output_dir / "missing_patterns.csv", index=False)
    outcome_by_income_missingness(combined).to_csv(
        output_dir / "outcome_by_income_missingness.csv", index=False
    )
    report_audit_progress(progress_callback, "Menulis tabel audit")
    return output_dir


def main() -> None:
    args = parse_args()
    with audit_terminal_progress() as progress_callback:
        output_dir = run_audit(
            args.raw_dir,
            args.output_dir,
            overwrite=args.overwrite,
            progress_callback=progress_callback,
        )
    print(f"Wrote audit tables to {output_dir}")


if __name__ == "__main__":
    main()
