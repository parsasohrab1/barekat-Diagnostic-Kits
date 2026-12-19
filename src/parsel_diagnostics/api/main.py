"""FastAPI application."""

from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from parsel_diagnostics import __version__
from parsel_diagnostics.api.routes import (
  audit,
  auth,
  batches,
  calibration,
  cases,
  changes,
  dashboard,
  diagnosis,
  drift,
  edge,
  fleet,
  health,
  hitl,
  import_qpcr,
  research_models,
  lis,
  ml,
  panels,
  reassessments,
  samples,
  tenants,
  validation,
)
from parsel_diagnostics.api.deps import require_platform_admin
from parsel_diagnostics.core.config import get_settings

logger = structlog.get_logger(__name__)

# Prefer the deployment working directory (Docker: /app), then the source checkout.
STATIC_DIR = Path.cwd() / "static"
if not STATIC_DIR.is_dir():
  STATIC_DIR = Path(__file__).resolve().parent.parent.parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
  settings = get_settings()
  logger.info("starting_app", env=settings.app_env, version=__version__)
  yield
  logger.info("shutting_down_app")


def create_app() -> FastAPI:
  settings = get_settings()

  app = FastAPI(
    title="Parsel-Diagnostic-Kits",
    description="Intelligent platform for analyzing diagnostic kit data",
    version=__version__,
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
  )

  app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.debug else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
  )

  prefix = settings.api_prefix
  app.include_router(health.router, prefix=prefix, tags=["Health"])
  app.include_router(auth.router, prefix=prefix, tags=["Auth"])
  app.include_router(samples.router, prefix=prefix, tags=["Samples"])
  app.include_router(calibration.router, prefix=prefix, tags=["Calibration"])
  app.include_router(batches.router, prefix=prefix, tags=["Batches"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(import_qpcr.router, prefix=prefix, tags=["Import"])
  app.include_router(research_models.router, prefix=prefix, tags=["Research Models"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  if settings.legacy_diagnostic_api_enabled:
    app.include_router(diagnosis.router, prefix=prefix, tags=["Legacy Diagnosis - Development Only"])
  app.include_router(validation.router, prefix=prefix, tags=["Validation"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(changes.router, prefix=prefix, tags=["Change Control"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(lis.router, prefix=prefix, tags=["LIS"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(drift.router, prefix=prefix, tags=["Drift"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(tenants.router, prefix=prefix, tags=["Tenants"])
  app.include_router(fleet.router, prefix=prefix, tags=["Fleet"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(audit.router, prefix=prefix, tags=["Audit"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(dashboard.router, prefix=prefix, tags=["Dashboard"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  if settings.legacy_dss_api_enabled:
    app.include_router(panels.router, prefix=prefix, tags=["Legacy DSS - Development Only"])
    app.include_router(cases.router, prefix=prefix, tags=["Legacy DSS - Development Only"])
    app.include_router(reassessments.router, prefix=prefix, tags=["Legacy DSS - Development Only"])
    app.include_router(hitl.router, prefix=prefix, tags=["Legacy DSS - Development Only"])
  app.include_router(ml.router, prefix=prefix, tags=["ML"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])
  app.include_router(edge.router, prefix=prefix, tags=["Edge"], dependencies=[Depends(require_platform_admin())] if settings.app_env != "development" else [])

  if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

  @app.get("/dashboard", include_in_schema=False)
  def lab_dashboard():
    page = STATIC_DIR / "dashboard.html"
    if not page.exists():
      return {"detail": "dashboard not found"}
    return FileResponse(page)

  return app


app = create_app()
