"""Boundary tests for the research-model API upload and artifact-path helpers."""

from __future__ import annotations

import hashlib
from io import BytesIO
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi import HTTPException, UploadFile

from parsel_diagnostics.api.routes import research_models


@pytest.mark.asyncio
async def test_read_csv_upload_returns_frame_and_exact_input_hash(monkeypatch):
    payload = b"sample_id,value\nS-1,1.5\nS-2,2.5\n"
    monkeypatch.setattr(
        research_models,
        "get_settings",
        lambda: SimpleNamespace(qpcr_max_upload_bytes=len(payload)),
    )
    upload = UploadFile(filename="research.csv", file=BytesIO(payload))

    frame, digest, content = await research_models._read_csv_upload(upload)

    assert frame.to_dict(orient="records") == [
        {"sample_id": "S-1", "value": 1.5},
        {"sample_id": "S-2", "value": 2.5},
    ]
    assert digest == hashlib.sha256(payload).hexdigest()
    assert content == payload


@pytest.mark.asyncio
async def test_read_csv_upload_rejects_oversized_content_before_parsing(monkeypatch):
    monkeypatch.setattr(
        research_models,
        "get_settings",
        lambda: SimpleNamespace(qpcr_max_upload_bytes=8),
    )
    upload = UploadFile(filename="large.csv", file=BytesIO(b"sample_id,value\nS-1,123\n"))

    with pytest.raises(HTTPException) as exc:
        await research_models._read_csv_upload(upload)

    assert exc.value.status_code == 413


@pytest.mark.asyncio
async def test_read_csv_upload_rejects_unsafe_zero_byte_limit(monkeypatch):
    monkeypatch.setattr(
        research_models,
        "get_settings",
        lambda: SimpleNamespace(qpcr_max_upload_bytes=0),
    )
    upload = UploadFile(filename="research.csv", file=BytesIO(b"a,b\n1,2\n"))

    with pytest.raises(HTTPException) as exc:
        await research_models._read_csv_upload(upload)

    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_read_csv_upload_rejects_empty_and_non_utf8_files(monkeypatch):
    monkeypatch.setattr(
        research_models,
        "get_settings",
        lambda: SimpleNamespace(qpcr_max_upload_bytes=128),
    )

    empty_upload = UploadFile(filename="empty.csv", file=BytesIO(b""))
    with pytest.raises(HTTPException) as empty_exc:
        await research_models._read_csv_upload(empty_upload)
    assert empty_exc.value.status_code == 400

    invalid_upload = UploadFile(filename="invalid.csv", file=BytesIO(b"\xff,\xfe\n"))
    with pytest.raises(HTTPException) as invalid_exc:
        await research_models._read_csv_upload(invalid_upload)
    assert invalid_exc.value.status_code == 400


@pytest.mark.asyncio
async def test_read_csv_upload_rejects_more_than_maximum_rows(monkeypatch):
    payload = pd.DataFrame({"sample_id": range(research_models.MAX_ROWS + 1)}).to_csv(index=False).encode()
    monkeypatch.setattr(
        research_models,
        "get_settings",
        lambda: SimpleNamespace(qpcr_max_upload_bytes=len(payload) + 1),
    )
    upload = UploadFile(filename="too-many-rows.csv", file=BytesIO(payload))

    with pytest.raises(HTTPException) as exc:
        await research_models._read_csv_upload(upload)

    assert exc.value.status_code == 400


def test_manifest_path_fails_closed_for_missing_or_external_paths(tmp_path):
    with pytest.raises(HTTPException) as missing_exc:
        research_models._manifest_path("", "qPCR-CURVE")
    assert missing_exc.value.status_code == 503

    external_manifest = tmp_path / "manifest.json"
    external_manifest.write_text("{}", encoding="utf-8")
    with pytest.raises(HTTPException) as external_exc:
        research_models._manifest_path(str(external_manifest), "qPCR-CURVE")
    assert external_exc.value.status_code == 503


