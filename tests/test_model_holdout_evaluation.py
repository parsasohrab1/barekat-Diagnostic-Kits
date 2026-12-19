"""Tests for explicit held-out model evaluation semantics."""

import numpy as np
from sklearn.model_selection import train_test_split

from parsel_diagnostics.data.synthetic import generate_diagnostic_kit_data
from parsel_diagnostics.ml.evaluation import evaluate_model
from parsel_diagnostics.ml.features import build_model, prepare_features


def test_prefitted_model_evaluation_can_be_marked_as_holdout():
  df = generate_diagnostic_kit_data(n_samples=160, realistic=False)
  X, y, _ = prepare_features(df)
  train_indices, test_indices = train_test_split(
    np.arange(len(df)), test_size=0.2, random_state=42, stratify=y
  )
  model = build_model()
  model.fit(X[train_indices], y[train_indices])

  holdout = df.iloc[test_indices].drop(columns=["Lab_Device"])
  result = evaluate_model(
    holdout,
    model=model,
    out_of_fold=False,
    evaluation_basis="holdout",
  )

  assert result.evaluation_basis == "holdout"
  assert (
    result.confusion_matrix.tn
    + result.confusion_matrix.fp
    + result.confusion_matrix.fn
    + result.confusion_matrix.tp
  ) == len(test_indices)


def test_unfitted_evaluation_is_explicitly_labelled_resubstitution():
  df = generate_diagnostic_kit_data(n_samples=120, realistic=False)
  result = evaluate_model(
    df.drop(columns=["Lab_Device"]),
    out_of_fold=False,
  )

  assert result.evaluation_basis == "resubstitution"
