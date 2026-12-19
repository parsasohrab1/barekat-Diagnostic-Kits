"""Exploratory reconstruction of artus HIV maxRatio features from public raw curves.

This script is an audit aid, not a clinical or diagnostic algorithm. It deliberately
does not feed reconstructed features into the HIV model or API.
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import CubicSpline
from scipy.ndimage import uniform_filter1d

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data" / "real" / "dataverse_files.zip"
OUTPUT_JSON = ROOT / "docs" / "evidence" / "hiv_raw_curve_feature_reconstruction_2026-12-16.json"
OUTPUT_MD = ROOT / "docs" / "evidence" / "hiv_raw_curve_feature_reconstruction_2026-12-16.md"


def _curve_features(cycles: np.ndarray, signal: np.ndarray) -> tuple[float, float, float]:
    """Return candidate MR, FCN and FCNA using a 5-point smoother and 0.01 spline grid."""
    smoothed = uniform_filter1d(signal.astype(float), size=5, mode="nearest")
    ratios = smoothed[1:] / smoothed[:-1] - 1.0
    ratio_cycles = cycles[1:].astype(float)
    grid = np.arange(ratio_cycles[0], ratio_cycles[-1] + 0.001, 0.01)
    interpolated = CubicSpline(ratio_cycles, ratios)(grid)
    peak_index = int(np.argmax(interpolated))
    mr = float(interpolated[peak_index])
    fcn = float(grid[peak_index])
    if not np.isfinite(mr) or mr <= 0:
        raise ValueError("Candidate maxRatio is non-positive or non-finite")
    return mr, fcn, float(fcn - np.log2(mr))


def main() -> None:
    if not ARCHIVE.is_file():
        raise FileNotFoundError(f"Public Dataverse archive not found: {ARCHIVE}")

    with zipfile.ZipFile(ARCHIVE) as archive:
        raw = pd.read_csv(archive.open("amplificationDataRaw.csv"), sep="\t")
        reference = pd.read_csv(archive.open("viralLoads.csv"), sep="\t")

    keys = ["serial", "run"]
    if raw.duplicated(keys + ["cycle"]).any() or reference.duplicated(keys).any():
        raise ValueError("Duplicate raw-cycle or reference-run keys found")
    if not raw[["HIV", "IC"]].apply(pd.to_numeric, errors="coerce").notna().all().all():
        raise ValueError("Raw channel contains non-numeric or missing values")

    summary = raw.groupby(keys).agg(
        rows=("cycle", "size"),
        cycles=("cycle", "nunique"),
        first_cycle=("cycle", "min"),
        last_cycle=("cycle", "max"),
    )
    if not (
        summary["rows"].eq(50).all()
        and summary["cycles"].eq(50).all()
        and summary["first_cycle"].eq(1).all()
        and summary["last_cycle"].eq(50).all()
    ):
        raise ValueError("Raw input contains incomplete or non-standard 50-cycle curves")

    standards = reference.loc[reference["type"].eq("std")].copy()
    if len(standards) != 480:
        raise ValueError(f"Expected 480 standard-dilution references, got {len(standards)}")
    joined = standards[keys].merge(
        summary.reset_index(), on=keys, how="left", validate="one_to_one", indicator=True
    )
    if not joined["_merge"].eq("both").all():
        raise ValueError("At least one standard reference does not map to a raw curve")

    raw_standards = standards[keys].merge(
        raw, on=keys, how="left", validate="one_to_many"
    )
    results: dict[str, dict[str, float | int | str]] = {}
    for channel in ("HIV", "IC"):
        feature_rows = []
        for (serial, run), group in raw_standards.groupby(keys, sort=False):
            group = group.sort_values("cycle")
            mr, fcn, fcna = _curve_features(
                group["cycle"].to_numpy(dtype=float),
                group[channel].to_numpy(dtype=float),
            )
            feature_rows.append({"serial": serial, "run": run, "mr": mr, "fcn": fcn, "fcna": fcna})

        candidate = pd.DataFrame(feature_rows)
        target = standards[keys + [f"mr_{channel}", f"fcna_{channel}"]]
        compared = candidate.merge(target, on=keys, validate="one_to_one")
        mr_error = (compared["mr"] - compared[f"mr_{channel}"]).abs()
        fcna_error = (compared["fcna"] - compared[f"fcna_{channel}"]).abs()
        results[channel] = {
            "n": int(len(compared)),
            "mr_mae": float(mr_error.mean()),
            "mr_median_absolute_error": float(mr_error.median()),
            "mr_p95_absolute_error": float(mr_error.quantile(0.95)),
            "mr_pearson_r": float(compared["mr"].corr(compared[f"mr_{channel}"])),
            "fcna_mae_cycles": float(fcna_error.mean()),
            "fcna_median_absolute_error_cycles": float(fcna_error.median()),
            "fcna_p95_absolute_error_cycles": float(fcna_error.quantile(0.95)),
            "fcna_pearson_r": float(compared["fcna"].corr(compared[f"fcna_{channel}"])),
        }

    payload = {
        "assessment_date": "2026-12-16",
        "scope": "exploratory_reconstruction_only",
        "source_archive": str(ARCHIVE.relative_to(ROOT)).replace("\\", "/"),
        "source_archive_sha256": hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
        "raw_curve_count": int(len(summary)),
        "raw_curve_cycles": 50,
        "standard_reference_count": int(len(standards)),
        "unmapped_standard_count": int((joined["_merge"] != "both").sum()),
        "algorithm": {
            "smoothing": "centered 5-point moving average",
            "ratio": "signal[n] / signal[n-1] - 1",
            "interpolation": "cubic spline at 0.01-cycle resolution",
            "mr": "maximum interpolated ratio",
            "fcn": "cycle coordinate at maximum ratio",
            "fcna": "fcn - log2(mr)",
            "response_shift": 0.0,
            "baseline_slope_correction": "not applied",
            "cq": "not reconstructed",
        },
        "channels": results,
        "decision": (
            "Do not connect this candidate extractor to inference. MR agreement is close, "
            "but FCNA has a material systematic cycle discrepancy and Cq is not reconstructed."
        ),
    }
    OUTPUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Exploratory reconstruction of artus HIV raw-curve features",
        "",
        "Assessment date: 2026-12-16",
        "",
        "## Scope",
        "",
        "This is a reproducible software/data-integrity experiment on public research standard-dilution curves. It is not a clinical-performance evaluation and is not wired into any inference endpoint.",
        "",
        f"- Raw curves: {payload['raw_curve_count']:,}, each with 50 cycles.",
        f"- Standard-dilution references: {payload['standard_reference_count']:,}; unmapped standards: {payload['unmapped_standard_count']}.",
        f"- Source archive SHA-256: {payload['source_archive_sha256']}.",
        "",
        "## Candidate algorithm",
        "",
        "- Centered 5-point moving average.",
        "- Ratio[n] = Signal[n] / Signal[n-1] - 1.",
        "- Cubic-spline interpolation at 0.01-cycle resolution.",
        "- MR = max(Ratio), FCN = cycle at max(Ratio), FCNA = FCN - log2(MR).",
        "- No response shift or baseline-slope correction; Cq is not reconstructed.",
        "",
        "## Comparison against the dataset's precomputed features",
        "",
        "| Channel | n | MR MAE | MR Pearson r | FCNA MAE (cycles) | FCNA Pearson r |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for channel, metrics in results.items():
        lines.append(
            f"| {channel} | {metrics['n']} | {metrics['mr_mae']:.6f} | "
            f"{metrics['mr_pearson_r']:.4f} | {metrics['fcna_mae_cycles']:.4f} | "
            f"{metrics['fcna_pearson_r']:.4f} |"
        )
    lines += [
        "",
        "## Interpretation and release decision",
        "",
        "The candidate reproduces MR closely, but FCNA differs by several cycles on average. High correlation does not remove this systematic disagreement. The article describes instrument-specific baseline-slope correction and a fourth-order zero-phase filter; this candidate does not reproduce that full preprocessing chain. Therefore these values must not be used as model inputs, and no production parser or API integration is enabled.",
        "",
        "The next software step is to establish the exact preprocessing/FCN convention from the source method or an independently supplied reference implementation, then rerun this fixed 480-run comparison without tuning against the holdout. The raw-to-reference key mapping is verified; feature-level equivalence is not.",
        "",
        "## Reproduction",
        "",
        "python scripts/audit_hiv_raw_curve_feature_reconstruction.py",
        "",
        "Machine-readable metrics: hiv_raw_curve_feature_reconstruction_2026-12-16.json.",
    ]
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_MD.relative_to(ROOT)}")
    print(f"Wrote {OUTPUT_JSON.relative_to(ROOT)}")
    for channel, metrics in results.items():
        print(
            f"{channel}: n={metrics['n']}, MR_MAE={metrics['mr_mae']:.6f}, "
            f"FCNA_MAE={metrics['fcna_mae_cycles']:.4f}, "
            f"FCNA_r={metrics['fcna_pearson_r']:.4f}"
        )


if __name__ == "__main__":
    main()
