# Exploratory reconstruction of artus HIV raw-curve features

Assessment date: 2026-12-16

## Scope

This is a reproducible software/data-integrity experiment on public research standard-dilution curves. It is not a clinical-performance evaluation and is not wired into any inference endpoint.

- Raw curves: 2,563, each with 50 cycles.
- Standard-dilution references: 480; unmapped standards: 0.
- Source archive SHA-256: 75ceeb0c9eee552f2e823a75a2644d22ee7fdd8de6b83e383875594f0e2c4b27.

## Candidate algorithm

- Centered 5-point moving average.
- Ratio[n] = Signal[n] / Signal[n-1] - 1.
- Cubic-spline interpolation at 0.01-cycle resolution.
- MR = max(Ratio), FCN = cycle at max(Ratio), FCNA = FCN - log2(MR).
- No response shift or baseline-slope correction; Cq is not reconstructed.

## Comparison against the dataset's precomputed features

| Channel | n | MR MAE | MR Pearson r | FCNA MAE (cycles) | FCNA Pearson r |
|---|---:|---:|---:|---:|---:|
| HIV | 480 | 0.000566 | 0.9993 | 3.1344 | 0.9990 |
| IC | 480 | 0.001218 | 0.9933 | 2.8029 | 0.9663 |

## Interpretation and release decision

The candidate reproduces MR closely, but FCNA differs by several cycles on average. High correlation does not remove this systematic disagreement. The original Shain et al. maxRatio paper describes baseline-slope correction and a fourth-order zero-phase filter in its Abbott m2000 implementation. The artus dataset paper says its maxRatio transform followed prior methods but does not disclose every preprocessing parameter used for these curves. This candidate therefore cannot claim exact reconstruction. Therefore these values must not be used as model inputs, and no production parser or API integration is enabled.

The next software step is to establish the exact preprocessing/FCN convention from the source method or an independently supplied reference implementation, then rerun this fixed 480-run comparison without tuning against the holdout. The raw-to-reference key mapping is verified; feature-level equivalence is not.

## Reproduction

python scripts/audit_hiv_raw_curve_feature_reconstruction.py

Machine-readable metrics: hiv_raw_curve_feature_reconstruction_2026-12-16.json.

