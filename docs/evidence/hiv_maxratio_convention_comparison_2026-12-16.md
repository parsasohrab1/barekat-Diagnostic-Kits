# HIV maxRatio FCNA convention comparison

Scope: exploratory comparison on 480 public artus HIV standard-dilution runs; not validation.

| Channel | Convention | MAE (cycles) | Median AE | P95 AE | Bias |
|---|---|---:|---:|---:|---:|
| HIV | log2_unrounded | 3.1344 | 3.1078 | 3.4372 | -3.1344 |
| HIV | log2_rounded | 3.1345 | 3.1067 | 3.4383 | -3.1345 |
| HIV | natural_log_rounded | 3.9779 | 3.9497 | 4.3610 | -3.9779 |
| HIV | natural_log_unrounded | 3.9778 | 3.9499 | 4.3608 | -3.9778 |
| IC | log2_unrounded | 2.8029 | 2.7643 | 3.1860 | -2.8029 |
| IC | log2_rounded | 2.8030 | 2.7650 | 3.1852 | -2.8030 |
| IC | natural_log_rounded | 3.5275 | 3.4834 | 3.9271 | -3.5275 |
| IC | natural_log_unrounded | 3.5275 | 3.4830 | 3.9246 | -3.5275 |

## Interpretation

The qpcR manual describes FCNA using log base 2. The published R source uses R's natural-log log() and rounds MR/FCN before calculation. Natural-log increases MAE: HIV 3.9779 versus 3.1344 cycles; IC 3.5275 versus 2.8029 cycles. Rounding has negligible impact.

This does not resolve the feature mismatch or prove which exact processing version generated the dataset features. No candidate is approved or connected to inference.

Sources:
- qpcR manual: https://rdrr.io/cran/qpcR/man/maxRatio.html
- qpcR source: https://rdrr.io/cran/qpcR/src/R/maxRatio.r
- qpcR efficiency source: https://rdrr.io/cran/qpcR/src/R/eff.R
- Marongiu et al. artus HIV-1 study: https://f1000research.com/articles/9-1030/v3
