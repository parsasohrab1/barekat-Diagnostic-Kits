# qPCR Random Forest — Research Evaluation

## Method
- Algorithm: RandomForestClassifier for `truth` and RandomForestRegressor for `ct` on true-positive wells.
- Input: 40 fluorescence-cycle features reconstructed from `raw_training.csv`.
- Normalization: each curve is transformed as `curve - min(curve) + 1`.
- Split: fixed 80/20 GroupShuffleSplit (`random_state=42`) grouped by numeric `card`.
- Train: 44,987 wells / 74 cards. Holdout: 11,552 wells / 19 cards. Card overlap: 0.
- Classifier: 500 trees, `max_features=sqrt`, `class_weight=balanced_subsample`.
- Ct regressor: 500 trees, `max_features=1.0`; fit and score only on `truth=1`.

## Primary holdout metrics

### Amplification classifier
| Metric | Random Forest |
|---|---:|
| Accuracy | 0.996364 |
| Balanced accuracy | 0.990707 |
| Precision | 0.995122 |
| Sensitivity | 0.982343 |
| Specificity | 0.999071 |
| F1 | 0.988691 |
| ROC-AUC | 0.997648 |
| PR-AUC | 0.996009 |

Confusion matrix: TN=9,674; FP=9; FN=33; TP=1,836.

### Ct regression
- Positive training wells: 6,323
- Positive holdout wells: 1,869
- MAE: 0.649700 cycles
- RMSE: 1.348925 cycles
- R²: 0.926987
- Within ±1 cycle: 83.09%
- Within ±2 cycles: 96.90%

## Comparison with previous XGBoost run
Both runs use the same card-grouped split and the same 40 cycle features.
- XGBoost classifier ROC-AUC: 0.997880; Random Forest: 0.997648.
- XGBoost classifier sensitivity: 0.984484; Random Forest: 0.982343.
- XGBoost Ct MAE: 0.632958; Random Forest: 0.649700.
- XGBoost Ct RMSE: 1.247853; Random Forest: 1.348925.

On this split, XGBoost is slightly better on the principal classification and Ct regression metrics. Random Forest is retained as a benchmark, not selected as the production model.

## Secondary archive evaluation
`niger_final.csv` was not used for fitting. Results are recorded in `metrics.json`. Its provenance and laboratory/instrument independence are not established, so this is not claimed as independent external validation.

## Limitations
Research-only results. No clinical, prospective, cross-laboratory, or cross-instrument validation has been performed. EQA raw fluorescence curves are unavailable. Do not use for diagnosis or patient reporting. These metrics do not establish TRL 5 for the complete product.

## Reproduction
```bash
python scripts/train_qpcr_random_forest.py --archive qPCR-amp-call-v1.0.0.zip --output artifacts/qpcr_random_forest
```
