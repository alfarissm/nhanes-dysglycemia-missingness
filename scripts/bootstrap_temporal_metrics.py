"""Add stratified bootstrap confidence intervals to an existing temporal run."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

from run_temporal_missingness_experiment import metric_values


DEFAULT_RESULTS_DIR = (
    Path(__file__).resolve().parents[1] / "results" / "temporal_missingness_v0_1"
)
METRICS = [
    "coverage",
    "auroc",
    "auprc",
    "brier_score",
    "calibration_intercept",
    "calibration_slope",
    "sensitivity",
    "specificity",
    "ppv",
    "npv",
]
BootstrapProgressCallback = Callable[[int], None]


def bootstrap_progress_total(n_bootstrap: int) -> int:
    """Return the number of bootstrap samples processed across all populations."""
    return 12 * n_bootstrap


@contextmanager
def bootstrap_terminal_progress(
    n_bootstrap: int,
    *,
    description: str = "Bootstrap temporal",
):
    """Provide a tqdm callback for CLI bootstrap runs, with a readable fallback."""
    total = bootstrap_progress_total(n_bootstrap)
    try:
        from tqdm.auto import tqdm
    except ImportError:
        completed = 0
        report_every = max(total // 20, 1)
        print("tqdm tidak tersedia; progres akan ditampilkan sebagai teks.")

        def progress_callback(advance: int = 1) -> None:
            nonlocal completed
            completed += advance
            if completed % report_every == 0 or completed == total:
                print(f"[{completed}/{total}] bootstrap")

        yield progress_callback
    else:
        with tqdm(total=total, desc=description, unit="replikasi") as progress_bar:
            yield progress_bar.update


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--split", default="exploratory_temporal_test")
    parser.add_argument("--n-bootstrap", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20260915)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def stratified_indices(y: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    positive = np.flatnonzero(y == 1)
    negative = np.flatnonzero(y == 0)
    if not len(positive) or not len(negative):
        raise ValueError("Bootstrap population must contain both outcome classes")
    indices = np.concatenate(
        [
            rng.choice(positive, size=len(positive), replace=True),
            rng.choice(negative, size=len(negative), replace=True),
        ]
    )
    rng.shuffle(indices)
    return indices


def metric_record(
    y: np.ndarray,
    probabilities: np.ndarray,
    threshold: float,
    scored: np.ndarray,
    weights: np.ndarray | None,
    include_coverage: bool,
) -> dict[str, float]:
    values = metric_values(
        y[scored],
        probabilities[scored],
        threshold,
        weights[scored] if weights is not None else None,
    )
    values["coverage"] = float(scored.mean()) if include_coverage else float("nan")
    return {metric: float(values[metric]) for metric in METRICS}


def bootstrap_population(
    y: np.ndarray,
    probabilities: np.ndarray,
    threshold: float,
    base_mask: np.ndarray,
    weights: np.ndarray | None,
    include_coverage: bool,
    n_bootstrap: int,
    rng: np.random.Generator,
    progress_callback: BootstrapProgressCallback | None = None,
) -> tuple[dict[str, float], dict[str, np.ndarray]]:
    y_base = y[base_mask]
    probabilities_base = probabilities[base_mask]
    weights_base = weights[base_mask] if weights is not None else None
    scored_base = np.isfinite(probabilities_base)
    point = metric_record(
        y_base,
        probabilities_base,
        threshold,
        scored_base,
        weights_base,
        include_coverage,
    )
    samples = {metric: [] for metric in METRICS}
    for _ in range(n_bootstrap):
        try:
            indices = stratified_indices(y_base, rng)
            boot_probabilities = probabilities_base[indices]
            boot_scored = np.isfinite(boot_probabilities)
            values = metric_record(
                y_base[indices],
                boot_probabilities,
                threshold,
                boot_scored,
                weights_base[indices] if weights_base is not None else None,
                include_coverage,
            )
        except ValueError:
            continue
        finally:
            if progress_callback is not None:
                progress_callback(1)
        for metric, value in values.items():
            if np.isfinite(value):
                samples[metric].append(value)
    return point, {metric: np.asarray(values) for metric, values in samples.items()}


def common_complete_mask(frame: pd.DataFrame) -> np.ndarray:
    values = frame["complete_case_primary_panel"]
    if values.dtype == bool:
        return values.to_numpy()
    return values.astype(str).str.lower().eq("true").to_numpy()


def run_bootstrap(
    args: argparse.Namespace,
    progress_callback: BootstrapProgressCallback | None = None,
) -> Path:
    if args.n_bootstrap < 100:
        raise ValueError("Use at least 100 bootstrap samples")
    results_dir = args.results_dir.resolve()
    output_path = results_dir / f"bootstrap_confidence_intervals_{args.split}.csv"
    if output_path.exists() and not args.overwrite:
        raise FileExistsError(f"Output exists: {output_path}. Use --overwrite to replace it.")

    manifest = json.loads((results_dir / "run_manifest.json").read_text(encoding="utf-8"))
    target = manifest["target"]
    thresholds = manifest["thresholds"]
    predictions = pd.read_csv(results_dir / f"predictions_{args.split}.csv")
    y = predictions[target].astype(int).to_numpy()
    complete_mask = common_complete_mask(predictions)
    rng = np.random.default_rng(args.seed)
    records = []

    for strategy, threshold in thresholds.items():
        probabilities = predictions[f"prediction_{strategy}"].to_numpy(dtype=float)
        evaluation_populations = [
            ("strategy_scored", np.ones(len(predictions), dtype=bool), None, True),
            ("common_complete_case", complete_mask, None, False),
        ]
        if strategy == "ipw":
            evaluation_populations.append(
                (
                    "ipw_weighted_scored",
                    np.ones(len(predictions), dtype=bool),
                    predictions["ipw_stabilized_weight"].to_numpy(dtype=float),
                    True,
                )
            )
        if strategy == "ipw_trimmed":
            evaluation_populations.append(
                (
                    "ipw_trimmed_weighted_scored",
                    np.ones(len(predictions), dtype=bool),
                    predictions["ipw_trimmed_weight"].to_numpy(dtype=float),
                    True,
                )
            )

        for population, base_mask, weights, include_coverage in evaluation_populations:
            point, samples = bootstrap_population(
                y,
                probabilities,
                float(threshold),
                base_mask,
                weights,
                include_coverage,
                args.n_bootstrap,
                rng,
                progress_callback=progress_callback,
            )
            for metric in METRICS:
                valid = samples[metric]
                records.append(
                    {
                        "analysis_split": args.split,
                        "strategy": strategy,
                        "evaluation_population": population,
                        "metric": metric,
                        "point_estimate": point[metric],
                        "ci_lower_95": float(np.quantile(valid, 0.025)) if len(valid) else np.nan,
                        "ci_upper_95": float(np.quantile(valid, 0.975)) if len(valid) else np.nan,
                        "valid_bootstrap_samples": int(len(valid)),
                        "requested_bootstrap_samples": args.n_bootstrap,
                        "seed": args.seed,
                        "method": "stratified evaluation-sample percentile bootstrap",
                    }
                )
    pd.DataFrame(records).to_csv(output_path, index=False)
    return output_path


def main() -> None:
    args = parse_args()
    with bootstrap_terminal_progress(args.n_bootstrap) as progress_callback:
        print(run_bootstrap(args, progress_callback=progress_callback))


if __name__ == "__main__":
    main()
