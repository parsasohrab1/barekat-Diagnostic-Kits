# Public qPCR dataset inventory

Assessment date: 2026-12-13. This inventory distinguishes raw amplification curves from derived Ct/clinical surveillance records.

## 1. qPCR-amp-call

- Repository: https://github.com/bbrintz/qPCR-amp-call
- Archive: https://zenodo.org/records/13798821
- DOI: https://doi.org/10.5281/zenodo.13798821
- Related paper: Brintz et al., *Automated post-run analysis of arrayed quantitative PCR amplification curves using machine learning*, Gates Open Research (2025), DOI: https://doi.org/10.12688/gatesopenres.16313.1
- Platform: TaqMan Array Card (TAC), a high-throughput arrayed qPCR platform.
- GitHub files inspected directly:
  - `raw_training.csv`: 30,921,212 bytes; 8,000 data rows Ã— 387 columns. Contains 40 cycles, 100 card IDs, FAM/VIC channels and 384 well-position columns per row.
  - `qpcr_training_data.csv`: 39,852,277 bytes; 56,539 data rows Ã— 63 columns. Contains card/dye/position identifiers, engineered curve features, `ct`, `truth`, and model-derived fields. The observed `truth` counts are 8,192 amplified and 48,347 not-amplified; Ct is missing for the 48,347 non-amplified records.
  - `niger_final.csv`: 77,948,217 bytes; 108,680 curve rows Ã— 46 columns. Contains 40 numbered cycle features (`Cyc1`â€“`Cyc40`), `Target Name`, `Well Position`, `Reporter` (FAM/VIC), `Ct`, and `truth`; 65 targets; 80,256 FAM rows and 28,424 VIC rows; 77,774 negative, 30,901 positive and 5 unlabeled rows. All 40 cycle values are present in every row. Local SHA-256: `fb89a8b178c3b4ef24e94145ee4368e6acf615474053169447701ca60483a7e6`. Stored at `data/real/qpcr_amp_call/niger_final.csv` (local-only; excluded from Git).
- Paper-level scale: the paper reports 165,214 amplification curves used for model development/testing and 1,472 reactions in an external EQA comparison. These are paper-reported totals and are distinct from the row counts in the individual CSV files listed above.
- Intended use: curve-level amplification classification and Ct estimation against the study's manual analysis labels. `truth` is an amplification label, not a disease diagnosis.
- Licence: the GitHub repository contains a CC0-1.0 LICENSE and the article states CC0 for the data. The Zenodo record page separately displays CC BY 4.0. The downloader targets the GitHub repository files; retain attribution and re-check the applicable terms before redistributing the Zenodo archive.
- Limitations: TAC-specific data; transfer to other qPCR instruments, kits, chemistries and laboratories must be tested. `niger_final.csv` has no card/run identifier or instrument provenance fields, so it is suitable only for exploratory out-of-source benchmarking until sample/run independence is established; do not claim it as an independent validation cohort. It is not QuantStudio 5 evidence. The three EQA result workbooks in the archive contain CT summaries only (Well Position, Sample Name, Target Name, CT), not raw cycle curves, so they cannot directly validate the curve classifier. Use card/run-grouped splits for datasets that expose those identifiers; never randomly split wells from the same card across train and test.

### Secondary public-dataset evaluation (2026-12-15)

- A candidate XGBoost classifier and Ct regressor were fitted on the TAC training source using a card-grouped 80/20 holdout; `niger_final.csv` was not used for fitting.
- Secondary labeled cohort: 108,675 curves; accuracy 99.523%, balanced accuracy 99.369%, sensitivity 99.010%, specificity 99.727%, ROC-AUC 0.999828, PR-AUC 0.999517.
- Ct regression on 30,901 truth-positive curves: MAE 0.780 cycles, RMSE 1.120 cycles, RÂ² 0.9583.
- This is an exploratory secondary benchmark only. The file does not expose reliable run/card/instrument identifiers; sample/run independence is unverified. It is TAC data, not QuantStudio 5 evidence. See [public secondary evaluation report](evidence/qpcr_public_secondary_evaluation.md) and machine-readable [metrics](evidence/qpcr_public_secondary_metrics.json).
- Formal product TRL remains TRL 4; these offline public-data metrics do not demonstrate an integrated prototype in a relevant laboratory environment.

