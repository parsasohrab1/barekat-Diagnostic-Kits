# HIV standard-dilution regression — research evidence

- Samples: 480 (382 train, 98 holdout)
- Independent runs: 122 (97 train, 25 holdout)
- Run overlap: 0
- Features: cq_HIV, mr_HIV, fcna_HIV, cq_IC, mr_IC, fcna_IC
- Target: `log10(conc_given)`
- MAE (log10): 0.002482
- RMSE (log10): 0.008093
- R² (log10): 0.999947
- Holdout prediction coverage: 100.0%

## Scope and limitations

This is a research-only model for standard dilution rows. It is **not** a patient viral-load
prediction model. Evaluation uses one run-grouped holdout split; no independent EQA,
laboratory, instrument, or clinical validation has been completed. It must not be used for
diagnosis, patient reporting, or clinical decisions. These results alone do not establish
TRL 5 for the complete product.

Reproduce with `python scripts/train_hiv_standard_model.py --archive data/real/dataverse_files.zip`.
