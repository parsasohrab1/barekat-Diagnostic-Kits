"""Tests for model registry and A/B testing."""

from pathlib import Path

from parsel_diagnostics.ml.registry import ModelRegistry, dataset_hash
from parsel_diagnostics.data.synthetic import generate_diagnostic_kit_data


def test_ab_test_routing(tmp_path: Path):
  registry = ModelRegistry(production_version="v1")
  registry.versions["v1"] = type(registry.versions)  # noqa — set properly below
  from parsel_diagnostics.ml.registry import ModelVersionInfo

  registry.versions["v1"] = ModelVersionInfo(
    version="v1", file="v1.pkl", algorithm="rf", features=[], metrics={"sensitivity": 0.9},
    dataset_hash="abc", created_at="2026-01-01T00:00:00+00:00", status="production",
  )
  registry.versions["v2"] = ModelVersionInfo(
    version="v2", file="v2.pkl", algorithm="rf", features=[], metrics={"sensitivity": 0.91},
    dataset_hash="def", created_at="2026-01-02T00:00:00+00:00", status="validated",
    validation_protocol_id="VAL-AB-1",
  )
  registry.ab_test.enabled = True
  registry.ab_test.challenger_version = "v2"
  registry.ab_test.traffic_pct = 1.0

  assert registry.route_version("any-sample") == "v2"

  registry.ab_test.traffic_pct = 0.0
  assert registry.route_version("any-sample") == "v1"


def test_quality_gate_blocks_degraded_model(tmp_path: Path):
  from parsel_diagnostics.core.config import Settings

  registry = ModelRegistry(production_version="v1")
  from parsel_diagnostics.ml.registry import ModelVersionInfo

  registry.versions["v1"] = ModelVersionInfo(
    version="v1", file="v1.pkl", algorithm="rf", features=[],
    metrics={"sensitivity": 0.95, "specificity": 0.95, "roc_auc": 0.98},
    dataset_hash="abc", created_at="2026-01-01T00:00:00+00:00", status="production",
  )
  path = tmp_path / "registry.json"
  settings = Settings(model_path=str(tmp_path), ml_rollback_threshold=0.05)

  promoted, msg = registry.register_version(
    version="v2",
    file="v2.pkl",
    algorithm="rf",
    features=["Ct_Value"],
    metrics={"sensitivity": 0.70, "specificity": 0.70, "roc_auc": 0.75},
    dataset_hash="xyz",
    promote=True,
    settings=settings,
  )
  registry.save(path)
  assert promoted is False
  assert "blocked" in msg
  assert registry.production_version == "v1"


def test_dataset_hash_stable():
  df = generate_diagnostic_kit_data(n_samples=50, realistic=False)
  assert dataset_hash(df) == dataset_hash(df)
  assert len(dataset_hash(df)) == 16



def test_staging_model_cannot_be_promoted_without_signed_validation(tmp_path: Path):
  import pytest

  from parsel_diagnostics.core.config import Settings
  from parsel_diagnostics.ml.registry import ModelVersionInfo, RegistryError

  registry = ModelRegistry(production_version="v1")
  registry.versions["v1"] = ModelVersionInfo(
    version="v1",
    file="v1.pkl",
    algorithm="rf",
    features=[],
    metrics={"sensitivity": 0.95, "specificity": 0.95, "roc_auc": 0.98},
    dataset_hash="base",
    created_at="2026-01-01T00:00:00+00:00",
    status="production",
    validation_protocol_id="VAL-BASE",
  )
  registry.versions["v2"] = ModelVersionInfo(
    version="v2",
    file="v2.pkl",
    algorithm="rf",
    features=[],
    metrics={"sensitivity": 0.96, "specificity": 0.96, "roc_auc": 0.99},
    dataset_hash="candidate",
    created_at="2026-01-02T00:00:00+00:00",
    status="staging",
  )
  settings = Settings(model_path=str(tmp_path))

  with pytest.raises(RegistryError, match="validated model"):
    registry.promote("v2", settings=settings)

  assert registry.production_version == "v1"


def test_promotion_requires_matching_protocol_and_change_control_for_force(tmp_path: Path):
  import pytest

  from parsel_diagnostics.core.config import Settings
  from parsel_diagnostics.ml.registry import ModelVersionInfo, RegistryError

  registry = ModelRegistry(production_version="v1")
  registry.versions["v1"] = ModelVersionInfo(
    version="v1",
    file="v1.pkl",
    algorithm="rf",
    features=[],
    metrics={"sensitivity": 0.95, "specificity": 0.95, "roc_auc": 0.98},
    dataset_hash="base",
    created_at="2026-01-01T00:00:00+00:00",
    status="production",
    validation_protocol_id="VAL-BASE",
  )
  registry.versions["v2"] = ModelVersionInfo(
    version="v2",
    file="v2.pkl",
    algorithm="rf",
    features=[],
    metrics={"sensitivity": 0.96, "specificity": 0.96, "roc_auc": 0.99},
    dataset_hash="candidate",
    created_at="2026-01-02T00:00:00+00:00",
    status="staging",
  )
  registry.mark_validated("v2", "VAL-CANDIDATE")
  settings = Settings(model_path=str(tmp_path))

  with pytest.raises(RegistryError, match="does not match"):
    registry.promote("v2", validation_protocol_id="VAL-WRONG", settings=settings)

  with pytest.raises(RegistryError, match="change request ID"):
    registry.promote(
      "v2",
      validation_protocol_id="VAL-CANDIDATE",
      force=True,
      settings=settings,
    )

  assert registry.production_version == "v1"


def test_mark_validated_requires_staging_model_and_protocol_id():
  import pytest

  from parsel_diagnostics.ml.registry import ModelVersionInfo, RegistryError

  registry = ModelRegistry(production_version="v1")
  registry.versions["v1"] = ModelVersionInfo(
    version="v1",
    file="v1.pkl",
    algorithm="rf",
    features=[],
    metrics={},
    dataset_hash="base",
    created_at="2026-01-01T00:00:00+00:00",
    status="production",
  )

  with pytest.raises(RegistryError, match="non-empty"):
    registry.mark_validated("v1", " ")

  with pytest.raises(RegistryError, match="Only a staging"):
    registry.mark_validated("v1", "VAL-INVALID")