## 2. artus HIV-1 qPCR

- Harvard Dataverse: https://doi.org/10.7910/DVN/0QQNPF
- Related article: Marongiu et al., *maxRatio improves the detection of samples with abnormal amplification profiles on QIAgen's artus HIV-1 qPCR assay*, F1000Research 9:1030, DOI: https://doi.org/10.12688/f1000research.25738.1
- Dataset version 2.0; release 2020-08-12; latest release 2021-08-26.
- Assay/platform: QIAGEN artus HIV-1 qPCR; dataset description reports 126 runs and 2,563 reactions, with HIV target and external-control channels.
- Public Dataverse tabular metadata:
  - `amplificationDataRaw.tab`: 128,150 observations; 1 variable; 5.4 MB displayed.
  - `dictionary.tab`: 18 observations; 3 variables; 1.1 KB displayed.
  - `viralLoads.tab`: 2,544 observations; 1 variable; 261.6 KB displayed.
- Licence/access: CC0 1.0; dataset and files are marked unrestricted in public metadata.
- Count discrepancy: dataset description says 2,563 reactions while the article abstract and viralLoads file metadata indicate 2,544. Reconcile after downloading and parsing the files.
- Intended use: raw curve/QC analysis and comparison of viral-load estimation methods. Do not treat the derived viral-load values as independent clinical ground truth without establishing their reference method and provenance.

## 3. Arizona SARS-CoV-2 Surveillance

- Dryad: https://doi.org/10.5061/dryad.z08kprrsh
- Related article: https://pmc.ncbi.nlm.nih.gov/articles/PMC12564657/
- File: `Surveillance_data_v2.csv`, approximately 291.97 MB.
- Dataset description: approximately 1.4 million saliva RT-PCR tests and 94,330 reported infections, collected 2020â€“2023.
- Assays: TaqPath COVID-19 Combo Kit 1.0 and Fast PCR Combo Kit 2.0; Ct variables include N, ORF1ab, S and internal controls (MS2/RNase P).
- Data type: derived Ct, test outcomes, sequencing and cohort metadata. It is not a raw amplification-curve dataset.
- Licence/reuse: the public landing page reviewed for this assessment did not clearly establish a reuse licence; it says to contact the authors for additional information. The file also contains pseudonymous sample/participant identifiers and demographic fields.
- Decision: do not download, mirror, or commit the row-level file until reuse terms and data-governance requirements are confirmed. If cleared, use only the minimum necessary variables and keep the data outside public source control.

## Real-data ingestion contract

The CSV importer accepts Ct-only rows, curve-vector rows, and numbered cycle-column rows. It preserves absent QC measurements as null and rejects incomplete curve-only rows rather than zero-filling. See [docs/REAL_DATA_INGESTION.md](REAL_DATA_INGESTION.md) for supported formats, provenance fields and release gates.

## Validation policy

1. Preserve each source file unchanged and record SHA-256, source URL, retrieval timestamp and licence.
2. Keep public research data separate from any project pilot or clinical data.
3. Do not use derived `ct`, `truth`, or post-run model output as predictors when those fields define the target; prevent label leakage.
4. Split qPCR-amp-call by card/run group, not random well-level rows.
5. Keep external EQA and any independent reference set out of training and model selection.
6. Public datasets support analytical research only; they do not establish clinical performance or TRL 5 in a relevant laboratory environment.


### Archive and raw-curve ingestion verification (2026-12-15)

- Both local public ZIP archives passed CRC checks; no duplicate member names, unsafe paths, encrypted members or symlink members were found. The qPCR-amp-call archive had 30 members (149,866,388 uncompressed bytes); the artus HIV-1 Dataverse archive had 3 members (5,944,866 uncompressed bytes).
- The TAC raw source was reconstructed into 76,800 curves (100 cards Ã— 2 channels Ã— 384 wells; 40 cycles each). All 56,539 labelled reference rows joined one-to-one to reconstructed curves; 20,261 reconstructed curves had no reference label and were excluded from the labelled feature matrix. The final matrix contains exactly 40 cycle columns and no non-finite values.
- Focused local tests: 25 passed across curve reconstruction, feature extraction, QuantStudio export parsing and mapper behavior.
- These results verify data ingestion and software behavior only. They do not prove QuantStudio/TAC signal equivalence or relevant-laboratory validation. Formal TRL remains 4. See [ingestion validation report](evidence/qpcr_public_data_ingestion_validation.md) and [machine-readable results](evidence/qpcr_public_data_ingestion_validation.json).


