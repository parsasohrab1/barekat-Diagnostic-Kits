"""Tenant isolation regression tests for sample retrieval and creation."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from parsel_diagnostics.core.database import Base
from parsel_diagnostics.models.fleet import Center, EdgeDevice, Tenant
from parsel_diagnostics.models.sample import KitCalibration, Sample
from parsel_diagnostics.models.user import User  # noqa: F401
from parsel_diagnostics.services.sample_service import SampleService


def _session():
  engine = create_engine("sqlite:///:memory:")
  Base.metadata.create_all(engine)
  return sessionmaker(bind=engine)()


def test_sample_list_and_get_are_scoped_to_tenant_and_center():
  db = _session()
  db.add_all([
    Tenant(tenant_id="tenant-a", name="Tenant A"),
    Tenant(tenant_id="tenant-b", name="Tenant B"),
    Center(center_id="center-a1", tenant_id="tenant-a", name="Center A1"),
    Center(center_id="center-a2", tenant_id="tenant-a", name="Center A2"),
    Center(center_id="center-b1", tenant_id="tenant-b", name="Center B1"),
  ])
  db.flush()
  db.add_all([
    Sample(sample_id="sample-a1", tenant_id="tenant-a", center_id="center-a1", kit_type="qpcr", status="pending"),
    Sample(sample_id="sample-a2", tenant_id="tenant-a", center_id="center-a2", kit_type="qpcr", status="pending"),
    Sample(sample_id="sample-b1", tenant_id="tenant-b", center_id="center-b1", kit_type="qpcr", status="pending"),
  ])
  db.commit()

  service = SampleService(db, storage=object())
  tenant_a = service.list_samples(tenant_id="tenant-a")
  center_a1 = service.list_samples(tenant_id="tenant-a", center_id="center-a1")

  assert {sample.sample_id for sample in tenant_a} == {"sample-a1", "sample-a2"}
  assert {sample.sample_id for sample in center_a1} == {"sample-a1"}
  assert service.get_sample("sample-b1", tenant_id="tenant-a") is None
  assert service.get_sample("sample-a2", tenant_id="tenant-a", center_id="center-a1") is None
  assert service.get_sample("sample-a1", tenant_id="tenant-a", center_id="center-a1") is not None
  db.close()


def test_sample_creation_uses_authenticated_tenant_not_request_tenant(monkeypatch):
  import parsel_diagnostics.services.sample_service as sample_module
  from parsel_diagnostics.schemas import SampleInput

  class Adapter:
    def extract_features(self, raw_data):
      return {"ct_value": 21.5}

  db = _session()
  db.add(Tenant(tenant_id="tenant-a", name="Tenant A"))
  db.add(Center(center_id="center-a1", tenant_id="tenant-a", name="Center A1"))
  db.commit()
  monkeypatch.setattr(sample_module, "get_kit_adapter", lambda _kit: Adapter())

  payload = SampleInput(
    sample_id="new-sample",
    tenant_id="tenant-b",
    center_id="center-b1",
    kit_type="qpcr",
  )
  record = SampleService(db, storage=object()).create_sample(
    payload,
    tenant_id="tenant-a",
    center_id="center-a1",
  )

  assert record.tenant_id == "tenant-a"
  assert record.center_id == "center-a1"
  db.close()

def test_platform_admin_gate_rejects_tenant_admin():
  import asyncio
  import uuid

  import pytest
  from fastapi import HTTPException

  from parsel_diagnostics.api.deps import CurrentUser, require_platform_admin

  tenant_admin = CurrentUser(
    id=uuid.uuid4(),
    email="tenant-admin@example.test",
    role="admin",
    full_name="Tenant Admin",
    tenant_id="tenant-a",
    is_platform_admin=False,
  )
  with pytest.raises(HTTPException) as exc:
    asyncio.run(require_platform_admin()(user=tenant_admin))
  assert exc.value.status_code == 403


def test_user_creation_rejects_center_from_another_tenant():
  import pytest

  from parsel_diagnostics.services.audit_service import AuthService

  db = _session()
  db.add_all([
    Tenant(tenant_id="tenant-a", name="Tenant A"),
    Tenant(tenant_id="tenant-b", name="Tenant B"),
    Center(center_id="center-b1", tenant_id="tenant-b", name="Center B1"),
  ])
  db.commit()

  with pytest.raises(ValueError, match="Center does not belong"):
    AuthService(db).create_user(
      email="operator@example.test",
      password="Strong-Test-Password-2026!",
      full_name="Operator",
      tenant_id="tenant-a",
      center_id="center-b1",
    )
  db.close()

def test_unscoped_operational_routers_are_platform_admin_only_in_production(monkeypatch):
  import uuid
  from types import SimpleNamespace

  from fastapi.testclient import TestClient

  from parsel_diagnostics.api.deps import CurrentUser, get_current_user
  from parsel_diagnostics.api.main import create_app
  from parsel_diagnostics.core.database import get_db

  settings = SimpleNamespace(
    app_env="production",
    debug=False,
    api_prefix="/api/v1",
    legacy_diagnostic_api_enabled=False,
    legacy_dss_api_enabled=False,
  )
  monkeypatch.setattr("parsel_diagnostics.api.main.get_settings", lambda: settings)
  app = create_app()
  app.dependency_overrides[get_current_user] = lambda: CurrentUser(
    id=uuid.uuid4(),
    email="tenant-admin@example.test",
    role="admin",
    full_name="Tenant Admin",
    tenant_id="tenant-a",
    is_platform_admin=False,
  )
  app.dependency_overrides[get_db] = lambda: None

  response = TestClient(app).get("/api/v1/batches/")
  assert response.status_code == 403


def test_qpcr_import_rejects_devices_outside_tenant_or_center():
  import uuid

  import pytest
  from fastapi import HTTPException

  from parsel_diagnostics.api.deps import CurrentUser
  from parsel_diagnostics.api.routes.import_qpcr import validate_import_devices

  db = _session()
  db.add_all([
    Tenant(tenant_id="tenant-a", name="Tenant A"),
    Tenant(tenant_id="tenant-b", name="Tenant B"),
    Center(center_id="center-a1", tenant_id="tenant-a", name="Center A1"),
    Center(center_id="center-a2", tenant_id="tenant-a", name="Center A2"),
    Center(center_id="center-b1", tenant_id="tenant-b", name="Center B1"),
    EdgeDevice(device_id="device-a1", tenant_id="tenant-a", center_id="center-a1"),
    EdgeDevice(device_id="device-a2", tenant_id="tenant-a", center_id="center-a2"),
    EdgeDevice(device_id="device-b1", tenant_id="tenant-b", center_id="center-b1"),
  ])
  db.commit()

  tenant_admin = CurrentUser(
    id=uuid.uuid4(),
    email="tenant-admin@example.test",
    role="admin",
    full_name="Tenant Admin",
    tenant_id="tenant-a",
  )
  center_operator = CurrentUser(
    id=uuid.uuid4(),
    email="center-operator@example.test",
    role="operator",
    full_name="Center Operator",
    tenant_id="tenant-a",
    center_id="center-a1",
  )

  validate_import_devices(db, tenant_admin, {"device-a1", "device-a2"})
  with pytest.raises(HTTPException) as cross_tenant:
    validate_import_devices(db, tenant_admin, {"device-b1"})
  assert cross_tenant.value.status_code == 404

  with pytest.raises(HTTPException) as cross_center:
    validate_import_devices(db, center_operator, {"device-a2"})
  assert cross_center.value.status_code == 404
  db.close()


def test_sample_creation_rejects_device_from_another_tenant(monkeypatch):
  import pytest

  from parsel_diagnostics.schemas import SampleInput
  import parsel_diagnostics.services.sample_service as sample_module

  class Adapter:
    def extract_features(self, raw_data):
      return {"ct_value": 21.5}

  db = _session()
  db.add_all([
    Tenant(tenant_id="tenant-a", name="Tenant A"),
    Tenant(tenant_id="tenant-b", name="Tenant B"),
    Center(center_id="center-a1", tenant_id="tenant-a", name="Center A1"),
    Center(center_id="center-b1", tenant_id="tenant-b", name="Center B1"),
    EdgeDevice(device_id="device-b1", tenant_id="tenant-b", center_id="center-b1"),
  ])
  db.commit()
  monkeypatch.setattr(sample_module, "get_kit_adapter", lambda _kit: Adapter())

  payload = SampleInput(
    sample_id="new-sample-cross-tenant-device",
    kit_type="qpcr",
    device_id="device-b1",
  )
  with pytest.raises(ValueError, match="authenticated tenant/center"):
    SampleService(db, storage=object()).create_sample(
      payload,
      tenant_id="tenant-a",
      center_id="center-a1",
    )
  db.close()

def test_sample_creation_rejects_calibration_lot_from_another_tenant(monkeypatch):
  import pytest

  import parsel_diagnostics.services.sample_service as sample_module
  from parsel_diagnostics.schemas import SampleInput

  class Adapter:
    def extract_features(self, raw_data):
      return {"ct_value": 21.5}

  db = _session()
  db.add_all([
    Tenant(tenant_id="tenant-a", name="Tenant A"),
    Tenant(tenant_id="tenant-b", name="Tenant B"),
    KitCalibration(
      lot_number="LOT-B",
      tenant_id="tenant-b",
      kit_type="qpcr",
    ),
  ])
  db.commit()
  monkeypatch.setattr(sample_module, "get_kit_adapter", lambda _kit: Adapter())

  payload = SampleInput(
    sample_id="sample-cross-tenant-calibration",
    kit_type="qpcr",
    calibration_lot="LOT-B",
  )
  with pytest.raises(ValueError, match="Calibration lot is not available"):
    SampleService(db, storage=object()).create_sample(
      payload,
      tenant_id="tenant-a",
    )
  db.close()


def test_tenant_scoped_sample_cannot_attach_unscoped_batch():
  import pytest

  from parsel_diagnostics.schemas import SampleInput

  db = _session()
  db.add(Tenant(tenant_id="tenant-a", name="Tenant A"))
  db.commit()
  payload = SampleInput(
    sample_id="sample-unscoped-batch",
    kit_type="qpcr",
    batch_id="batch-other-tenant",
  )
  with pytest.raises(ValueError, match="Batch association is unavailable"):
    SampleService(db, storage=object()).create_sample(
      payload,
      tenant_id="tenant-a",
    )
  db.close()


def test_calibration_read_is_scoped_to_authenticated_tenant_and_center():
  import uuid

  import pytest
  from fastapi import HTTPException

  from parsel_diagnostics.api.deps import CurrentUser
  from parsel_diagnostics.api.routes.calibration import get_calibration

  db = _session()
  db.add_all([
    Tenant(tenant_id="tenant-a", name="Tenant A"),
    Tenant(tenant_id="tenant-b", name="Tenant B"),
    Center(center_id="center-a1", tenant_id="tenant-a", name="Center A1"),
    Center(center_id="center-a2", tenant_id="tenant-a", name="Center A2"),
    KitCalibration(lot_number="LOT-A1", tenant_id="tenant-a", center_id="center-a1", kit_type="qpcr"),
    KitCalibration(lot_number="LOT-A2", tenant_id="tenant-a", center_id="center-a2", kit_type="qpcr"),
    KitCalibration(lot_number="LOT-B1", tenant_id="tenant-b", kit_type="qpcr"),
  ])
  db.commit()
  center_operator = CurrentUser(
    id=uuid.uuid4(),
    email="center-operator@example.test",
    role="admin",
    full_name="Center Operator",
    tenant_id="tenant-a",
    center_id="center-a1",
  )

  assert get_calibration("LOT-A1", db, center_operator).lot_number == "LOT-A1"
  with pytest.raises(HTTPException) as other_center:
    get_calibration("LOT-A2", db, center_operator)
  with pytest.raises(HTTPException) as other_tenant:
    get_calibration("LOT-B1", db, center_operator)

  assert other_center.value.status_code == 404
  assert other_tenant.value.status_code == 404
  db.close()
