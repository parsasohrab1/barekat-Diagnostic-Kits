"""Health check endpoints."""

from pathlib import Path

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from parsel_diagnostics import __version__
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import engine
from parsel_diagnostics.ml.classifier import DiagnosticPredictor
from parsel_diagnostics.ml.hiv_dilution import HIVStandardPredictor
from parsel_diagnostics.ml.qpcr_curve import QPCRCurvePredictor
from parsel_diagnostics.schemas import HealthResponse

router = APIRouter()


def _check_database() -> str:
  try:
    with engine.connect() as conn:
      conn.execute(text("SELECT 1"))
    return "healthy"
  except Exception:
    return "unhealthy"


def _check_diagnostic_model() -> str:
  """Production readiness requires a loadable, trusted main diagnostic model."""
  settings = get_settings()
  if settings.app_env == "development":
    return "not_required"
  try:
    DiagnosticPredictor(settings)._load()
    return "healthy"
  except Exception:
    return "unavailable"


def _check_research_model(predictor_type: type, manifest_path: str) -> str:
  """Check that a research model manifest and its checksum-pinned artifact load."""
  try:
    predictor_type.from_manifest(Path(manifest_path))
    return "healthy"
  except Exception:
    return "unavailable"


def _readiness_services() -> dict[str, str]:
  return {
    "database": _check_database(),
    "diagnostic_model": _check_diagnostic_model(),
  }


def _research_readiness_services() -> dict[str, str]:
  settings = get_settings()
  return {
    "database": _check_database(),
    "qpcr_research_model": _check_research_model(
      QPCRCurvePredictor, settings.qpcr_curve_manifest_path
    ),
    "hiv_standard_research_model": _check_research_model(
      HIVStandardPredictor, settings.hiv_standard_manifest_path
    ),
  }


def _overall_status(services: dict[str, str]) -> str:
  return (
    "healthy"
    if all(value in {"healthy", "not_required"} for value in services.values())
    else "unhealthy"
  )


@router.get("/health/live")
def liveness() -> dict:
  return {"status": "alive", "version": __version__}


@router.get("/health/ready")
def readiness(response: Response) -> dict:
  services = _readiness_services()
  overall = _overall_status(services)
  if overall == "unhealthy":
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
  return {
    "status": overall,
    "version": __version__,
    "services": services,
  }


@router.get("/health/research-ready")
def research_readiness(response: Response) -> dict:
  """Readiness for the separately gated research inference modules."""
  services = _research_readiness_services()
  overall = _overall_status(services)
  if overall == "unhealthy":
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
  return {
    "status": overall,
    "version": __version__,
    "services": services,
    "scope": "research_only",
  }


@router.get("/health", response_model=HealthResponse)
def health_check(response: Response) -> HealthResponse:
  services = _readiness_services()
  overall = _overall_status(services)
  if overall == "unhealthy":
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
  return HealthResponse(
    status=overall,
    version=__version__,
    services=services,
  )
