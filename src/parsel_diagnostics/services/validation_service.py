"""Clinical validation protocol service.

The legacy execution path fitted a new model on the same rows it evaluated and
could then mark that resubstitution score as signed validation. It is deliberately
blocked until an independently locked model artifact and a provenance-checked
holdout cohort are supported end-to-end.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from parsel_diagnostics.ml.registry import ModelRegistry, RegistryError
from parsel_diagnostics.models.quality import ClinicalValidationProtocol
from parsel_diagnostics.schemas import (
    ClinicalValidationCreate,
    ClinicalValidationResponse,
    ClinicalValidationSignRequest,
)
from parsel_diagnostics.services.audit_trail import AuditTrailService


class ValidationError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class ClinicalValidationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditTrailService(db)

    def create(
        self,
        body: ClinicalValidationCreate,
        *,
        actor_id: str | None = None,
        actor_email: str | None = None,
        actor_role: str | None = None,
    ) -> ClinicalValidationProtocol:
        protocol_id = body.protocol_id or f"VAL-{uuid.uuid4().hex[:10].upper()}"
        existing = (
            self.db.query(ClinicalValidationProtocol)
            .filter(ClinicalValidationProtocol.protocol_id == protocol_id)
            .first()
        )
        if existing:
            raise ValidationError(f"Protocol {protocol_id} has already been registered")

        row = ClinicalValidationProtocol(
            protocol_id=protocol_id,
            model_version=body.model_version,
            build_series=body.build_series,
            batch_id=body.batch_id,
            lot_number=body.lot_number,
            data_path=body.data_path,
            status="draft",
            min_sensitivity=body.min_sensitivity,
            min_specificity=body.min_specificity,
            min_roc_auc=body.min_roc_auc,
            min_samples=body.min_samples,
            created_by=actor_id,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)

        self.audit.log(
            "validation.created",
            actor_id=actor_id,
            actor_email=actor_email,
            actor_role=actor_role,
            resource_type="validation_protocol",
            resource_id=protocol_id,
            model_version=body.model_version,
            detail={
                "build_series": body.build_series,
                "batch_id": body.batch_id,
                "lot_number": body.lot_number,
            },
        )
        return row

    def get(self, protocol_id: str) -> ClinicalValidationProtocol | None:
        return (
            self.db.query(ClinicalValidationProtocol)
            .filter(ClinicalValidationProtocol.protocol_id == protocol_id)
            .first()
        )

    def list_protocols(self, limit: int = 50) -> list[ClinicalValidationProtocol]:
        return (
            self.db.query(ClinicalValidationProtocol)
            .order_by(ClinicalValidationProtocol.created_at.desc())
            .limit(limit)
            .all()
        )

    def run(
        self,
        protocol_id: str,
        *,
        actor_id: str | None = None,
        actor_email: str | None = None,
        actor_role: str | None = None,
    ) -> ClinicalValidationProtocol:
        row = self.get(protocol_id)
        if not row:
            raise ValidationError("Protocol not found")

        reason = (
            "Blocked: the legacy validator trained a fresh model and evaluated it on "
            "the same dataset (resubstitution). Independent validation requires a "
            "locked, pre-trained model artifact, a provenance-verified holdout cohort, "
            "and a pre-specified analysis plan. No validation pass can be issued by "
            "this endpoint until that workflow is implemented."
        )
        row.status = "blocked"
        row.passed = False
        row.failure_reason = reason
        row.result_json = (
            '{"evaluation_status":"blocked","evaluation_basis":"not_run",'
            '"reason":"same-dataset model fitting is not independent validation"}'
        )
        self.db.commit()
        self.db.refresh(row)

        self.audit.log(
            "validation.blocked",
            actor_id=actor_id,
            actor_email=actor_email,
            actor_role=actor_role,
            resource_type="validation_protocol",
            resource_id=protocol_id,
            model_version=row.model_version,
            detail={"reason": "independent_holdout_workflow_not_implemented"},
        )
        return row

    def sign(
        self,
        protocol_id: str,
        body: ClinicalValidationSignRequest,
        *,
        actor_id: str,
        actor_email: str,
        actor_role: str,
    ) -> ClinicalValidationProtocol:
        row = self.get(protocol_id)
        if not row:
            raise ValidationError("Protocol not found")
        if row.status != "passed" or not row.passed:
            raise ValidationError("Only independently validated successful protocols can be signed")

        row.status = "signed"
        row.signed_by = actor_id
        row.signed_by_email = actor_email
        row.signed_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(row)

        try:
            registry = ModelRegistry.load()
            registry.mark_validated(row.model_version, row.protocol_id)
        except RegistryError:
            pass

        self.audit.log(
            "validation.signed",
            actor_id=actor_id,
            actor_email=actor_email,
            actor_role=actor_role,
            resource_type="validation_protocol",
            resource_id=protocol_id,
            model_version=row.model_version,
            detail={"note": body.note},
        )
        return row

    def to_response(self, row: ClinicalValidationProtocol) -> ClinicalValidationResponse:
        return ClinicalValidationResponse(
            protocol_id=row.protocol_id,
            model_version=row.model_version,
            build_series=row.build_series,
            batch_id=row.batch_id,
            lot_number=row.lot_number,
            data_path=row.data_path,
            status=row.status,
            min_sensitivity=row.min_sensitivity,
            min_specificity=row.min_specificity,
            min_roc_auc=row.min_roc_auc,
            min_samples=row.min_samples,
            sample_count=row.sample_count,
            sensitivity=row.sensitivity,
            specificity=row.specificity,
            roc_auc=row.roc_auc,
            passed=row.passed,
            failure_reason=row.failure_reason,
            signed_by_email=row.signed_by_email,
            signed_at=row.signed_at,
            created_at=row.created_at,
        )
