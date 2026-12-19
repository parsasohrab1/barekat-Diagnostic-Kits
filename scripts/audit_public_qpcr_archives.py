#!/usr/bin/env python3
"""Inspect committed qPCR research archives and emit a schema report.

This is deliberately an audit-only step: it never guesses target mappings or trains
on derived labels/features. The report is used to define a reviewed, leakage-safe
adapter before model fitting.
"""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARCHIVES = [
    ROOT / "data/real/qPCR-amp-call-v1.0.0.zip",
    ROOT / "data/real/dataverse_files.zip",
]
KEY_HINTS = (
    "card", "run", "plate", "well", "position", "dye", "channel",
    "cycle", "sample", "truth", "ct", "fluorescence", "signal",
)


def inspect_csv(archive: Path, member: str, sample_rows: int) -> dict[str, Any]:
    suffix = Path(member).suffix.casefold()
    delimiter = "\t" if suffix in {".tab", ".tsv"} else ","
    with zipfile.ZipFile(archive) as zf, zf.open(member) as stream:
        sample = pd.read_csv(
            stream, sep=delimiter, nrows=sample_rows, low_memory=False
        )
        info = zf.getinfo(member)
    sample_head = sample.head(3)
    return {
        "archive": archive.name,
        "member": member,
        "delimiter": "tab" if delimiter == "\t" else "comma",
        "uncompressed_bytes": info.file_size,
        "sample_rows_read": len(sample),
        "columns": [str(c) for c in sample.columns],
        "candidate_columns": [
            str(c) for c in sample.columns
            if any(hint in str(c).casefold() for hint in KEY_HINTS)
        ],
        "dtypes": {str(k): str(v) for k, v in sample.dtypes.items()},
        "sample": sample_head.where(pd.notna(sample_head), None).to_dict(orient="records"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "reports/public_qpcr_schema.json")
    parser.add_argument("--sample-rows", type=int, default=5)
    parser.add_argument("--archives", nargs="*", type=Path, default=DEFAULT_ARCHIVES)
    args = parser.parse_args()

    report: dict[str, Any] = {"status": "schema_audit_only", "archives": [], "csv_files": []}
    errors: list[str] = []
    for archive in args.archives:
        if not archive.is_file():
            errors.append(f"Missing archive: {archive}")
            continue
        archive_info: dict[str, Any] = {"archive": archive.name, "members": []}
        try:
            with zipfile.ZipFile(archive) as zf:
                for member in zf.namelist():
                    if member.endswith("/"):
                        continue
                    archive_info["members"].append({
                        "name": member,
                        "bytes": zf.getinfo(member).file_size,
                    })
                    if member.casefold().endswith((".csv", ".tsv", ".tab")):
                        try:
                            report["csv_files"].append(
                                inspect_csv(archive, member, args.sample_rows)
                            )
                        except Exception as exc:  # report malformed/unexpected files, do not hide them
                            errors.append(f"{archive.name}:{member}: {type(exc).__name__}: {exc}")
            report["archives"].append(archive_info)
        except zipfile.BadZipFile as exc:
            errors.append(f"Invalid ZIP {archive}: {exc}")

    report["errors"] = errors
    report["next_step"] = (
        "Review observed columns and row samples; define explicit raw-curve/label joins "
        "and group identifiers before training. Never use target-derived Ct/truth fields "
        "as predictors."
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    print(json.dumps({
        "archives_seen": len(report["archives"]),
        "tabular_files_seen": len(report["csv_files"]),
        "errors": errors,
        "report": str(args.output),
    }, indent=2, ensure_ascii=False))
    if errors:
        raise SystemExit(1)
    if not report["csv_files"]:
        raise SystemExit("No CSV/TSV/TAB files were found in the supplied archives.")


if __name__ == "__main__":
    main()
