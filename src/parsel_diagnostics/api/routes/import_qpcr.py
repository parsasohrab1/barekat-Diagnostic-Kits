"""qPCR instrument output import API (CSV / RDML)."""

import hashlib

from parsel_diagnostics import __version__
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from parsel_diagnostics.api.deps import CurrentUser, require_permission
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.core.rbac import Permission
from parsel_diagnostics.core.storage import StorageService
from parsel_diagnostics.models.fleet import EdgeDevice
from parsel_diagnostics.models.sample import KitCalibration
from parsel_diagnostics.importers.qpcr_csv import parse_qpcr_csv, wells_summary
from parsel_diagnostics.importers.qpcr_rdml import parse_qpcr_rdml
from parsel_diagnostics.importers.quantstudio import parse_quantstudio_export
from parsel_diagnostics.schemas import QpcrImportResponse, QuantStudioPreviewResponse
from parsel_diagnostics.services.audit_trail import AuditTrailService
from parsel_diagnostics.services.sample_service import SampleService

router = APIRouter(prefix="/import")


async def read_qpcr_upload(file: UploadFile, max_bytes: int) -> bytes:
  """Read at most max_bytes + 1 to reject oversized uploads before parsing/archive."""
  if max_bytes < 1:
    raise ValueError("max_bytes must be greater than zero")
  content = await file.read(max_bytes + 1)
  if len(content) > max_bytes:
    raise HTTPException(
      status_code=413,
      detail=f"Upload exceeds the configured {max_bytes}-byte limit",
    )
  return content


def validate_import_devices(db: Session, user: CurrentUser, device_ids: set[str]) -> None:
  """Ensure every referenced instrument belongs to the caller's tenant and center."""
  if user.is_platform_admin:
    return
  for device_id in device_ids:
    query = db.query(EdgeDevice).filter(
      EdgeDevice.device_id == device_id,
      EdgeDevice.tenant_id == user.tenant_id,
      EdgeDevice.status != "quarantined",
    )
    if user.center_id:
      query = query.filter(EdgeDevice.center_id == user.center_id)
    if not query.first():
      raise HTTPException(status_code=404, detail="Device not found")


def archive_qpcr_source(content: bytes, fmt: str) -> str:
  """Retain the exact uploaded source bytes under a content-addressed object key."""
  digest = hashlib.sha256(content).hexdigest()
  formats = {
    "rdml": ("rdml", "application/xml"),
    "csv": ("csv", "text/csv"),
    "quantstudio": ("txt", "text/plain"),
  }
  if fmt not in formats:
    raise ValueError("Unsupported qPCR source format")
  extension, content_type = formats[fmt]
  object_key = f"qpcr-imports/{digest[:2]}/{digest}.{extension}"
  return StorageService().upload_bytes(content, object_key, content_type=content_type)


