"""Regression tests for qPCR CSV ingestion and missing-measurement semantics."""

from io import BytesIO

import pytest
from fastapi import HTTPException
from fastapi import UploadFile

from parsel_diagnostics.api.routes.import_qpcr import read_qpcr_upload
from parsel_diagnostics.importers.qpcr_csv import parse_qpcr_csv, wells_summary


@pytest.mark.asyncio
async def test_upload_reader_accepts_file_at_configured_limit():
  upload = UploadFile(filename="sample.csv", file=BytesIO(b"12345"))
  assert await read_qpcr_upload(upload, 5) == b"12345"


@pytest.mark.asyncio
async def test_upload_reader_rejects_oversized_file_before_full_read():
  upload = UploadFile(filename="large.csv", file=BytesIO(b"123456"))
  with pytest.raises(HTTPException) as exc:
    await read_qpcr_upload(upload, 5)
  assert exc.value.status_code == 413


@pytest.mark.asyncio
async def test_upload_reader_rejects_invalid_limit():
  upload = UploadFile(filename="sample.csv", file=BytesIO(b"x"))
  with pytest.raises(ValueError, match="greater than zero"):
    await read_qpcr_upload(upload, 0)


def test_curve_only_export_is_accepted_without_ct_or_invented_qc():
  content = (
    "Sample ID,Well,Target,Raw Fluorescence\n"
    'S-001,A01,N,"0.10;0.11;0.12;0.14;0.20;0.45;0.90;1.40;1.80;2.00"\n'
  )

  wells = parse_qpcr_csv(content)

  assert len(wells) == 1
  sample = wells[0].sample
  assert sample.ct_value is None
  assert sample.curve_data == [0.10, 0.11, 0.12, 0.14, 0.20, 0.45, 0.90, 1.40, 1.80, 2.00]
  assert sample.quality_score is None
  assert sample.signal_to_noise is None
  assert sample.amplification_efficiency is None
  assert wells_summary(wells)["with_raw_curve"] == 1
  assert wells_summary(wells)["with_measured_qc"] == 0


def test_ct_only_export_does_not_synthesize_quality_metrics():
  content = "Sample ID,Well,Ct,Target\nS-002,B02,24.7,GENE-X\n"

  well = parse_qpcr_csv(content)[0]

  assert well.sample.ct_value == pytest.approx(24.7)
  assert well.sample.curve_data is None
  assert well.sample.quality_score is None
  assert well.sample.signal_to_noise is None
  assert well.sample.amplification_efficiency is None


def test_explicit_qc_measurements_are_preserved():
  content = (
    "Sample ID,Well,Cq,Raw Fluorescence,Signal-to-Noise,Amplification Efficiency,Quality Score\n"
    'S-003,C03,25.2,"0.1|0.2|0.4|0.8|1.2|1.8|2.0",12.5,0.94,0.88\n'
  )

  sample = parse_qpcr_csv(content)[0].sample

  assert sample.ct_value == pytest.approx(25.2)
  assert sample.signal_to_noise == pytest.approx(12.5)
  assert sample.amplification_efficiency == pytest.approx(0.94)
  assert sample.quality_score == pytest.approx(0.88)


def test_row_without_ct_and_without_parseable_curve_is_rejected():
  content = "Sample ID,Well,Raw Fluorescence\nS-004,D04,not-a-curve\n"

  with pytest.raises(ValueError, match="neither a valid Ct/Cq value nor a parseable raw curve"):
    parse_qpcr_csv(content)


def test_missing_sample_and_well_identifiers_are_rejected():
  content = "Ct,Raw Fluorescence\n24.1,0.1|0.2|0.3\n"

  with pytest.raises(ValueError, match="Sample or Well column"):
    parse_qpcr_csv(content)


def test_wide_cycle_columns_are_reconstructed_in_numeric_order():
  headers = ["Sample ID", "Well"] + [f"Cycle {i}" for i in range(1, 11)]
  values = ["S-005", "E05"] + [str(i / 10) for i in range(1, 11)]
  content = ",".join(headers) + "\n" + ",".join(values) + "\n"

  sample = parse_qpcr_csv(content)[0].sample

  assert sample.ct_value is None
  assert sample.curve_data == pytest.approx([i / 10 for i in range(1, 11)])
  assert sample.quality_score is None
  assert sample.signal_to_noise is None
  assert sample.amplification_efficiency is None


def test_wide_cycle_columns_with_missing_measurement_are_not_zero_filled():
  headers = ["Sample ID", "Well"] + [f"Cycle {i}" for i in range(1, 11)]
  values = ["S-006", "F06"] + [str(i / 10) for i in range(1, 10)] + [""]
  content = ",".join(headers) + "\n" + ",".join(values) + "\n"

  with pytest.raises(ValueError, match="neither a valid Ct/Cq value nor a parseable raw curve"):
    parse_qpcr_csv(content)
