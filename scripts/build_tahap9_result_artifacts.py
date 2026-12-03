"""Build non-destructive tables and figures from verified NHANES rerun outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


try:
    PROJECT_ROOT
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]


PRIMARY_DIR = PROJECT_ROOT / "results" / "rerun_20260921_primary"
STRICT_DIR = PROJECT_ROOT / "results" / "rerun_20260923_strict_pregnancy"
OUTCOME_DIR = PROJECT_ROOT / "results" / "rerun_20260923_diabetes_hba1c_6_5"
BENCHMARK_DIR = PROJECT_ROOT / "results" / "rerun_20260923_unpenalized_logistic_benchmark"
COHORT_PATH = PROJECT_ROOT / "data" / "processed" / "rerun_20260921" / "nhanes_analytic_cohort_v0_1.csv"
STRATEGIES = ["cca", "mi", "ipw", "ipw_trimmed", "reduced"]
LABELS = {"cca": "CCA", "mi": "MI", "ipw": "IPW", "ipw_trimmed": "IPW-trimmed", "reduced": "Reduced"}
COLORS = {"cca": "#0072B2", "mi": "#009E73", "ipw": "#D55E00", "ipw_trimmed": "#CC79A7", "reduced": "#7F7F7F"}
QUINTILE_ORDER = ["Q1", "Q2", "Q3", "Q4", "Q5"]
SPLITS = ["development", "locking_validation", "exploratory_temporal_test"]
SPLIT_LABELS = {
    "development": "Development 2011–2016",
    "locking_validation": "Locking validation 2017–Maret 2020",
    "exploratory_temporal_test": "Evaluasi temporal eksploratori 2021–2023",
}


def require_file(path: Path) -> Path:
    if not path.is_file():
        raise FileNotFoundError(f"Required verified input is missing: {path}")
    return path


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def temporal_rows(metrics: pd.DataFrame, population: str) -> pd.DataFrame:
    rows = metrics.loc[
        metrics["analysis_split"].eq("exploratory_temporal_test")
        & metrics["evaluation_population"].eq(population)
    ].copy()
    if set(rows["strategy"]) != set(STRATEGIES):
        raise ValueError(f"Incomplete strategy rows for {population}")
    rows = rows.set_index("strategy").loc[STRATEGIES].reset_index()
    rows.insert(1, "strategy_label", rows["strategy"].map(LABELS))
    return rows


def temporal_quintile_rows(quintiles: pd.DataFrame) -> pd.DataFrame:
    rows = quintiles.loc[quintiles["analysis_split"].eq("exploratory_temporal_test")].copy()
    expected_rows = len(STRATEGIES) * len(QUINTILE_ORDER)
    if len(rows) != expected_rows:
        raise ValueError("Incomplete temporal risk-quintile rows")
    expected_index = pd.MultiIndex.from_product(
        [STRATEGIES, QUINTILE_ORDER],
        names=["strategy", "risk_quintile"],
    )
    return rows.set_index(["strategy", "risk_quintile"]).reindex(expected_index).reset_index()


def build_risk_quintile_table(quintiles: pd.DataFrame) -> pd.DataFrame:
    temporal = temporal_quintile_rows(quintiles)
    rates = temporal.pivot(index="strategy", columns="risk_quintile", values="event_rate").reindex(STRATEGIES)
    participants = temporal.pivot(index="strategy", columns="risk_quintile", values="participants").reindex(STRATEGIES)
    table = pd.DataFrame(index=STRATEGIES)
    table.index.name = "strategy"
    table["strategy_label"] = [LABELS[strategy] for strategy in table.index]
    for quintile in QUINTILE_ORDER:
        column_prefix = quintile.lower()
        table[f"{column_prefix}_participants"] = participants[quintile].astype(int)
        table[f"{column_prefix}_event_rate_percent"] = rates[quintile] * 100
    return table.reset_index()


def clean_axis(axis) -> None:
    axis.spines[["top", "right"]].set_visible(False)
    axis.grid(axis="y", color="#D9D9D9", linewidth=0.8)
    axis.set_axisbelow(True)


def save_coverage_figure(table: pd.DataFrame, path: Path) -> None:
    fig, axis = plt.subplots(figsize=(8.2, 4.8))
    x = np.arange(len(table))
    values = table["coverage"].to_numpy() * 100
    bars = axis.bar(x, values, color=[COLORS[item] for item in table["strategy"]])
    axis.set_xticks(x, table["strategy_label"])
    axis.set_ylim(0, 108)
    axis.set_ylabel("Cakupan peserta (%)")
    axis.set_title("Cakupan prediksi pada evaluasi temporal eksploratori")
    for bar, value in zip(bars, values, strict=True):
        axis.text(bar.get_x() + bar.get_width() / 2, value + 1.2, f"{value:.1f}%", ha="center")
    clean_axis(axis)
    fig.tight_layout()
    fig.savefig(path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def save_common_auroc_figure(table: pd.DataFrame, path: Path) -> None:
    fig, axis = plt.subplots(figsize=(8.2, 4.8))
    x = np.arange(len(table))
    values = table["auroc"].to_numpy()
    errors = np.vstack([values - table["ci_lower_95"].to_numpy(), table["ci_upper_95"].to_numpy() - values])
    axis.bar(x, values, color=[COLORS[item] for item in table["strategy"]], yerr=errors, capsize=4)
    axis.set_xticks(x, table["strategy_label"])
    axis.set_ylim(0.65, 0.80)
    axis.set_ylabel("AUROC")
    axis.set_title("AUROC pada subset complete-case yang sama\n(dengan IK bootstrap 95%)")
    for index, value in enumerate(values):
        axis.text(index, value + 0.006, f"{value:.3f}", ha="center")
    clean_axis(axis)
    fig.tight_layout()
    fig.savefig(path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def save_quintile_figure(quintile_table: pd.DataFrame, path: Path) -> None:
    fig, axes = plt.subplots(2, 3, figsize=(11.2, 7.0), sharey=True)
    axes_flat = axes.flat
    x = np.arange(len(QUINTILE_ORDER))
    indexed = quintile_table.set_index("strategy").loc[STRATEGIES]
    for axis, strategy in zip(axes_flat, STRATEGIES):
        values = np.array([indexed.loc[strategy, f"{quintile.lower()}_event_rate_percent"] for quintile in QUINTILE_ORDER])
        axis.plot(x, values, marker="o", linewidth=2, color=COLORS[strategy])
        for position, value in zip(x, values, strict=True):
            axis.annotate(f"{value:.1f}%", (position, value), xytext=(0, 6), textcoords="offset points", ha="center", fontsize=8)
        axis.set_xticks(x, QUINTILE_ORDER)
        axis.set_ylim(0, 65)
        axis.set_xlabel("Kuintil")
        axis.set_title(LABELS[strategy], fontweight="bold")
        clean_axis(axis)
    axes[0, 0].set_ylabel("Proporsi HbA1c ≥5,7% (%)")
    axes[1, 0].set_ylabel("Proporsi HbA1c ≥5,7% (%)")
    axes[1, 2].axis("off")
    fig.suptitle("Proporsi outcome HbA1c ≥5,7% menurut kuintil skor risiko", fontsize=15, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def save_robustness_figure(table: pd.DataFrame, path: Path) -> None:
    fig, (primary_axis, delta_axis) = plt.subplots(1, 2, figsize=(13.4, 4.8), gridspec_kw={"width_ratios": [1, 1.25]})
    x = np.arange(len(table))
    primary_values = table["primary_auroc"].to_numpy()
    bars = primary_axis.bar(x, primary_values, color=[COLORS[strategy] for strategy in table["strategy"]])
    for bar, value in zip(bars, primary_values, strict=True):
        primary_axis.text(bar.get_x() + bar.get_width() / 2, value + 0.002, f"{value:.5f}", ha="center", fontsize=9)
    primary_axis.set_xticks(x, table["strategy_label"])
    primary_axis.set_ylim(0.70, 0.78)
    primary_axis.set_ylabel("AUROC outcome primer")
    primary_axis.set_title("A. AUROC elastic-net primer")
    clean_axis(primary_axis)

    delta_scale = 1000
    width = 0.36
    strict_delta = table["delta_strict_pregnancy_auroc"].to_numpy() * delta_scale
    benchmark_delta = table["delta_unpenalized_auroc"].to_numpy() * delta_scale
    strict_bars = delta_axis.bar(x - width / 2, strict_delta, width, label="Kehamilan ketat", color="#E69F00")
    benchmark_bars = delta_axis.bar(
        x + width / 2,
        benchmark_delta,
        width,
        label="Regresi logistik tanpa regularisasi",
        color="#009E73",
    )
    delta_axis.axhline(0, color="#333333", linewidth=1)
    for bars, values in [(strict_bars, strict_delta), (benchmark_bars, benchmark_delta)]:
        for bar, value in zip(bars, values, strict=True):
            vertical_alignment = "bottom" if value >= 0 else "top"
            offset = 0.035 if value >= 0 else -0.035
            delta_axis.text(bar.get_x() + bar.get_width() / 2, value + offset, f"{value:+.2f}", ha="center", va=vertical_alignment, fontsize=8)
    delta_axis.set_xticks(x, table["strategy_label"])
    delta_axis.set_ylim(-0.85, 0.75)
    delta_axis.set_ylabel("Δ AUROC terhadap primer (×10⁻³)")
    delta_axis.set_title("B. Perubahan dari elastic-net primer")
    delta_axis.legend(frameon=False)
    delta_axis.text(0.01, 0.03, "Garis 0 = tidak ada perubahan dari elastic-net primer", transform=delta_axis.transAxes, fontsize=9)
    clean_axis(delta_axis)
    fig.suptitle("Kestabilan AUROC pada analisis sensitivitas dan benchmark", fontsize=15, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    fig.savefig(path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def generate_result_artifacts(output_dir: Path) -> Path:
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists and will not be overwritten: {output_dir}")
    inputs = {
        "cohort": require_file(COHORT_PATH),
        "primary_metrics": require_file(PRIMARY_DIR / "temporal_metrics.csv"),
        "primary_bootstrap": require_file(PRIMARY_DIR / "bootstrap_confidence_intervals_exploratory_temporal_test.csv"),
        "primary_ess": require_file(PRIMARY_DIR / "stage8_ipw_weight_ess.csv"),
        "primary_quintiles": require_file(PRIMARY_DIR / "stage8_risk_score_quintiles.csv"),
        "strict_metrics": require_file(STRICT_DIR / "temporal_metrics.csv"),
        "outcome_metrics": require_file(OUTCOME_DIR / "temporal_metrics.csv"),
        "benchmark_metrics": require_file(BENCHMARK_DIR / "temporal_metrics.csv"),
    }
    primary_metrics = pd.read_csv(inputs["primary_metrics"])
    strict_metrics = pd.read_csv(inputs["strict_metrics"])
    outcome_metrics = pd.read_csv(inputs["outcome_metrics"])
    benchmark_metrics = pd.read_csv(inputs["benchmark_metrics"])
    bootstrap = pd.read_csv(inputs["primary_bootstrap"])
    ess = pd.read_csv(inputs["primary_ess"])
    quintiles = pd.read_csv(inputs["primary_quintiles"])

    cohort = pd.read_csv(
        inputs["cohort"],
        usecols=["analysis_split", "dysglycemia_hba1c_5_7", "diabetes_hba1c_6_5", "complete_case_primary_panel"],
    )
    cohort_table = (
        cohort.groupby("analysis_split", observed=True)
        .agg(
            eligible_participants=("analysis_split", "size"),
            events_hba1c_5_7=("dysglycemia_hba1c_5_7", "sum"),
            events_hba1c_6_5=("diabetes_hba1c_6_5", "sum"),
            complete_case_primary_panel=("complete_case_primary_panel", "sum"),
        )
        .reindex(SPLITS)
        .reset_index()
    )
    if cohort_table["eligible_participants"].isna().any():
        raise ValueError("Cohort split summary is incomplete")
    cohort_table.insert(0, "split_label", cohort_table["analysis_split"].map(SPLIT_LABELS))

    strategy_table = temporal_rows(primary_metrics, "strategy_scored")
    strategy_table = strategy_table[
        ["strategy", "strategy_label", "eligible_participants", "scored_participants", "coverage", "events", "event_rate", "auroc", "auprc", "brier_score", "sensitivity", "specificity", "ppv", "npv", "calibration_intercept", "calibration_slope"]
    ]
    common_table = temporal_rows(primary_metrics, "common_complete_case")
    ci = bootstrap.loc[
        bootstrap["evaluation_population"].eq("common_complete_case") & bootstrap["metric"].eq("auroc"),
        ["strategy", "ci_lower_95", "ci_upper_95", "valid_bootstrap_samples"],
    ]
    if set(ci["strategy"]) != set(STRATEGIES):
        raise ValueError("Common complete-case AUROC bootstrap rows are incomplete")
    common_table = common_table.merge(ci, on="strategy", validate="one_to_one")
    common_table = common_table[
        ["strategy", "strategy_label", "participants", "auroc", "ci_lower_95", "ci_upper_95", "valid_bootstrap_samples", "auprc", "brier_score", "calibration_intercept", "calibration_slope", "sensitivity", "specificity"]
    ]
    primary_indexed = temporal_rows(primary_metrics, "strategy_scored").set_index("strategy")
    strict_indexed = temporal_rows(strict_metrics, "strategy_scored").set_index("strategy")
    outcome_indexed = temporal_rows(outcome_metrics, "strategy_scored").set_index("strategy")
    benchmark_indexed = temporal_rows(benchmark_metrics, "strategy_scored").set_index("strategy")
    robustness = pd.DataFrame(index=STRATEGIES)
    robustness.index.name = "strategy"
    robustness["strategy_label"] = [LABELS[strategy] for strategy in robustness.index]
    robustness["primary_auroc"] = primary_indexed["auroc"]
    robustness["strict_pregnancy_auroc"] = strict_indexed["auroc"]
    robustness["delta_strict_pregnancy_auroc"] = strict_indexed["auroc"] - primary_indexed["auroc"]
    robustness["unpenalized_benchmark_auroc"] = benchmark_indexed["auroc"]
    robustness["delta_unpenalized_auroc"] = benchmark_indexed["auroc"] - primary_indexed["auroc"]
    robustness["hba1c_6_5_auroc"] = outcome_indexed["auroc"]
    robustness["hba1c_6_5_events"] = outcome_indexed["events"].astype(int)
    robustness["hba1c_6_5_coverage"] = outcome_indexed["coverage"]
    robustness = robustness.reset_index()
    ess_table = ess.loc[ess["analysis_split"].eq("exploratory_temporal_test")].copy()
    if set(ess_table["strategy"]) != {"ipw", "ipw_trimmed"}:
        raise ValueError("Temporal IPW ESS rows are incomplete")
    ess_table.insert(1, "strategy_label", ess_table["strategy"].map(LABELS))
    quintile_table = build_risk_quintile_table(quintiles)

    output_dir.mkdir(parents=True)
    cohort_table.to_csv(output_dir / "table_01_cohort_split.csv", index=False, encoding="utf-8")
    strategy_table.to_csv(output_dir / "table_02_primary_temporal_strategy_scored.csv", index=False, encoding="utf-8")
    common_table.to_csv(output_dir / "table_03_primary_common_complete_case.csv", index=False, encoding="utf-8")
    ess_table.to_csv(output_dir / "table_04_ipw_ess_temporal.csv", index=False, encoding="utf-8")
    robustness.to_csv(output_dir / "table_05_sensitivity_benchmark.csv", index=False, encoding="utf-8")
    quintile_table.to_csv(output_dir / "table_06_risk_quintile_event_rate_temporal.csv", index=False, encoding="utf-8")
    save_coverage_figure(strategy_table, output_dir / "figure_01_coverage_temporal.png")
    save_common_auroc_figure(common_table, output_dir / "figure_02_auroc_common_complete_case.png")
    save_quintile_figure(quintile_table, output_dir / "figure_03_risk_quintile_event_rate.png")
    save_robustness_figure(robustness, output_dir / "figure_04_robustness_auroc.png")
    readme = "\n".join(
        [
            "# Tabel dan Grafik Hasil NHANES — Tahap 9B (Revisi Pelaporan)",
            "",
            "Artefak ini hanya merangkum output rerun yang telah diverifikasi; tidak ada cohort atau model yang dibangun ulang.",
            "",
            "## Isi paket",
            "",
            "- **Tabel 1.** Ringkasan cohort per split.",
            "- **Tabel 2.** Cakupan prediksi dan metrik temporal pada populasi yang memperoleh skor dari strategi masing-masing.",
            "- **Tabel 3.** Perbandingan pada subset complete-case yang sama, termasuk IK bootstrap AUROC 95%.",
            "- **Tabel 4.** ESS dan distribusi bobot IPW pada evaluasi temporal.",
            "- **Tabel 5.** Analisis sensitivitas kehamilan, benchmark regresi logistik tanpa regularisasi, dan outcome HbA1c ≥6,5%.",
            "- **Tabel 6.** Jumlah peserta dan proporsi outcome pada setiap kuintil skor risiko temporal.",
            "- **Gambar 1.** Cakupan prediksi pada evaluasi temporal eksploratori.",
            "- **Gambar 2.** AUROC pada subset complete-case yang sama dengan IK bootstrap 95%.",
            "- **Gambar 3.** Lima panel strategi untuk memperlihatkan proporsi outcome menurut kuintil skor risiko tanpa garis yang saling menutupi.",
            "- **Gambar 4.** AUROC primer dan perubahan AUROC pada analisis sensitivitas serta benchmark.",
            "",
            "## Catatan pelaporan",
            "",
            "- AUROC pada Tabel 2 tidak digunakan untuk menentukan strategi yang lebih baik karena populasi yang memperoleh skor berbeda. Perbandingan diskriminasi yang adil berada pada Tabel 3 dan Gambar 2.",
            "- Evaluasi temporal 2021–2023 tetap eksploratori. IK bootstrap adalah IK metrik individual, bukan uji beda berpasangan antarstrategi.",
            "- Bila ruang naskah utama terbatas, Tabel 4 dan 6 serta Gambar 3 dapat ditempatkan pada lampiran tanpa mengubah artefak sumber.",
            "",
        ]
    )
    (output_dir / "README.md").write_text(readme + "\n", encoding="utf-8")
    manifest = {
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "reporting_version": "v3_editorial_revision",
        "purpose": "Reporting tables and figures only; no cohort/model/training output was changed.",
        "temporal_evaluation_label": "exploratory_temporal_test",
        "source_files": {name: {"path": str(path), "sha256": sha256_file(path)} for name, path in inputs.items()},
        "files": sorted([*(path.name for path in output_dir.iterdir() if path.is_file()), "report_manifest.json"]),
    }
    (output_dir / "report_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output_dir


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    print(generate_result_artifacts(args.output_dir))


if __name__ == "__main__":
    main()
