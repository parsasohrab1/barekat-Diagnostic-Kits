"""Multi-center and aggregate reports API."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from parsel_diagnostics.api.deps import CurrentUser, require_permission, require_platform_admin
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.core.rbac import Permission
from parsel_diagnostics.models.fleet import Center
from parsel_diagnostics.schemas import (
  CenterAggregateReport,
  CenterCreate,
  CenterResponse,
  TenantAggregateReport,
  TenantCreate,
  TenantResponse,
)
from parsel_diagnostics.services.tenant_service import TenantError, TenantService

router = APIRouter(prefix="/tenants")


def _actor(user: CurrentUser) -> dict:
  return {
    "actor_id": str(user.id),
    "actor_email": user.email,
    "actor_role": user.role,
  }


@router.post("/", response_model=TenantResponse, status_code=201)
def create_tenant(
  body: TenantCreate,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_platform_admin()),
) -> TenantResponse:
  service = TenantService(db)
  try:
    row = service.create_tenant(body, **_actor(user))
  except TenantError as exc:
    raise HTTPException(status_code=409, detail=exc.message) from exc
  return service.to_tenant_response(row)


@router.get("/", response_model=list[TenantResponse])
def list_tenants(
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.DIAGNOSIS_READ)),
) -> list[TenantResponse]:
  if not user.is_platform_admin and not user.tenant_id:
    raise HTTPException(status_code=403, detail="Tenant assignment required")
  service = TenantService(db)
  scoped_tenant = None if user.is_platform_admin else user.tenant_id
  return [service.to_tenant_response(t) for t in service.list_tenants(scoped_tenant)]


@router.post("/centers", response_model=CenterResponse, status_code=201)
def create_center(
  body: CenterCreate,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_platform_admin()),
) -> CenterResponse:
  service = TenantService(db)
  try:
    row = service.create_center(body, **_actor(user))
  except TenantError as exc:
    raise HTTPException(status_code=400, detail=exc.message) from exc
  return service.to_center_response(row)


@router.get("/centers", response_model=list[CenterResponse])
def list_centers(
  tenant_id: str | None = Query(None),
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.DIAGNOSIS_READ)),
) -> list[CenterResponse]:
  if not user.is_platform_admin:
    if not user.tenant_id:
      raise HTTPException(status_code=403, detail="Tenant assignment required")
    if tenant_id and tenant_id != user.tenant_id:
      raise HTTPException(status_code=404, detail="Tenant not found")
    tenant_id = user.tenant_id
  service = TenantService(db)
  centers = service.list_centers(tenant_id)
  if user.center_id:
    centers = [center for center in centers if center.center_id == user.center_id]
  return [service.to_center_response(c) for c in centers]


@router.get("/centers/{center_id}/aggregate", response_model=CenterAggregateReport)
def center_aggregate(
  center_id: str,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.DIAGNOSIS_READ)),
) -> CenterAggregateReport:
  service = TenantService(db)
  center = db.query(Center).filter_by(center_id=center_id).first()
  if not center or (
    not user.is_platform_admin
    and (center.tenant_id != user.tenant_id or (user.center_id and center_id != user.center_id))
  ):
    raise HTTPException(status_code=404, detail="Center not found")
  return service.center_aggregate(center_id)


@router.get("/{tenant_id}/aggregate", response_model=TenantAggregateReport)
def tenant_aggregate(
  tenant_id: str,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.DIAGNOSIS_READ)),
) -> TenantAggregateReport:
  if not user.is_platform_admin and tenant_id != user.tenant_id:
    raise HTTPException(status_code=404, detail="Tenant not found")
  if not user.is_platform_admin and user.center_id:
    raise HTTPException(status_code=403, detail="Center-scoped users cannot view tenant-wide aggregates")
  return TenantService(db).tenant_aggregate(tenant_id)
