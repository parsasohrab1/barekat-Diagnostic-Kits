"""Model evaluation with IVD metrics."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import (
  accuracy_score,
  confusion_matrix,
  roc_auc_score,
  roc_curve,
)
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

from parsel_diagnostics.ml.features import build_model, get_feature_columns
from parsel_diagnostics.schemas import (
  ConfusionMatrixSchema,
  CrossValidationFold,
  IVDEvaluationResult,
  MetricWithCI,
  PerLotEvaluation,
)

GROUP_COLUMN_CANDIDATES = (
  "Card_ID", "card_id", "CardID",
  "Run_ID", "run_id", "RunID",
  "Lab_Device", "lab_device", "Device_ID", "device_id",
  "Lab_ID", "lab_id", "Study_ID", "study_id",
)


def _wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
  if total == 0:
    return 0.0, 0.0
  p = successes / total
  denom = 1 + z**2 / total
  centre = p + z**2 / (2 * total)
  margin = z * np.sqrt((p * (1 - p) + z**2 / (4 * total)) / total)
  lower = max(0.0, (centre - margin) / denom)
  upper = min(1.0, (centre + margin) / denom)
  # Preserve exact mathematical endpoints despite floating-point rounding.
  if successes == 0:
    lower = 0.0
  if successes == total:
    upper = 1.0
  return float(lower), float(upper)


def _metric_with_ci(successes: int, total: int) -> MetricWithCI:
  # Keep the point estimate independent of its confidence interval.
  value = successes / total if total > 0 else 0.0
  lo, hi = _wilson_ci(successes, total)
  return MetricWithCI(value=value, ci_lower=lo, ci_upper=hi)


def _compute_ivd_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_proba: np.ndarray | None) -> dict:
  cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
  tn, fp, fn, tp = int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1])
  sensitivity = _metric_with_ci(tp, tp + fn)
  specificity = _metric_with_ci(tn, tn + fp)
  ppv = (
    _metric_with_ci(tp, tp + fp)
    if (tp + fp) > 0
    else MetricWithCI(value=0.0, ci_lower=0.0, ci_upper=0.0)
  )
  npv = (
    _metric_with_ci(tn, tn + fn)
    if (tn + fn) > 0
    else MetricWithCI(value=0.0, ci_lower=0.0, ci_upper=0.0)
  )
  roc_auc = 0.0
  fpr, tpr, thresholds = [], [], []
  if y_proba is not None and len(np.unique(y_true)) > 1:
    roc_auc = float(roc_auc_score(y_true, y_proba))
    fpr, tpr, thresholds = roc_curve(y_true, y_proba)
  return {
    "accuracy": float(accuracy_score(y_true, y_pred)),
    "sensitivity": sensitivity,
    "specificity": specificity,
    "ppv": ppv,
    "npv": npv,
    "roc_auc": roc_auc,
    "confusion_matrix": ConfusionMatrixSchema(tn=tn, fp=fp, fn=fn, tp=tp),
    "roc_curve": {
      "fpr": [float(x) for x in fpr[:50]],
      "tpr": [float(x) for x in tpr[:50]],
      "thresholds": [float(x) for x in thresholds[:50]],
    },
  }


def _prepare_xy(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, list[str]]:
  feature_cols = get_feature_columns(df)
  extra_cols = ["Ct_Value", "Signal_to_Noise", "Amplification_Efficiency", "Quality_Score"]
  all_features = feature_cols + [c for c in extra_cols if c in df.columns]
  if not all_features:
    raise ValueError("No supported model feature columns were found in the evaluation dataset.")
  if "True_Status" not in df.columns:
    raise ValueError("Evaluation dataset must contain the True_Status target column.")
  return df[all_features].values, df["True_Status"].values, all_features


def _resolve_group_column(df: pd.DataFrame, group_col: str | None) -> str | None:
  if group_col is not None:
    if group_col not in df.columns:
      raise ValueError(f"Requested evaluation group column '{group_col}' is missing.")
    return group_col
  normalized = {str(column).casefold(): str(column) for column in df.columns}
  for candidate in GROUP_COLUMN_CANDIDATES:
    actual = normalized.get(candidate.casefold())
    if actual is not None and df[actual].nunique(dropna=False) > 1:
      return actual
  return None


def _out_of_fold_predictions(
  df: pd.DataFrame, X: np.ndarray, y: np.ndarray, group_col: str | None
) -> tuple[np.ndarray, np.ndarray, list[CrossValidationFold], str]:
  """Score every row using a model that has not seen its card/run/device group."""
  pred = np.zeros(len(y), dtype=int)
  proba = np.zeros(len(y), dtype=float)
  folds: list[CrossValidationFold] = []
  class_counts = np.bincount(y.astype(int), minlength=2)
  if len(np.unique(y)) != 2 or int(class_counts.min()) < 2:
    raise ValueError(
      "Out-of-fold evaluation requires both target classes and at least two rows "
      "per class. Use an independent validation set for smaller datasets."
    )
  if group_col is not None and df[group_col].nunique(dropna=False) > 1:
    groups = df[group_col].fillna("__MISSING_GROUP__").astype(str).to_numpy()
    groups_per_class = [len(np.unique(groups[y == label])) for label in (0, 1)]
    n_splits = min(5, len(np.unique(groups)), min(groups_per_class))
    if n_splits < 2:
      raise ValueError(
        f"Grouped evaluation by '{group_col}' requires at least two independent "
        "groups represented in each target class."
      )
    splitter = StratifiedGroupKFold(
      n_splits=n_splits, shuffle=True, random_state=42
    ).split(X, y, groups)
    basis = f"out_of_fold_by_group:{group_col}"
  else:
    n_splits = min(5, int(class_counts.min()))
    splitter = StratifiedKFold(
      n_splits=n_splits, shuffle=True, random_state=42
    ).split(X, y)
    basis = "out_of_fold_stratified"
  for fold_idx, (train_idx, test_idx) in enumerate(splitter, start=1):
    fold_model = build_model()
    fold_model.fit(X[train_idx], y[train_idx])
    pred[test_idx] = fold_model.predict(X[test_idx])
    proba[test_idx] = fold_model.predict_proba(X[test_idx])[:, 1]
    metrics = _compute_ivd_metrics(y[test_idx], pred[test_idx], proba[test_idx])
    if group_col is not None and group_col in df.columns:
      held_out_groups = pd.unique(df.iloc[test_idx][group_col].astype(str))
      group_label = (
        str(held_out_groups[0])
        if len(held_out_groups) == 1
        else f"{len(held_out_groups)} held-out groups"
      )
    else:
      group_label = f"fold-{fold_idx}"
    folds.append(CrossValidationFold(
      fold=fold_idx,
      group=group_label,
      accuracy=metrics["accuracy"],
      sensitivity=metrics["sensitivity"].value,
      specificity=metrics["specificity"].value,
      roc_auc=metrics["roc_auc"],
    ))
  return pred, proba, folds, basis


def evaluate_model(
  df: pd.DataFrame,
  model=None,
  *,
  group_col: str | None = None,
  lot_col: str = "Kit_Lot",
  out_of_fold: bool = True,
  evaluation_basis: str | None = None,
) -> IVDEvaluationResult:
  """Evaluate an IVD classifier with grouped out-of-fold predictions by default."""
  X, y, features = _prepare_xy(df)
  y = np.asarray(y).astype(int)
  resolved_group_col = _resolve_group_column(df, group_col)
  if out_of_fold:
    y_pred, y_proba, cv_folds, basis = _out_of_fold_predictions(
      df, X, y, resolved_group_col
    )
  else:
    if model is None:
      model = build_model()
      model.fit(X, y)
      basis = "resubstitution"
    else:
      basis = evaluation_basis or "pre_fitted_model"
    y_pred = model.predict(X)
    y_proba = model.predict_proba(X)[:, 1] if hasattr(model, "predict_proba") else None
    # A pre-fitted holdout score must not silently trigger a second CV analysis
    # over the same holdout rows. Use out_of_fold=True for a separate CV report.
    cv_folds = []
  overall = _compute_ivd_metrics(y, y_pred, y_proba)
  per_lot: list[PerLotEvaluation] = []
  if lot_col in df.columns:
    lots = df[lot_col].values
    for lot in pd.unique(lots):
      mask = lots == lot
      lot_metrics = _compute_ivd_metrics(
        y[mask], y_pred[mask], y_proba[mask] if y_proba is not None else None
      )
      per_lot.append(PerLotEvaluation(
        kit_lot=str(lot),
        sample_count=int(mask.sum()),
        confusion_matrix=lot_metrics["confusion_matrix"],
        sensitivity=lot_metrics["sensitivity"].value,
        specificity=lot_metrics["specificity"].value,
      ))
  return IVDEvaluationResult(
    accuracy=overall["accuracy"],
    sensitivity=overall["sensitivity"],
    specificity=overall["specificity"],
    ppv=overall["ppv"],
    npv=overall["npv"],
    roc_auc=overall["roc_auc"],
    confusion_matrix=overall["confusion_matrix"],
    roc_curve=overall["roc_curve"],
    cross_validation=cv_folds,
    per_lot=per_lot,
    feature_columns=features,
    evaluation_basis=basis,
  )
