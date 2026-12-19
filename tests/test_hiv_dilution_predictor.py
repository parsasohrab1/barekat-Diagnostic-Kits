"""Tests for the isolated HIV standard-dilution inference module."""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from parsel_diagnostics.ml import hiv_dilution


class FakeStandardModel:
  n_features_in_ = 6

  def predict(self, features):
    return np.full(len(features), -2.5)


def _valid_records():
  return pd.DataFrame(
    [
      {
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
    ]
  )


def _predictor(tmp_path, monkeypatch):
  model_path = tmp_path / "hiv-standard.joblib"
  model_path.write_bytes(b"trusted-test-artifact")
  digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
  monkeypatch.setattr(hiv_dilution.joblib, "load", lambda _: FakeStandardModel())
  return hiv_dilution.HIVStandardPredictor(model_path, digest)


def test_hiv_standard_predictor_returns_only_research_standard_estimates(tmp_path, monkeypatch):
  predictor = _predictor(tmp_path, monkeypatch)

  result = predictor.predict(_valid_records())

  assert result.loc[0, "serial"] == "STD-001"
  assert result.loc[0, "run"] == "RUN-01"
  assert result.loc[0, "predicted_log10_conc"] == -2.5
  assert result.loc[0, "model_sha256"] == predictor.model_sha256
  assert result.loc[0, "intended_use"] == "research_only_hiv_standard_dilution"


def test_hiv_standard_predictor_rejects_unknown_ntc_and_patient_rows(tmp_path, monkeypatch):
  predictor = _predictor(tmp_path, monkeypatch)

  for row_type in ("ukn", "ntc", "patient"):
    records = _valid_records()
    records.loc[0, "type"] = row_type
    with pytest.raises(hiv_dilution.HIVStandardModelError, match="only type=std"):
      predictor.predict(records)


def test_hiv_standard_predictor_rejects_checksum_mismatch(tmp_path, monkeypatch):
  model_path = tmp_path / "hiv-standard.joblib"
  model_path.write_bytes(b"changed-artifact")
  monkeypatch.setattr(hiv_dilution.joblib, "load", lambda _: FakeStandardModel())

  with pytest.raises(hiv_dilution.HIVStandardModelError, match="checksum mismatch"):
    hiv_dilution.HIVStandardPredictor(model_path, "0" * 64)


def test_hiv_standard_predictor_rejects_rows_without_usable_features(tmp_path, monkeypatch):
  predictor = _predictor(tmp_path, monkeypatch)
  records = _valid_records()
  records.loc[0, list(hiv_dilution.HIV_STANDARD_FEATURES)] = np.nan

  with pytest.raises(hiv_dilution.HIVStandardModelError, match="no usable model features"):
    predictor.predict(records)


def test_hiv_standard_predictor_requires_full_sha256(tmp_path):
  model_path = tmp_path / "hiv-standard.joblib"
  model_path.write_bytes(b"artifact")

  with pytest.raises(hiv_dilution.HIVStandardModelError, match="64-character"):
    hiv_dilution.HIVStandardPredictor(model_path, "short")



def test_hiv_standard_predictor_loads_from_training_manifest(tmp_path, monkeypatch):
  model_path = tmp_path / "model.joblib"
  model_path.write_bytes(b"manifest-pinned-model")
  digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
  manifest_path = tmp_path / "manifest.json"
  manifest_path.write_text(
    json.dumps({
      "task": "research-only regression of log10(conc_given) for standard dilution samples",
      "model_file": "model.joblib",
      "model_sha256": digest,
      "preprocessing_version": hiv_dilution.HIV_STANDARD_PREPROCESSING_VERSION,
      "features": list(hiv_dilution.HIV_STANDARD_FEATURES),
    }),
    encoding="utf-8",
  )
  monkeypatch.setattr(hiv_dilution.joblib, "load", lambda _: FakeStandardModel())

  predictor = hiv_dilution.HIVStandardPredictor.from_manifest(manifest_path)

  result = predictor.predict(_valid_records())
  assert result.loc[0, "predicted_log10_conc"] == -2.5
  assert result.loc[0, "preprocessing_version"] == hiv_dilution.HIV_STANDARD_PREPROCESSING_VERSION


def test_hiv_standard_predictor_rejects_qpcr_curve_schema(tmp_path, monkeypatch):
  model_path = tmp_path / "hiv-standard.joblib"
  model_path.write_bytes(b"trusted-test-artifact")
  digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
  monkeypatch.setattr(hiv_dilution.joblib, "load", lambda _: FakeStandardModel())
  predictor = hiv_dilution.HIVStandardPredictor(model_path, digest)

  qpcr_row = {
    "type": "std",
    "serial": "STD-001",
    "run": "RUN-01",
    "card": "CARD-1",
    "dye": "FAM",
    "position": "A1",
  }
  qpcr_row.update({f"Cyc{i}": float(i) for i in range(1, 41)})

  with pytest.raises(hiv_dilution.HIVStandardModelError, match="Missing required HIV standard fields"):
    predictor.predict(pd.DataFrame([qpcr_row]))


def test_hiv_manifest_rejects_unknown_preprocessing_version(tmp_path):
  model_path = tmp_path / "model.joblib"
  model_path.write_bytes(b"manifest-pinned-model")
  manifest_path = tmp_path / "manifest.json"
  manifest_path.write_text(
    json.dumps({
      "task": "research-only regression of log10(conc_given) for standard dilution samples",
      "model_file": "model.joblib",
      "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
      "preprocessing_version": "unknown-version",
      "features": list(hiv_dilution.HIV_STANDARD_FEATURES),
    }),
    encoding="utf-8",
  )

  with pytest.raises(hiv_dilution.HIVStandardModelError, match="preprocessing version"):
    hiv_dilution.HIVStandardPredictor.from_manifest(manifest_path)


def test_hiv_manifest_rejects_reordered_feature_contract(tmp_path):
  model_path = tmp_path / "model.joblib"
  model_path.write_bytes(b"manifest-pinned-model")
  features = list(hiv_dilution.HIV_STANDARD_FEATURES)
  features[0], features[1] = features[1], features[0]
  manifest_path = tmp_path / "manifest.json"
  manifest_path.write_text(
    json.dumps({
      "task": "research-only regression of log10(conc_given) for standard dilution samples",
      "model_file": "model.joblib",
      "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
      "preprocessing_version": hiv_dilution.HIV_STANDARD_PREPROCESSING_VERSION,
      "features": features,
    }),
    encoding="utf-8",
  )

  with pytest.raises(hiv_dilution.HIVStandardModelError, match="feature order"):
    hiv_dilution.HIVStandardPredictor.from_manifest(manifest_path)
