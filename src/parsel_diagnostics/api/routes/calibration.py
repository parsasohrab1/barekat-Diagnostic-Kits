"""Kit calibration API endpoints."""

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from parsel_diagnostics.api.deps import CurrentUser, require_permission
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.core.rbac import Permission
from parsel_diagnostics.core.storage import get_storage
from parsel_diagnostics.models.sample import KitCalibration
from parsel_diagnostics.schemas import CalibrationCreate, CalibrationResponse

router = APIRouter(prefix="/calibration")


@router.post("/", response_model=CalibrationResponse, status_code=201, dependencies=[Depends(require_permission(Permission.CALIBRATION_MANAGE))])
def register_calibration(
  body: CalibrationCreate,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.CALIBRATION_MANAGE)),
) -> CalibrationResponse:
  """Record kit calibration (lot number, expiry, cutoff, standard curve)."""
  existing = db.query(KitCalibration).filter(KitCalibration.lot_number == body.lot_number).first()
  if existing:
    raise HTTPException(status_code=409, detail="This lot has already been registered")

  storage = get_storage()
  curve_path = None
  curve_json = None
  if body.standard_curve:
    curve_json = json.dumps(body.standard_curve, ensure_ascii=False)
    curve_path = storage.upload_json(body.standard_curve, storage.calibration_key(body.lot_number))

  record = KitCalibration(
    lot_number=body.lot_number,
    kit_type=body.kit_type,
    expiry_date=body.expiry_date,
    cutoff_value=body.cutoff_value,
    tenant_id=None if user.is_platform_admin else user.tenant_id,
    center_id=None if user.is_platform_admin else user.center_id,
    standard_curve_path=curve_path,
    standard_curve_json=curve_json,
  )
  db.add(record)
  db.commit()
  db.refresh(record)

  return CalibrationResponse(
    lot_number=record.lot_number,
    kit_type=record.kit_type,
    expiry_date=record.expiry_date,
    cutoff_value=record.cutoff_value,
    standard_curve_path=record.standard_curve_path,
    created_at=record.created_at,
  )


@router.post("/upload", response_model=CalibrationResponse, status_code=201, dependencies=[Depends(require_permission(Permission.CALIBRATION_MANAGE))])
async def upload_calibration(
  lot_number: str = Form(...),
  kit_type: str = Form("qpcr"),
  cutoff_value: float | None = Form(None),
  curve_file: UploadFile = File(...),
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.CALIBRATION_MANAGE)),
) -> CalibrationResponse:
  """Upload the standard curve file to MinIO."""
  limit = get_settings().qpcr_max_upload_bytes
  if limit < 1:
    raise HTTPException(status_code=503, detail="Calibration upload limit is not configured safely")
  content = await curve_file.read(limit + 1)
  if len(content) > limit:
    raise HTTPException(status_code=413, detail="Calibration file exceeds the configured upload limit")
  try:
    standard_curve = json.loads(content)
  except (UnicodeDecodeError, json.JSONDecodeError) as exc:
    raise HTTPException(status_code=400, detail="Calibration file must contain valid UTF-8 JSON") from exc
  if not isinstance(standard_curve, list):
    raise HTTPException(status_code=400, detail="Invalid standard curve format")

  body = CalibrationCreate(
    lot_number=lot_number,
    kit_type=kit_type,
    cutoff_value=cutoff_value,
    standard_curve=standard_curve,
  )
  return register_calibration(body, db, user)


@router.get("/{lot_number}", response_model=CalibrationResponse, dependencies=[Depends(require_permission(Permission.SAMPLES_READ))])
def get_calibration(
  lot_number: str,
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.SAMPLES_READ)),
) -> CalibrationResponse:
  """Get calibration information."""
  query = db.query(KitCalibration).filter(KitCalibration.lot_number == lot_number)
  if not user.is_platform_admin:
    query = query.filter(KitCalibration.tenant_id == user.tenant_id)
    if user.center_id:
      query = query.filter(KitCalibration.center_id == user.center_id)
  record = query.first()
  if not record:
    raise HTTPException(status_code=404, detail="Calibration not found")
  return CalibrationResponse(
    lot_number=record.lot_number,
    kit_type=record.kit_type,
    expiry_date=record.expiry_date,
    cutoff_value=record.cutoff_value,
    standard_curve_path=record.standard_curve_path,
    created_at=record.created_at,
  )
