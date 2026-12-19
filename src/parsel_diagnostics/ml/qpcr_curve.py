"""Research-only inference for qPCR amplification curves and Ct estimation."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

QPCR_PREPROCESSING_VERSION = "qpcr-curve-min-shift-plus-one-v1"
QPCR_CYCLE_FEATURES = tuple(f"Cyc{i}" for i in range(1, 41))
QPCR_CURVE_METADATA = ("card", "dye", "position")


class QPCRCurveModelError(ValueError):
  """Raised when qPCR curve inputs or pinned model artifacts are invalid."""


def _verified_artifact(path: Path, expected_sha256: str, label: str) -> tuple[Path, str]:
  if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256 or ""):
    raise QPCRCurveModelError(f"A full SHA-256 checksum is required for {label}")
  resolved = Path(path)
  if not resolved.is_file():
    raise QPCRCurveModelError(f"Required {label} artifact is missing")
  digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
  if digest.casefold() != expected_sha256.casefold():
    raise QPCRCurveModelError(f"{label} artifact checksum mismatch")
  return resolved, digest


class QPCRCurvePredictor:
  """Load checksum-pinned qPCR models; report amplification and Ct, never disease."""

  def __init__(
    self,
    classifier_path: Path,
    classifier_sha256: str,
    ct_regressor_path: Path,
    ct_regressor_sha256: str,
    *,
    threshold: float = 0.5,
  ) -> None:
    if not 0.0 <= threshold <= 1.0:
      raise QPCRCurveModelError("Classifier threshold must be between 0 and 1")

    classifier_file, self.classifier_sha256 = _verified_artifact(
      classifier_path, classifier_sha256, "qPCR amplification classifier"
    )
    regressor_file, self.ct_regressor_sha256 = _verified_artifact(
      ct_regressor_path, ct_regressor_sha256, "qPCR Ct regressor"
    )
    self.classifier = joblib.load(classifier_file)
    self.ct_regressor = joblib.load(regressor_file)
    self.threshold = float(threshold)
    self.preprocessing_version = QPCR_PREPROCESSING_VERSION

    for label, model in (
      ("qPCR amplification classifier", self.classifier),
      ("qPCR Ct regressor", self.ct_regressor),
    ):
      feature_count = getattr(model, "n_features_in_", len(QPCR_CYCLE_FEATURES))
      if feature_count != len(QPCR_CYCLE_FEATURES):
        raise QPCRCurveModelError(f"{label} feature count does not match the 40-cycle schema")

  @classmethod
  def from_manifest(
    cls, manifest_path: Path, *, threshold: float | None = None
  ) -> "QPCRCurvePredictor":
    """Load model locations and pinned hashes from the training-generated manifest."""
    manifest_file = Path(manifest_path).resolve()
    if not manifest_file.is_file():
      raise QPCRCurveModelError("qPCR model manifest is missing")
    try:
      manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
      artifacts = manifest["model_artifacts"]
      classifier = artifacts["amplification_classifier"]
      regressor = artifacts["ct_regressor"]
      base = manifest_file.parent
      classifier_path = (base / classifier["file"]).resolve()
      regressor_path = (base / regressor["file"]).resolve()
      if not classifier_path.is_relative_to(base) or not regressor_path.is_relative_to(base):
        raise QPCRCurveModelError("Model artifact paths must remain inside the manifest directory")
      selected_threshold = (
        manifest.get("classifier_threshold_default", 0.5) if threshold is None else threshold
      )
      if manifest.get("intended_use") != "research_only_amplification_curve_analysis":
        raise QPCRCurveModelError("Manifest intended-use scope must be amplification analysis only")
      if manifest.get("ct_estimate_status") != "exploratory_not_validated":
        raise QPCRCurveModelError("Ct estimator must be explicitly marked exploratory and not validated")
      if manifest.get("ct_use_permitted") is not False:
        raise QPCRCurveModelError("Manifest must prohibit operational use of Ct estimates")
      if manifest.get("preprocessing_version") != QPCR_PREPROCESSING_VERSION:
        raise QPCRCurveModelError("Unsupported or missing qPCR preprocessing version")
      if manifest.get("features") != list(QPCR_CYCLE_FEATURES):
        raise QPCRCurveModelError("Manifest qPCR feature order does not match the 40-cycle schema")
      if manifest.get("normalization") != "curve - min(curve) + 1":
        raise QPCRCurveModelError("Manifest qPCR normalization does not match the pinned preprocessing")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
      if isinstance(exc, QPCRCurveModelError):
        raise
      raise QPCRCurveModelError("qPCR model manifest is incomplete or invalid") from exc

    return cls(
      classifier_path,
      classifier["sha256"],
      regressor_path,
      regressor["sha256"],
      threshold=float(selected_threshold),
    )

  @staticmethod
  def _prepare_curves(records: pd.DataFrame) -> np.ndarray:
    if not isinstance(records, pd.DataFrame) or records.empty:
      raise QPCRCurveModelError("A non-empty qPCR curve table is required")

    required = set(QPCR_CURVE_METADATA + QPCR_CYCLE_FEATURES)
    missing = sorted(required.difference(records.columns))
    if missing:
      raise QPCRCurveModelError(f"Missing qPCR curve fields: {missing}")

    for column in QPCR_CURVE_METADATA:
      if records[column].isna().any() or records[column].astype(str).str.strip().eq("").any():
        raise QPCRCurveModelError(f"Required qPCR curve metadata is missing: {column}")

    cycles = records.loc[:, list(QPCR_CYCLE_FEATURES)].apply(pd.to_numeric, errors="coerce")
    values = cycles.to_numpy(dtype=np.float32, copy=True)
    if not np.isfinite(values).all():
      raise QPCRCurveModelError(
        "Every qPCR curve must contain 40 finite cycle measurements"
      )

    baseline = np.min(values, axis=1, keepdims=True)
    normalized = values - baseline + 1.0
    return normalized.astype(np.float32)

  def predict(self, records: pd.DataFrame) -> pd.DataFrame:
    """Return amplification probability and Ct estimate for valid research curves."""
    features = self._prepare_curves(records)
    if not hasattr(self.classifier, "predict_proba"):
      raise QPCRCurveModelError("Amplification classifier must expose predict_proba")

    probabilities = np.asarray(self.classifier.predict_proba(features), dtype=float)
    if probabilities.shape != (len(records), 2) or not np.isfinite(probabilities).all():
      raise QPCRCurveModelError("Amplification classifier returned invalid probabilities")

    detected = probabilities[:, 1] >= self.threshold
    predicted_ct = np.full(len(records), np.nan, dtype=float)
    if detected.any():
      ct_values = np.asarray(self.ct_regressor.predict(features[detected]), dtype=float)
      if ct_values.shape != (int(detected.sum()),) or not np.isfinite(ct_values).all():
        raise QPCRCurveModelError("Ct regressor returned invalid predictions")
      predicted_ct[detected] = ct_values

    result = records.loc[:, list(QPCR_CURVE_METADATA)].copy()
    result["amplification_probability"] = probabilities[:, 1]
    result["amplification_detected"] = detected
    result["predicted_ct"] = predicted_ct
    result["classifier_sha256"] = self.classifier_sha256
    result["ct_regressor_sha256"] = self.ct_regressor_sha256
    result["classifier_threshold"] = self.threshold
    result["ct_estimate_status"] = "exploratory_not_validated"
    result["ct_use_permitted"] = False
    result["preprocessing_version"] = QPCR_PREPROCESSING_VERSION
    result["intended_use"] = "research_only_qpcr_amplification_curve_analysis"
    return result
