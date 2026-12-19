"""Importer for qPCR instrument CSV output.

Missing Ct/QC values stay missing. The importer must never manufacture QC evidence
from a Ct value; downstream QC can only use measurements actually present in the file.
"""
from __future__ import annotations
import csv
import io
import re
from typing import Any
from parsel_diagnostics.schemas import ImportedQpcrWell, SampleInput

_SAMPLE_KEYS = ("sample", "sample_id", "sample id", "sample name", "samplename", "name")
_WELL_KEYS = ("well", "well_position", "position")
_CT_KEYS = ("ct", "cq", "cт", "ct mean", "cq mean", "threshold cycle")
_TARGET_KEYS = ("target", "gene", "assay", "detector", "target name")
_ROLE_KEYS = ("role", "sample type", "type", "control", "task")
_CURVE_KEYS = ("raw fluorescence", "fluorescence curve", "fluorescence values", "curve data", "curve", "rn values", "delta rn values")
_SNR_KEYS = ("signal to noise", "signal-to-noise", "signal/noise", "snr")
_EFFICIENCY_KEYS = ("amplification efficiency", "pcr efficiency", "efficiency")
_QUALITY_KEYS = ("quality score", "qc score", "quality")
_CYCLE_COLUMN = re.compile(r"^(?:cycle|rn|fluorescence|rfu|delta rn)\s*0*(\d+)$")

def _norm(header: str) -> str:
  return re.sub(r"\s+", " ", header.strip().lower().replace("_", " "))

def _find_col(headers: list[str], candidates: tuple[str, ...]) -> str | None:
  normalized = {_norm(h): h for h in headers}
  for cand in candidates:
    if cand in normalized:
      return normalized[cand]
  for key, original in normalized.items():
    for cand in candidates:
      if cand in key:
        return original
  return None

def _parse_ct(value: str | None) -> float | None:
  if value is None:
    return None
  text = value.strip()
  if not text or text.upper() in {"UND", "UNDETERMINED", "N/A", "NA", "-", "NULL"}:
    return None
  try:
    return float(text.replace(",", "."))
  except ValueError:
    return None

def _parse_curve(value: str | None) -> list[float] | None:
  if not value or not value.strip():
    return None
  text = value.strip()
  if text.startswith("[") and text.endswith("]"):
    text = text[1:-1].strip()
  if ";" in text or "|" in text or any(ch.isspace() for ch in text):
    parts = re.split(r"[;|\s]+", text)
  else:
    parts = text.split(",")
  points: list[float] = []
  for part in parts:
    token = part.strip().strip("[]")
    if not token:
      continue
    try:
      points.append(float(token.replace(",", ".")))
    except ValueError:
      return None
  return points or None

def _cycle_columns(headers: list[str]) -> list[str]:
  found: list[tuple[int, str]] = []
  for header in headers:
    match = _CYCLE_COLUMN.fullmatch(_norm(header))
    if match:
      found.append((int(match.group(1)), header))
  found.sort(key=lambda item: item[0])
  if len(found) < 10:
    return []
  cycles = [number for number, _ in found]
  if len(cycles) != len(set(cycles)):
    raise ValueError("Duplicate cycle/fluorescence column numbers were found")
  return [header for _, header in found]

def _parse_cycle_columns(row: dict[str, str], columns: list[str]) -> list[float] | None:
  if not columns:
    return None
  values: list[float] = []
  for column in columns:
    raw = (row.get(column) or "").strip()
    if not raw:
      return None
    try:
      values.append(float(raw.replace(",", ".")))
    except ValueError:
      return None
  return values

def _infer_role(raw: str | None, sample_id: str) -> str:
  text = (raw or "").strip().lower()
  sid = sample_id.lower()
  if text in {"positive", "pos", "pc", "positive control", "+", "posctrl"} or sid.startswith("pc") or "pos" in sid:
    return "positive_control"
  if text in {"negative", "neg", "nc", "ntc", "negative control", "-", "negctrl"} or sid.startswith("nc") or sid.startswith("ntc") or "neg" in sid or "ntc" in sid:
    return "negative_control"
  return "patient"