@router.post("/qpcr", response_model=QpcrImportResponse, status_code=201)
async def import_qpcr_file(
  file: UploadFile = File(...),
  format: str = Form("auto"),
  calibration_lot: str | None = Form(None),
  batch_id: str | None = Form(None),
  device_id: str | None = Form(None),
  instrument_model: str | None = Form(None),
  lab_id: str | None = Form(None),
  operator_code: str | None = Form(None),
  assay_id: str | None = Form(None),
  run_id: str | None = Form(None),
  reference_method: str | None = Form(None),
  persist: bool = Form(True),
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.SAMPLES_WRITE)),
) -> QpcrImportResponse:
  """Upload qPCR instrument output — CSV or RDML format."""
  if batch_id and not user.is_platform_admin:
    raise HTTPException(
      status_code=403,
      detail="Batch association is restricted until tenant-scoped batch access is implemented",
    )
  if calibration_lot and not user.is_platform_admin:
    calibration_query = db.query(KitCalibration).filter(
      KitCalibration.lot_number == calibration_lot,
      KitCalibration.tenant_id == user.tenant_id,
    )
    if user.center_id:
      calibration_query = calibration_query.filter(KitCalibration.center_id == user.center_id)
    if not calibration_query.first():
      raise HTTPException(status_code=404, detail="Calibration lot not found")

  content = await read_qpcr_upload(file, get_settings().qpcr_max_upload_bytes)
  if not content:
    raise HTTPException(status_code=400, detail="The file is empty")

  original_filename = file.filename or "unnamed"
  filename = original_filename.lower()
  source_sha256 = hashlib.sha256(content).hexdigest()
  fmt = format.lower().strip()
  if fmt == "auto":
    if filename.endswith(".rdml") or filename.endswith(".xml"):
      fmt = "rdml"
    else:
      fmt = "csv"

  try:
    if fmt == "rdml":
      wells = parse_qpcr_rdml(content, calibration_lot=calibration_lot)
    elif fmt == "csv":
      wells = parse_qpcr_csv(content, calibration_lot=calibration_lot)
    else:
      raise HTTPException(status_code=400, detail="The format must be csv or rdml")
  except ValueError as exc:
    raise HTTPException(status_code=400, detail=str(exc)) from exc

  referenced_devices = {
    value
    for value in [device_id, *(well.sample.device_id for well in wells)]
    if value
  }
  validate_import_devices(db, user, referenced_devices)

  raw_file_uri = archive_qpcr_source(content, fmt)

  sample_service = SampleService(db)
  saved = []
  for well in wells:
    well.sample.batch_id = batch_id
    if not user.is_platform_admin:
      well.sample.tenant_id = user.tenant_id
      well.sample.center_id = user.center_id
    well.sample.device_id = device_id or well.sample.device_id
    well.sample.sample_role = well.role
    well.sample.calibration_lot = calibration_lot or well.sample.calibration_lot
    if persist:
      try:
        record = sample_service.create_sample(
          well.sample,
          curve_data=well.sample.curve_data,
          tenant_id=None if user.is_platform_admin else user.tenant_id,
          center_id=None if user.is_platform_admin else user.center_id,
        )
      except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
      saved.append(sample_service.to_response(record))

  AuditTrailService(db).log(
    "qpcr.imported",
    actor_id=str(user.id),
    actor_email=user.email,
    actor_role=user.role,
    resource_type="import",
    resource_id=batch_id or filename or "qpcr",
    detail={
      "format": fmt,
      "filename": original_filename,
      "file_size_bytes": len(content),
      "file_sha256": source_sha256,
      "raw_file_uri": raw_file_uri,
      "application_version": __version__,
      "parser": "qpcr_rdml" if fmt == "rdml" else "qpcr_csv",
      "parser_version": __version__,
      "device_id": device_id,
      "instrument_model": instrument_model,
      "lab_id": lab_id,
      "operator_code": operator_code,
      "assay_id": assay_id,
      "run_id": run_id,
      "reference_method": reference_method,
      "imported": len(wells),
      "batch_id": batch_id,
      "calibration_lot": calibration_lot,
    },
  )

  return QpcrImportResponse(
    imported=len(wells),
    batch_id=batch_id,
    summary=wells_summary(wells),
    samples=saved,
    wells=wells if not persist else [],
  )