def test_manifest_path_accepts_files_inside_configured_model_directory(tmp_path, monkeypatch):
    model_root = tmp_path / "models"
    model_root.mkdir()
    manifest = model_root / "qpcr_curve" / "manifest.json"
    manifest.parent.mkdir()
    manifest.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        research_models,
        "get_settings",
        lambda: SimpleNamespace(model_path=str(model_root)),
    )

    assert research_models._manifest_path(str(manifest), "qPCR-CURVE") == manifest.resolve()


def test_research_inference_response_schema_is_fail_closed():
    from pydantic import ValidationError

    from parsel_diagnostics.schemas import ResearchInferenceResponse

    valid = ResearchInferenceResponse(
        module="QPCR-CURVE",
        input_sha256="a" * 64,
        intended_use="research_only_qpcr_amplification_curve_analysis",
        preprocessing_version="qpcr-curve-min-shift-plus-one-v1",
        ct_estimate_status="exploratory_not_validated",
        ct_use_permitted=False,
        rows=[{"amplification_detected": True}],
    )
    assert valid.research_only is True
    assert valid.diagnostic_use_permitted is False

    with pytest.raises(ValidationError):
        ResearchInferenceResponse(
            module="QPCR-CURVE",
            input_sha256="a" * 64,
            intended_use="research_only_qpcr_amplification_curve_analysis",
            preprocessing_version="qpcr-curve-min-shift-plus-one-v1",
            diagnostic_use_permitted=True,
            rows=[],
        )

    with pytest.raises(ValidationError):
        ResearchInferenceResponse(
            module="QPCR-CURVE",
            input_sha256="not-a-sha",
            intended_use="research_only_qpcr_amplification_curve_analysis",
            rows=[],
        )


def test_research_inference_audit_records_explicit_module_id(monkeypatch):
    captured = {}

    class FakeAuditTrail:
        def __init__(self, _db):
            pass

        def log(self, event, **kwargs):
            captured["event"] = event
            captured.update(kwargs)

    monkeypatch.setattr(research_models, "AuditTrailService", FakeAuditTrail)
    user = SimpleNamespace(id="user-1", email="operator@example.test", role="operator")

    research_models._audit(
        None,
        user,
        "research.qpcr_curve_inferred",
        "a" * 64,
        "QPCR-CURVE",
        {"input_sha256": "a" * 64},
    )

    assert captured["detail"]["module_id"] == "QPCR-CURVE"
    assert captured["resource_type"] == "research_inference"


def test_research_inference_response_is_module_typed_and_non_diagnostic():
  from pydantic import ValidationError

  from parsel_diagnostics.schemas import ResearchInferenceResponse

  qpcr = ResearchInferenceResponse(
    module="QPCR-CURVE",
    input_sha256="a" * 64,
    intended_use="research_only_qpcr_amplification_curve_analysis",
    preprocessing_version="qpcr-curve-min-shift-plus-one-v1",
    ct_estimate_status="exploratory_not_validated",
    ct_use_permitted=False,
    rows=[{"amplification_detected": True}],
  )
  hiv = ResearchInferenceResponse(
    module="HIV-DILUTION",
    input_sha256="b" * 64,
    intended_use="research_only_hiv_standard_dilution",
    preprocessing_version="hiv-standard-median-impute-indicator-v1",
    rows=[{"predicted_log10_conc": -2.5}],
  )

  assert qpcr.diagnostic_use_permitted is False
  assert qpcr.ct_use_permitted is False
  assert hiv.diagnostic_use_permitted is False
  assert hiv.ct_estimate_status is None

  with pytest.raises(ValidationError):
    ResearchInferenceResponse(
      module="HIV-DILUTION",
      input_sha256="not-a-sha",
      intended_use="research_only_hiv_standard_dilution",
      preprocessing_version="hiv-standard-median-impute-indicator-v1",
      rows=[],
    )

  with pytest.raises(ValidationError):
    ResearchInferenceResponse(
      module="QPCR-CURVE",
      input_sha256="c" * 64,
      intended_use="research_only_qpcr_amplification_curve_analysis",
      preprocessing_version="qpcr-curve-min-shift-plus-one-v1",
      diagnostic_use_permitted=True,
      rows=[],
    )


  with pytest.raises(ValidationError, match="invalid intended-use"):
    ResearchInferenceResponse(
      module="QPCR-CURVE",
      input_sha256="d" * 64,
      intended_use="research_only_hiv_standard_dilution",
      preprocessing_version="hiv-standard-median-impute-indicator-v1",
      ct_estimate_status="exploratory_not_validated",
      ct_use_permitted=False,
      rows=[],
    )

  with pytest.raises(ValidationError, match="cannot contain qPCR Ct"):
    ResearchInferenceResponse(
      module="HIV-DILUTION",
      input_sha256="e" * 64,
      intended_use="research_only_hiv_standard_dilution",
      preprocessing_version="hiv-standard-median-impute-indicator-v1",
      ct_estimate_status="exploratory_not_validated",
      ct_use_permitted=False,
      rows=[],
    )


