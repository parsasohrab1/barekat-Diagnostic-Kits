"""Authenticated, research-only inference endpoints for the standalone qPCR and HIV-standard models."""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from parsel_diagnostics.api.deps import CurrentUser, require_permission
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.core.rbac import Permission
from parsel_diagnostics.core.storage import StorageService
from parsel_diagnostics.ml.hiv_dilution import HIVStandardModelError, HIVStandardPredictor
from parsel_diagnostics.ml.qpcr_curve import QPCRCurveModelError, QPCRCurvePredictor
from parsel_diagnostics.services.audit_trail import AuditTrailService
from parsel_diagnostics.schemas import ResearchInferenceResponse

router = APIRouter(prefix="/research-models")
MAX_ROWS = 10_000


def _manifest_path(configured_path: str, label: str) -> Path:
    """Resolve manifests only from the controlled model-artifact directory."""
    if not configured_path:
        raise HTTPException(status_code=503, detail=f"{label} model manifest is not configured")
    root = Path(get_settings().model_path).resolve()
    path = Path(configured_path).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(status_code=503, detail=f"{label} model manifest must be inside data/models")
    if not path.is_file():
        raise HTTPException(status_code=503, detail=f"{label} model manifest or artifacts are unavailable")
    return path


async def _read_csv_upload(file: UploadFile) -> tuple[pd.DataFrame, str, bytes]:
    """Bound request memory before parsing and retain the exact uploaded bytes."""
    limit = get_settings().qpcr_max_upload_bytes
    if limit < 1:
        raise HTTPException(status_code=503, detail="Research upload limit is not configured safely")
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=413, detail="Research input exceeds the configured upload limit")
    if not content:
        raise HTTPException(status_code=400, detail="Research input file is empty")
    digest = hashlib.sha256(content).hexdigest()
    try:
        frame = pd.read_csv(BytesIO(content))
    except (UnicodeDecodeError, pd.errors.ParserError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Research input must be a valid UTF-8 CSV file") from exc
    if frame.empty or len(frame) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"Research input must contain 1 to {MAX_ROWS} rows")
    return frame, digest, content


def archive_research_source(content: bytes, module_id: str) -> str:
    """Store exact source bytes under a module-specific content-addressed object key."""
    if module_id not in {"QPCR-CURVE", "HIV-DILUTION"}:
        raise ValueError("Unsupported research inference module")
    digest = hashlib.sha256(content).hexdigest()
    module_path = module_id.casefold()
    object_key = f"research-inference/{module_path}/{digest[:2]}/{digest}.csv"
    return StorageService().upload_bytes(
        content,
        object_key,
        content_type="text/csv",
    )


def _archive_research_source_or_503(content: bytes, module_id: str) -> str:
    """Fail closed with a service-unavailable response when source retention fails."""
    try:
        return archive_research_source(content, module_id)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Research source archive is unavailable; the request was not completed",
        ) from exc

def _records_for_response(frame: pd.DataFrame) -> list[dict]:
    """Convert non-finite numeric outputs to JSON nulls before response validation."""
    records = frame.to_dict(orient="records")
    for row in records:
        for key, value in row.items():
            if pd.isna(value) or (
                isinstance(value, (float, np.floating)) and not np.isfinite(value)
            ):
                row[key] = None
    return records


def _audit(
    db: Session,
    user: CurrentUser,
    event: str,
    resource_id: str,
    module_id: str,
    detail: dict,
) -> None:
    AuditTrailService(db).log(
        event,
        actor_id=str(user.id),
        actor_email=user.email,
        actor_role=user.role,
        resource_type="research_inference",
        resource_id=resource_id,
        detail={**detail, "module_id": module_id},
    )


@router.post(
    "/qpcr-curve",
    response_model=ResearchInferenceResponse,
    response_model_exclude_none=True,
)
async def infer_qpcr_curve(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_permission(Permission.ML_MANAGE)),
) -> dict:
    """Research-only qPCR amplification/Ct estimates; never a disease diagnosis."""
    frame, input_sha256, content = await _read_csv_upload(file)
    manifest = _manifest_path(get_settings().qpcr_curve_manifest_path, "qPCR-CURVE")
    try:
        predictor = QPCRCurvePredictor.from_manifest(manifest)
        result = predictor.predict(frame)
    except (QPCRCurveModelError, OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"qPCR research inference rejected: {exc}") from exc

    raw_file_uri = _archive_research_source_or_503(content, "QPCR-CURVE")
    _audit(
        db, user, "research.qpcr_curve_inferred", input_sha256, "QPCR-CURVE",
        {
            "input_sha256": input_sha256,
            "raw_file_uri": raw_file_uri,
            "file_size_bytes": len(content),
            "filename": file.filename or "unnamed",
            "rows": len(result),
            "classifier_sha256": predictor.classifier_sha256,
            "ct_regressor_sha256": predictor.ct_regressor_sha256,
            "preprocessing_version": predictor.preprocessing_version,
            "intended_use": "research_only_qpcr_amplification_curve_analysis",
        },
    )
    return {
        "module": "QPCR-CURVE",
        "research_only": True,
        "diagnostic_use_permitted": False,
        "input_sha256": input_sha256,
        "intended_use": "research_only_qpcr_amplification_curve_analysis",
        "ct_estimate_status": "exploratory_not_validated",
        "ct_use_permitted": False,
        "preprocessing_version": predictor.preprocessing_version,
        "rows": _records_for_response(result),
    }


@router.post(
    "/hiv-dilution",
    response_model=ResearchInferenceResponse,
    response_model_exclude_none=True,
)
async def infer_hiv_standard_dilution(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_permission(Permission.ML_MANAGE)),
) -> dict:
    """Research-only estimates for standard-dilution rows; rejects patient samples."""
    frame, input_sha256, content = await _read_csv_upload(file)
    manifest = _manifest_path(get_settings().hiv_standard_manifest_path, "HIV-DILUTION")
    try:
        predictor = HIVStandardPredictor.from_manifest(manifest)
        result = predictor.predict(frame)
    except (HIVStandardModelError, OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"HIV standard research inference rejected: {exc}") from exc

    raw_file_uri = _archive_research_source_or_503(content, "HIV-DILUTION")
    _audit(
        db, user, "research.hiv_standard_inferred", input_sha256, "HIV-DILUTION",
        {
            "input_sha256": input_sha256,
            "raw_file_uri": raw_file_uri,
            "file_size_bytes": len(content),
            "filename": file.filename or "unnamed",
            "rows": len(result),
            "model_sha256": predictor.model_sha256,
            "preprocessing_version": predictor.preprocessing_version,
            "intended_use": "research_only_hiv_standard_dilution",
        },
    )
    return {
        "module": "HIV-DILUTION",
        "research_only": True,
        "diagnostic_use_permitted": False,
        "input_sha256": input_sha256,
        "intended_use": "research_only_hiv_standard_dilution",
        "preprocessing_version": predictor.preprocessing_version,
        "rows": _records_for_response(result),
    }
