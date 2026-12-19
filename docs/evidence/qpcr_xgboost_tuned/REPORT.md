# Tuned XGBoost — qPCR curve benchmark

## Data and evaluation design
- 56,539 labeled wells and 40 cycle features.
- Curves reconstructed from `raw_training.csv`, joined one-to-one to `qpcr_training_data.csv`.
- Normalization: `curve - min(curve) + 1`.
- Locked split: `GroupShuffleSplit(test_size=0.20, random_state=42)`, grouped by card.
- Training: 44,987 wells / 74 cards. Holdout: 11,552 wells / 19 cards. Card overlap: 0.
- Hyperparameter selection used 3-fold `GroupKFold` within training only.

## Selected parameters
Classifier: `n_estimators=600, max_depth=4, learning_rate=0.04, min_child_weight=2, subsample=0.85, colsample_bytree=0.85, reg_lambda=3.0`.

Regressor: `n_estimators=700, max_depth=4, learning_rate=0.025, min_child_weight=2, subsample=0.85, colsample_bytree=0.85, reg_lambda=3.0`.

## Locked holdout — classifier, threshold 0.50
- ROC-AUC: 0.997908
- PR-AUC: 0.996805
- Balanced accuracy: 99.21%
- Sensitivity: 98.50%
- Specificity: 99.92%
- Precision: 99.57%
- Confusion matrix: TN=9,675; FP=8; FN=28; TP=1,841.

## Alternate research threshold
A threshold of 0.06 was selected by maximizing balanced accuracy on out-of-fold predictions from training only. On holdout: balanced accuracy 99.27%, sensitivity 98.82%, specificity 99.71%, precision 98.51%; TN=9,655; FP=28; FN=22; TP=1,847. This is not a clinically approved threshold.

## Ct regression — true-positive holdout wells
- MAE: 0.62887 cycles
- RMSE: 1.23361 cycles
- R²: 0.93894
- Within ±1 cycle: 84.16%
- Within ±2 cycles: 97.16%
- Train positives: 6,323; holdout positives: 1,869.

## Error review at threshold 0.50
There were 8 false positives and 28 false negatives.
- FAM: 7 FP, 14 FN; sensitivity 99.06%, specificity 99.88%.
- VIC: 1 FP, 14 FN; sensitivity 96.27%, specificity 99.97%.

The higher miss rate in the VIC subset warrants investigation with assay/dye-specific provenance and additional independent data. It does not establish a systematic dye effect.

## Limitations
The results are from one card-grouped holdout from the supplied archive. The secondary `niger_final.csv` is not treated as independent external validation because provenance and laboratory independence are not established. No prospective, inter-laboratory, inter-instrument, or clinical validation is established. Research-only; not suitable for diagnosis or patient reporting.


## Cycle-window ablation (locked holdout; exploratory)
The selected classifier parameters were retrained using only the first 30, 35, or all 40 cycle features, retaining the same card-grouped split.

| Cycles used | ROC-AUC | PR-AUC | Balanced accuracy | Sensitivity | Specificity | FN |
|---:|---:|---:|---:|---:|---:|---:|
| 30 | 0.96772 | 0.94361 | 92.63% | 85.66% | 99.61% | 268 |
| 35 | 0.99591 | 0.99275 | 98.45% | 97.00% | 99.90% | 56 |
| 40 | 0.99791 | 0.99681 | 99.21% | 98.50% | 99.92% | 28 |

Removing the final cycles reduces sensitivity substantially. Late-cycle measurements carry important discriminative information in this dataset; shortened-run use is not supported by the current evidence. This exploratory result requires follow-up with instrument- and assay-specific data.


### Concentration of false negatives by card
Of the 14 VIC false negatives at threshold 0.50, 10 occurred on holdout card 1 (10 of 132 VIC-positive wells on that card). This clustering makes card-level effects a priority for investigation. It does not identify the cause; the source card metadata, raw curves, plate layout, and label mapping should be audited before attributing it to assay chemistry or instrument behavior.
