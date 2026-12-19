"""Research-only inference for HIV standard-dilution rows.

This module is deliberately separate from the patient-facing diagnostic classifier.
It accepts only rows explicitly identified as standard dilutions (type=std).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

HIV_STANDARD_PREPROCESSING_VERSION = "hiv-standard-median-impute-indicator-v1"
HIV_STANDARD_FEATURES = (
  "cq_HIV",
  "mr_HIV",
  "fcna_HIV",
  "cq_IC",
  "mr_IC",
  "fcna_IC",
)
HIV_STANDARD_REQUIRED_METADATA = ("type", "serial", "run")


class HIVStandardModelError(ValueError):
  """Raised when the standard-dilution model or its input is not trustworthy."""


class HIVStandardPredictor:
  """Load a checksum-pinned research model and predict only standard-dilution rows."""

  def __init__(self, model_path: Path, expected_sha256: str) -> None:
    self.model_path = Path(model_path)
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256 or ""):
      raise HIVStandardModelError("A full 64-character SHA-256 checksum is required")
    if not self.model_path.is_file():
      raise HIVStandardModelError("HIV standard-dilution model artifact is missing")

    digest = hashlib.sha256(self.model_path.read_bytes()).hexdigest()
    if digest.casefold() != expected_sha256.casefold():
      raise HIVStandardModelError("HIV standard-dilution model checksum mismatch")

    self.model_sha256 = digest
    self.preprocessing_version = HIV_STANDARD_PREPROCESSING_VERSION
    self.model = joblib.load(self.model_path)
    model_features = getattr(self.model, "n_features_in_", len(HIV_STANDARD_FEATURES))
    if model_features != len(HIV_STANDARD_FEATURES):
      raise HIVStandardModelError("Model feature count does not match the HIV standard schema")

  @classmethod
  def from_manifest(cls, manifest_path: Path) -> "HIVStandardPredictor":
    """Load the trained artifact using the SHA-256 recorded by its training manifest."""
    manifest_file = Path(manifest_path).resolve()
    if not manifest_file.is_file():
      raise HIVStandardModelError("HIV standard-dilution model manifest is missing")
    try:
      manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
      model_file = manifest.get("model_file", "model.joblib")
      model_path = (manifest_file.parent / model_file).resolve()
      if not model_path.is_relative_to(manifest_file.parent):
        raise HIVStandardModelError("Model artifact path must remain inside the manifest directory")
      if "standard dilution" not in str(manifest.get("task", "")).casefold():
        raise HIVStandardModelError("Manifest task is not an HIV standard-dilution model")
      if manifest.get("preprocessing_version") != HIV_STANDARD_PREPROCESSING_VERSION:
        raise HIVStandardModelError("Unsupported or missing HIV standard preprocessing version")
      if manifest.get("features") != list(HIV_STANDARD_FEATURES):
        raise HIVStandardModelError("Manifest HIV feature order does not match the standard-dilution schema")
      return cls(model_path, manifest["model_sha256"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
      if isinstance(exc, HIVStandardModelError):
        raise
      raise HIVStandardModelError("HIV model manifest is incomplete or invalid") from exc

  def predict(self, records: pd.DataFrame) -> pd.DataFrame:
    """Return research estimates for standard rows; reject patient/unknown/NTC rows."""
    if not isinstance(records, pd.DataFrame) or records.empty:
      raise HIVStandardModelError("A non-empty tabular input is required")

    required = set(HIV_STANDARD_REQUIRED_METADATA + HIV_STANDARD_FEATURES)
    missing = sorted(required.difference(records.columns))
    if missing:
      raise HIVStandardModelError(f"Missing required HIV standard fields: {missing}")

    row_types = records["type"].astype(str).str.strip().str.casefold()
    if not row_types.eq("std").all():
      raise HIVStandardModelError("HIV-DILUTION accepts only type=std standard-dilution rows")

    for column in HIV_STANDARD_REQUIRED_METADATA[1:]:
      if records[column].isna().any() or records[column].astype(str).str.strip().eq("").any():
        raise HIVStandardModelError(f"Required standard metadata is missing: {column}")

    features = records.loc[:, list(HIV_STANDARD_FEATURES)].apply(pd.to_numeric, errors="coerce")
    features = features.replace([np.inf, -np.inf], np.nan)
    if features.isna().all(axis=1).any():
      raise HIVStandardModelError("A standard row has no usable model features")

    predictions = np.asarray(self.model.predict(features), dtype=float)
    if predictions.shape != (len(records),) or not np.isfinite(predictions).all():
      raise HIVStandardModelError("Model returned invalid standard-dilution predictions")

    result = records.loc[:, ["serial", "run"]].copy()
    result["predicted_log10_conc"] = predictions
    result["model_sha256"] = self.model_sha256
    result["preprocessing_version"] = self.preprocessing_version
    result["intended_use"] = "research_only_hiv_standard_dilution"
    return result
