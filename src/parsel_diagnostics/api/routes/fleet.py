"""Model fleet and edge devices API."""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pathlib import Path
from sqlalchemy.orm import Session

from parsel_diagnostics.api.deps import CurrentUser, require_permission, require_platform_admin
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.core.rbac import Permission
from parsel_diagnostics.models.fleet import EdgeDevice, FleetModelRelease
from parsel_diagnostics.schemas import (
  DeviceModelAck,
  EdgeDeviceCreate,
  EdgeDeviceResponse,
  FleetManifestResponse,
  FleetReleaseCreate,
  FleetReleaseResponse,
)
from parsel_diagnostics.services.fleet_service import FleetError, FleetService

router = APIRouter(prefix="/fleet")


def _resolve_published_model_path(
  requested_path: str,
  model_root: str | Path,
  published_paths: list[str],
) -> Path:
  """Resolve downloads only to existing ONNX files in published edge bundles."""
  root = Path(model_root).resolve()
  file_path = Path(requested_path).resolve()
  if not file_path.is_relative_to(root) or file_path.suffix.lower() != ".onnx":
    raise HTTPException(status_code=404, detail="Model file not found")
  if not any(Path(candidate).resolve() == file_path for candidate in published_paths):
    raise HTTPException(status_code=404, detail="Model file not found")
  if not file_path.is_file():
    raise HTTPException(status_code=404, detail="Model file not found")
  return file_path


def _require_device_scope(db: Session, device_id: str, user: CurrentUser) -> None:
  """Fail closed when a tenant user references a device outside their scope."""
  if user.is_platform_admin:
    return
  if not user.tenant_id:
    raise HTTPException(status_code=403, detail="Tenant assignment required")
  query = db.query(EdgeDevice).filter(
    EdgeDevice.device_id == device_id,
    EdgeDevice.tenant_id == user.tenant_id,
  )
  if user.center_id:
    query = query.filter(EdgeDevice.center_id == user.center_id)
  if not query.first():
    raise HTTPException(status_code=404, detail="Device not found")


def _actor(user: CurrentUser) -> dict:
  return {
    "actor_id": str(user.id),
    "actor_email": user.email,
    "actor_role": user.role,
  }


@router.post("/devices", response_model=EdgeDeviceResponse, status_code=201)
def register_device(
  body: EdgeDeviceCreate,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_platform_admin()),
) -> EdgeDeviceResponse:
  service = FleetService(db)
  try:
    row = service.register_device(body, **_actor(user))
  except FleetError as exc:
    raise HTTPException(status_code=409, detail=exc.message) from exc
  return service.to_device_response(row)


@router.get("/devices", response_model=list[EdgeDeviceResponse])
def list_devices(
  tenant_id: str | None = Query(None),
  center_id: str | None = Query(None),
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.DIAGNOSIS_READ)),
) -> list[EdgeDeviceResponse]:
  if not user.is_platform_admin:
    if not user.tenant_id:
      raise HTTPException(status_code=403, detail="Tenant assignment required")
    # Request filters are never an authorization source.
    tenant_id = user.tenant_id
    center_id = user.center_id
  service = FleetService(db)
  return [
    service.to_device_response(d)
    for d in service.list_devices(tenant_id=tenant_id, center_id=center_id)
  ]


@router.post("/releases", response_model=FleetReleaseResponse, status_code=201)
def create_release(
  body: FleetReleaseCreate,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_platform_admin()),
) -> FleetReleaseResponse:
  service = FleetService(db)
  try:
    row = service.create_release(body, **_actor(user))
  except Exception as exc:
    raise HTTPException(status_code=400, detail=str(exc)) from exc
  return service.to_release_response(row)


@router.post("/releases/{release_id}/publish", response_model=FleetReleaseResponse)
def publish_release(
  release_id: str,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_platform_admin()),
) -> FleetReleaseResponse:
  service = FleetService(db)
  try:
    row = service.publish_release(release_id, **_actor(user))
  except FleetError as exc:
    raise HTTPException(status_code=404, detail=exc.message) from exc
  return service.to_release_response(row)


@router.get("/manifest/{device_id}", response_model=FleetManifestResponse)
def get_manifest(
  device_id: str,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.EDGE_OPERATE)),
) -> FleetManifestResponse:
  _require_device_scope(db, device_id, user)
  try:
    return FleetService(db).get_manifest_for_device(device_id)
  except FleetError as exc:
    raise HTTPException(status_code=404, detail=exc.message) from exc


@router.get("/download")
def download_model(
  path: str = Query(..., description="ONNX file path from the manifest"),
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.EDGE_OPERATE)),
):
  _ = user
  releases_query = db.query(FleetModelRelease).filter(FleetModelRelease.status == "published")
  if not user.is_platform_admin:
    if not user.tenant_id:
      raise HTTPException(status_code=403, detail="Tenant assignment required")
    # Tenant users may download only releases explicitly targeted to their tenant.
    releases_query = releases_query.filter(FleetModelRelease.target_tenant_id == user.tenant_id)
  published_releases = releases_query.all()
  file_path = _resolve_published_model_path(
    path,
    get_settings().edge_bundle_dir,
    [release.onnx_path for release in published_releases],
  )
  return FileResponse(file_path, filename=file_path.name, media_type="application/octet-stream")


@router.post("/ack", response_model=EdgeDeviceResponse)
def ack_update(
  body: DeviceModelAck,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.EDGE_OPERATE)),
) -> EdgeDeviceResponse:
  _require_device_scope(db, body.device_id, user)
  service = FleetService(db)
  try:
    row = service.ack_model_update(body, **_actor(user))
  except FleetError as exc:
    raise HTTPException(status_code=404, detail=exc.message) from exc
  return service.to_device_response(row)