### Signal semantics and QuantStudio 5 compatibility assessment (2026-12-15)

The published qPCR-amp-call method describes FAM/VIC standardization against ROX before per-curve minimum normalization. The upstream training script applies the minimum shift to `raw_training.csv` without an explicit ROX division, and that file has no separate ROX column. The same upstream script explicitly divides EQA FAM/VIC values by ROX. Whether the released training file was pre-standardized is therefore not proven by the available source artifacts. QuantStudio 5 Raw Data is documented as pre-passive-reference-normalization, while Amplification Data contains processed Rn/Delta Rn values. Neither field is yet proven equivalent to the model's training representation. Keep the QuantStudio mapper gated; do not attest compatibility or activate inference until source preprocessing and a genuine instrument export are independently reconciled. Full assessment: [signal-semantics compatibility report](evidence/qpcr_signal_semantics_compatibility_assessment.md).


## Additional public external datasets screened â€” 2026-12-15

| Dataset | Use | Reference | Compatibility / decision |
|---|---|---|---|
| Figshare 10.6084/m9.figshare.30833918.v1, QuantStudio 7 Pro EDS | 40-cycle FAM/ROX cross-platform signal benchmark; source file SHA-256 e4e2081534994f39ae3342b4918472829660233bdfeb22e36326e6dd34ba177f | Vendor AmpStatus/Cq from same run | FAM/ROX numerically matches vendor Rn; not QS5 and not an orthogonal reference method. Source CC-BY-4.0; source file not copied into this repository. |
| PCRedux RAS002/RAS003 | 384 40-cycle curves; unanimous three-rater labels | Three human raters | No instrument, reporter dye, passive reference, or Ct metadata; not suitable for formal model performance claims. Files not copied into repository. |

### Raw amplification-to-reference mapping verification (2026-12-16)

- amplificationDataRaw.csv: 128,150 rows, 2,563 unique (serial, run) reactions, 50 cycles per reaction, cycles 1â€“50, with HIV and internal-control channels.
- viralLoads.csv: 2,544 unique (serial, run) reference rows. All 2,544 keys map one-to-one to complete raw curves; 19 raw curves have no corresponding reference row.
- All 480 type=std dilution rows map to complete raw curves.
- Duplicate (serial, run, cycle) rows and non-numeric channel values are rejected by the integrity test.
- Test: tests/test_real_model_runtime_smoke.py::test_public_artus_hiv_raw_curves_map_one_to_one_to_reference_runs.
- This verifies dataset integrity and linkage only. It does not establish a raw-signal feature extractor, assay performance, independent clinical validation, or patient-sample model readiness.

### Exploratory raw HIV curve feature reconstruction (2026-12-16)

- Added reproducible audit script: `scripts/audit_hiv_raw_curve_feature_reconstruction.py`.
- The script processes all 480 public standard-dilution runs using a candidate 5-point smoothing + ratio + 0.01-cycle cubic-spline workflow and compares MR/FCNA to the dataset's precomputed features.
- MR agreement is close (HIV MR MAE 0.000566; IC MR MAE 0.001218), but FCNA absolute error remains material (HIV 3.134 cycles; IC 2.803 cycles). Correlation is high but does not eliminate this systematic error.
- The candidate does not reproduce the full preprocessing chain or instrument-specific settings used to generate the published derived features; Cq is not reconstructed.
- Decision: do not connect candidate raw-curve features to the HIV model or inference API. The raw-to-reference mapping is proven, but feature-level equivalence is not. See [reconstruction report](evidence/hiv_raw_curve_feature_reconstruction_2026-12-16.md) and [machine-readable metrics](evidence/hiv_raw_curve_feature_reconstruction_2026-12-16.json).
