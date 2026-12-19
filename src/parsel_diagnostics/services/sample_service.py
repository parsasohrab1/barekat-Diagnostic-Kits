"""Sample management service."""

import json

from sqlalchemy.orm import Session

from parsel_diagnostics.core.storage import StorageService, get_storage
from parsel_diagnostics.kits.registry import get_kit_adapter
from parsel_diagnostics.models.fleet import EdgeDevice
from parsel_diagnostics.models.sample import KitCalibration, Sample
from parsel_diagnostics.pipeline.report import sample_to_raw_data
from parsel_diagnostics.schemas import SampleInput, SampleResponse


class SampleService:
  def __init__(self, db: Session, storage: StorageService | None = None) -> None:
    self.db = db
    self.storage = storage or get_storage()

  def get_calibration(self, lot_number: str | None) -> dict | None:
    if not lot_number:
      return None
    cal = self.db.query(KitCalibration).filter(KitCalibration.lot_number == lot_number).first()
    if not cal:
      return None
    result: dict = {
      "lot_number": cal.lot_number,
      "kit_type": cal.kit_type,
      "cutoff_value": cal.cutoff_value,
    }
    if cal.standard_curve_json:
      result["standard_curve"] = json.loads(cal.standard_curve_json)
    return result

  def create_sample(
    self,
    sample_input: SampleInput,
    curve_data: list[float] | None = None,
    tenant_id: str | None = None,
    center_id: str | None = None,
  ) -> Sample:
    if tenant_id is not None:
      sample_input.tenant_id = tenant_id
      sample_input.center_id = center_id
      if sample_input.device_id:
        device_query = self.db.query(EdgeDevice).filter(
          EdgeDevice.device_id == sample_input.device_id,
          EdgeDevice.tenant_id == tenant_id,
          EdgeDevice.status != "quarantined",
        )
        if center_id is not None:
          device_query = device_query.filter(EdgeDevice.center_id == center_id)
        if not device_query.first():
          raise ValueError("Device is not available in the authenticated tenant/center")
      if sample_input.batch_id:
        raise ValueError("Batch association is unavailable to tenant-scoped users until batch isolation is implemented")
      if sample_input.calibration_lot:
        calibration_query = self.db.query(KitCalibration).filter(
          KitCalibration.lot_number == sample_input.calibration_lot,
          KitCalibration.tenant_id == tenant_id,
        )
        if center_id is not None:
          calibration_query = calibration_query.filter(KitCalibration.center_id == center_id)
        if not calibration_query.first():
          raise ValueError("Calibration lot is not available in the authenticated tenant/center")

    existing_query = self.db.query(Sample).filter(Sample.sample_id == sample_input.sample_id)
    if tenant_id is not None:
      existing_query = existing_query.filter(Sample.tenant_id == tenant_id)
    if center_id is not None:
      existing_query = existing_query.filter(Sample.center_id == center_id)
    existing = existing_query.first()
    if existing:
      return existing
    if tenant_id is not None:
      collision = self.db.query(Sample.id).filter(Sample.sample_id == sample_input.sample_id).first()
      if collision:
        raise ValueError("Sample ID is already registered")

    adapter = get_kit_adapter(sample_input.kit_type)
    raw_data = sample_to_raw_data(sample_input)
    if curve_data:
      raw_data["curve_data"] = curve_data
      sample_input.curve_data = curve_data
    features = adapter.extract_features(raw_data)

    curve_key = None
    raw_path = None
    if curve_data:
      curve_key = self.storage.curve_key(sample_input.sample_id)
      raw_path = self.storage.upload_json(curve_data, curve_key)

    record = Sample(
      sample_id=sample_input.sample_id,
      patient_id=sample_input.patient_id,
      kit_type=sample_input.kit_type,
      status="pending",
      calibration_lot=sample_input.calibration_lot,
      batch_id=sample_input.batch_id,
      sample_role=sample_input.sample_role,
      tenant_id=sample_input.tenant_id,
      center_id=sample_input.center_id,
      device_id=sample_input.device_id,
      ct_value=features.get("ct_value") if features.get("ct_value") is not None else sample_input.ct_value,
      od_ratio=features.get("od_ratio"),
      peak_intensity=features.get("peak_intensity"),
      quality_score=sample_input.quality_score,
      signal_to_noise=sample_input.signal_to_noise,
      amplification_efficiency=sample_input.amplification_efficiency,
      calibration_error=sample_input.calibration_error,
      raw_data_path=raw_path,
      curve_object_key=curve_key,
      features_json=json.dumps(features, ensure_ascii=False),
    )
    self.db.add(record)
    self.db.commit()
    self.db.refresh(record)
    return record

  def load_curve(self, sample: Sample) -> list[float] | None:
    if not sample.curve_object_key:
      return None
    try:
      data = self.storage.download_json(sample.curve_object_key)
      return data if isinstance(data, list) else None
    except Exception:
      return None

  def sample_to_input(self, sample: Sample) -> SampleInput:
    features = json.loads(sample.features_json) if sample.features_json else {}
    curve = self.load_curve(sample)
    return SampleInput(
      sample_id=sample.sample_id,
      patient_id=sample.patient_id,
      kit_type=sample.kit_type,
      calibration_lot=sample.calibration_lot,
      batch_id=sample.batch_id,
      sample_role=sample.sample_role or "patient",  # type: ignore[arg-type]
      tenant_id=sample.tenant_id,
      center_id=sample.center_id,
      device_id=sample.device_id,
      ct_value=sample.ct_value,
      od_ratio=sample.od_ratio,
      peak_intensity=sample.peak_intensity,
      quality_score=sample.quality_score,
      signal_to_noise=sample.signal_to_noise,
      amplification_efficiency=sample.amplification_efficiency,
      calibration_error=sample.calibration_error,
      curve_data=curve,
      features=features,
    )

  def to_response(self, sample: Sample) -> SampleResponse:
    return SampleResponse(
      sample_id=sample.sample_id,
      patient_id=sample.patient_id,
      kit_type=sample.kit_type,
      status=sample.status,
      calibration_lot=sample.calibration_lot,
      batch_id=sample.batch_id,
      sample_role=sample.sample_role or "patient",
      raw_data_path=sample.raw_data_path,
      curve_object_key=sample.curve_object_key,
      created_at=sample.created_at,
    )

  def list_samples(
    self,
    limit: int = 50,
    tenant_id: str | None = None,
    center_id: str | None = None,
  ) -> list[SampleResponse]:
    query = self.db.query(Sample)
    if tenant_id is not None:
      query = query.filter(Sample.tenant_id == tenant_id)
    if center_id is not None:
      query = query.filter(Sample.center_id == center_id)
    rows = query.order_by(Sample.created_at.desc()).limit(limit).all()
    return [self.to_response(s) for s in rows]

  def get_sample(
    self,
    sample_id: str,
    tenant_id: str | None = None,
    center_id: str | None = None,
  ) -> Sample | None:
    query = self.db.query(Sample).filter(Sample.sample_id == sample_id)
    if tenant_id is not None:
      query = query.filter(Sample.tenant_id == tenant_id)
    if center_id is not None:
      query = query.filter(Sample.center_id == center_id)
    return query.first()

  def mark_status(self, sample_id: str, status: str) -> None:
    sample = self.get_sample(sample_id)
    if sample:
      sample.status = status
      self.db.commit()
