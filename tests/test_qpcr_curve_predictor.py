"""Tests for the isolated qPCR curve inference module."""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from parsel_diagnostics.ml import qpcr_curve


class FakeAmplificationClassifier:
  n_features_in_ = 40

  def predict_proba(self, features):
    return np.array([[0.1, 0.9], [0.8, 0.2]])[: len(features)]


class FakeCtRegressor:
  n_features_in_ = 40

  def predict(self, features):
    return np.full(len(features), 23.4)


def _records():
  rows = []
  for position in ("A1", "A2"):
    row = {"card": "CARD-1", "dye": "FAM", "position": position}
    row.update({f"Cyc{i}": float(i) for i in range(1, 41)})
    rows.append(row)
  return pd.DataFrame(rows)


def _predictor(tmp_path, monkeypatch, threshold=0.5):
  classifier_path = tmp_path / "classifier.joblib"
  regressor_path = tmp_path / "ct-regressor.joblib"
  classifier_path.write_bytes(b"trusted-classifier")
  regressor_path.write_bytes(b"trusted-regressor")
  classifier_hash = hashlib.sha256(classifier_path.read_bytes()).hexdigest()
  regressor_hash = hashlib.sha256(regressor_path.read_bytes()).hexdigest()

  def fake_load(path):
    if path.name == classifier_path.name:
      return FakeAmplificationClassifier()
    return FakeCtRegressor()

  monkeypatch.setattr(qpcr_curve.joblib, "load", fake_load)
  return qpcr_curve.QPCRCurvePredictor(
    classifier_path,
    classifier_hash,
    regressor_path,
    regressor_hash,
    threshold=threshold,
  )


def test_qpcr_curve_predictor_returns_amplification_and_ct_not_disease(tmp_path, monkeypatch):
  predictor = _predictor(tmp_path, monkeypatch)
  assert predictor.preprocessing_version == qpcr_curve.QPCR_PREPROCESSING_VERSION

  result = predictor.predict(_records())

  assert result["amplification_detected"].tolist() == [True, False]
  assert result.loc[0, "predicted_ct"] == 23.4
  assert np.isnan(result.loc[1, "predicted_ct"])
  assert result.loc[0, "intended_use"] == "research_only_qpcr_amplification_curve_analysis"
  assert result.loc[0, "ct_estimate_status"] == "exploratory_not_validated"
  assert not bool(result.loc[0, "ct_use_permitted"])
  assert result.loc[0, "classifier_sha256"] == predictor.classifier_sha256
  assert result.loc[0, "classifier_threshold"] == 0.5


@pytest.mark.parametrize("invalid_value", [np.nan, np.inf, -np.inf, "not-a-number"])
def test_qpcr_curve_predictor_rejects_incomplete_or_non_finite_curves(
  tmp_path, monkeypatch, invalid_value
):
  predictor = _predictor(tmp_path, monkeypatch)
  records = _records()
  if isinstance(invalid_value, str):
    records["Cyc20"] = records["Cyc20"].astype(object)
  records.loc[0, "Cyc20"] = invalid_value

  with pytest.raises(qpcr_curve.QPCRCurveModelError, match="40 finite cycle measurements"):
    predictor.predict(records)


def test_qpcr_curve_predictor_rejects_artifact_checksum_mismatch(tmp_path, monkeypatch):
  classifier_path = tmp_path / "classifier.joblib"
  regressor_path = tmp_path / "ct-regressor.joblib"
  classifier_path.write_bytes(b"classifier")
  regressor_path.write_bytes(b"regressor")
  monkeypatch.setattr(qpcr_curve.joblib, "load", lambda _: FakeAmplificationClassifier())

  with pytest.raises(qpcr_curve.QPCRCurveModelError, match="checksum mismatch"):
    qpcr_curve.QPCRCurvePredictor(
      classifier_path,
      "0" * 64,
      regressor_path,
      hashlib.sha256(regressor_path.read_bytes()).hexdigest(),
    )


