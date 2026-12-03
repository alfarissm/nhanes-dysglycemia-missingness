"""Exploratory, fixed-prediction evaluation of MI incomplete cases and calibration.

Keeps all primary artifacts read-only. See the dated supplementary protocol.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import shutil
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn
from threadpoolctl import threadpool_limits

from run_temporal_missingness_experiment import metric_values


PROJECT = Path(__file__).resolve().parents[1]
STRATEGIES = ["cca", "mi", "ipw", "ipw_trimmed", "reduced"]
METRICS = ["auroc", "auprc", "brier_score", "calibration_intercept", "calibration_slope",
           "sensitivity", "specificity", "ppv", "npv", "event_rate", "mean_prediction",
           "mean_prediction_minus_event_rate"]


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metrics(y: np.ndarray, p: np.ndarray, threshold: float) -> dict[str, float]:
    values = metric_values(y, p, threshold)
    values["mean_prediction"] = float(p.mean())
    values["mean_prediction_minus_event_rate"] = float(p.mean() - y.mean())
    return {key: float(values[key]) for key in METRICS}


def wilson(events: int, participants: int) -> tuple[float, float]:
    z = 1.959963984540054
    observed = events / participants
    denominator = 1 + z * z / participants
    center = (observed + z * z / (2 * participants)) / denominator
    half = z * np.sqrt(observed * (1 - observed) / participants + z * z / (4 * participants**2)) / denominator
    return float(max(0, center - half)), float(min(1, center + half))


def grouped_calibration(frame: pd.DataFrame, target: str, strategy: str, population: str) -> list[dict]:
    probabilities = frame[f"prediction_{strategy}"]
    groups = pd.qcut(probabilities, q=10, labels=False, duplicates="drop")
    records = []
    for index in sorted(groups.unique()):
        selected = frame.loc[groups.eq(index)]
        y = selected[target].astype(int)
        p = selected[f"prediction_{strategy}"]
        lower, upper = wilson(int(y.sum()), len(y))
        records.append({"population": population, "strategy": strategy, "bin": int(index) + 1,
                        "participants": len(y), "events": int(y.sum()), "mean_prediction": float(p.mean()),
                        "event_rate": float(y.mean()), "prediction_min": float(p.min()), "prediction_max": float(p.max()),
                        "wilson_lower_95": lower, "wilson_upper_95": upper})
    assert sum(row["participants"] for row in records) == len(frame)
    assert sum(row["events"] for row in records) == int(frame[target].sum())
    return records


def make_figure(bins: pd.DataFrame, summaries: pd.DataFrame, output: Path) -> None:
    plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"],
                         "font.size": 12, "axes.titlesize": 12, "axes.labelsize": 11,
                         "xtick.labelsize": 11, "ytick.labelsize": 11, "axes.unicode_minus": False})
    fig, axes = plt.subplots(2, 2, figsize=(7.4, 7.0), sharex=True, sharey=True, layout="constrained")
    colors = {"cca": "#0072B2", "mi": "#009E73", "ipw": "#D55E00", "ipw_trimmed": "#CC79A7", "reduced": "#666666"}
    names = {"cca": "CCA", "mi": "MI", "ipw": "IPW", "ipw_trimmed": "IPW-trimmed", "reduced": "Reduced"}
    styles = {"cca": "-", "mi": "-", "ipw": "--", "ipw_trimmed": ":", "reduced": "-."}
    for ax in axes.flat:
        ax.plot([0, 100], [0, 100], color="#222222", linestyle="--", linewidth=1, label="Ideal", zorder=1)
        ax.set_xlim(0, 100)
        ax.set_ylim(0, 100)
        ax.set_xticks([0, 20, 40, 60, 80, 100])
        ax.set_yticks([0, 20, 40, 60, 80, 100])
        ax.grid(alpha=.22)
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_xlabel("Rerata prediksi (%)")
        ax.set_ylabel("Proporsi outcome (%)")
    ax = axes[0, 0]
    for strategy in STRATEGIES:
        values = bins.loc[bins.population.eq("common_complete_case") & bins.strategy.eq(strategy)]
        ax.plot(100 * values.mean_prediction, 100 * values.event_rate, marker="o", markersize=3.3,
                linewidth=1.35, linestyle=styles[strategy], color=colors[strategy], label=names[strategy])
    ax.set_title("A. Semua strategi, peserta lengkap\nn = 3.869")
    ax.legend(loc="upper left", fontsize=9, frameon=False, ncol=2, handlelength=1.8, columnspacing=.7)
    panels = [(axes[0, 1], "all_eligible", "B. MI, seluruh eligible"),
              (axes[1, 0], "R1_complete", "C. MI, prediktor lengkap"),
              (axes[1, 1], "R0_incomplete", "D. MI, prediktor tidak lengkap")]
    for ax, population, title in panels:
        values = bins.loc[bins.population.eq(population) & bins.strategy.eq("mi")]
        summary = summaries.loc[summaries.population.eq(population)].iloc[0]
        errors = np.vstack([values.event_rate - values.wilson_lower_95, values.wilson_upper_95 - values.event_rate]) * 100
        ax.errorbar(100 * values.mean_prediction, 100 * values.event_rate, yerr=errors,
                    fmt="o-", markersize=3.6, linewidth=1.5, capsize=2, elinewidth=.85, color=colors["mi"], ecolor="#73AFA0", zorder=2)
        ax.set_title(title + f"\nn = {int(summary.participants):,}".replace(",", "."))
        note = f"Teramati: {100 * summary.event_rate:.2f}%\nRerata prediksi: {100 * summary.mean_prediction:.2f}%".replace(".", ",")
        ax.text(.035, .97, note, transform=ax.transAxes, ha="left", va="top", fontsize=10,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": .85, "pad": 2})
    fig.savefig(output / "figure_05_calibration_temporal.png", dpi=300, facecolor="white")
    fig.savefig(output / "figure_05_calibration_temporal.pdf", facecolor="white")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=PROJECT / "results" / "rerun_20260921_primary")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--n-bootstrap", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261104)
    args = parser.parse_args()
    assert args.n_bootstrap >= 1000
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    assert not (output / "run_manifest.json").exists(), "Output exists; use a new output folder"
    assert (output / "PROTOKOL_TAMBAHAN.md").exists(), "Record the supplementary protocol before computing results"
    manifest_path = args.results_dir / "run_manifest.json"
    predictions_path = args.results_dir / "predictions_exploratory_temporal_test.csv"
    primary_metrics_path = args.results_dir / "temporal_metrics.csv"
    primary_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cohort_path = Path(primary_manifest["cohort_path"])
    target = primary_manifest["target"]
    threshold = float(primary_manifest["thresholds"]["mi"])
    inputs = {"manifest": manifest_path, "predictions": predictions_path, "metrics": primary_metrics_path, "cohort": cohort_path,
              "metric_source": PROJECT / "scripts" / "run_temporal_missingness_experiment.py",
              "script": Path(__file__), "protocol": output / "PROTOKOL_TAMBAHAN.md"}
    input_hashes = {name: {"path": str(path), "sha256": file_hash(path)} for name, path in inputs.items()}
    plan = {"started_at": datetime.now(timezone.utc).isoformat(), "status": "post_hoc_exploratory_after_primary_results_seen",
            "bootstrap": {"method": "ordinary_participant_percentile", "stratify_outcome": False,
                          "n_replicates": args.n_bootstrap, "seed": args.seed, "fixed_model_predictions_threshold": True},
            "input_files": input_hashes}
    (output / "execution_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    predictions = pd.read_csv(predictions_path)
    cohort = pd.read_csv(cohort_path)
    temporal = cohort.loc[cohort.analysis_split.eq("exploratory_temporal_test")].set_index("participant_id")
    assert predictions.participant_id.is_unique and temporal.index.is_unique
    assert set(predictions.participant_id) == set(temporal.index)
    aligned = temporal.loc[predictions.participant_id]
    complete = predictions.complete_case_primary_panel.astype(str).str.lower().eq("true").to_numpy()
    recomputed_complete = aligned[primary_manifest["predictors"]].notna().all(axis=1).to_numpy()
    assert np.array_equal(complete, recomputed_complete)
    assert np.array_equal(predictions[target].to_numpy(), aligned[target].to_numpy())
    assert len(predictions) == 4698 and int((~complete).sum()) == 829
    assert predictions.prediction_mi.notna().all() and predictions.prediction_mi.between(0, 1).all()
    assert predictions.loc[~complete, ["prediction_cca", "prediction_ipw", "prediction_ipw_trimmed"]].isna().all().all()
    primary = pd.read_csv(primary_metrics_path)
    populations = {"all_eligible": np.ones(len(predictions), dtype=bool), "R1_complete": complete, "R0_incomplete": ~complete}
    summaries, ci_records, samples_rows = [], [], []
    caught = []
    with threadpool_limits(limits=1), warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for group_index, (name, mask) in enumerate(populations.items()):
            frame = predictions.loc[mask]
            y, p = frame[target].to_numpy(dtype=int), frame.prediction_mi.to_numpy(dtype=float)
            point = metrics(y, p, threshold)
            positive = p >= threshold
            summary = {"population": name, "participants": len(y), "events": int(y.sum()), "threshold": threshold,
                       "TP": int(((y == 1) & positive).sum()), "FN": int(((y == 1) & ~positive).sum()),
                       "FP": int(((y == 0) & positive).sum()), "TN": int(((y == 0) & ~positive).sum()), **point}
            summaries.append(summary)
            if name != "R0_incomplete":
                reference_population = "strategy_scored" if name == "all_eligible" else "common_complete_case"
                reference = primary.loc[primary.analysis_split.eq("exploratory_temporal_test") & primary.strategy.eq("mi") & primary.evaluation_population.eq(reference_population)].iloc[0]
                for key in METRICS:
                    if key in reference.index:
                        assert abs(point[key] - reference[key]) < 1e-8, (name, key)
            rng = np.random.default_rng(args.seed + group_index)
            bootstrap_samples = {key: [] for key in METRICS}
            failures = 0
            for replicate in range(args.n_bootstrap):
                indices = rng.integers(0, len(y), size=len(y))
                if len(np.unique(y[indices])) < 2:
                    failures += 1
                    continue
                values = metrics(y[indices], p[indices], threshold)
                samples_rows.append({"population": name, "replicate": replicate + 1, **values})
                for key, value in values.items():
                    if np.isfinite(value):
                        bootstrap_samples[key].append(value)
            for key, values in bootstrap_samples.items():
                assert len(values) >= int(.95 * args.n_bootstrap), (name, key, len(values))
                ci_records.append({"population": name, "metric": key, "point_estimate": point[key],
                                   "ci_lower_95": float(np.quantile(values, .025)), "ci_upper_95": float(np.quantile(values, .975)),
                                   "valid_replicates": len(values), "requested_replicates": args.n_bootstrap,
                                   "failed_single_class_replicates": failures, "seed": args.seed + group_index,
                                   "method": "ordinary_participant_percentile_fixed_predictions"})
            print(f"Completed {name}: n={len(y)}, valid bootstrap >= {min(len(v) for v in bootstrap_samples.values())}")
    warning_counts = Counter(f"{type(w.message).__name__}: {str(w.message)}" for w in caught)
    summaries_frame = pd.DataFrame(summaries)
    ci_frame = pd.DataFrame(ci_records)
    summaries_frame.to_csv(output / "mi_population_summary.csv", index=False)
    ci_frame.to_csv(output / "mi_bootstrap_confidence_intervals.csv", index=False)
    pd.DataFrame(samples_rows).to_csv(output / "mi_bootstrap_replicates.csv", index=False)
    bin_records = []
    for strategy in STRATEGIES:
        bin_records.extend(grouped_calibration(predictions.loc[complete], target, strategy, "common_complete_case"))
    for name, mask in populations.items():
        bin_records.extend(grouped_calibration(predictions.loc[mask], target, "mi", name))
    bins = pd.DataFrame(bin_records)
    bins.to_csv(output / "calibration_bins.csv", index=False)
    make_figure(bins, summaries_frame, output)
    r0 = next(row for row in summaries if row["population"] == "R0_incomplete")
    assert r0["events"] == 257 and r0["TP"] == 217 and r0["FN"] == 40 and r0["FP"] == 265 and r0["TN"] == 307
    for name, item in input_hashes.items():
        assert file_hash(Path(item["path"])) == item["sha256"], f"Input changed: {name}"
    validation = {"unique_and_matched_IDs": True, "outcomes_match_cohort": True, "R_matches_predictor_missingness": True,
                  "existing_MI_primary_metrics_match": True, "primary_inputs_preserved": True,
                  "all_bootstrap_metrics_have_1000_valid_replicates": bool(ci_frame.valid_replicates.eq(args.n_bootstrap).all()),
                  "confusion_counts_R0_verified": True, "all_calibration_bins_account_for_participants_and_events": True,
                  "warnings": dict(warning_counts)}
    result = {**plan, "completed_at": datetime.now(timezone.utc).isoformat(), "target": target, "mi_threshold": threshold,
              "training_or_imputation_refit": False, "calibration_diagnostic_regressions_refit_per_bootstrap": True,
              "calibration_bins": "within_model_population_quantiles_max_10", "curve_intervals": "pointwise_binomial_Wilson_95_percent_not_simultaneous",
              "versions": {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
                           "scikit_learn": sklearn.__version__, "matplotlib": matplotlib.__version__},
              "validation": validation, "summaries": summaries,
              "output_files": [{"path": p.name, "sha256": file_hash(p)} for p in sorted(output.iterdir()) if p.is_file()]}
    (output / "run_manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(Path(__file__), output / "evaluate_incomplete_cases_calibration_source.py")
    print(json.dumps({"output_dir": str(output), "R0": r0, "validation": validation}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
