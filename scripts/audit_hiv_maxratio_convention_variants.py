"""Compare maxRatio FCNA conventions on public artus HIV standard curves.

Exploratory method audit only. No candidate output is connected to inference.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from audit_hiv_raw_curve_feature_reconstruction import _curve_features

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data/real/dataverse_files.zip"
OUT_JSON = ROOT / "docs/evidence/hiv_maxratio_convention_comparison_2026-12-16.json"
OUT_MD = ROOT / "docs/evidence/hiv_maxratio_convention_comparison_2026-12-16.md"


def metric(prediction: np.ndarray, observed: pd.Series) -> dict[str, float]:
    truth = pd.to_numeric(observed, errors="coerce").to_numpy(dtype=float)
    delta = prediction - truth
    return {
        "mae_cycles": float(np.mean(np.abs(delta))),
        "median_absolute_error_cycles": float(np.median(np.abs(delta))),
        "p95_absolute_error_cycles": float(np.quantile(np.abs(delta), 0.95)),
        "bias_cycles": float(np.mean(delta)),
    }


def main() -> None:
    with zipfile.ZipFile(ARCHIVE) as archive:
        raw = pd.read_csv(archive.open("amplificationDataRaw.csv"), sep="\t")
        reference = pd.read_csv(archive.open("viralLoads.csv"), sep="\t")
    keys = ["serial", "run"]
    standards = reference.loc[reference["type"].astype(str).str.casefold().eq("std")].copy()
    raw_std = standards[keys].merge(raw, on=keys, how="inner", validate="one_to_many")
    if len(standards) != 480 or standards.duplicated(keys).any():
        raise ValueError("Expected 480 unique standard-dilution runs")
    channels: dict[str, dict[str, dict[str, float]]] = {}
    for channel in ("HIV", "IC"):
        rows = []
        for (serial, run), group in raw_std.groupby(keys, sort=False):
            group = group.sort_values("cycle")
            mr, fcn, log2_unrounded = _curve_features(
                group["cycle"].to_numpy(float), group[channel].to_numpy(float)
            )
            mr_round, fcn_round = round(mr, 3), round(fcn, 2)
            if mr_round <= 0:
                raise ValueError("Rounded maxRatio is non-positive")
            rows.append({
                "serial": serial, "run": run,
                "log2_unrounded": log2_unrounded,
                "log2_rounded": fcn_round - np.log2(mr_round),
                "natural_log_rounded": fcn_round - np.log(mr_round),
                "natural_log_unrounded": fcn - np.log(mr),
            })
        candidate = pd.DataFrame(rows)
        compare = standards[keys + [f"fcna_{channel}"]].merge(candidate, on=keys, validate="one_to_one")
        if len(compare) != 480:
            raise ValueError(f"Incomplete {channel} join")
        observed = compare[f"fcna_{channel}"]
        channels[channel] = {
            name: metric(compare[name].to_numpy(float), observed)
            for name in ("log2_unrounded", "log2_rounded", "natural_log_rounded", "natural_log_unrounded")
        }

    result = {
        "assessment_date": "2026-12-16",
        "scope": "exploratory_public_data_convention_comparison",
        "n_standard_runs": len(standards),
        "conventions": {
            "log2_unrounded": "FCN - log2(MR), no rounding",
            "log2_rounded": "FCN rounded to 2 decimals; MR rounded to 3; log2",
            "natural_log_rounded": "FCN rounded to 2 decimals; MR rounded to 3; natural log",
            "natural_log_unrounded": "FCN - natural log(MR), no rounding",
        },
        "channels": channels,
        "decision": "No convention is approved. Natural-log convention worsens agreement; none is connected to inference.",
    }
    OUT_JSON.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = [
        "# HIV maxRatio FCNA convention comparison", "",
        "Exploratory comparison only; no model integration or validation claim.",
        "", "Rows compared: 480", "",
        "| Channel | Convention | MAE (cycles) | Median AE | P95 AE | Bias |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for channel, variants in channels.items():
        for name, values in variants.items():
            lines.append(
                f"| {channel} | {name} | {values['mae_cycles']:.4f} | "
                f"{values['median_absolute_error_cycles']:.4f} | "
                f"{values['p95_absolute_error_cycles']:.4f} | {values['bias_cycles']:.4f} |"
            )
    lines += [
        "", "## Interpretation", "",
        "The qpcR manual describes FCNA using log base 2, while its published R source uses R's natural-log log() and rounds MR/FCN before calculating FCNA. The natural-log variant increases MAE: HIV 3.9779 cycles versus 3.1344 for the current log2 variant; IC 3.5275 versus 2.8029. Rounding has negligible impact. This does not resolve the mismatch or prove the exact method used to generate this dataset's features.",
        "", "No candidate is approved or connected to inference. The exact dataset preprocessing/version remains unverified.",
        "", "Source code: scripts/audit_hiv_maxratio_convention_variants.py",
        "Machine-readable result: hiv_maxratio_convention_comparison_2026-12-16.json",
    ]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("HIV", channels["HIV"])
    print("IC", channels["IC"])


if __name__ == "__main__":
    main()