def test_qpcr_curve_predictor_rejects_invalid_threshold(tmp_path):
  with pytest.raises(qpcr_curve.QPCRCurveModelError, match="between 0 and 1"):
    qpcr_curve.QPCRCurvePredictor(
      tmp_path / "classifier.joblib",
      "0" * 64,
      tmp_path / "ct-regressor.joblib",
      "0" * 64,
      threshold=1.1,
    )



def test_qpcr_curve_predictor_loads_from_training_manifest(tmp_path, monkeypatch):
  classifier_path = tmp_path / "truth_xgboost_tuned.joblib"
  regressor_path = tmp_path / "ct_xgboost_tuned.joblib"
  classifier_path.write_bytes(b"manifest-pinned-classifier")
  regressor_path.write_bytes(b"manifest-pinned-regressor")
  classifier_hash = hashlib.sha256(classifier_path.read_bytes()).hexdigest()
  regressor_hash = hashlib.sha256(regressor_path.read_bytes()).hexdigest()
  manifest_path = tmp_path / "manifest.json"
  manifest_path.write_text(
    json.dumps({
      "intended_use": "research_only_amplification_curve_analysis",
      "ct_estimate_status": "exploratory_not_validated",
      "ct_use_permitted": False,
      "preprocessing_version": "qpcr-curve-min-shift-plus-one-v1",
      "features": list(qpcr_curve.QPCR_CYCLE_FEATURES),
      "normalization": "curve - min(curve) + 1",
      "classifier_threshold_default": 0.5,
      "model_artifacts": {
        "amplification_classifier": {
          "file": classifier_path.name,
          "sha256": classifier_hash,
        },
        "ct_regressor": {
          "file": regressor_path.name,
          "sha256": regressor_hash,
        },
      },
    }),
    encoding="utf-8",
  )

  def fake_load(path):
    if path.name == classifier_path.name:
      return FakeAmplificationClassifier()
    return FakeCtRegressor()

  monkeypatch.setattr(qpcr_curve.joblib, "load", fake_load)
  predictor = qpcr_curve.QPCRCurvePredictor.from_manifest(manifest_path)

  assert predictor.threshold == 0.5
  assert predictor.predict(_records()).loc[0, "amplification_detected"]


def test_qpcr_curve_parser_rejects_hiv_standard_schema():
  from parsel_diagnostics.ml.qpcr_curve import QPCRCurveModelError, QPCRCurvePredictor

  hiv_row = {
    "type": "std",
    "serial": "STD-001",
    "run": "RUN-01",
    "cq_HIV": 28.1,
    "mr_HIV": 0.92,
    "fcna_HIV": 1.1,
    "cq_IC": 24.3,
    "mr_IC": 0.88,
    "fcna_IC": 0.9,
  }
  with pytest.raises(QPCRCurveModelError, match="Missing qPCR curve fields"):
    QPCRCurvePredictor._prepare_curves(pd.DataFrame([hiv_row]))


def test_qpcr_curve_predictor_rejects_hiv_standard_schema(tmp_path, monkeypatch):
  predictor = _predictor(tmp_path, monkeypatch)
  hiv_row = {
    "type": "std",
    "serial": "STD-001",
    "run": "RUN-01",
    "cq_HIV": 28.1,
    "mr_HIV": 0.92,
    "fcna_HIV": 1.1,
    "cq_IC": 24.3,
    "mr_IC": 0.88,
    "fcna_IC": 0.9,
  }

  with pytest.raises(qpcr_curve.QPCRCurveModelError, match="Missing qPCR curve fields"):
    predictor.predict(pd.DataFrame([hiv_row]))


