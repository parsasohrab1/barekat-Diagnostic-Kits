"""Tests for API liveness and readiness endpoints."""

from types import SimpleNamespace

from fastapi import Response
from fastapi.testclient import TestClient

from parsel_diagnostics.api.main import create_app
from parsel_diagnostics.api.routes import health


def test_liveness():
  client = TestClient(create_app())
  response = client.get("/api/v1/health/live")
  assert response.status_code == 200
  assert response.json()["status"] == "alive"


def test_development_readiness_does_not_require_a_production_model(monkeypatch):
  monkeypatch.setattr(
    health,
    "get_settings",
    lambda: SimpleNamespace(app_env="development"),
  )
  monkeypatch.setattr(health, "_check_database", lambda: "healthy")
  response = Response()

  result = health.readiness(response)

  assert response.status_code == 200
  assert result["status"] == "healthy"
  assert result["services"]["diagnostic_model"] == "not_required"


def test_production_readiness_fails_when_main_model_is_unavailable(monkeypatch):
  class MissingModel:
    def __init__(self, _settings):
      pass

    def _load(self):
      raise RuntimeError("main diagnostic artifact missing")

  monkeypatch.setattr(
    health,
    "get_settings",
    lambda: SimpleNamespace(app_env="production"),
  )
  monkeypatch.setattr(health, "_check_database", lambda: "healthy")
  monkeypatch.setattr(health, "DiagnosticPredictor", MissingModel)
  response = Response()

  result = health.readiness(response)

  assert response.status_code == 503
  assert result["status"] == "unhealthy"
  assert result["services"]["diagnostic_model"] == "unavailable"


def test_production_readiness_is_healthy_with_loadable_main_model(monkeypatch):
  class AvailableModel:
    def __init__(self, _settings):
      pass

    def _load(self):
      return {"model": object()}

  monkeypatch.setattr(
    health,
    "get_settings",
    lambda: SimpleNamespace(app_env="production"),
  )
  monkeypatch.setattr(health, "_check_database", lambda: "healthy")
  monkeypatch.setattr(health, "DiagnosticPredictor", AvailableModel)
  response = Response()

  result = health.readiness(response)

  assert response.status_code == 200
  assert result["status"] == "healthy"
  assert result["services"]["diagnostic_model"] == "healthy"


def test_health_payload_exposes_diagnostic_model_readiness(monkeypatch):
  monkeypatch.setattr(
    health,
    "get_settings",
    lambda: SimpleNamespace(app_env="development"),
  )
  monkeypatch.setattr(health, "_check_database", lambda: "healthy")
  response = Response()

  result = health.health_check(response)

  assert response.status_code == 200
  assert result.services["diagnostic_model"] == "not_required"


def test_research_readiness_checks_both_research_models_independently(monkeypatch):
  settings = SimpleNamespace(
    qpcr_curve_manifest_path="models/qpcr/manifest.json",
    hiv_standard_manifest_path="models/hiv/manifest.json",
  )
  monkeypatch.setattr(health, "get_settings", lambda: settings)
  monkeypatch.setattr(health, "_check_database", lambda: "healthy")
  monkeypatch.setattr(
    health.QPCRCurvePredictor,
    "from_manifest",
    lambda _path: object(),
  )
  monkeypatch.setattr(
    health.HIVStandardPredictor,
    "from_manifest",
    lambda _path: object(),
  )
  response = Response()

  result = health.research_readiness(response)

  assert response.status_code == 200
  assert result["status"] == "healthy"
  assert result["scope"] == "research_only"
  assert result["services"]["qpcr_research_model"] == "healthy"
  assert result["services"]["hiv_standard_research_model"] == "healthy"


def test_research_readiness_fails_when_either_research_model_is_unavailable(monkeypatch):
  settings = SimpleNamespace(
    qpcr_curve_manifest_path="models/qpcr/manifest.json",
    hiv_standard_manifest_path="models/hiv/manifest.json",
  )
  monkeypatch.setattr(health, "get_settings", lambda: settings)
  monkeypatch.setattr(health, "_check_database", lambda: "healthy")
  monkeypatch.setattr(
    health.QPCRCurvePredictor,
    "from_manifest",
    lambda _path: object(),
  )

  def missing_hiv_model(_path):
    raise RuntimeError("model artifact unavailable")

  monkeypatch.setattr(
    health.HIVStandardPredictor,
    "from_manifest",
    missing_hiv_model,
  )
  response = Response()

  result = health.research_readiness(response)

  assert response.status_code == 503
  assert result["status"] == "unhealthy"
  assert result["services"]["qpcr_research_model"] == "healthy"
  assert result["services"]["hiv_standard_research_model"] == "unavailable"
