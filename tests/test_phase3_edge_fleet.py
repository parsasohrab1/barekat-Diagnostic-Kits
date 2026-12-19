"""Phase 3 tests — edge sync, conflict, multi-tenant, bundle lock."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from parsel_diagnostics.core.database import Base
from parsel_diagnostics.edge.bundle import verify_bundle_signature
from parsel_diagnostics.edge.offline_store import OfflineStore
from parsel_diagnostics.schemas import (
  CenterCreate,
  ClinicalMetricsSchema,
  DiagnosisReport,
  EdgeDeviceCreate,
  SampleInput,
  TenantCreate,
)
from parsel_diagnostics.services.diagnosis_service import DiagnosisService
from parsel_diagnostics.services.fleet_service import FleetService
from parsel_diagnostics.services.tenant_service import TenantService


@pytest.fixture()
def db_session():
  engine = create_engine("sqlite:///:memory:")
  import parsel_diagnostics.models.audit  # noqa: F401
  import parsel_diagnostics.models.fleet  # noqa: F401
  import parsel_diagnostics.models.lis  # noqa: F401
  import parsel_diagnostics.models.quality  # noqa: F401
  import parsel_diagnostics.models.sample  # noqa: F401
  import parsel_diagnostics.models.user  # noqa: F401

  Base.metadata.create_all(engine)
  Session = sessionmaker(bind=engine)
  session = Session()
  try:
    yield session
  finally:
    session.close()


@pytest.fixture()
def offline_db(tmp_path: Path) -> OfflineStore:
  return OfflineStore(db_path=tmp_path / "offline.db")


def _report(sample_id: str = "S1", **kwargs) -> DiagnosisReport:
  data = dict(
    sample_id=sample_id,
    kit_type="qpcr",
    result="positive",
    confidence=0.9,
    qc_passed=True,
    recommendation="report",
    clinical_metrics=ClinicalMetricsSchema(primary_value=22.0, cutoff=30.0, unit="Ct"),
    model_version="v1",
  )
  data.update(kwargs)
  return DiagnosisReport(**data)


def test_offline_store_client_report_and_retry(offline_db: OfflineStore):
  offline_db.set_device_context(device_id="DEV-1", center_id="CTR-1", tenant_id="T-1")
  sample = SampleInput(sample_id="S-OFF-1", ct_value=22.0, quality_score=0.9)
  offline_db.enqueue_sample(sample)
  crid = offline_db.save_diagnosis(_report("S-OFF-1"))
  assert crid.startswith("CRPT-")
  pending = offline_db.list_pending_sync()
  assert len(pending) == 1
  assert pending[0]["client_report_id"] == crid
  assert pending[0]["report"]["device_id"] == "DEV-1"

  offline_db.mark_failed(crid, "network down")
  pending2 = offline_db.list_pending_sync()
  assert pending2[0]["sync_attempts"] >= 1

  offline_db.mark_synced("S-OFF-1", crid, resolution="accepted")
  assert offline_db.pending_sync_count() == 0


def test_sync_conflict_reject_duplicate(db_session):
  svc = DiagnosisService(db_session)
  report = _report("S-CONF", client_report_id="CRPT-SAME")
  first = svc.ingest_edge_report(
    report=report,
    client_report_id="CRPT-SAME",
    device_id="DEV-1",
    center_id="CTR-1",
    tenant_id="T-1",
    conflict_policy="reject_duplicate",
  )
  assert first["conflict"] is False
  assert first["resolution"] == "accepted"

  second = svc.ingest_edge_report(
    report=_report("S-CONF", client_report_id="CRPT-SAME", result="negative"),
    client_report_id="CRPT-SAME",
    conflict_policy="reject_duplicate",
  )
  assert second["conflict"] is True
  assert second["resolution"] == "rejected_duplicate"
  assert second["report_id"] == first["report_id"]


def test_sync_conflict_client_wins(db_session):
  svc = DiagnosisService(db_session)
  svc.ingest_edge_report(
    report=_report("S-CW", client_report_id="CRPT-CW", result="positive"),
    client_report_id="CRPT-CW",
  )
  updated = svc.ingest_edge_report(
    report=_report("S-CW", client_report_id="CRPT-CW", result="negative"),
    client_report_id="CRPT-CW",
    conflict_policy="client_wins",
  )
  assert updated["resolution"] == "client_wins"
  from parsel_diagnostics.models.sample import Diagnosis

  row = db_session.query(Diagnosis).filter(Diagnosis.client_report_id == "CRPT-CW").first()
  assert row is not None
  assert row.result == "negative"


def test_multi_tenant_aggregates(db_session):
  tenants = TenantService(db_session)
  tenants.create_tenant(TenantCreate(tenant_id="T1", name="Network A"))
  tenants.create_center(
    CenterCreate(center_id="C1", tenant_id="T1", name="Lab North", region="Tehran")
  )
  tenants.create_center(CenterCreate(center_id="C2", tenant_id="T1", name="Lab South"))

  from parsel_diagnostics.models.sample import Diagnosis, Sample

  db_session.add(Sample(sample_id="S1", kit_type="qpcr", center_id="C1", tenant_id="T1"))
  db_session.add(Sample(sample_id="S2", kit_type="qpcr", center_id="C1", tenant_id="T1"))
  db_session.add(
    Diagnosis(
      sample_id="S1",
      kit_type="qpcr",
      result="positive",
      confidence=0.9,
      center_id="C1",
      tenant_id="T1",
      qc_passed=True,
    )
  )
  db_session.add(
    Diagnosis(
      sample_id="S2",
      kit_type="qpcr",
      result="negative",
      confidence=0.8,
      center_id="C1",
      tenant_id="T1",
      qc_passed=False,
    )
  )
  db_session.commit()

  agg = tenants.center_aggregate("C1")
  assert agg.samples == 2
  assert agg.diagnoses == 2
  assert agg.positive == 1
  assert agg.qc_failures == 1

  tagg = tenants.tenant_aggregate("T1")
  assert tagg.centers == 2
  assert tagg.samples == 2
  assert tagg.positive_rate == 0.5


def test_fleet_device_register_and_manifest_empty(db_session):
  tenants = TenantService(db_session)
  tenants.create_tenant(TenantCreate(tenant_id="T1", name="Net"))
  tenants.create_center(CenterCreate(center_id="C1", tenant_id="T1", name="Lab"))
  fleet = FleetService(db_session)
  device = fleet.register_device(
    EdgeDeviceCreate(device_id="DEV-99", center_id="C1", tenant_id="T1", label="Kiosk A")
  )
  assert device.status == "registered"
  with pytest.raises(Exception):
    fleet.get_manifest_for_device("DEV-99")


def test_fleet_device_registration_rejects_cross_tenant_center(db_session):
  from parsel_diagnostics.services.fleet_service import FleetError

  tenants = TenantService(db_session)
  tenants.create_tenant(TenantCreate(tenant_id="T-A", name="Tenant A"))
  tenants.create_tenant(TenantCreate(tenant_id="T-B", name="Tenant B"))
  tenants.create_center(CenterCreate(center_id="C-A", tenant_id="T-A", name="Center A"))
  tenants.create_center(CenterCreate(center_id="C-B", tenant_id="T-B", name="Center B"))

  with pytest.raises(FleetError, match="does not belong"):
    FleetService(db_session).register_device(
      EdgeDeviceCreate(
        device_id="DEV-CROSS-TENANT",
        center_id="C-B",
        tenant_id="T-A",
        label="Invalid cross-tenant device",
      )
    )


def test_bundle_signature_roundtrip():
  from parsel_diagnostics.edge.bundle import _sign

  checksum = "abc123"
  secret = "edge-bundle-dev-secret"
  sig = _sign(checksum, secret)
  assert verify_bundle_signature(checksum, sig, secret)
  assert not verify_bundle_signature(checksum, "deadbeef", secret)


def test_edge_latency_config():
  from parsel_diagnostics.core.config import get_settings

  s = get_settings()
  assert s.edge_latency_sla_ms == 100.0
  assert s.edge_ort_intra_op_threads == 1


def test_fleet_tenant_users_cannot_override_device_scope(db_session):
  import uuid

  from fastapi import HTTPException

  from parsel_diagnostics.api.deps import CurrentUser
  from parsel_diagnostics.api.routes import fleet as fleet_routes
  from parsel_diagnostics.models.fleet import EdgeDevice
  from parsel_diagnostics.schemas import DeviceModelAck

  tenants = TenantService(db_session)
  tenants.create_tenant(TenantCreate(tenant_id="TENANT-A", name="Tenant A"))
  tenants.create_tenant(TenantCreate(tenant_id="TENANT-B", name="Tenant B"))
  tenants.create_center(CenterCreate(center_id="CENTER-A", tenant_id="TENANT-A", name="Center A"))
  tenants.create_center(CenterCreate(center_id="CENTER-B", tenant_id="TENANT-B", name="Center B"))
  db_session.add_all([
    EdgeDevice(device_id="DEVICE-A", tenant_id="TENANT-A", center_id="CENTER-A", status="registered"),
    EdgeDevice(device_id="DEVICE-B", tenant_id="TENANT-B", center_id="CENTER-B", status="registered"),
  ])
  db_session.commit()
  tenant_user = CurrentUser(
    id=uuid.uuid4(),
    email="operator@tenant-a.test",
    role="operator",
    full_name="Tenant A Operator",
    tenant_id="TENANT-A",
    center_id="CENTER-A",
  )

  visible = fleet_routes.list_devices(
    tenant_id="TENANT-B",
    center_id="CENTER-B",
    db=db_session,
    user=tenant_user,
  )
  assert [row.device_id for row in visible] == ["DEVICE-A"]

  with pytest.raises(HTTPException) as manifest_error:
    fleet_routes.get_manifest("DEVICE-B", db_session, tenant_user)
  assert manifest_error.value.status_code == 404

  with pytest.raises(HTTPException) as ack_error:
    fleet_routes.ack_update(
      DeviceModelAck(
        device_id="DEVICE-B",
        model_version="v1",
        checksum_sha256="0" * 64,
      ),
      db_session,
      tenant_user,
    )
  assert ack_error.value.status_code == 404


def test_fleet_tenant_user_cannot_download_another_tenants_release(db_session, tmp_path, monkeypatch):
  import uuid
  from types import SimpleNamespace

  from fastapi import HTTPException

  from parsel_diagnostics.api.deps import CurrentUser
  from parsel_diagnostics.api.routes import fleet as fleet_routes
  from parsel_diagnostics.models.fleet import FleetModelRelease

  bundle_root = tmp_path / "bundles"
  bundle_root.mkdir()
  model_path = bundle_root / "tenant-b.onnx"
  model_path.write_bytes(b"tenant-b-model")
  db_session.add(FleetModelRelease(
    release_id="REL-TENANT-B",
    model_version="v1",
    onnx_path=str(model_path),
    checksum_sha256="0" * 64,
    status="published",
    target_tenant_id="TENANT-B",
    rollout_pct=100,
  ))
  db_session.commit()
  monkeypatch.setattr(
    fleet_routes,
    "get_settings",
    lambda: SimpleNamespace(edge_bundle_dir=str(bundle_root)),
  )
  tenant_user = CurrentUser(
    id=uuid.uuid4(),
    email="operator@tenant-a.test",
    role="operator",
    full_name="Tenant A Operator",
    tenant_id="TENANT-A",
    center_id="CENTER-A",
  )

  with pytest.raises(HTTPException) as download_error:
    fleet_routes.download_model(str(model_path), db_session, tenant_user)
  assert download_error.value.status_code == 404


def test_fleet_release_rejects_unknown_target_tenant_and_out_of_range_rollout(db_session):
  from pydantic import ValidationError

  from parsel_diagnostics.services.fleet_service import FleetError

  with pytest.raises(ValidationError):
    from parsel_diagnostics.schemas import FleetReleaseCreate
    FleetReleaseCreate(model_version="v1", rollout_pct=101)
  with pytest.raises(ValidationError):
    FleetReleaseCreate(model_version="v1", rollout_pct=0.5)

  with pytest.raises(ValidationError):
    FleetReleaseCreate(model_version="v1", rollout_pct=float("nan"))

  from parsel_diagnostics.schemas import DeviceModelAck
  with pytest.raises(ValidationError):
    DeviceModelAck(
      device_id="DEVICE-A",
      model_version="v1",
      checksum_sha256="a" * 64,
      latency_p95_ms=-1,
    )

  with pytest.raises(FleetError, match="target tenant"):
    FleetService(db_session).create_release(
      FleetReleaseCreate(
        model_version="v1",
        target_tenant_id="TENANT-DOES-NOT-EXIST",
      )
    )


def test_fleet_ack_requires_a_published_release_for_the_device_tenant(db_session):

  from parsel_diagnostics.models.fleet import EdgeDevice, FleetModelRelease
  from parsel_diagnostics.schemas import DeviceModelAck
  from parsel_diagnostics.services.fleet_service import FleetError

  tenants = TenantService(db_session)
  tenants.create_tenant(TenantCreate(tenant_id="TENANT-A", name="Tenant A"))
  tenants.create_tenant(TenantCreate(tenant_id="TENANT-B", name="Tenant B"))
  tenants.create_center(CenterCreate(center_id="CENTER-A", tenant_id="TENANT-A", name="Center A"))
  db_session.add(EdgeDevice(
    device_id="DEVICE-A",
    tenant_id="TENANT-A",
    center_id="CENTER-A",
    status="registered",
  ))
  db_session.add(FleetModelRelease(
    release_id="REL-TENANT-B",
    model_version="v1",
    onnx_path="bundles/tenant-b.onnx",
    checksum_sha256="a" * 64,
    locked=True,
    status="published",
    target_tenant_id="TENANT-B",
    rollout_pct=100,
  ))
  db_session.commit()
  service = FleetService(db_session)

  with pytest.raises(FleetError, match="published release"):
    service.ack_model_update(DeviceModelAck(
      device_id="DEVICE-A",
      model_version="v1",
      checksum_sha256="a" * 64,
    ))

  with pytest.raises(FleetError, match="published release"):
    service.ack_model_update(DeviceModelAck(
      device_id="DEVICE-A",
      model_version="v1",
      checksum_sha256="b" * 64,
    ))

  db_session.add(FleetModelRelease(
    release_id="REL-TENANT-A-ZERO",
    model_version="v0",
    onnx_path="bundles/tenant-a-v0.onnx",
    checksum_sha256="c" * 64,
    locked=True,
    status="published",
    target_tenant_id="TENANT-A",
    rollout_pct=0,
  ))
  db_session.commit()
  with pytest.raises(FleetError, match="rollout allocation"):
    service.ack_model_update(DeviceModelAck(
      device_id="DEVICE-A",
      model_version="v0",
      checksum_sha256="c" * 64,
    ))

  db_session.add(FleetModelRelease(
    release_id="REL-TENANT-A",
    model_version="v1",
    onnx_path="bundles/tenant-a.onnx",
    checksum_sha256="b" * 64,
    locked=True,
    status="published",
    target_tenant_id="TENANT-A",
    rollout_pct=100,
  ))
  db_session.commit()

  updated = service.ack_model_update(DeviceModelAck(
    device_id="DEVICE-A",
    model_version="v1",
    checksum_sha256="b" * 64,
    latency_p95_ms=25.0,
    sla_ok=True,
  ))
  assert updated.model_version == "v1"
  assert updated.onnx_checksum == "b" * 64


def test_quarantined_fleet_device_cannot_receive_or_ack_model(db_session):
  from parsel_diagnostics.models.fleet import EdgeDevice, FleetModelRelease
  from parsel_diagnostics.schemas import DeviceModelAck
  from parsel_diagnostics.services.fleet_service import FleetError

  tenants = TenantService(db_session)
  tenants.create_tenant(TenantCreate(tenant_id="TENANT-Q", name="Tenant Q"))
  tenants.create_center(CenterCreate(center_id="CENTER-Q", tenant_id="TENANT-Q", name="Center Q"))
  db_session.add(EdgeDevice(
    device_id="DEVICE-QUARANTINED",
    tenant_id="TENANT-Q",
    center_id="CENTER-Q",
    status="quarantined",
  ))
  db_session.add(FleetModelRelease(
    release_id="REL-TENANT-Q",
    model_version="v1",
    onnx_path="bundles/tenant-q.onnx",
    checksum_sha256="d" * 64,
    locked=True,
    status="published",
    target_tenant_id="TENANT-Q",
    rollout_pct=100,
  ))
  db_session.commit()
  service = FleetService(db_session)

  with pytest.raises(FleetError, match="Quarantined"):
    service.get_manifest_for_device("DEVICE-QUARANTINED")

  with pytest.raises(FleetError, match="Quarantined"):
    service.ack_model_update(DeviceModelAck(
      device_id="DEVICE-QUARANTINED",
      model_version="v1",
      checksum_sha256="d" * 64,
    ))