def test_qpcr_manifest_rejects_operational_ct_permission(tmp_path):
  classifier_path = tmp_path / "classifier.joblib"
  regressor_path = tmp_path / "ct-regressor.joblib"
  classifier_path.write_bytes(b"manifest-pinned-classifier")
  regressor_path.write_bytes(b"manifest-pinned-regressor")
  manifest_path = tmp_path / "manifest.json"
  manifest_path.write_text(
    json.dumps({
      "intended_use": "research_only_amplification_curve_analysis",
      "ct_estimate_status": "exploratory_not_validated",
      "ct_use_permitted": True,
      "preprocessing_version": "qpcr-curve-min-shift-plus-one-v1",
      "features": list(qpcr_curve.QPCR_CYCLE_FEATURES),
      "normalization": "curve - min(curve) + 1",
      "model_artifacts": {
        "amplification_classifier": {
          "file": classifier_path.name,
          "sha256": hashlib.sha256(classifier_path.read_bytes()).hexdigest(),
        },
        "ct_regressor": {
          "file": regressor_path.name,
          "sha256": hashlib.sha256(regressor_path.read_bytes()).hexdigest(),
        },
      },
    }),
    encoding="utf-8",
  )

  with pytest.raises(qpcr_curve.QPCRCurveModelError, match="prohibit operational use"):
    qpcr_curve.QPCRCurvePredictor.from_manifest(manifest_path)


def test_qpcr_manifest_rejects_unknown_preprocessing_version(tmp_path):
  classifier_path = tmp_path / "classifier.joblib"
  regressor_path = tmp_path / "ct-regressor.joblib"
  classifier_path.write_bytes(b"manifest-pinned-classifier")
  regressor_path.write_bytes(b"manifest-pinned-regressor")
  manifest_path = tmp_path / "manifest.json"
  manifest_path.write_text(
    json.dumps({
      "intended_use": "research_only_amplification_curve_analysis",
      "ct_estimate_status": "exploratory_not_validated",
      "ct_use_permitted": False,
      "preprocessing_version": "unknown-version",
      "model_artifacts": {
        "amplification_classifier": {
          "file": classifier_path.name,
          "sha256": hashlib.sha256(classifier_path.read_bytes()).hexdigest(),
        },
        "ct_regressor": {
          "file": regressor_path.name,
          "sha256": hashlib.sha256(regressor_path.read_bytes()).hexdigest(),
        },
      },
    }),
    encoding="utf-8",
  )

  with pytest.raises(qpcr_curve.QPCRCurveModelError, match="preprocessing version"):
    qpcr_curve.QPCRCurvePredictor.from_manifest(manifest_path)


def test_qpcr_manifest_rejects_reordered_feature_contract(tmp_path):
  classifier_path = tmp_path / "classifier.joblib"
  regressor_path = tmp_path / "ct-regressor.joblib"
  classifier_path.write_bytes(b"manifest-pinned-classifier")
  regressor_path.write_bytes(b"manifest-pinned-regressor")
  features = list(qpcr_curve.QPCR_CYCLE_FEATURES)
  features[0], features[1] = features[1], features[0]
  manifest_path = tmp_path / "manifest.json"
  manifest_path.write_text(
    json.dumps({
      "intended_use": "research_only_amplification_curve_analysis",
      "ct_estimate_status": "exploratory_not_validated",
      "ct_use_permitted": False,
      "preprocessing_version": qpcr_curve.QPCR_PREPROCESSING_VERSION,
      "features": features,
      "normalization": "curve - min(curve) + 1",
      "model_artifacts": {
        "amplification_classifier": {
          "file": classifier_path.name,
          "sha256": hashlib.sha256(classifier_path.read_bytes()).hexdigest(),
        },
        "ct_regressor": {
          "file": regressor_path.name,
          "sha256": hashlib.sha256(regressor_path.read_bytes()).hexdigest(),
        },
      },
    }),
    encoding="utf-8",
  )

  with pytest.raises(qpcr_curve.QPCRCurveModelError, match="feature order"):
    qpcr_curve.QPCRCurvePredictor.from_manifest(manifest_path)