def test_research_audit_event_records_explicit_module_id(monkeypatch):
  events = []

  class FakeAuditTrail:
    def __init__(self, db):
      self.db = db

    def log(self, event, **kwargs):
      events.append((event, kwargs))

  monkeypatch.setattr(research_models, "AuditTrailService", FakeAuditTrail)
  user = SimpleNamespace(
    id="user-1",
    email="researcher@example.test",
    role="admin",
  )

  research_models._audit(
    db=None,
    user=user,
    event="research.qpcr_curve_inferred",
    resource_id="a" * 64,
    module_id="QPCR-CURVE",
    detail={"input_sha256": "a" * 64},
  )

  assert events[0][1]["detail"]["module_id"] == "QPCR-CURVE"
  assert events[0][1]["detail"]["input_sha256"] == "a" * 64


def test_research_response_rows_convert_non_finite_values_to_json_null():
  frame = pd.DataFrame({
    "predicted_ct": [23.4, float("nan"), float("inf")],
    "status": ["valid", None, "invalid"],
  })

  records = research_models._records_for_response(frame)

  assert records == [
    {"predicted_ct": 23.4, "status": "valid"},
    {"predicted_ct": None, "status": None},
    {"predicted_ct": None, "status": "invalid"},
  ]


def test_research_response_rejects_preprocessing_version_from_other_module():
  from pydantic import ValidationError

  from parsel_diagnostics.schemas import ResearchInferenceResponse

  with pytest.raises(ValidationError, match="unsupported preprocessing version"):
    ResearchInferenceResponse(
      module="QPCR-CURVE",
      input_sha256="f" * 64,
      intended_use="research_only_qpcr_amplification_curve_analysis",
      preprocessing_version="hiv-standard-median-impute-indicator-v1",
      ct_estimate_status="exploratory_not_validated",
      ct_use_permitted=False,
      rows=[],
    )


def test_archive_research_source_uses_module_specific_content_addressed_key(monkeypatch):
    captured = {}

    class FakeStorage:
        def upload_bytes(self, data, object_key, content_type):
            captured.update(data=data, object_key=object_key, content_type=content_type)
            return f"s3://research-test/{object_key}"

    monkeypatch.setattr(research_models, "StorageService", FakeStorage)
    source = b"type,serial,run\nstd,STD-1,RUN-1\n"
    digest = hashlib.sha256(source).hexdigest()

    uri = research_models.archive_research_source(source, "HIV-DILUTION")

    assert captured["data"] == source
    assert captured["object_key"] == f"research-inference/hiv-dilution/{digest[:2]}/{digest}.csv"
    assert captured["content_type"] == "text/csv"
    assert uri == f"s3://research-test/research-inference/hiv-dilution/{digest[:2]}/{digest}.csv"


def test_archive_research_source_rejects_unknown_module():
    with pytest.raises(ValueError, match="Unsupported research inference module"):
        research_models.archive_research_source(b"source", "UNKNOWN")
