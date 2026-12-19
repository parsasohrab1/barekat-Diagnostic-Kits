"""API tests for the non-inference QuantStudio import preview."""

import uuid
from types import SimpleNamespace

from fastapi.testclient import TestClient

from parsel_diagnostics.api.deps import CurrentUser, get_current_user
from parsel_diagnostics.api.main import create_app
from parsel_diagnostics.api.routes import import_qpcr
from parsel_diagnostics.core.database import get_db


class _StorageRecorder:
    uploads: list[dict] = []
    fail = False

    def upload_bytes(self, data, object_key, content_type):
        if self.fail:
            raise RuntimeError("storage unavailable")
        self.uploads.append(
            {"data": data, "object_key": object_key, "content_type": content_type}
        )
        return f"s3://test-bucket/{object_key}"


class _AuditRecorder:
    events: list[tuple[str, dict]] = []

    def __init__(self, _db):
        pass

    def log(self, event, **kwargs):
        self.events.append((event, kwargs))


def _quantstudio_text() -> str:
    return (
        "* Instrument Type = QuantStudio 5\n"
        "* Instrument Serial Number = QS5-DEMO-001\n"
        "* Passive Reference = ROX\n"
        "* Experiment Name = Preview Demo\n"
        "Sample Setup Data\n"
        "Well\tSample Name\tTarget Name\tTask\tReporter\n"
        "1\tDEMO-SAMPLE-01\tTARGET-A\tUNKNOWN\tFAM\n"
        "2\tDEMO-SAMPLE-02\tTARGET-A\tUNKNOWN\tFAM\n"
        "\n"
        "Raw data\n"
        "Well\tCycle\tFAM\tROX\n"
        "1\t1\t100.0\t20.0\n"
        "1\t2\t105.0\t20.5\n"
        "2\t1\t80.0\t18.0\n"
        "\n"
        "Amplification data\n"
        "Well\tCycle\tTarget Name\tRn\tDelta Rn\n"
        "1\t1\tTARGET-A\t0.12\t\n"
        "1\t2\tTARGET-A\t0.18\t0.04\n"
        "2\t1\tTARGET-A\t0.09\t0.01\n"
        "\n"
        "Results Data\n"
        "Well\tSample Name\tTarget Name\tCt\tAmp Status\n"
        "1\tDEMO-SAMPLE-01\tTARGET-A\t35.2\tAMP\n"
        "2\tDEMO-SAMPLE-02\tTARGET-A\tundetermined\tNO_AMP\n"
    )


def _client(monkeypatch, *, max_upload_bytes=1_000_000):
    settings = SimpleNamespace(
        app_env="development",
        debug=False,
        api_prefix="/api/v1",
        legacy_diagnostic_api_enabled=True,
        legacy_dss_api_enabled=True,
        qpcr_max_upload_bytes=max_upload_bytes,
    )
    import parsel_diagnostics.api.main as main_module

    monkeypatch.setattr(main_module, "get_settings", lambda: settings)
    monkeypatch.setattr(import_qpcr, "get_settings", lambda: settings)
    monkeypatch.setattr(import_qpcr, "StorageService", _StorageRecorder)
    monkeypatch.setattr(import_qpcr, "AuditTrailService", _AuditRecorder)

    _StorageRecorder.uploads = []
    _StorageRecorder.fail = False
    _AuditRecorder.events = []

    user = CurrentUser(
        id=uuid.uuid4(),
        email="quantstudio-preview@example.test",
        role="admin",
        full_name="QuantStudio Preview Test",
        tenant_id="quantstudio-preview",
        is_platform_admin=False,
    )
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_quantstudio_preview_archives_exact_file_and_returns_metadata_only(monkeypatch):
    content = _quantstudio_text().encode("utf-8")
    with _client(monkeypatch) as client:
        response = client.post(
            "/api/v1/import/quantstudio/preview",
            files={"file": ("run.txt", content, "text/plain")},
        )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["preview_only"] is True
    assert payload["diagnostic_use_permitted"] is False
    assert payload["signal_compatibility_status"] == "not_established"
    assert payload["instrument_model"] == "QuantStudio 5"
    assert payload["instrument_serial"] == "QS5-DEMO-001"
    assert payload["experiment_name"] == "Preview Demo"
    assert payload["passive_reference_dye"] == "ROX"
    assert payload["raw_rows"] == 3
    assert payload["raw_wells"] == 2
    assert payload["raw_cycles"] == 2
    assert payload["raw_cycle_min"] == 1
    assert payload["raw_cycle_max"] == 2
    assert payload["raw_wells_with_inconsistent_cycle_sets"] == 1
    assert payload["raw_measurement_columns"] == ["FAM", "ROX"]
    assert payload["sample_setup_rows"] == 2
    assert payload["amplification_rows"] == 3
    assert payload["amplification_wells"] == 2
    assert payload["amplification_targets"] == ["TARGET-A"]
    assert payload["amplification_measurement_columns"] == ["Rn", "Delta Rn"]
    assert payload["results_rows"] == 2
    assert "DEMO-SAMPLE-01" not in response.text
    assert "100.0" not in response.text

    assert len(_StorageRecorder.uploads) == 1
    assert _StorageRecorder.uploads[0]["data"] == content
    assert _StorageRecorder.uploads[0]["content_type"] == "text/plain"
    assert _StorageRecorder.uploads[0]["object_key"].endswith(".txt")
    assert len(_AuditRecorder.events) == 1
    event, details = _AuditRecorder.events[0]
    assert event == "qpcr.quantstudio_previewed"
    assert details["detail"]["file_sha256"] == payload["source_sha256"]
    assert details["detail"]["signal_compatibility_status"] == "not_established"
    assert details["detail"]["diagnostic_use_permitted"] is False


def test_quantstudio_preview_rejects_unsupported_summary_only_file(monkeypatch):
    content = (
        b"* Instrument Type = QuantStudio 5\n"
        b"Results Data\n"
        b"Well\tCt\n"
        b"1\t25.4\n"
    )
    with _client(monkeypatch) as client:
        response = client.post(
            "/api/v1/import/quantstudio/preview",
            files={"file": ("summary.txt", content, "text/plain")},
        )

    assert response.status_code == 400
    assert "Raw data or Amplification data" in response.json()["detail"]
    assert _StorageRecorder.uploads == []
    assert _AuditRecorder.events == []


def test_quantstudio_preview_rejects_oversized_upload(monkeypatch):
    content = _quantstudio_text().encode("utf-8")
    with _client(monkeypatch, max_upload_bytes=10) as client:
        response = client.post(
            "/api/v1/import/quantstudio/preview",
            files={"file": ("run.txt", content, "text/plain")},
        )

    assert response.status_code == 413
    assert _StorageRecorder.uploads == []
    assert _AuditRecorder.events == []


def test_quantstudio_preview_fails_closed_when_source_archive_fails(monkeypatch):
    content = _quantstudio_text().encode("utf-8")
    _StorageRecorder.fail = True
    with _client(monkeypatch) as client:
        _StorageRecorder.fail = True
        response = client.post(
            "/api/v1/import/quantstudio/preview",
            files={"file": ("run.txt", content, "text/plain")},
        )

    assert response.status_code == 503
    assert "archive is unavailable" in response.json()["detail"]
    assert _AuditRecorder.events == []
