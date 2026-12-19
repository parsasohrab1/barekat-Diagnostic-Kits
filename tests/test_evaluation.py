"""Tests for IVD evaluation pipeline."""

import pandas as pd
import pytest

from parsel_diagnostics.data.synthetic import generate_diagnostic_kit_data
from parsel_diagnostics.ml.evaluation import _metric_with_ci, evaluate_model
from parsel_diagnostics.ml.features import build_model, prepare_features


def test_wilson_interval_does_not_change_point_estimate():
  perfect = _metric_with_ci(20, 20)
  zero = _metric_with_ci(0, 20)
  assert perfect.value == 1.0
  assert perfect.ci_lower < perfect.value
  assert perfect.ci_upper == 1.0
  assert zero.value == 0.0
  assert zero.ci_lower == 0.0
  assert zero.ci_upper > zero.value


def test_ivd_metrics_with_ci():
  df = generate_diagnostic_kit_data(n_samples=400, realistic=True)
  X, y, _ = prepare_features(df)
  model = build_model()
  model.fit(X, y)
  result = evaluate_model(df, model=model)
  assert 0.0 <= result.sensitivity.value <= 1.0
  assert result.sensitivity.ci_lower <= result.sensitivity.value <= result.sensitivity.ci_upper
  assert 0.0 <= result.roc_auc <= 1.0
  assert result.confusion_matrix.tp + result.confusion_matrix.tn >= 0


def test_cross_validation_by_lab():
  df = generate_diagnostic_kit_data(n_samples=600, realistic=True)
  X, y, _ = prepare_features(df)
  model = build_model()
  model.fit(X, y)
  result = evaluate_model(df, model=model)
  assert len(result.cross_validation) >= 1


def test_grouped_evaluation_prefers_card_level_split():
  rows = []
  for card in range(10):
    for sample in range(20):
      rows.append({
        "Card_ID": f"card-{card}",
        "Lab_Device": f"device-{card % 2}",
        "Feature_1": float(sample + card),
        "True_Status": sample % 2,
        "Kit_Lot": f"lot-{card % 3}",
      })
  result = evaluate_model(pd.DataFrame(rows))
  assert result.evaluation_basis == "out_of_fold_by_group:Card_ID"
  assert len(result.cross_validation) >= 2


def test_grouped_evaluation_rejects_single_class_group_coverage():
  rows = []
  for card in range(3):
    statuses = [0] if card == 0 else [1]
    for status in statuses:
      for sample in range(20):
        rows.append({
          "Card_ID": f"card-{card}",
          "Feature_1": float(sample),
          "True_Status": status,
        })
  with pytest.raises(ValueError, match="at least two independent groups"):
    evaluate_model(pd.DataFrame(rows))


def test_per_lot_confusion_matrix():
  df = generate_diagnostic_kit_data(n_samples=600, realistic=True)
  X, y, _ = prepare_features(df)
  model = build_model()
  model.fit(X, y)
  result = evaluate_model(df, model=model)
  assert len(result.per_lot) == df["Kit_Lot"].nunique()
  for lot_eval in result.per_lot:
    cm = lot_eval.confusion_matrix
    assert cm.tp + cm.tn + cm.fp + cm.fn == lot_eval.sample_count


def test_headline_metrics_are_out_of_fold_not_resubstitution():
  df = generate_diagnostic_kit_data(n_samples=400, realistic=True)
  result = evaluate_model(df)
  assert result.evaluation_basis.startswith("out_of_fold")
  assert result.confusion_matrix.tp + result.confusion_matrix.fn + result.confusion_matrix.tn + result.confusion_matrix.fp == len(df)
  in_sample = evaluate_model(df, out_of_fold=False)
  assert in_sample.evaluation_basis == "resubstitution"
