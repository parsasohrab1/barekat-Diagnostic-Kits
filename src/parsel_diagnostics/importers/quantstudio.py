"""Parser for documented QuantStudio 3/5 tab-delimited export sections.

This importer extracts vendor-exported measurements only. It does not map
signals to a trained model schema or assert equivalence with training data.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd


_SECTION_NAMES = {
  "file header",
  "sample setup data",
  "raw data",
  "amplification data",
  "multicomponent data",
  "results data",
}


@dataclass(frozen=True)
class QuantStudioExport:
  """Parsed metadata and measurement tables from a QuantStudio text export."""

  header: dict[str, str]
  raw_data: pd.DataFrame | None
  amplification_data: pd.DataFrame | None
  source_sha256: str
  sample_setup_data: pd.DataFrame | None = None
  multicomponent_data: pd.DataFrame | None = None
  results_data: pd.DataFrame | None = None


def _heading(line: str) -> str:
  return line.strip().lstrip("*").strip().rstrip(":").strip().casefold()


def _is_section_heading(line: str) -> bool:
  return _heading(line) in _SECTION_NAMES


def _column_map(columns: list[str]) -> dict[str, str]:
  mapped: dict[str, str] = {}
  for column in columns:
    key = " ".join(column.strip().casefold().split())
    if not key:
      raise ValueError("QuantStudio section contains an empty column name")
    if key in mapped:
      raise ValueError(f"QuantStudio section contains duplicate column: {column}")
    mapped[key] = column
  return mapped


def _read_section(lines: list[str], section: str) -> pd.DataFrame | None:
  matches = [index for index, line in enumerate(lines) if _heading(line) == section]
  if not matches:
    return None
  if len(matches) > 1:
    raise ValueError(f"QuantStudio export contains duplicate {section} sections")

  index = matches[0] + 1
  while index < len(lines) and not lines[index].strip():
    index += 1
  if index >= len(lines) or _is_section_heading(lines[index]):
    raise ValueError(f"QuantStudio {section} section is missing its tabular header")

  try:
    columns = next(csv.reader([lines[index]], delimiter="\t"))
  except csv.Error as exc:
    raise ValueError(f"QuantStudio {section} header is malformed") from exc
  columns = [column.strip() for column in columns]
  _column_map(columns)

  rows: list[list[str]] = []
  for line in lines[index + 1 :]:
    if not line.strip() or _is_section_heading(line) or line.lstrip().startswith("*"):
      break
    try:
      row = next(csv.reader([line], delimiter="\t"))
    except csv.Error as exc:
      raise ValueError(f"QuantStudio {section} contains a malformed row") from exc
    if len(row) != len(columns):
      raise ValueError(
        f"QuantStudio {section} row has {len(row)} fields; expected {len(columns)}"
      )
    rows.append([value.strip() for value in row])

  if not rows:
    raise ValueError(f"QuantStudio {section} section contains no measurement rows")
  return pd.DataFrame(rows, columns=columns)


def _required_columns(
  frame: pd.DataFrame,
  section: str,
  required: tuple[str, ...],
) -> dict[str, str]:
  mapping = _column_map(list(frame.columns))
  missing = [name for name in required if " ".join(name.casefold().split()) not in mapping]
  if missing:
    raise ValueError(f"QuantStudio {section} requires columns: {', '.join(required)}")
  return mapping


def _integer_column(
  frame: pd.DataFrame,
  source: str,
  canonical: str,
  *,
  minimum: int,
  maximum: int,
  section: str,
) -> None:
  values = pd.to_numeric(frame[source], errors="coerce")
  invalid = (
    values.isna()
    | ~np.isfinite(values.to_numpy(dtype=float))
    | (values % 1 != 0)
    | (values < minimum)
    | (values > maximum)
  )
  if invalid.any():
    raise ValueError(
      f"QuantStudio {section} column {canonical} must contain integers "
      f"between {minimum} and {maximum}"
    )
  frame[canonical] = values.astype("int64")
  if source != canonical:
    frame.drop(columns=[source], inplace=True)


def _measurement_column(
  frame: pd.DataFrame,
  source: str,
  *,
  section: str,
  allow_missing: bool,
) -> None:
  raw = frame[source].astype(str).str.strip()
  missing = raw.eq("") | raw.str.casefold().isin({"nan", "none", "null"})
  values = pd.to_numeric(raw.mask(missing), errors="coerce")
  invalid = (~missing & values.isna()) | values.map(
    lambda value: False if pd.isna(value) else not np.isfinite(value)
  )
  if invalid.any():
    raise ValueError(
      f"QuantStudio {section} column {source!r} contains non-numeric or non-finite values"
    )
  if not allow_missing and values.isna().any():
    raise ValueError(f"QuantStudio {section} column {source!r} contains missing measurements")
  frame[source] = values.astype(float)


def _parse_raw_data(frame: pd.DataFrame | None) -> pd.DataFrame | None:
  if frame is None:
    return None
  mapping = _required_columns(frame, "Raw data", ("Well", "Cycle"))
  well_column = mapping["well"]
  cycle_column = mapping["cycle"]
  signal_columns = [
    column for column in frame.columns
    if column not in {well_column, cycle_column}
  ]
  if not signal_columns:
    raise ValueError("QuantStudio Raw data requires at least one filter-set measurement column")

  _integer_column(
    frame, well_column, "Well", minimum=1, maximum=384, section="Raw data"
  )
  _integer_column(
    frame, cycle_column, "Cycle", minimum=1, maximum=1000, section="Raw data"
  )
  for column in signal_columns:
    _measurement_column(frame, column, section="Raw data", allow_missing=True)
  if frame[signal_columns].isna().all(axis=1).any():
    raise ValueError("QuantStudio Raw data contains a row without usable fluorescence measurements")
  if frame.duplicated(["Well", "Cycle"]).any():
    raise ValueError("Duplicate Raw data rows for the same Well/Cycle pair")
  return frame


def _parse_amplification_data(frame: pd.DataFrame | None) -> pd.DataFrame | None:
  if frame is None:
    return None
  mapping = _required_columns(
    frame, "Amplification data", ("Well", "Cycle", "Target Name", "Rn")
  )
  well_column = mapping["well"]
  cycle_column = mapping["cycle"]
  target_column = mapping["target name"]
  rn_column = mapping["rn"]
  delta_column = mapping.get("delta rn")

  _integer_column(
    frame, well_column, "Well", minimum=1, maximum=384, section="Amplification data"
  )
  _integer_column(
    frame, cycle_column, "Cycle", minimum=1, maximum=1000, section="Amplification data"
  )
  if target_column != "Target Name":
    frame.rename(columns={target_column: "Target Name"}, inplace=True)
  if frame["Target Name"].astype(str).str.strip().eq("").any():
    raise ValueError("QuantStudio Amplification data contains a missing Target Name")
  _measurement_column(frame, rn_column, section="Amplification data", allow_missing=False)
  if delta_column:
    _measurement_column(
      frame, delta_column, section="Amplification data", allow_missing=True
    )
    if delta_column != "Delta Rn":
      frame.rename(columns={delta_column: "Delta Rn"}, inplace=True)
  if frame.duplicated(["Well", "Cycle", "Target Name"]).any():
    raise ValueError(
      "Duplicate Amplification data rows for the same Well/Cycle/Target Name"
    )
  return frame


def parse_quantstudio_export(content: bytes | str) -> QuantStudioExport:
  """Parse documented QuantStudio 3/5 TXT export sections.

  Raw data and Amplification data are retained as separate tables because they
  represent different signal processing stages. Missing Delta Rn remains NaN.
  """
  source_bytes = content if isinstance(content, bytes) else content.encode("utf-8")
  source_sha256 = hashlib.sha256(source_bytes).hexdigest()
  if isinstance(content, bytes):
    try:
      text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
      raise ValueError("QuantStudio export must be UTF-8 encoded") from exc
  else:
    text = content
  if not text.strip():
    raise ValueError("QuantStudio export is empty")

  lines = text.splitlines()
  header: dict[str, str] = {}
  for line in lines:
    stripped = line.strip()
    if not stripped.startswith("*") or "=" not in stripped:
      continue
    name, value = stripped[1:].split("=", 1)
    name = name.strip()
    if name:
      header[name] = value.strip()

  sample_setup_data = _read_section(lines, "sample setup data")
  raw_data = _read_section(lines, "raw data")
  amplification_data = _read_section(lines, "amplification data")
  multicomponent_data = _read_section(lines, "multicomponent data")
  results_data = _read_section(lines, "results data")
  if raw_data is None and amplification_data is None:
    raise ValueError("No supported Raw data or Amplification data section was found")

  return QuantStudioExport(
    header=header,
    raw_data=_parse_raw_data(raw_data),
    amplification_data=_parse_amplification_data(amplification_data),
    source_sha256=source_sha256,
    sample_setup_data=sample_setup_data,
    multicomponent_data=multicomponent_data,
    results_data=results_data,
  )
