# Real qPCR CSV ingestion contract

Status: software-side ingestion hardening; not evidence of clinical or laboratory validation.

## Accepted row formats

The CSV importer accepts a row when it has a sample or well identifier and at least one of:

1. A Ct/Cq summary column.
2. A vector-valued raw fluorescence column (semicolon, pipe, whitespace, or comma separated).
3. At least ten numbered cycle/fluorescence columns, such as `Cycle 1` â€¦ `Cycle 40`, `Rn 1` â€¦, or `RFU 1` â€¦.

Numbered cycle columns are ordered numerically, not lexicographically. A missing or non-numeric cycle value is not replaced with zero. If neither a valid Ct nor a complete parseable curve is present for a row, import fails with the row number.

## Measurement integrity

- Ct/Cq is imported only when present in the source.
- Quality score, signal-to-noise and amplification efficiency remain null unless their own source columns are present.
- The importer does not derive QC values from Ct. Ct is not a proxy for instrument QC.
- Raw row values are retained in `ImportedQpcrWell.raw_row`.
- A Ct-only export can be ingested as a summary record, but it is not a raw-curve validation record.
- Curve-only exports are accepted without requiring a precomputed Ct.

## Provenance required for relevant-environment validation

For every real run, retain the original file unchanged and record, outside the model feature matrix:

- source laboratory and responsible operator / reviewer;
- instrument manufacturer, model, serial or anonymized device ID, software and export version;
- run / plate / card identifier and well position;
- assay / kit identifier, reagent lot, expiry and calibration lot;
- collection / processing dates at the minimum precision permitted by governance;
- reference method and reference result, including how discordant / indeterminate results are adjudicated;
- original file SHA-256, source location, retrieval/import timestamp and parser version.

Do not use sample, patient, plate or instrument identifiers as model predictors. Use them for grouping, traceability and independent holdout design only. De-identify or pseudonymize identifiers before they enter the project repository.

## API import provenance manifest

The `POST /api/v1/import/qpcr` endpoint records an append-only `qpcr.imported` audit event containing:

- original upload filename and byte size;
- SHA-256 of the exact uploaded bytes;
- content-addressed raw-file storage URI returned by the configured S3/MinIO storage service (or local fallback path if object storage is unavailable);
- application/parser version and selected parser family (CSV or RDML);
- batch and calibration lot;
- optional device ID, instrument model, laboratory ID, operator code, assay ID, run ID and reference method.

The device ID is also copied to each imported sample record when supplied. The remaining provenance fields are retained in the hash-chained audit detail and are not added to model features. Optional fields are not proof of completeness: a run must not qualify for validation evidence until the laboratory completes and reviews the required provenance and reference-result record. The import endpoint now archives the exact uploaded bytes under `qpcr-imports/{sha256-prefix}/{sha256}.{csv|rdml}` and records the returned storage URI in the audit event. The content-addressed key makes identical uploads address the same object; it does not itself enforce immutability. Production deployment must verify S3/MinIO access controls, encryption, versioning/object-lock or equivalent retention controls, backup/restore, and governance. The storage service permits local-disk fallback only outside production, for both upload and download. In `production`, object-storage upload or download failure raises an error; the service neither writes nor reads a local fallback copy.

## Dataset-specific boundaries

- qPCR-amp-call provides raw TaqMan Array Card fluorescence and manual amplification labels. Its `truth` label means amplification, not disease status. It is suitable for analytical software development and card-grouped benchmarking, not independent clinical validation.
- artus HIV-1 includes raw amplification data in Dataverse tabular files. A dataset-specific parser and verified raw-to-reference mapping are still required before it can be used as an independent validation cohort.
- Arizona surveillance is derived Ct/outcome data, not raw curves, and remains excluded pending reuse and governance clearance.

## Release gate

Do not mark a dataset as real-world validation evidence until provenance and reference labels have been reviewed. Do not promote a model or claim whole-product TRL 5 from parser tests, public research archives, simulated data, or model metrics alone. The relevant-environment evidence must come from the intended laboratory workflow with independently reference-confirmed results and reviewed acceptance criteria.


## Passive-reference normalization update â€” 2026-12-15

The QuantStudio raw-data mapper now supports an explicitly selected passive-reference filter set. When supplied, it computes reporter/passive-reference values per Well/Cycle (for example, FAM/ROX) and records the source channel, passive-reference channel, and preprocessing method in provenance. It rejects missing/non-finite channels and non-positive passive-reference values.

This is an opt-in transformation, not an automatic assumption. The caller must explicitly map filter sets and provide an independent signal-compatibility review reference. The public QS7 Pro benchmark supports FAM/ROX to Rn for that file only; it does not yet prove compatibility for the provisional QuantStudio 5 target or resolve the original qPCR-amp-call training archive preprocessing discrepancy. Do not activate inference until the exact QS5 export has been reviewed.


## QuantStudio text-export preview â€” 2026-12-16

The authenticated endpoint `POST /api/v1/import/quantstudio/preview` parses a QuantStudio text export without creating sample records or running any model. The parser retains the File Header, Sample Setup Data, Raw Data, Amplification Data, Multicomponent Data and Results Data sections when present. The preview response exposes instrument metadata, section row counts, well/cycle counts, channel/target names and cross-well cycle-set consistency counts; it does not return sample names or raw measurement values.

The exact uploaded bytes are stored under a SHA-256-addressed `.txt` object key and the `qpcr.quantstudio_previewed` audit event records the hash, storage URI, parser version and section summary. The endpoint is fail-closed if source archival fails. The response always marks `signal_compatibility_status=not_established` and `diagnostic_use_permitted=false`. It is an ingestion/inspection path only: it does not call the QuantStudio model mapper, does not persist samples, and does not establish that the file's signal representation matches model training data.

The parser and preview API are covered by synthetic export fixtures and regression tests. A public QS5 example workbook is not a physical instrument run; no physical QuantStudio export has been accepted as compatibility evidence in this software-only checkpoint.


### QuantStudio signal semantics — official export specification

Thermo Fisher's QuantStudio 3/5 export guide distinguishes the signal stages: Raw Data contains unnormalized fluorescence per filter set; Amplification Data contains Rn normalized to the passive reference and, when exported, baseline-compensated Delta Rn. The preview response therefore exposes the Passive Reference metadata and the Amplification Data measurement-column names separately from Raw Data filter-set names. It does not convert one stage into another.

The optional mapper's reporter/passive-reference division is only a candidate transformation. It must not be described as vendor Rn or treated as equivalent to the training signal without a paired, independently reviewed comparison. Source: Thermo Fisher Scientific, *QuantStudio Design and Analysis desktop Software Command-Line Application Guide*, publication MAN0010409, pp. 27–34: https://documents.thermofisher.com/TFS-Assets/LSG/manuals/MAN0010409_QuantStudio_CLA_UG.pdf
