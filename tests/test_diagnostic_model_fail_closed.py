"""Production diagnosis must never silently downgrade to rule-based inference."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from parsel_diagnostics.api.routes import diagnosis as diagnosis_route
from parsel_diagnostics.ml import classifier
from parsel_diagnostics.ml.classifier import DiagnosticPredictor, ModelUnavailableError
from parsel_diagnostics.ml.registry import ModelRegistry, ModelVersionInfo
from parsel_diagnostics.services import diagnosis_service


def _settings(tmp_path, app_env="production"):
  return SimpleNamespace(
    app_env=app_env,
    model_path=str(tmp_path),
    classifier_model="diagnostic_classifier_v1.pkl",
    ml_ab_test_enabled=False,
    require_batch_controls=False,
  )


def _locked_registry(*, file="v3.pkl", checksum="", protocol=None):
  return ModelRegistry(
    production_version="v3",
    production_locked=True,
    versions={
      "v3": ModelVersionInfo(
        version="v3",
        file=file,
        algorithm="random_forest",
        features=["Ct_Value"],
        metrics={},
        dataset_hash="",
        created_at="2026-12-16T00:00:00+00:00",
        status="locked",
        file_checksum=checksum,
        locked=True,
        validation_protocol_id=protocol,
      )
    },
  )


def test_production_model_load_requires_validation_protocol_and_checksum(
  tmp_path,
  monkeypatch,
):
  registry = _locked_registry()
  monkeypatch.setattr(classifier.ModelRegistry, "load", lambda: registry)
  predictor = DiagnosticPredictor(settings=_settings(tmp_path))

  with pytest.raises(ModelUnavailableError, match="validation-protocol or checksum"):
    predictor._load()


def test_production_model_load_rejects_checksum_mismatch(tmp_path, monkeypatch):
  model_file = tmp_path / "v3.pkl"
  model_file.write_bytes(b"untrusted-model-bytes")
  registry = _locked_registry(checksum="0" * 32, protocol="VAL-SIGNED-001")
  monkeypatch.setattr(classifier.ModelRegistry, "load", lambda: registry)
  predictor = DiagnosticPredictor(settings=_settings(tmp_path))

  with pytest.raises(ModelUnavailableError, match="checksum"):
    predictor._load()


def test_production_model_load_rejects_registry_path_traversal(tmp_path, monkeypatch):
  registry = _locked_registry(
    file="../outside.pkl",
    checksum="1" * 32,
    protocol="VAL-SIGNED-002",
  )
  monkeypatch.setattr(classifier.ModelRegistry, "load", lambda: registry)
  predictor = DiagnosticPredictor(settings=_settings(tmp_path))

  with pytest.raises(ModelUnavailableError, match="escapes"):
    predictor._load()


def test_development_model_missing_remains_a_file_not_found_for_local_fallback(
  tmp_path,
  monkeypatch,
):
  registry = ModelRegistry(production_version="v1")
  monkeypatch.setattr(classifier.ModelRegistry, "load", lambda: registry)
  predictor = DiagnosticPredictor(settings=_settings(tmp_path, "development"))

  with pytest.raises(FileNotFoundError, match="Model not found"):
    predictor._load()


def _service_with_fake_predictor(monkeypatch, tmp_path, app_env):
  settings = _settings(tmp_path, app_env)
  monkeypatch.setattr(diagnosis_service, "get_settings", lambda: settings)

  class FakePredictor:
    fallback_calls = 0

    def predict(self, _features, sample_id=None):
      raise FileNotFoundError("no diagnostic model artifact")

    def predict_rule_based(self, _features):
      self.fallback_calls += 1
      return "negative", 0.8, "rule-based"

  predictor = FakePredictor()
  service = diagnosis_service.DiagnosisService.__new__(diagnosis_service.DiagnosisService)
  service.sample_service = SimpleNamespace(get_calibration=lambda _lot: None)
  service._get_predictor = lambda: predictor

  def fake_process_sample(sample, predict_fn, *, calibration, explain_fn):
    result = predict_fn({"ct_value": 22.0})
    return SimpleNamespace(sample_id=sample.sample_id, result=result)

  monkeypatch.setattr(diagnosis_service, "process_sample", fake_process_sample)
  monkeypatch.setattr(
    "parsel_diagnostics.pipeline.clinical_explain.build_clinical_explanation",
    lambda *_args, **_kwargs: None,
  )
  sample = SimpleNamespace(
    sample_id="SAMPLE-001",
    sample_role="sample",
    batch_id=None,
    calibration_lot=None,
  )
  return service, predictor, sample


def test_production_diagnosis_does_not_use_rule_based_fallback(monkeypatch, tmp_path):
  service, predictor, sample = _service_with_fake_predictor(monkeypatch, tmp_path, "production")

  with pytest.raises(ModelUnavailableError, match="no trusted model artifact"):
    service.analyze(sample, save=False)

  assert predictor.fallback_calls == 0


def test_development_diagnosis_keeps_explicit_rule_based_fallback(monkeypatch, tmp_path):
  service, predictor, sample = _service_with_fake_predictor(monkeypatch, tmp_path, "development")

  report = service.analyze(sample, save=False)

  assert predictor.fallback_calls == 1
  assert report.result == ("negative", 0.8, "rule-based")


def test_diagnosis_api_maps_missing_trusted_model_to_service_unavailable(monkeypatch):
  class FakeService:
    def __init__(self, _db):
      pass

    def analyze(self, *_args, **_kwargs):
      raise ModelUnavailableError("trusted model artifact unavailable")

  class FakeSampleService:
    def __init__(self, _db):
      pass

    def create_sample(self, *_args, **_kwargs):
      return None

  monkeypatch.setattr(diagnosis_route, "DiagnosisService", FakeService)
  monkeypatch.setattr(diagnosis_route, "SampleService", FakeSampleService)
  request = SimpleNamespace(sample=SimpleNamespace(curve_data=None))
  user = SimpleNamespace(id="user-1", email="operator@example.test", role="admin")

  with pytest.raises(HTTPException) as error:
    diagnosis_route.analyze_sample(
      request,
      async_mode=False,
      db=None,
      user=user,
    )

  assert error.value.status_code == 503
  assert "trusted model artifact unavailable" in error.value.detail


def test_offline_onnx_backend_fails_closed_outside_development_when_model_missing(
  tmp_path,
):
  from parsel_diagnostics.edge.bundle import BundleError
  from parsel_diagnostics.edge.offline_service import OfflineDiagnosisService

  service = OfflineDiagnosisService.__new__(OfflineDiagnosisService)
  service.settings = SimpleNamespace(
    app_env="production",
    inference_backend="onnx",
    onnx_model_path=str(tmp_path / "missing.onnx"),
    edge_require_locked_model=False,
  )
  service._onnx = None

  with pytest.raises(BundleError, match="Configured ONNX model is unavailable"):
    service._get_onnx()


def test_offline_onnx_backend_can_defer_to_sklearn_in_development_when_missing(
  tmp_path,
):
  from parsel_diagnostics.edge.offline_service import OfflineDiagnosisService

  service = OfflineDiagnosisService.__new__(OfflineDiagnosisService)
  service.settings = SimpleNamespace(
    app_env="development",
    inference_backend="onnx",
    onnx_model_path=str(tmp_path / "missing.onnx"),
    edge_require_locked_model=False,
  )
  service._onnx = None

  assert service._get_onnx() is None


def test_empty_production_registry_fails_closed(tmp_path, monkeypatch):
  registry = ModelRegistry(production_version="", production_locked=False, versions={})
  monkeypatch.setattr(classifier.ModelRegistry, "load", lambda: registry)
  predictor = DiagnosticPredictor(settings=_settings(tmp_path))

  with pytest.raises(ModelUnavailableError, match="No diagnostic model version is registered"):
    predictor._load()
