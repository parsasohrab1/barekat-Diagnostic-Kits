"""Laboratory operator dashboard and live operations telemetry."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from urllib.request import urlopen

import redis
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from parsel_diagnostics.api.deps import CurrentUser, get_current_user
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import engine, get_db
from parsel_diagnostics.models.sample import AssayBatch, Diagnosis, DiagnosisJob, Sample
from parsel_diagnostics.schemas import DashboardSummary
from parsel_diagnostics.tasks.celery_app import celery_app

router = APIRouter(prefix="/dashboard")
_LAST_CPU_SAMPLE: tuple[float, int] | None = None


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(get_current_user),
) -> DashboardSummary:
  _ = user
  samples_total = db.query(Sample).count()
  samples_pending = db.query(Sample).filter(Sample.status == "pending").count()
  jobs_running = (
    db.query(DiagnosisJob).filter(DiagnosisJob.status.in_(["pending", "running"])).count()
  )
  jobs_completed = db.query(DiagnosisJob).filter(DiagnosisJob.status == "completed").count()
  batches_open = (
    db.query(AssayBatch).filter(AssayBatch.status.in_(["open", "controls_pending"])).count()
  )
  batches_validated = db.query(AssayBatch).filter(AssayBatch.controls_validated.is_(True)).count()
  reports_pending = db.query(Diagnosis).filter(Diagnosis.approval_status == "pending").count()
  qc_failures = db.query(Diagnosis).filter(Diagnosis.qc_passed.is_(False)).count()

  return DashboardSummary(
    samples_total=samples_total,
    samples_pending=samples_pending,
    jobs_running=jobs_running,
    jobs_completed=jobs_completed,
    batches_open=batches_open,
    batches_validated=batches_validated,
    reports_pending_approval=reports_pending,
    recent_qc_failures=qc_failures,
  )


def _probe_database() -> dict:
  started = time.perf_counter()
  try:
    with engine.connect() as connection:
      connection.exec_driver_sql("SELECT 1")
    return {"status": "healthy", "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
  except Exception as exc:
    return {"status": "unhealthy", "error": type(exc).__name__}


def _probe_redis() -> dict:
  settings = get_settings()
  started = time.perf_counter()
  client = None
  broker_client = None
  try:
    client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
    client.ping()
    info = client.info("memory")
    broker_client = redis.Redis.from_url(
      settings.celery_broker_url, socket_connect_timeout=1, socket_timeout=1
    )
    queue_depth = int(broker_client.llen("celery"))
    return {
      "status": "healthy",
      "latency_ms": round((time.perf_counter() - started) * 1000, 1),
      "used_memory_bytes": int(info.get("used_memory", 0)),
      "queue_depth": queue_depth,
    }
  except Exception as exc:
    return {"status": "unhealthy", "error": type(exc).__name__}
  finally:
    if client is not None:
      client.close()
    if broker_client is not None:
      broker_client.close()


def _probe_minio() -> dict:
  url = get_settings().s3_endpoint.rstrip("/") + "/minio/health/ready"
  started = time.perf_counter()
  try:
    with urlopen(url, timeout=1.5) as response:
      healthy = 200 <= response.status < 300
    return {
      "status": "healthy" if healthy else "unhealthy",
      "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }
  except Exception as exc:
    return {"status": "unhealthy", "error": type(exc).__name__}


def _probe_worker() -> dict:
  started = time.perf_counter()
  try:
    inspector = celery_app.control.inspect(timeout=0.35)
    ping = inspector.ping() or {}
    active = inspector.active() or {}
    reserved = inspector.reserved() or {}
    return {
      "status": "healthy" if ping else "unhealthy",
      "workers": sorted(ping.keys()),
      "active_tasks": sum(len(tasks) for tasks in active.values()),
      "reserved_tasks": sum(len(tasks) for tasks in reserved.values()),
      "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }
  except Exception as exc:
    return {"status": "unhealthy", "workers": [], "error": type(exc).__name__}


def _container_resources() -> dict:
  global _LAST_CPU_SAMPLE
  resources: dict[str, int | float | None] = {
    "memory_used_bytes": None,
    "memory_limit_bytes": None,
    "cpu_percent": None,
    "disk_used_bytes": None,
    "disk_total_bytes": None,
  }
  cgroup = Path("/sys/fs/cgroup")
  try:
    resources["memory_used_bytes"] = int((cgroup / "memory.current").read_text().strip())
    memory_limit = (cgroup / "memory.max").read_text().strip()
    resources["memory_limit_bytes"] = None if memory_limit == "max" else int(memory_limit)
  except (OSError, ValueError):
    pass
  try:
    cpu_values = dict(
      line.split()
      for line in (cgroup / "cpu.stat").read_text().splitlines()
      if len(line.split()) == 2
    )
    usage_usec = int(cpu_values["usage_usec"])
    now = time.monotonic()
    quota_text = (cgroup / "cpu.max").read_text().split()
    quota_cores = (
      1.0
      if quota_text[0] == "max"
      else max(int(quota_text[0]) / int(quota_text[1]), 0.01)
    )
    if _LAST_CPU_SAMPLE is not None:
      previous_time, previous_usage = _LAST_CPU_SAMPLE
      elapsed = now - previous_time
      if elapsed > 0:
        resources["cpu_percent"] = round(
          min(max((usage_usec - previous_usage) / 1_000_000 / elapsed / quota_cores * 100, 0), 100),
          1,
        )
    _LAST_CPU_SAMPLE = (now, usage_usec)
  except (OSError, ValueError, KeyError, ZeroDivisionError):
    pass
  try:
    disk = shutil.disk_usage("/data")
    resources["disk_used_bytes"] = disk.used
    resources["disk_total_bytes"] = disk.total
  except OSError:
    pass
  return resources


@router.get("/live")
def dashboard_live(
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(get_current_user),
) -> dict:
  """Live dependency probes, queue telemetry, and API-container resource usage."""
  _ = user
  services = {
    "api": {"status": "healthy"},
    "postgres": _probe_database(),
    "redis": _probe_redis(),
    "minio": _probe_minio(),
    "celery_worker": _probe_worker(),
  }
  job_counts = dict(
    db.query(DiagnosisJob.status, func.count(DiagnosisJob.id))
    .group_by(DiagnosisJob.status)
    .all()
  )
  jobs = {
    status: int(job_counts.get(status, 0))
    for status in ("pending", "running", "completed", "failed")
  }
  statuses = [service["status"] for service in services.values()]
  overall = "healthy" if all(status == "healthy" for status in statuses) else (
    "degraded" if any(status == "healthy" for status in statuses) else "unhealthy"
  )
  return {
    "status": overall,
    "timestamp": time.time(),
    "services": services,
    "jobs": jobs,
    "resources": _container_resources(),
    "scope": "api_container_and_dependency_probes",
  }