@router.post("/quantstudio/preview", response_model=QuantStudioPreviewResponse)
async def preview_quantstudio_export(
  file: UploadFile = File(...),
  db: Session = Depends(get_db),
  user: CurrentUser = Depends(require_permission(Permission.SAMPLES_WRITE)),
) -> QuantStudioPreviewResponse:
  '''Parse and archive a QuantStudio export without creating samples or running inference.'''
  content = await read_qpcr_upload(file, get_settings().qpcr_max_upload_bytes)
  if not content:
    raise HTTPException(status_code=400, detail="The file is empty")

  try:
    parsed = parse_quantstudio_export(content)
  except ValueError as exc:
    raise HTTPException(status_code=400, detail=str(exc)) from exc

  raw = parsed.raw_data
  sample_setup = parsed.sample_setup_data
  amplification = parsed.amplification_data
  multicomponent = parsed.multicomponent_data
  results = parsed.results_data

  raw_wells = 0
  raw_cycles = 0
  raw_cycle_min = None
  raw_cycle_max = None
  inconsistent_cycle_sets = 0
  raw_columns: list[str] = []
  if raw is not None:
    raw_wells = int(raw["Well"].nunique())
    raw_cycles = int(raw["Cycle"].nunique())
    raw_cycle_min = int(raw["Cycle"].min())
    raw_cycle_max = int(raw["Cycle"].max())
    raw_columns = [column for column in raw.columns if column not in {"Well", "Cycle"}]
    expected_cycles = set(raw["Cycle"].astype(int).unique())
    inconsistent_cycle_sets = sum(
      set(group["Cycle"].astype(int).tolist()) != expected_cycles
      for _, group in raw.groupby("Well", sort=False)
    )

  amplification_wells = 0
  amplification_targets: list[str] = []
  amplification_columns: list[str] = []
  if amplification is not None:
    amplification_wells = int(amplification["Well"].nunique())
    amplification_targets = sorted(amplification["Target Name"].astype(str).unique().tolist())
    amplification_columns = [
      column for column in amplification.columns
      if column not in {"Well", "Cycle", "Target Name"}
    ]

  try:
    raw_file_uri = archive_qpcr_source(content, "quantstudio")
  except (OSError, RuntimeError, ValueError) as exc:
    raise HTTPException(
      status_code=503,
      detail="QuantStudio source archive is unavailable; the preview was not completed",
    ) from exc

  source_sha256 = parsed.source_sha256
  AuditTrailService(db).log(
    "qpcr.quantstudio_previewed",
    actor_id=str(user.id),
    actor_email=user.email,
    actor_role=user.role,
    resource_type="import_preview",
    resource_id=source_sha256,
    detail={
      "format": "quantstudio_txt",
      "filename": file.filename or "unnamed",
      "file_size_bytes": len(content),
      "file_sha256": source_sha256,
      "raw_file_uri": raw_file_uri,
      "application_version": __version__,
      "parser": "quantstudio",
      "parser_version": __version__,
      "instrument_model": parsed.header.get("Instrument Type", ""),
      "passive_reference_dye": parsed.header.get("Passive Reference", ""),
      "raw_rows": 0 if raw is None else len(raw),
      "raw_wells": raw_wells,
      "raw_cycles": raw_cycles,
      "raw_wells_with_inconsistent_cycle_sets": int(inconsistent_cycle_sets),
      "sample_setup_rows": 0 if sample_setup is None else len(sample_setup),
      "amplification_rows": 0 if amplification is None else len(amplification),
      "amplification_measurement_columns": amplification_columns,
      "multicomponent_rows": 0 if multicomponent is None else len(multicomponent),
      "results_rows": 0 if results is None else len(results),
      "signal_compatibility_status": "not_established",
      "diagnostic_use_permitted": False,
    },
  )

  return QuantStudioPreviewResponse(
    source_sha256=source_sha256,
    instrument_model=parsed.header.get("Instrument Type", "unknown"),
    instrument_serial=parsed.header.get("Instrument Serial Number"),
    experiment_name=parsed.header.get("Experiment Name"),
    passive_reference_dye=parsed.header.get("Passive Reference") or None,
    raw_rows=0 if raw is None else len(raw),
    raw_wells=raw_wells,
    raw_cycles=raw_cycles,
    raw_cycle_min=raw_cycle_min,
    raw_cycle_max=raw_cycle_max,
    raw_wells_with_inconsistent_cycle_sets=int(inconsistent_cycle_sets),
    raw_measurement_columns=raw_columns,
    sample_setup_rows=0 if sample_setup is None else len(sample_setup),
    sample_setup_columns=[] if sample_setup is None else list(sample_setup.columns),
    amplification_rows=0 if amplification is None else len(amplification),
    amplification_wells=amplification_wells,
    amplification_targets=amplification_targets,
    amplification_measurement_columns=amplification_columns,
    multicomponent_rows=0 if multicomponent is None else len(multicomponent),
    results_rows=0 if results is None else len(results),
    results_columns=[] if results is None else list(results.columns),
  )
