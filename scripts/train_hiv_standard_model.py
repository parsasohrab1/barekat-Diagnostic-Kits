#!/usr/bin/env python3
"""Train a research-only regressor for HIV qPCR standard-dilution samples.

The target is log10(conc_given) for type=std rows only. This is not a patient
viral-load model and is not validated for clinical use.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ["cq_HIV", "mr_HIV", "fcna_HIV", "cq_IC", "mr_IC", "fcna_IC"]
PREPROCESSING_VERSION = "hiv-standard-median-impute-indicator-v1"
TARGET = "conc_given"
GROUP = "run"


def load_standard_rows(archive_path: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    with zipfile.ZipFile(archive_path) as archive:
        member = "viralLoads.csv"
        if member not in archive.namelist():
            raise ValueError(f"Required file {member!r} is missing from {archive_path}")
        raw_bytes = archive.read(member)
        raw = pd.read_csv(archive.open(member), sep="\t")

    required = set(FEATURES + [TARGET, GROUP, "type", "serial"])
    missing = sorted(required.difference(raw.columns))
    if missing:
        raise ValueError(f"viralLoads.csv is missing required columns: {missing}")

    mask = raw["type"].astype(str).str.casefold().eq("std") & raw[TARGET].notna()
    frame = raw.loc[mask].copy()
    frame[TARGET] = pd.to_numeric(frame[TARGET], errors="coerce")
    frame = frame.loc[np.isfinite(frame[TARGET]) & (frame[TARGET] > 0)]
    for column in FEATURES:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frame[column] = frame[column].replace([np.inf, -np.inf], np.nan)
    frame = frame.loc[frame[GROUP].notna()].reset_index(drop=True)
    if frame.empty or frame[GROUP].nunique() < 2:
        raise ValueError("At least two usable independent standard-dilution runs are required.")

    hashes = {
        "archive_sha256": hashlib.sha256(archive_path.read_bytes()).hexdigest(),
        "viralLoads.csv_sha256": hashlib.sha256(raw_bytes).hexdigest(),
    }
    return frame, hashes


def train_and_evaluate(
    frame: pd.DataFrame, random_state: int = 42
) -> tuple[Pipeline, dict[str, Any], pd.DataFrame]:
    X = frame[FEATURES]
    y = np.log10(frame[TARGET].astype(float))
    groups = frame[GROUP]
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=random_state)
    train_idx, test_idx = next(splitter.split(X, y, groups=groups))
    train_groups = set(groups.iloc[train_idx].tolist())
    test_groups = set(groups.iloc[test_idx].tolist())
    overlap = train_groups.intersection(test_groups)
    if overlap:
        raise RuntimeError(f"Group leakage detected: {sorted(overlap)}")
    if y.iloc[train_idx].nunique() < 2 or y.iloc[test_idx].nunique() < 2:
        raise ValueError("Train and holdout partitions must span multiple target values.")

    model = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
        ("model", ExtraTreesRegressor(
            n_estimators=500, min_samples_leaf=2, max_features=0.9,
            random_state=random_state, n_jobs=-1,
        )),
    ])
    model.fit(X.iloc[train_idx], y.iloc[train_idx])
    predicted = model.predict(X.iloc[test_idx])
    truth = y.iloc[test_idx].to_numpy()
    coverage = float(np.isfinite(predicted).mean() * 100)
    if coverage != 100.0:
        raise RuntimeError("Non-finite holdout predictions were produced.")

    metrics = {
        "task": "research-only regression of log10(conc_given) for standard dilution samples",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "n_total": int(len(frame)),
        "n_train": int(len(train_idx)),
        "n_test": int(len(test_idx)),
        "n_runs_total": int(groups.nunique()),
        "n_train_runs": int(len(train_groups)),
        "n_test_runs": int(len(test_groups)),
        "run_overlap": int(len(overlap)),
        "features": FEATURES,
        "target": "log10(conc_given)",
        "group_column": GROUP,
        "split": "GroupShuffleSplit(test_size=0.20, random_state=42)",
        "estimator": "ExtraTreesRegressor(n_estimators=500, min_samples_leaf=2, max_features=0.9)",
        "MAE_log10": float(mean_absolute_error(truth, predicted)),
        "RMSE_log10": float(mean_squared_error(truth, predicted) ** 0.5),
        "R2_log10": float(r2_score(truth, predicted)),
        "prediction_coverage_pct": coverage,
        "limitations": [
            "Only standard dilution samples; not patient viral-load prediction.",
            "Single group holdout split; no independent laboratory/device validation.",
            "No EQA test performed.",
            "Not clinically validated; not for diagnosis or patient reporting.",
        ],
    }
    predictions = frame.iloc[test_idx][["serial", GROUP]].copy()
    predictions["y_true_log10"] = truth
    predictions["y_pred_log10"] = predicted
    predictions["abs_error_log10"] = np.abs(truth - predicted)
    return model, metrics, predictions


def write_outputs(
    archive_path: Path, output: Path, model: Pipeline, metrics: dict[str, Any],
    predictions: pd.DataFrame, source_hashes: dict[str, str],
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    predictions.to_csv(output / "holdout_predictions.csv", index=False)
    model_path = output / "model.joblib"
    joblib.dump(model, model_path)
    manifest = {
        "task": "research-only regression of log10(conc_given) for standard dilution samples",
        "archive": archive_path.name,
        "source_url": "https://doi.org/10.7910/DVN/0QQNPF",
        "source_hashes": source_hashes,
        "model_file": model_path.name,
        "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
        "preprocessing_version": PREPROCESSING_VERSION,
        "features": FEATURES,
        "environment": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "scikit_learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    report = f"""# HIV standard-dilution regression — research evidence

- Samples: {metrics['n_total']} ({metrics['n_train']} train, {metrics['n_test']} holdout)
- Independent runs: {metrics['n_runs_total']} ({metrics['n_train_runs']} train, {metrics['n_test_runs']} holdout)
- Run overlap: {metrics['run_overlap']}
- Features: {', '.join(FEATURES)}
- Target: `{metrics['target']}`
- MAE (log10): {metrics['MAE_log10']:.6f}
- RMSE (log10): {metrics['RMSE_log10']:.6f}
- R² (log10): {metrics['R2_log10']:.6f}
- Holdout prediction coverage: {metrics['prediction_coverage_pct']:.1f}%

## Scope and limitations

Research-only model for standard dilution rows; **not** a patient viral-load model.
Only one run-grouped holdout split has been evaluated. No independent EQA, laboratory,
instrument, or clinical validation has been completed. Not for diagnosis, patient
reporting, or clinical decisions. These results alone do not establish TRL 5.

Reproduce with `python scripts/train_hiv_standard_model.py --archive data/real/dataverse_files.zip`.
"""
    (output / "REPORT.md").write_text(report, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "data/real/dataverse_files.zip")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/hiv_standard")
    args = parser.parse_args()
    if not args.archive.is_file():
        raise SystemExit(f"Dataset archive not found: {args.archive}")
    frame, hashes = load_standard_rows(args.archive)
    model, metrics, predictions = train_and_evaluate(frame)
    write_outputs(args.archive, args.output, model, metrics, predictions, hashes)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    print(f"Outputs: {args.output.resolve()}")


if __name__ == "__main__":
    main()
