# qPCR Approximate RBF-SVM Benchmark

## Scope
Research-only benchmark for binary amplification classification (truth) and Ct regression on truth-positive wells. Curves were reconstructed from raw_training.csv and joined one-to-one to qpcr_training_data.csv.

## Split and preprocessing
- 56,539 labeled wells; 40 cycle features.
- GroupShuffleSplit: 80/20, random_state=42, grouped by card.
- 44,987 training wells across 74 cards; 11,552 holdout wells across 19 cards.
- Card overlap: 0.
- Per-curve normalization: curve - min(curve) + 1.

## Method
An exact RBF SVC on the full training set would be computationally expensive. This benchmark uses RBFSampler with 1,024 random Fourier features followed by LinearSVC for classification and LinearSVR for Ct regression. This is an approximate RBF-SVM, not exact kernel SVC. Classification output is a decision score, not a calibrated probability.

## Holdout results

### Classification
- Accuracy: 0.995325
- Balanced accuracy: 0.988792
- Precision: 0.991870
- Sensitivity: 0.979133
- Specificity: 0.998451
- F1: 0.985460
- ROC-AUC: 0.998479
- PR-AUC: 0.996731
- Confusion matrix: TN=9668, FP=15, FN=39, TP=1830

### Ct regression on true-positive wells
- Train positive wells: 6323
- Holdout positive wells: 1869
- MAE: 0.927740 cycles
- RMSE: 1.556725 cycles
- R²: 0.902759
- Within ±1 cycle: 72.45%
- Within ±2 cycles: 90.26%

## Interpretation
The approximate RBF-SVM provides strong discrimination, but on the fixed grouped holdout it does not outperform XGBoost or Random Forest on balanced accuracy, sensitivity, specificity, or Ct MAE. It should remain a benchmark rather than the selected candidate based on current evidence.

## Limitations
- Approximate RBF kernel, not exact kernel SVC.
- Decision scores are not calibrated probabilities.
- No independent external validation established in this run.
- No prospective, inter-laboratory, inter-instrument, or clinical validation.
- Research-only; not suitable for diagnosis or patient reporting.