def parse_qpcr_csv(content: bytes | str, *, calibration_lot: str | None = None, default_kit_type: str = "qpcr") -> list[ImportedQpcrWell]:
  """Parse summary or vector-curve qPCR CSV exports into wells.

  A row needs a sample/well identifier and at least one of Ct or raw fluorescence.
  Missing QC measurements remain None; they are never inferred from Ct.
  """
  text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
  lines = text.splitlines()
  header_idx = 0
  for i, line in enumerate(lines[:40]):
    lower = line.lower()
    if "sample" in lower and any(key in lower for key in ("ct", "cq", "well", "fluorescence", "curve", "delta rn", "cycle")):
      header_idx = i
      break
  reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
  if not reader.fieldnames:
    raise ValueError("The CSV file has no valid header")
  headers = list(reader.fieldnames)
  sample_col = _find_col(headers, _SAMPLE_KEYS)
  well_col = _find_col(headers, _WELL_KEYS)
  ct_col = _find_col(headers, _CT_KEYS)
  target_col = _find_col(headers, _TARGET_KEYS)
  role_col = _find_col(headers, _ROLE_KEYS)
  curve_col = _find_col(headers, _CURVE_KEYS)
  cycle_cols = _cycle_columns(headers)
  snr_col = _find_col(headers, _SNR_KEYS)
  efficiency_col = _find_col(headers, _EFFICIENCY_KEYS)
  quality_col = _find_col(headers, _QUALITY_KEYS)

  if not sample_col and not well_col:
    raise ValueError("The Sample or Well column was not found in the CSV")
  if not ct_col and not curve_col and not cycle_cols:
    raise ValueError("The CSV must contain Ct/Cq, a raw curve vector, or at least 10 numbered cycle columns")

  wells: list[ImportedQpcrWell] = []
  seen: set[str] = set()
  for row_num, row in enumerate(reader, start=2):
    sample_raw = (row.get(sample_col) or "").strip() if sample_col else ""
    well_raw = (row.get(well_col) or "").strip() if well_col else ""
    if not sample_raw and not well_raw:
      continue
    sample_id = sample_raw or f"WELL-{well_raw}"
    unique_key = f"{sample_id}|{well_raw}|{row.get(target_col) if target_col else ''}"
    if unique_key in seen:
      sample_id = f"{sample_id}-{row_num}"
    seen.add(unique_key)

    ct_value = _parse_ct(row.get(ct_col) if ct_col else None)
    curve = _parse_curve(row.get(curve_col) if curve_col else None)
    if curve is None:
      curve = _parse_cycle_columns(row, cycle_cols)
    if ct_value is None and curve is None:
      raise ValueError(f"Row {row_num} has neither a valid Ct/Cq value nor a parseable raw curve")

    role = _infer_role(row.get(role_col) if role_col else None, sample_id)
    target = (row.get(target_col) or "").strip() if target_col else None
    sample = SampleInput(
      sample_id=sample_id[:32],
      kit_type=default_kit_type,
      calibration_lot=calibration_lot,
      ct_value=ct_value,
      curve_data=curve,
      quality_score=_parse_ct(row.get(quality_col) if quality_col else None),
      signal_to_noise=_parse_ct(row.get(snr_col) if snr_col else None),
      amplification_efficiency=_parse_ct(row.get(efficiency_col) if efficiency_col else None),
    )
    wells.append(ImportedQpcrWell(
      sample=sample, well=well_raw or None, target=target,
      role=role, source_format="csv",
      raw_row={k: (v or "") for k, v in row.items()},
    ))
  if not wells:
    raise ValueError("No valid sample was found in the CSV")
  return wells

def wells_summary(wells: list[ImportedQpcrWell]) -> dict[str, Any]:
  return {
    "total": len(wells),
    "patient": sum(1 for w in wells if w.role == "patient"),
    "positive_control": sum(1 for w in wells if w.role == "positive_control"),
    "negative_control": sum(1 for w in wells if w.role == "negative_control"),
    "with_ct": sum(1 for w in wells if w.sample.ct_value is not None),
    "with_raw_curve": sum(1 for w in wells if w.sample.curve_data is not None),
    "with_measured_qc": sum(1 for w in wells if w.sample.quality_score is not None or w.sample.signal_to_noise is not None or w.sample.amplification_efficiency is not None),
  }
