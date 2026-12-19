"""Model fleet management — secure ONNX release and device updates."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import or_
from sqlalchemy.orm import Session

from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.edge.bundle import build_locked_edge_bundle
from parsel_diagnostics.models.fleet import Center, EdgeDevice, FleetModelRelease, Tenant
from parsel_diagnostics.schemas import (
  DeviceModelAck,
  EdgeDeviceCreate,
  EdgeDeviceResponse,
  FleetManifestResponse,
  FleetReleaseCreate,
  FleetReleaseResponse,
)
from parsel_diagnostics.services.audit_trail import AuditTrailService


class FleetError(Exception):
  def __init__(self, message: str) -> None:
    self.message = message
    super().__init__(message)


def _hash_token(token: str) -> str:
  return hashlib.sha256(token.encode("utf-8")).hexdigest()


class FleetService:
  def __init__(self, db: Session) -> None:
    self.db = db
    self.settings = get_settings()
    self.audit = AuditTrailService(db)

  def register_device(self, body: EdgeDeviceCreate, **actor) -> EdgeDevice:
    tenant = self.db.query(Tenant).filter(
      Tenant.tenant_id == body.tenant_id,
      Tenant.status == "active",
    ).first()
    if not tenant:
      raise FleetError("Device tenant does not exist or is not active")
    center = self.db.query(Center).filter(
      Center.center_id == body.center_id,
      Center.tenant_id == body.tenant_id,
      Center.status == "active",
    ).first()
    if not center:
      raise FleetError("Device center does not belong to the selected active tenant")
    if self.db.query(EdgeDevice).filter(EdgeDevice.device_id == body.device_id).first():
      raise FleetError(f"Duplicate device: {body.device_id}")
    row = EdgeDevice(
      device_id=body.device_id,
      center_id=body.center_id,
      tenant_id=body.tenant_id,
      label=body.label,
      device_token_hash=_hash_token(body.device_token) if body.device_token else None,
      status="registered",
    )
    self.db.add(row)
    self.db.commit()
    self.db.refresh(row)
    self.audit.log(
      "fleet.device_registered",
      resource_type="edge_device",
      resource_id=body.device_id,
      **actor,
    )
    return row

  def list_devices(self, tenant_id: str | None = None, center_id: str | None = None) -> list[EdgeDevice]:
    q = self.db.query(EdgeDevice)
    if tenant_id:
      q = q.filter(EdgeDevice.tenant_id == tenant_id)
    if center_id:
      q = q.filter(EdgeDevice.center_id == center_id)
    return q.order_by(EdgeDevice.created_at.desc()).all()

  def create_release(self, body: FleetReleaseCreate, **actor) -> FleetModelRelease:
    rollout_pct = float(body.rollout_pct)
    if not rollout_pct.is_integer() or not 0.0 <= rollout_pct <= 100.0:
      raise FleetError("Release rollout percentage must be an integer between 0 and 100")
    if body.target_tenant_id:
      tenant = self.db.query(Tenant).filter(
        Tenant.tenant_id == body.target_tenant_id,
        Tenant.status == "active",
      ).first()
      if not tenant:
        raise FleetError("Release target tenant does not exist or is not active")
    bundle = build_locked_edge_bundle(
      model_version=body.model_version,
      settings=self.settings,
      run_benchmark=True,
    )
    release_id = f"REL-{uuid.uuid4().hex[:10].upper()}"
    bench = bundle.get("benchmark") or {}
    row = FleetModelRelease(
      release_id=release_id,
      model_version=body.model_version,
      onnx_path=bundle["onnx_path"],
      checksum_sha256=bundle["checksum_sha256"],
      signature=bundle["signature"],
      locked=True,
      status="published" if body.publish else "staged",
      min_latency_p95_ms=bench.get("p95_ms"),
      target_tenant_id=body.target_tenant_id,
      rollout_pct=body.rollout_pct,
      manifest_json=json.dumps(bundle, ensure_ascii=False),
      published_at=datetime.now(timezone.utc) if body.publish else None,
    )
    self.db.add(row)
    self.db.commit()
    self.db.refresh(row)
    self.audit.log(
      "fleet.release_created",
      resource_type="fleet_release",
      resource_id=release_id,
      model_version=body.model_version,
      detail={"publish": body.publish, "sla_ok": bundle.get("sla_ok")},
      **actor,
    )
    return row

  def publish_release(self, release_id: str, **actor) -> FleetModelRelease:
    row = self.db.query(FleetModelRelease).filter(FleetModelRelease.release_id == release_id).first()
    if not row:
      raise FleetError("Release not found")
    if row.target_tenant_id:
      tenant = self.db.query(Tenant).filter(
        Tenant.tenant_id == row.target_tenant_id,
        Tenant.status == "active",
      ).first()
      if not tenant:
        raise FleetError("Release target tenant does not exist or is not active")
    row.status = "published"
    row.published_at = datetime.now(timezone.utc)
    self.db.commit()
    self.db.refresh(row)
    self.audit.log(
      "fleet.release_published",
      resource_type="fleet_release",
      resource_id=release_id,
      model_version=row.model_version,
      **actor,
    )
    return row

  def get_manifest_for_device(self, device_id: str) -> FleetManifestResponse:
    device = self.db.query(EdgeDevice).filter(EdgeDevice.device_id == device_id).first()
    if not device:
      raise FleetError(f"Device not found: {device_id}")
    if device.status == "quarantined":
      raise FleetError("Quarantined device cannot receive model manifests")

    q = (
      self.db.query(FleetModelRelease)
      .filter(FleetModelRelease.status == "published")
      .order_by(FleetModelRelease.published_at.desc())
    )
    release = None
    for cand in q.all():
      if cand.target_tenant_id and cand.target_tenant_id != device.tenant_id:
        continue
      # rollout sticky by device_id hash
      bucket = int(hashlib.md5(device_id.encode()).hexdigest(), 16) % 100
      if bucket < int(cand.rollout_pct):
        release = cand
        break
    if not release:
      raise FleetError("There is no published release for this device")

    device.last_seen_at = datetime.now(timezone.utc)
    device.status = "online"
    self.db.commit()

    return FleetManifestResponse(
      model_version=release.model_version,
      release_id=release.release_id,
      checksum_sha256=release.checksum_sha256,
      signature=release.signature,
      download_path=release.onnx_path,
      locked=release.locked,
      latency_sla_ms=self.settings.edge_latency_sla_ms,
    )

  def ack_model_update(self, body: DeviceModelAck, **actor) -> EdgeDevice:
    device = self.db.query(EdgeDevice).filter(EdgeDevice.device_id == body.device_id).first()
    if not device:
      raise FleetError("Device not found")
    if device.status == "quarantined":
      raise FleetError("Quarantined device cannot acknowledge model updates")
    published_release = (
      self.db.query(FleetModelRelease)
      .filter(
        FleetModelRelease.model_version == body.model_version,
        FleetModelRelease.checksum_sha256 == body.checksum_sha256,
        FleetModelRelease.status == "published",
        or_(
          FleetModelRelease.target_tenant_id.is_(None),
          FleetModelRelease.target_tenant_id == device.tenant_id,
        ),
      )
      .first()
    )
    if not published_release:
      raise FleetError("Acknowledged model is not a published release for this device tenant")
    rollout_bucket = int(hashlib.md5(device.device_id.encode()).hexdigest(), 16) % 100
    if rollout_bucket >= int(published_release.rollout_pct):
      raise FleetError("Acknowledged model is outside this device's rollout allocation")
    device.model_version = body.model_version
    device.onnx_checksum = body.checksum_sha256
    device.last_latency_p95_ms = body.latency_p95_ms
    device.sla_ok = body.sla_ok
    device.last_seen_at = datetime.now(timezone.utc)
    device.status = "online" if body.sla_ok is not False else "quarantined"
    self.db.commit()
    self.db.refresh(device)
    self.audit.log(
      "fleet.model_acked",
      resource_type="edge_device",
      resource_id=body.device_id,
      model_version=body.model_version,
      detail={"sla_ok": body.sla_ok, "p95": body.latency_p95_ms},
      **actor,
    )
    return device

  def apply_model_to_local(self, download_path: str, target_onnx: str | None = None) -> dict:
    """Secure copy of the model from the release to the device ONNX path (for CLI/agent)."""
    src = Path(download_path)
    if not src.exists():
      raise FleetError(f"Model file not found: {src}")
    dest = Path(target_onnx or self.settings.onnx_model_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(src.read_bytes())
    # copy lockfile if present
    lock_src = src.parent / "model.lock.json"
    if lock_src.exists():
      (dest.parent / "model.lock.json").write_text(
        lock_src.read_text(encoding="utf-8"), encoding="utf-8"
      )
    meta_src = src.with_suffix(".onnx.json")
    if meta_src.exists():
      dest.with_suffix(".onnx.json").write_text(
        meta_src.read_text(encoding="utf-8"), encoding="utf-8"
      )
    return {"onnx_path": str(dest), "checksum": hashlib.sha256(dest.read_bytes()).hexdigest()[:32]}

  def to_device_response(self, row: EdgeDevice) -> EdgeDeviceResponse:
    return EdgeDeviceResponse(
      device_id=row.device_id,
      center_id=row.center_id,
      tenant_id=row.tenant_id,
      label=row.label,
      model_version=row.model_version,
      onnx_checksum=row.onnx_checksum,
      status=row.status,
      last_seen_at=row.last_seen_at,
      last_sync_at=row.last_sync_at,
      last_latency_p95_ms=row.last_latency_p95_ms,
      sla_ok=row.sla_ok,
      created_at=row.created_at,
    )

  def to_release_response(self, row: FleetModelRelease) -> FleetReleaseResponse:
    return FleetReleaseResponse(
      release_id=row.release_id,
      model_version=row.model_version,
      onnx_path=row.onnx_path,
      checksum_sha256=row.checksum_sha256,
      signature=row.signature,
      locked=row.locked,
      status=row.status,
      rollout_pct=row.rollout_pct,
      target_tenant_id=row.target_tenant_id,
      min_latency_p95_ms=row.min_latency_p95_ms,
      created_at=row.created_at,
      published_at=row.published_at,
    )
