"""Sample management API endpoints."""

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from parsel_diagnostics.api.deps import CurrentUser, require_permission
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.core.rbac import Permission
from parsel_diagnostics.schemas import SampleCreateRequest, SampleInput, SampleResponse
from parsel_diagnostics.services.sample_service import SampleService

router = APIRouter(prefix="/samples")


@router.post("/", response_model=SampleResponse, status_code=201)
def create_sample(
  request: SampleCreateRequest,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.SAMPLES_WRITE)),
) -> SampleResponse:
  """Register a new sample."""
  service = SampleService(db)
  try:
    record = service.create_sample(
      request.sample,
      curve_data=request.sample.curve_data,
      tenant_id=None if user.is_platform_admin else user.tenant_id,
      center_id=None if user.is_platform_admin else user.center_id,
    )
  except ValueError as exc:
    raise HTTPException(status_code=409, detail=str(exc)) from exc
  return service.to_response(record)


@router.post("/upload", response_model=SampleResponse, status_code=201)
async def upload_sample(
  sample_id: str = Form(...),
  kit_type: str = Form("qpcr"),
  patient_id: str | None = Form(None),
  calibration_lot: str | None = Form(None),
  quality_score: float | None = Form(None),
  ct_value: float | None = Form(None),
  curve_file: UploadFile | None = File(None),
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.SAMPLES_WRITE)),
) -> SampleResponse:
  """Upload a sample with a raw curve (40 qPCR cycles)."""
  curve_data = None
  if curve_file:
    limit = get_settings().qpcr_max_upload_bytes
    if limit < 1:
      raise HTTPException(status_code=503, detail="Sample upload limit is not configured safely")
    content = await curve_file.read(limit + 1)
    if len(content) > limit:
      raise HTTPException(status_code=413, detail="Sample curve exceeds the configured upload limit")
    try:
      parsed = json.loads(content)
      if isinstance(parsed, list):
        curve_data = parsed
      elif isinstance(parsed, dict):
        curve_data = parsed.get("curve_data")
      else:
        raise HTTPException(status_code=400, detail="Curve JSON must be an array or an object containing curve_data")
    except json.JSONDecodeError:
      try:
        text = content.decode("utf-8").strip()
        curve_data = [float(x) for x in text.replace(",", " ").split()]
      except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Curve file must contain valid UTF-8 JSON or numeric text") from exc

  sample_input = SampleInput(
    sample_id=sample_id,
    patient_id=patient_id,
    kit_type=kit_type,
    calibration_lot=calibration_lot,
    ct_value=ct_value,
    quality_score=quality_score,
    curve_data=curve_data,
  )
  service = SampleService(db)
  try:
    record = service.create_sample(
      sample_input,
      curve_data=curve_data,
      tenant_id=None if user.is_platform_admin else user.tenant_id,
      center_id=None if user.is_platform_admin else user.center_id,
    )
  except ValueError as exc:
    raise HTTPException(status_code=409, detail=str(exc)) from exc
  return service.to_response(record)


@router.get("/", response_model=list[SampleResponse])
def list_samples(
  limit: int = 50,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.SAMPLES_READ)),
) -> list[SampleResponse]:
  """List samples within the authenticated user's tenant and center."""
  return SampleService(db).list_samples(
    limit=limit,
    tenant_id=None if user.is_platform_admin else user.tenant_id,
    center_id=None if user.is_platform_admin else user.center_id,
  )


@router.get("/{sample_id}", response_model=SampleResponse)
def get_sample(
  sample_id: str,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.SAMPLES_READ)),
) -> SampleResponse:
  """Get sample details."""
  service = SampleService(db)
  record = service.get_sample(
    sample_id,
    tenant_id=None if user.is_platform_admin else user.tenant_id,
    center_id=None if user.is_platform_admin else user.center_id,
  )
  if not record:
    raise HTTPException(status_code=404, detail="Sample not found")
  return service.to_response(record)
