# qPCR Curve Models — Research Evaluation

## Data reconstruction
- Raw archive: 8,000 cycle rows × 387 columns (40 cycles, 100 cards, FAM/VIC).
- Labeled table: 56,539 unique (card, position, dye) wells across 93 cards.
- All 56,539 labeled wells matched one-to-one to reconstructed raw curves.
- Each 40-cycle curve was normalized as curve - min(curve) + 1, matching the supplied R pipeline.

## Primary evaluation: card-grouped holdout
A fixed GroupShuffleSplit (20%, random_state=42) was grouped by numeric card:
- Train: 44,987 wells / 74 cards.
- Holdout: 11,552 wells / 19 cards.
- Card overlap: 0.
- Holdout: 9,683 negative and 1,869 positive.

### Amplification classifier (truth)
| Metric | Result |
|---|---:|
| Accuracy | 0.996797 |
| Balanced accuracy | 0.991829 |
| Precision | 0.995671 |
| Sensitivity | 0.984484 |
| Specificity | 0.999174 |
| F1 | 0.990046 |
| ROC-AUC | 0.997880 |
| PR-AUC | 0.996877 |

Confusion matrix: TN=9,675; FP=8; FN=29; TP=1,840.

### Ct regression
Trained and evaluated only on true-positive wells:
- Positive training wells: 6,323
- Positive holdout wells: 1,869
- MAE: 0.632958 cycles
- RMSE: 1.247853 cycles
- R²: 0.937518
- Within ±1 cycle: 83.31%
- Within ±2 cycles: 96.90%

## Secondary archive dataset: niger_final.csv
This file was not used to fit either model in this run. On its 108,675 rows with truth:
- ROC-AUC: 0.999835
- PR-AUC: 0.999552
- Balanced accuracy: 0.993677
- Ct MAE on 30,901 positives: 0.777950 cycles
- Ct RMSE: 1.116402 cycles

The archive does not establish the full provenance or laboratory/instrument independence of niger_final.csv. These numbers are therefore a secondary archive-dataset evaluation, not a claim of independent external validation.

## EQA limitation
Three EQA result workbooks and the MALED comparison workbook are present. However, the raw fluorescence files referenced by the R script (file1.csv, file2.csv, file3.csv) are absent. The supplied EQA result workbooks contain reference CT calls but not the 40-cycle curves required for model inference. EQA model validation could not be performed.

## Reproduction
```bash
python scripts/train_qpcr_curve_models.py --archive qPCR-amp-call-v1.0.0.zip --output artifacts/qpcr_curves
```

## Limitations
Research-only results. No prospective, clinical, cross-laboratory, or cross-instrument validation was performed. Do not use for diagnosis, patient reporting, or treatment decisions. Model metrics alone do not establish TRL 5 for the complete product.
