"""Specification-derived tests for QuantStudio 3/5 text exports.

Fixtures here are synthetic. They are not captured from a physical instrument.
"""

import hashlib

import numpy as np
import pytest

from parsel_diagnostics.importers.quantstudio import parse_quantstudio_export


def _export_text() -> str:
  return (
    "* Instrument Type = QuantStudio 5\n"
    "* Instrument Serial Number = QS5-TEST-001\n"
    "* Block Type = 96-well\n"
    "* Experiment Name = Synthetic export\n"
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
    "2\t1\tTARGET-B\t0.09\t0.01\n"
  )


def test_quantstudio_parser_extracts_header_raw_and_amplification_sections():
  parsed = parse_quantstudio_export(_export_text())

  assert parsed.header["Instrument Type"] == "QuantStudio 5"
  assert parsed.header["Instrument Serial Number"] == "QS5-TEST-001"
  assert parsed.header["Block Type"] == "96-well"
  assert parsed.raw_data is not None
  assert parsed.amplification_data is not None
  assert parsed.raw_data["Well"].tolist() == [1, 1, 2]
  assert parsed.raw_data["Cycle"].tolist() == [1, 2, 1]
  assert parsed.raw_data["FAM"].tolist() == [100.0, 105.0, 80.0]
  assert parsed.amplification_data["Target Name"].tolist() == [
    "TARGET-A", "TARGET-A", "TARGET-B"
  ]
  assert parsed.amplification_data["Rn"].tolist() == [0.12, 0.18, 0.09]


def test_quantstudio_parser_preserves_missing_delta_rn_as_missing():
  parsed = parse_quantstudio_export(_export_text())

  assert parsed.amplification_data is not None
  assert np.isnan(parsed.amplification_data.loc[0, "Delta Rn"])
  assert parsed.amplification_data.loc[1, "Delta Rn"] == pytest.approx(0.04)


def test_quantstudio_parser_accepts_utf8_bom_bytes():
  parsed = parse_quantstudio_export(b"\xef\xbb\xbf" + _export_text().encode("utf-8"))

  assert parsed.header["Instrument Type"] == "QuantStudio 5"
  assert len(parsed.raw_data) == 3


def test_quantstudio_parser_rejects_duplicate_raw_well_cycle_rows():
  content = _export_text().replace(
    "1\t2\t105.0\t20.5\n",
    "1\t1\t105.0\t20.5\n",
  )

  with pytest.raises(ValueError, match="(?i)duplicate.*well.*cycle"):
    parse_quantstudio_export(content)


def test_quantstudio_parser_rejects_non_numeric_raw_measurements():
  content = _export_text().replace("1\t1\t100.0\t20.0", "1\t1\tnot-a-number\t20.0")

  with pytest.raises(ValueError, match="numeric"):
    parse_quantstudio_export(content)


def test_quantstudio_parser_rejects_incomplete_required_section_columns():
  content = _export_text().replace(
    "Well\tCycle\tFAM\tROX\n"
    "1\t1\t100.0\t20.0\n"
    "1\t2\t105.0\t20.5\n"
    "2\t1\t80.0\t18.0\n",
    "Well\tFAM\tROX\n"
    "1\t100.0\t20.0\n"
    "1\t105.0\t20.5\n"
    "2\t80.0\t18.0\n",
  )

  with pytest.raises(ValueError, match="Well.*Cycle"):
    parse_quantstudio_export(content)


def test_quantstudio_parser_rejects_summary_only_or_unsupported_export():
  with pytest.raises(ValueError, match="Raw data or Amplification data"):
    parse_quantstudio_export(
      "* Instrument Type = QuantStudio 5\n"
      "Results data\n"
      "Well\tCt\n"
      "1\t25.4\n"
    )


def test_quantstudio_parser_can_return_raw_data_without_amplification_section():
  content = (
    "* Instrument Type = QuantStudio 5\n"
    "Raw data\n"
    "Well\tCycle\tFAM\n"
    "1\t1\t100.0\n"
    "1\t2\t105.0\n"
  )

  parsed = parse_quantstudio_export(content)

  assert parsed.raw_data is not None
  assert parsed.amplification_data is None
  assert parsed.raw_data["FAM"].tolist() == [100.0, 105.0]



def test_quantstudio_parser_calculates_hash_from_exact_original_bytes():
  source = b"\\xef\\xbb\\xbf" + _export_text().encode("utf-8")

  parsed = parse_quantstudio_export(source)

  assert parsed.source_sha256 == hashlib.sha256(source).hexdigest()


def _export_with_all_sections() -> str:
  return (
    "* Instrument Type = QuantStudio 5\n"
    "Sample Setup Data\n"
    "Well\tSample Name\tTarget Name\tTask\tReporter\n"
    "1\tCONTROL-01\tTARGET-A\tUNKNOWN\tFAM\n"
    "\n"
    "Raw data\n"
    "Well\tCycle\tFAM\tROX\n"
    "1\t1\t100.0\t20.0\n"
    "1\t2\t105.0\t20.5\n"
    "\n"
    "Amplification data\n"
    "Well\tCycle\tTarget Name\tRn\tDelta Rn\n"
    "1\t1\tTARGET-A\t0.12\t\n"
    "1\t2\tTARGET-A\t0.18\t0.04\n"
    "\n"
    "Multicomponent Data\n"
    "Well\tCycle\tComponent\tValue\n"
    "1\t1\tFAM\t100.0\n"
    "\n"
    "Results Data\n"
    "Well\tSample Name\tTarget Name\tCt\tAmp Status\n"
    "1\tCONTROL-01\tTARGET-A\t35.2\tAMP\n"
  )


def test_quantstudio_parser_preserves_sample_setup_multicomponent_and_results_sections():
  parsed = parse_quantstudio_export(_export_with_all_sections())

  assert parsed.sample_setup_data is not None
  assert parsed.sample_setup_data.loc[0, "Sample Name"] == "CONTROL-01"
  assert parsed.sample_setup_data.loc[0, "Reporter"] == "FAM"
  assert parsed.multicomponent_data is not None
  assert parsed.multicomponent_data.loc[0, "Component"] == "FAM"
  assert parsed.results_data is not None
  assert parsed.results_data.loc[0, "Amp Status"] == "AMP"
  assert parsed.results_data.loc[0, "Ct"] == "35.2"


def test_quantstudio_parser_rejects_duplicate_sample_setup_sections():
  content = _export_with_all_sections().replace(
    "Sample Setup Data\n",
    "Sample Setup Data\nWell\tSample Name\n1\tCONTROL-01\n\nSample Setup Data\n",
    1,
  )

  with pytest.raises(ValueError, match="duplicate sample setup data"):
    parse_quantstudio_export(content)


def test_quantstudio_parser_rejects_malformed_generic_section_rows():
  content = _export_with_all_sections().replace(
    "1\tCONTROL-01\tTARGET-A\tUNKNOWN\tFAM\n",
    "1\tCONTROL-01\tTARGET-A\tUNKNOWN\n",
    1,
  )

  with pytest.raises(ValueError, match="(?i)sample setup data row has"):
    parse_quantstudio_export(content)
