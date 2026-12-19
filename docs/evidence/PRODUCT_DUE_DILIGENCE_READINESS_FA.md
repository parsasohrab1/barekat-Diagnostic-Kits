# Parsel Diagnostic Kits — Due Diligence Readiness

Assessment date: 2026-12-14  
Branch: `development`  
Scope: repository evidence and software controls only. This is not an external expert opinion, clinical validation report, regulatory clearance, or TRL certification.

## Executive status

- Current whole-product position: **TRL 4; TRL 5 not yet demonstrated**.
- The software and research evidence package is materially more reviewable than a prototype-only submission.
- GitHub Actions CI run [49301847713](https://github.com/Parsel-Official/Parsel-Diagnostic-Kits/actions/runs/49301847713) for exact code commit `cfd422ca897a363c2b44d6c704b4433aefd6cb13` completed successfully on 2026-12-14. All four jobs passed: Unit tests, Lint, Audit committed public qPCR archives, and Docker build.
- The product still lacks verified end-to-end operation in the intended laboratory environment using the intended instrument/assay and independent reference results.
- A domain expert must determine whether the evidence meets the applicable TRL framework and intended-use requirements.

## Evidence available for review

| Area | Repository evidence | What it establishes |
|---|---|---|
| Research model — qPCR amplification curves | `docs/evidence/qpcr_xgboost_tuned/` | Reproducible research performance on a grouped holdout from the source dataset; not clinical disease accuracy |
| Research model — HIV dilution standards | `docs/evidence/hiv_standard/` | Regression performance on held-out standard runs; not patient viral-load validation |
| Dataset provenance and limitations | `docs/DATASET_INVENTORY.md` | Source-level dataset inventory, intended scope and limitations |
| Data ingestion | `docs/REAL_DATA_INGESTION.md`, CSV/RDML importers and tests | Import handling, rejection of incomplete curves and avoidance of fabricated QC values |
| Raw-file traceability | `src/parsel_diagnostics/api/routes/import_qpcr.py`, `src/parsel_diagnostics/core/storage.py`, `tests/test_qpcr_raw_archive.py` | SHA-256 of uploaded bytes, content-addressed object key, audit URI and fail-closed production storage behavior |
| Software verification | GitHub Actions CI | Test/lint/archive-audit/container-build status for the specific commit shown by the run |
| Validation plan | `docs/validation/CLINICAL_PERFORMANCE_VALIDATION_PROTOCOL_FA.md`, `docs/validation/INDEPENDENT_VALIDATION_EXECUTION_RECORD_TEMPLATE_FA.md` | Draft study framework and blank execution record; neither proves that a study has occurred |
| Intended use and module boundaries | `docs/product/INTENDED_USE_AND_PRODUCT_BOUNDARY_FA.md`, `docs/product/MODULE_SEPARATION_AND_VALIDATION_MATRIX_FA.md` | Provisional two-module scope, separate data/model/validation boundaries and remaining integration work |
| Research inference wrappers | `src/parsel_diagnostics/ml/qpcr_curve.py`, `src/parsel_diagnostics/ml/hiv_dilution.py` and matching tests | Checksum-pinned research inference; qPCR amplification/Ct only and HIV standard-dilution rows only; not yet exposed through module-specific API endpoints |
| TRL gap analysis | `docs/evidence/TRL5_FINAL_GAP_ASSESSMENT_FA.md` | Current known blockers and evidence boundaries |

## Critical controls added during this readiness pass

### Production configuration fails closed

Production settings now reject:
- disabled authentication;
- debug mode;
- simulated pipeline mode;
- default or short JWT and edge-bundle secrets;
- bundled development database and S3 credentials;
- Redis URLs without authentication.

The checked-in `.env.example` is explicitly labelled development-only. Production still requires the operator to supply unique secrets and credentials through a secure deployment mechanism; the repository does not prove that a production environment has been configured.

### Invalid self-validation path blocked

The previous clinical-validation service fitted a new model on the same dataset it evaluated, then permitted the resulting resubstitution score to be signed. That is not independent validation and could create a misleading pass.

The endpoint now records the protocol as `blocked`, marks `passed=false`, records the reason in the audit trail, and refuses sign-off. This is intentionally fail-closed. It remains blocked until the implementation evaluates a pre-trained, checksum-verified, locked model against a provenance-verified independent holdout cohort under a pre-specified analysis plan.

## Additional software safeguards and module separation

### Two independent research modules

- **QPCR-CURVE:** separate amplification classifier and Ct regressor; 40-cycle schema; training-compatible baseline normalization; artifact SHA-256 verification; threshold is included in each inference result. The output is an amplification pattern and Ct estimate, not disease status.
- **HIV-DILUTION:** separate regressor; only rows explicitly marked `type=std` are accepted; `ukn`, `ntc` and patient rows are rejected; artifact SHA-256 and feature count are checked. The output is a research estimate for standard-dilution rows, not patient viral load.
- Both inference services load model artifacts through training-generated manifests. The training artifacts themselves are not committed as runtime production artifacts; they must be generated, reviewed and deployed through a controlled process.
- The two services are not yet connected to independent authenticated API endpoints, upload workflows, deployment settings or a module-specific production registry. They remain research-only.

### Model lifecycle and evaluation controls

- Generic ML dataset paths are restricted to the application data directory.
- Exploratory evaluation endpoints are disabled in production; non-production evaluation uses grouped out-of-fold analysis.
- Classifier training now evaluates the saved artifact on the held-out partition, and the result basis is explicitly recorded as holdout.
- Model registry promotion rejects staging models and requires a matching recorded validation protocol; A/B challengers must be validated; forced promotion is routed through change control; rollback excludes unvalidated candidates.
- These controls improve software governance. They do not replace an independent laboratory validation study.

## Remaining gates before a defensible TRL 5 review

### Must be completed in the relevant laboratory environment
1. Obtain formal owner/laboratory approval of the provisional Intended Use for each module; confirm the target instrument, assay/kit, sample/material type, export format and exact role of each output.
2. Complete the separate authenticated API and upload integration for both research modules, then run representative real instrument exports through the deployed product from upload to QC, inference and report.
3. Preserve the independent reference-method result for each included sample and define discordance adjudication before analysis.
4. Use a locked model and a holdout cohort that was not used for training, feature selection, threshold selection or tuning.
5. Demonstrate the intended instrument, reagent lot and relevant operating conditions; document invalids, exclusions and missing data.
6. Have the protocol, acceptance criteria, statistical analysis and results reviewed by an independent qualified laboratory/statistical expert.
7. Record environment identity, software/model hashes, operator roles, timestamps, raw-file hashes and audit verification.

### Must be completed for deployment assurance
1. Generate and checksum the module model artifacts from the recorded training scripts, then configure their manifest paths and access controls in a controlled staging deployment.
2. Verify authentication, role separation, tenant isolation and audit access with negative as well as positive tests.
3. Configure encryption in transit/at rest, least-privilege storage credentials, retention/versioning or object-lock controls, backups and a witnessed restore test.
4. Run integration and load tests against the actual deployment topology; Docker image build is not an integration test.
5. Measure edge performance on the target low-power hardware, not the developer workstation.
6. Verify model artifact checksums, registry state, rollback and release/change-control records.

## Expert review checklist

- [ ] Intended use and product boundary approved.
- [ ] Intended instrument, assay and sample matrix confirmed.
- [ ] Real relevant-environment workflow witnessed.
- [ ] Independent reference labels and adjudication verified.
- [ ] Model frozen before holdout evaluation.
- [ ] Statistical plan and sample-size rationale approved.
- [ ] Sensitivity/specificity and confidence intervals reviewed where applicable.
- [ ] Invalid rate, missingness, subgroup and lot/device effects reviewed.
- [ ] Raw data, hashes, audit trail and access controls verified.
- [ ] Production deployment, backup and restore evidence inspected.
- [ ] Residual risks and limitations accepted by the responsible expert.
- [ ] TRL level and scope formally signed by the authorized reviewer.

## Explicit limitations

- A successful CI run demonstrates only the checks implemented in that workflow for its exact commit.
- Public research datasets are not a substitute for an independent cohort from the intended environment.
- The qPCR amplification-curve task and HIV dilution-standard regression task are distinct; they must not be combined into one clinical intended-use claim.
- The new inference wrappers are research-only software components; until API integration, deployment configuration and independent module-specific validation are complete, they are not a released diagnostic workflow.
- No code change, simulated dataset, public benchmark or draft protocol can stand in for a real laboratory study or an expert's formal determination.
- Until the remaining gates are evidenced, whole-product TRL 5 must not be claimed.

## Review entry

The reviewer should record name, role/qualification, organization, review date, exact commit SHA, documents inspected, deviations, decision, conditions and signature in a controlled record outside this developer-authored draft.

## Software readiness update - 16 December 2026

This section supersedes earlier statements in this document that the two research inference modules had no dedicated API endpoints.

### Current software changes

- Dedicated authenticated upload/inference endpoints are implemented:
  - `POST /api/v1/research-models/qpcr-curve`
  - `POST /api/v1/research-models/hiv-dilution`
- Both endpoints require `ML_MANAGE`, enforce a bounded CSV upload, restrict model manifests to the configured model directory, hash the exact uploaded bytes, emit module-specific audit events and return a typed research-only response.
- The qPCR response explicitly marks Ct as exploratory and not permitted for operational use. The HIV endpoint only accepts standard-dilution rows through its predictor and does not return qPCR Ct metadata.
- HTTP-level regression tests now cover successful uploads to both routes, permission rejection, upload-size rejection, response contracts and audit module identifiers.
- Research model packaging now stages and verifies bundles before publishing them. A failed load or checksum validation preserves the previous valid bundle.
- A separate audit found that the general diagnostic classifier registry referenced a locked `v3` model that had no corresponding artifact, checksum or validation-protocol ID. Placeholder registry metrics were removed; non-development inference now fails closed with HTTP 503 unless a registered, checksummed and protocol-linked model artifact is present. Rule-based fallback is development-only. The qPCR-amp-call `truth` label is an amplification label, not a disease reference label, so it is not repurposed as a general disease classifier. See `docs/evidence/MAIN_DIAGNOSTIC_MODEL_ARTIFACT_GAP_FA.md`.
- qPCR models are reserialized during packaging to refresh legacy XGBoost pickle state. Both source and packaged SHA-256 values are retained in the manifest.
- Research inference uploads are archived as exact content-addressed CSV objects under module-specific S3 keys. Their URI, SHA-256, filename, size, model checksum and module identifier are recorded in audit; an unavailable archive returns 503 and the inference result is not returned.
- The runtime handoff ZIP was rebuilt from the reserialized model bundles; all seven files passed SHA-256 verification after extraction.

### Verification records

- Commit `71e0da6`: CI and Infrastructure Integration completed successfully. CI recorded 230 passed, 2 skipped; the infrastructure workflow verified PostgreSQL, Redis, MinIO, API, Celery, password-rotation migration rollback/upgrade, and PostgreSQL backup/restore.
- Commit `41acf17`: GitHub CI completed Unit Tests with **234 passed, 2 skipped and 1 non-blocking warning**. Lint, public archive audit, dependency vulnerability audit and SPDX SBOM generation also succeeded. Docker Build and Infrastructure Integration were still running when this update was prepared.
- Commit `1ac655a`: added HTTP-level research endpoint tests. GitHub Actions completed successfully: **238 passed, 2 skipped and 1 non-blocking warning**; Lint, public archive audit, dependency vulnerability audit, SPDX SBOM, Docker Build and Infrastructure Integration all passed.
- The dependency audit for commit `41acf17` reported: **No known vulnerabilities found**. The SPDX SBOM was generated and uploaded as a GitHub Actions artifact.

Latest source commit at the time of writing: `1ac655a2aabb4d488bbe9dccaf4c941eeffc9fa8`.

## Verification update - 16 December 2026

This entry supersedes the earlier latest-commit reference above.

- Commit c7b506c: **241 passed, 2 skipped, 1 warning**. Lint, public archive audit, dependency audit, SPDX SBOM, Docker Build and Infrastructure Integration all passed. Infrastructure checks confirmed password-rotation migration rollback/upgrade, PostgreSQL backup/restore across 26 tables, and PostgreSQL/Redis/MinIO/API/Celery integration.
- Commit f4b6968: **251 passed, 2 skipped, 1 warning**. Lint, public archive audit, dependency audit/SBOM, Docker Build and Infrastructure Integration all passed.
- Commit d6711d2: **255 passed, 2 skipped, 1 warning**. Lint, archive audit and dependency audit/SBOM passed. Docker Build and Infrastructure Integration were still running when this entry was prepared.
- The d6711d2 change also makes readiness report the main diagnostic model separately. Development marks it not_required; non-development readiness returns HTTP 503 if the trusted main classifier artifact is unavailable.
- Latest source commit: d6711d2bb74967dc04fb6f1565e7fe5f8d48efbc.
- Commit pending after d6711d2: committed pytest integration tests now exercise the actual qPCR and HIV model artifacts through the authenticated FastAPI endpoints using the committed public qPCR dataset and a synthetic standard-dilution fixture. Local result: **2 passed**. This is a software integration check only, not analytical or laboratory validation.
- Commit pending after d6711d2: real-artifact HTTP integration coverage was expanded to the public qPCR dataset (20 curve rows) and the public artus HIV-1 Dataverse archive (all 480 standard-dilution rows). The HIV request includes only metadata and predictor features; reference concentrations and derived viral-load targets are excluded from the uploaded inference input. Both real model endpoints returned HTTP 200, archived the exact input bytes and emitted audit events. Local pytest: **2 passed**. This is an inference-path software smoke test, not a new performance estimate or diagnostic claim.
