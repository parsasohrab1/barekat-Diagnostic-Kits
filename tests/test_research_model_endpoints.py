"""HTTP-level tests for the authenticated research-only inference endpoints."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pandas as pd
from fastapi.testclient import TestClient

from parsel_diagnostics.api.deps import CurrentUser, get_current_user
from parsel_diagnostics.api.main import create_app
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.api.routes import research_models


class _AuditRecorder:
    events: list[tuple[str, dict]] = []

    def __init__(self, _db):
        pass

    def log(self, event, **kwargs):
        self.events.append((event, kwargs))


class _StorageRecorder:
    uploads: list[dict] = []

    def upload_bytes(self, data, object_key, content_type):
        self.uploads.append(
            {"data": data, "object_key": object_key, "content_type": content_type}
        )
        return f"s3://research-test/{object_key}"


def _client(monkeypatch, tmp_path, *, role="admin", upload_limit=1024 * 1024):
    model_root = tmp_path / "models"
    (model_root / "qpcr_curve").mkdir(parents=True)
    (model_root / "hiv_standard").mkdir(parents=True)
    qpcr_manifest = model_root / "qpcr_curve" / "manifest.json"
    hiv_manifest = model_root / "hiv_standard" / "manifest.json"
    qpcr_manifest.write_text("{}", encoding="utf-8")
    hiv_manifest.write_text("{}", encoding="utf-8")

    settings = SimpleNamespace(
        app_env="development",
        debug=False,
        api_prefix="/api/v1",
        legacy_diagnostic_api_enabled=True,
        legacy_dss_api_enabled=True,
        model_path=str(model_root),
        qpcr_curve_manifest_path=str(qpcr_manifest),
        hiv_standard_manifest_path=str(hiv_manifest),
        qpcr_max_upload_bytes=upload_limit,
    )
    monkeypatch.setattr("parsel_diagnostics.api.main.get_settings", lambda: settings)
    monkeypatch.setattr(research_models, "get_settings", lambda: settings)

    user = CurrentUser(
        id=uuid.uuid4(),
        email="research-operator@example.test",
        role=role,
        full_name="Research Operator",
        tenant_id="tenant-test",
        is_platform_admin=False,
    )
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: None
    _AuditRecorder.events = []
    _StorageRecorder.uploads = []
    monkeypatch.setattr(research_models, "AuditTrailService", _AuditRecorder)
    monkeypatch.setattr(research_models, "StorageService", _StorageRecorder)
    return TestClient(app)


def _qpcr_csv() -> bytes:
    cycles = ",".join(f"Cyc{i}" for i in range(1, 41))
    values = ",".join(str(i) for i in range(1, 41))
    return f"card,dye,position,{cycles}\nCARD-1,FAM,A1,{values}\n".encode("utf-8")


def test_qpcr_research_endpoint_accepts_upload_archives_source_and_records_audit(
    tmp_path,
    monkeypatch,
):
    class FakePredictor:
        preprocessing_version = "qpcr-curve-min-shift-plus-one-v1"
        classifier_sha256 = "a" * 64
        ct_regressor_sha256 = "b" * 64

        def predict(self, frame):
            assert len(frame) == 1
            return pd.DataFrame(
                [{
                    "amplification_probability": 0.97,
                    "amplification_detected": True,
                    "predicted_ct": 24.1,
                    "ct_estimate_status": "exploratory_not_validated",
                    "ct_use_permitted": False,
                    "preprocessing_version": self.preprocessing_version,
                    "intended_use": "research_only_qpcr_amplification_curve_analysis",
                }]
            )

    monkeypatch.setattr(
        research_models.QPCRCurvePredictor,
        "from_manifest",
        lambda _path: FakePredictor(),
    )
    client = _client(monkeypatch, tmp_path)
    source = _qpcr_csv()

    response = client.post(
        "/api/v1/research-models/qpcr-curve",
        files={"file": ("curves.csv", source, "text/csv")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["module"] == "QPCR-CURVE"
    assert payload["research_only"] is True
    assert payload["diagnostic_use_permitted"] is False
    assert payload["ct_use_permitted"] is False
    assert payload["rows"][0]["predicted_ct"] == 24.1
    assert _StorageRecorder.uploads[0]["data"] == source
    assert _StorageRecorder.uploads[0]["object_key"].startswith("research-inference/qpcr-curve/")
    assert _AuditRecorder.events[0][0] == "research.qpcr_curve_inferred"
    detail = _AuditRecorder.events[0][1]["detail"]
    assert detail["module_id"] == "QPCR-CURVE"
    assert detail["raw_file_uri"].startswith("s3://research-test/research-inference/qpcr-curve/")
    assert detail["file_size_bytes"] == len(source)


def test_hiv_dilution_endpoint_accepts_standard_rows_archives_source_and_records_audit(
    tmp_path,
    monkeypatch,
):
    class FakePredictor:
        preprocessing_version = "hiv-standard-median-impute-indicator-v1"
        model_sha256 = "c" * 64

        def predict(self, frame):
            assert frame["type"].tolist() == ["std"]
            return pd.DataFrame(
                [{
                    "serial": "STD-001",
                    "run": "RUN-01",
                    "predicted_log10_conc": -2.5,
                    "model_sha256": self.model_sha256,
                    "preprocessing_version": self.preprocessing_version,
                    "intended_use": "research_only_hiv_standard_dilution",
                }]
            )

    monkeypatch.setattr(
        research_models.HIVStandardPredictor,
        "from_manifest",
        lambda _path: FakePredictor(),
    )
    client = _client(monkeypatch, tmp_path)
    source = (
        "type,serial,run,cq_HIV,mr_HIV,fcna_HIV,cq_IC,mr_IC,fcna_IC\n"
        "std,STD-001,RUN-01,28.1,0.92,1.1,24.3,0.88,0.9\n"
    ).encode("utf-8")

    response = client.post(
        "/api/v1/research-models/hiv-dilution",
        files={"file": ("standards.csv", source, "text/csv")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["module"] == "HIV-DILUTION"
    assert payload["diagnostic_use_permitted"] is False
    assert payload["rows"][0]["predicted_log10_conc"] == -2.5
    assert "ct_use_permitted" not in payload
    assert _StorageRecorder.uploads[0]["data"] == source
    assert _StorageRecorder.uploads[0]["object_key"].startswith("research-inference/hiv-dilution/")
    assert _AuditRecorder.events[0][0] == "research.hiv_standard_inferred"
    detail = _AuditRecorder.events[0][1]["detail"]
    assert detail["module_id"] == "HIV-DILUTION"
    assert detail["raw_file_uri"].startswith("s3://research-test/research-inference/hiv-dilution/")
    assert detail["file_size_bytes"] == len(source)


def test_research_inference_endpoint_rejects_user_without_ml_permission(
    tmp_path,
    monkeypatch,
):
    client = _client(monkeypatch, tmp_path, role="operator")

    response = client.post(
        "/api/v1/research-models/qpcr-curve",
        files={"file": ("curves.csv", _qpcr_csv(), "text/csv")},
    )

    assert response.status_code == 403
    assert "ml:manage" in response.json()["detail"]
    assert _StorageRecorder.uploads == []


def test_research_inference_endpoint_rejects_oversized_upload_before_model_load(
    tmp_path,
    monkeypatch,
):
    client = _client(monkeypatch, tmp_path, upload_limit=16)

    response = client.post(
        "/api/v1/research-models/qpcr-curve",
        files={"file": ("curves.csv", _qpcr_csv(), "text/csv")},
    )

    assert response.status_code == 413
    assert _AuditRecorder.events == []
    assert _StorageRecorder.uploads == []


def test_research_inference_fails_closed_when_raw_archive_is_unavailable(
    tmp_path,
    monkeypatch,
):
    class FakePredictor:
        preprocessing_version = "qpcr-curve-min-shift-plus-one-v1"
        classifier_sha256 = "a" * 64
        ct_regressor_sha256 = "b" * 64

        def predict(self, frame):
            return pd.DataFrame([{"amplification_detected": True}])

    class BrokenStorage:
        def upload_bytes(self, *_args, **_kwargs):
            raise RuntimeError("object storage unavailable")

    monkeypatch.setattr(
        research_models.QPCRCurvePredictor,
        "from_manifest",
        lambda _path: FakePredictor(),
    )
    client = _client(monkeypatch, tmp_path)
    monkeypatch.setattr(research_models, "StorageService", BrokenStorage)

    response = client.post(
        "/api/v1/research-models/qpcr-curve",
        files={"file": ("curves.csv", _qpcr_csv(), "text/csv")},
    )

    assert response.status_code == 503
    assert "archive is unavailable" in response.json()["detail"]
    assert _AuditRecorder.events == []
