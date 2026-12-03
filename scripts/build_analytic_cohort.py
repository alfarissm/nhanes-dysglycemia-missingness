"""Build the common NHANES analytic cohort for CCA, MI, and IPW experiments."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from audit_pivot_variables import CYCLES, PREDICTORS, build_cycle_cohort, read_component


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
WEIGHT_COLUMNS = {
    "2011_2012": "WTMEC2YR",
    "2013_2014": "WTMEC2YR",
    "2015_2016": "WTMEC2YR",
    "2017_2020": "WTMECPRP",
    "2021_2023": "WTMEC2YR",
}
WEIGHT_PERIODS = {
    "2011_2012": "2_year",
    "2013_2014": "2_year",
    "2015_2016": "2_year",
    "2017_2020": "prepandemic_combined",
    "2021_2023": "2_year",
}
ANALYSIS_SPLITS = {
    "development_2011_2016": "development",
    "validation_2017_2020": "locking_validation",
    "exploratory_test_2021_2023": "exploratory_temporal_test",
}
CohortProgressCallback = Callable[[str, int], None]


def report_cohort_progress(
    progress_callback: CohortProgressCallback | None,
    description: str,
    advance: int = 1,
) -> None:
    """Send completed cohort-building work to an optional progress reporter."""
    if progress_callback is not None:
        progress_callback(description, advance)


@contextmanager
def cohort_terminal_progress(*, description: str = "Cohort NHANES"):
    """Provide a tqdm callback for CLI cohort runs, with a readable fallback."""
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
        help="Directory containing official NHANES XPT cycle subdirectories.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for the analytic cohort CSV and manifest JSON.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing cohort export for the same protocol version.",
    )
    return parser.parse_args()


def add_survey_design_metadata(cohort: pd.DataFrame, raw_dir: Path, cycle: str) -> pd.DataFrame:
    demographics = read_component(raw_dir, cycle, "DEMO")
    weight_column = WEIGHT_COLUMNS[cycle]
    required_columns = ["SEQN", "SDMVPSU", "SDMVSTRA", weight_column]
    missing_columns = sorted(set(required_columns).difference(demographics.columns))
    if missing_columns:
        raise ValueError(f"DEMO for {cycle} is missing: {', '.join(missing_columns)}")

    design = demographics[required_columns].rename(
        columns={
            "SDMVPSU": "survey_psu",
            "SDMVSTRA": "survey_strata",
            weight_column: "examination_weight",
        }
    )
    output = cohort.merge(design, on="SEQN", how="left", validate="one_to_one")
    if output["examination_weight"].isna().any():
        raise ValueError(f"Survey-design metadata did not merge for every {cycle} cohort record")
    output["examination_weight_source"] = weight_column
    output["examination_weight_period"] = WEIGHT_PERIODS[cycle]
    return output


def build_cohort(
    raw_dir: Path,
    progress_callback: CohortProgressCallback | None = None,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for cycle in CYCLES:
        cohort, _ = build_cycle_cohort(raw_dir, cycle)
        cohort = add_survey_design_metadata(cohort, raw_dir, cycle)
        cohort["analysis_split"] = cohort["period"].map(ANALYSIS_SPLITS)
        if cohort["analysis_split"].isna().any():
            raise ValueError(f"Unexpected period mapping in {cycle}")
        cohort["participant_id"] = (
            cohort["survey_cycle"].astype(str)
            + "_"
            + cohort["SEQN"].astype("Int64").astype(str)
        )
        cohort["complete_case_primary_panel"] = cohort[list(PREDICTORS)].notna().all(axis=1)
        frames.append(cohort)
        report_cohort_progress(progress_callback, f"Membangun cohort siklus {cycle}")

    output = pd.concat(frames, ignore_index=True)
    if output["participant_id"].duplicated().any():
        raise ValueError("participant_id must be unique across the analytic cohort")
    return output


def build_manifest(cohort: pd.DataFrame, raw_dir: Path, output_name: str) -> dict[str, object]:
    period_summary = []
    for split, frame in cohort.groupby("analysis_split", sort=False):
        period_summary.append(
            {
                "analysis_split": split,
                "participants": int(len(frame)),
                "dysglycemia_events_hba1c_5_7": int(frame["dysglycemia_hba1c_5_7"].sum()),
                "diabetes_events_hba1c_6_5": int(frame["diabetes_hba1c_6_5"].sum()),
                "complete_case_primary_panel": int(frame["complete_case_primary_panel"].sum()),
            }
        )
    predictor_missingness = {
        predictor: {
            "missing_count": int(cohort[predictor].isna().sum()),
            "missing_rate": float(cohort[predictor].isna().mean()),
        }
        for predictor in PREDICTORS
    }
    return {
        "protocol_version": "analysis_v0.1",
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source": "official NHANES XPT files",
        "raw_dir": str(raw_dir.resolve()),
        "cycles": list(CYCLES),
        "output_file": output_name,
        "participants": int(len(cohort)),
        "unique_participant_ids": int(cohort["participant_id"].nunique()),
        "predictors": list(PREDICTORS),
        "outcomes": ["dysglycemia_hba1c_5_7", "diabetes_hba1c_6_5"],
        "period_summary": period_summary,
        "predictor_missingness": predictor_missingness,
        "survey_weight_note": (
            "Survey-design columns are retained for a later verified sensitivity analysis; "
            "they are not used by the primary unweighted prediction analysis."
        ),
    }


def write_cohort(
    raw_dir: Path,
    output_dir: Path,
    *,
    overwrite: bool = False,
    progress_callback: CohortProgressCallback | None = None,
) -> tuple[Path, Path]:
    """Build and export the analytic cohort without overwriting by default."""
    output_dir = output_dir.resolve()
    cohort_path = output_dir / "nhanes_analytic_cohort_v0_1.csv"
    manifest_path = output_dir / "nhanes_analytic_cohort_v0_1_manifest.json"
    if not overwrite and (cohort_path.exists() or manifest_path.exists()):
        raise FileExistsError("Cohort export already exists. Use --overwrite to replace it intentionally.")

    cohort = build_cohort(raw_dir.resolve(), progress_callback=progress_callback)
    output_dir.mkdir(parents=True, exist_ok=True)
    cohort.to_csv(cohort_path, index=False)
    manifest_path.write_text(
        json.dumps(build_manifest(cohort, raw_dir, cohort_path.name), indent=2) + "\n",
        encoding="utf-8",
    )
    report_cohort_progress(progress_callback, "Menulis cohort dan manifest")
    return cohort_path, manifest_path


def main() -> None:
    args = parse_args()
    with cohort_terminal_progress() as progress_callback:
        cohort_path, manifest_path = write_cohort(
            args.raw_dir,
            args.output_dir,
            overwrite=args.overwrite,
            progress_callback=progress_callback,
        )
    print(cohort_path)
    print(manifest_path)


if __name__ == "__main__":
    main()
