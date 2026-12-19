# TRL assessment â€” Parsel-Diagnostic-Kits

Historical baseline assessed 2026-10-08. This opening snapshot is retained for audit history; it is superseded by the dated updates below and `docs/evidence/TRL5_FINAL_GAP_ASSESSMENT_FA.md`. Scale: NASA/EU TRL. Target: **TRL 5** â€” technology validated in a *relevant environment*.

## Verdict

| Scope | TRL | Basis |
|---|---|---|
| Software chain (raw qPCR curve â†’ Ct â†’ QC â†’ call â†’ report) | **5 on simulated data; not yet on real data** | `docs/evidence/trl5_report.md`: 14/14 pre-set criteria pass, incl. an unseen instrument and leave-one-lot-out |
| Whole product as a diagnostic claim | **4** | No real instrument runs or clinical specimens exist in the repo |

A formal TRL 5 claim for a diagnostic needs the open items below. The simulation shows the *software* is sound under stated assumptions; it says nothing about assay biology.

## Defects found and fixed during the audit

1. **No-template curves were read as strong positives.** `estimate_ct` min-max scaled each curve, so noise became Ct = 2.0. Replaced with baseline-subtracted threshold detection and an explicit "not amplified" result (`pipeline/feature_extraction.py`).
2. **Production never used the ML model.** The registry pointed at files that don't exist, so every sample silently fell back to `Ct < 30`. That rule detects 54 % of true positives on an unseen instrument and 0 % at â‰¤10 copies.
3. **Feature mismatch was silently zero-filled.** Models expect `Ct_Value`, `Feature_1â€¦12`; the pipeline emits lowercase keys, and `features.get(c, 0.0)` hid it. Now case-insensitive and raises `FeatureMismatchError` (sklearn and ONNX paths); the service logs the fallback.
4. **Registry `dataset_hash` hashed only row count + positives.** Now a content hash.
5. **Pilot evaluation was in-sample.** `evaluate_pilot.py` now reports out-of-fold results and warns when labels are perfectly Ct-separable.

Regression tests: `tests/test_curve_validation.py`.

## Open items (cannot be closed in software)

| # | Item | Why it blocks a real TRL 5 |
|---|---|---|
| 1 | **Real data.** `data/pilot/pilot_qpcr.csv` is tagged `pilot_lab_anonymized` but is perfectly separable at Ct 30 (neg â‰¥ 30.2, pos â‰¤ 29.99) and nothing documents its origin. Treat it as synthetic unless its lab provenance can be shown. | Relevant-environment validation needs independent ground truth (e.g. reference-method results) |
| 2 | Real instrument exports (QuantStudio/CFX/LightCycler/Rotor-Gene RDML/CSV) run through `importers/` with a reference method comparison | Simulator â‰  optics, chemistry, inhibition in real matrices |
| 3 | Integrated stack run (Postgres + Redis + MinIO Server (Chainguard container) via `docker compose`) with the API under load | Tests use SQLite/mocks; Docker daemon was not running in this session |
| 4 | `ml/evaluation.py::evaluate_model` overall metrics (used by registry quality gates) are in-sample | Promotion gate can pass on resubstitution numbers |
| 5 | Committed `registry.json` lists `v3` with placeholder hashes (`abc`, `def`) and a missing file; test suite rewrites this tracked file | Misleading traceability record |
| 6 | Curve model is not in the real registry; run `train_curve_classifier` on validated data first | Harness used a sandbox registry |
| 7 | Edge latency on a real low-power device (harness p95 43 ms is this PC) | |
| 8 | Historical Ruff baseline reported 327 findings | **Closed for the current reviewed commit:** the CI lint job completed successfully on 2026-12-14. This does not erase the historical finding. |

## Known limits of the evidence

- Truth is simulated template count; late weak amplification in artifact wells vs. 1â€“2 real molecules is a simulator assumption. Detection at 1 copy is 0.60 (n=10), 2 copies 0.875 (n=16) â€” reported, not gated.
- Two criteria pass narrowly: Ct bias 0.272 (limit 0.30), stress sensitivity 0.905 (limit 0.90).
- Criteria were written by the implementer, not an independent reviewer.

## Path to a defensible TRL 5

1. Provide provenance for the pilot file or replace it with â‰¥ 100 reference-confirmed specimens (â‰¥ 30 positives incl. near-LoD) run on â‰¥ 2 instruments and â‰¥ 2 reagent lots.
2. Run `scripts/trl5_validation.py`-style criteria on that data (swap the simulator for the importer) â€” same acceptance table.
3. Close items 3â€“6; get criteria reviewed by someone independent.

Reproduce: `python scripts/trl5_validation.py` (â‰ˆ1 min, writes `docs/evidence/`).


## Subsequent software-side TRL work â€” 2026-12-14

The CSV ingestion boundary was hardened to reduce false evidence during real-data onboarding:

- Supports Ct/Cq summary rows, vector-valued raw fluorescence, and numbered cycle columns (10 or more).
- Accepts curve-only rows without requiring a precomputed Ct.
- Does not synthesize quality score, signal-to-noise, or amplification efficiency from Ct; absent measurements remain null.
- Rejects rows with neither a valid Ct nor a complete parseable raw curve; incomplete cycle vectors are not zero-filled.
- Added regression tests and documented provenance / reference-label requirements in `docs/REAL_DATA_INGESTION.md`.

**Verification status at the time of this historical note:** no workflow result had yet returned. The later CI run for commit `8dee809` completed successfully (unit tests, lint, public qPCR archive audit and Docker build). Subsequent security and validation-gate changes are tracked in the Due Diligence readiness report and their own CI runs. Vendor-export compatibility is not established merely by unit tests.

**TRL effect:** this improves software readiness and the integrity of incoming evidence. It does not close the real-laboratory validation gap. Whole-product TRL 5 remains unsubstantiated until reference-confirmed data from the intended laboratory workflow, real instrument integration, and the remaining system-level gates are completed.


### Import provenance implementation â€” 2026-12-14

The qPCR upload API now computes SHA-256 over the exact uploaded bytes and records file name, byte size, application/parser version, parser family, batch/lot and optional laboratory, operator, instrument, device, assay, run and reference-method identifiers in the hash-chained `qpcr.imported` audit event. A supplied device ID is also attached to imported sample records. These fields are kept outside model features.

This establishes an auditable import identity and captures provenance fields at ingestion; it does not prove that optional metadata is complete, retain the original file by itself, or provide reference-confirmed labels. The subsequent CI run for commit `8dee809` passed. Therefore this is a traceability improvement only and does not change the TRL verdict above.


## Dated update â€” 2026-12-15 software relevant-environment execution

A controlled software integration exercise was completed for both research modules using public research data:
- QPCR-CURVE: 108,680 secondary public curves replayed through the checksum-pinned candidate predictor; 600 real public curves also passed through the HTTP research endpoint. Incomplete curves returned HTTP 422. Repeated predictions on a fixed 500-row subset were byte-identical.
- HIV-DILUTION: the public standard-dilution model was retrained (480 rows, 122 run groups, zero train/holdout run overlap); 25 type=std rows passed through the HTTP research endpoint and type=ukn was rejected with HTTP 422.
- Both endpoint smoke tests used a temporary model bundle, an in-memory SQLite audit database, and checksum-verified manifests. The audit hash chain verified in both tests. Temporary bundles were removed after the tests; no production model was promoted.
- Local full suite at the preceding checkpoint: 149 passed, 2 skipped. The latest CI for commit e2d2577 completed with 154 passed, 2 skipped; Lint, public archive audit, and Docker build all passed. Ruff and docker compose config --quiet passed.
- Docker Compose services were not started because the Docker Engine was unavailable on the workstation. The API smoke tests used SQLite, not the deployment PostgreSQL/Redis/MinIO Server (Chainguard container) stack.

Full execution record and hashes: docs/evidence/trl5_software_relevant_environment_execution_2026-12-15_FA.md.

**TRL decision remains 4.** This work closes software-side replay, endpoint, artifact-checksum, invalid-input, and audit-chain evidence gaps. It does not close the real target-instrument signal compatibility, independent reference-method, relevant-laboratory execution, production-stack, or independent-review gates. Public-data replay is not represented as independent laboratory validation.


## Dated update â€” 2026-12-15 additional cross-platform and gap-closure evidence

- A public QuantStudio 7 Pro EDS file (40 cycles, FAM reporter, ROX passive reference) was evaluated. FAM/ROX reproduced vendor Rn with median Pearson r 0.9999999999878 and maximum absolute difference 2.385e-7.
- The locked classifier matched vendor AmpStatus on 293 unambiguous wells (90 AMP, 203 NO_AMP), but vendor status is not an orthogonal reference method and the instrument is QS7 Pro, not the provisional QS5 target.
- The Ct regressor showed MAE 2.2459 cycles and only 5.56% within Â±2 cycles; it is not accepted for operational Ct reporting.
- A separate PCRedux set of 384 40-cycle curves with unanimous three-rater labels was screened. Instrument/dye/passive-reference semantics were absent; unadjusted inference returned all-positive predictions. This is a signal-domain stress test, not a formal performance estimate.
- QuantStudio mapper now supports an explicitly supplied passive-reference filter set and reporter/reference division. It does not infer dye/filter mappings and still requires a compatibility review reference.
- Docker Compose now includes a one-shot Alembic migration service, service health checks, Redis authentication, and a MinIO Server (Chainguard container) object-storage path. A dedicated GitHub Actions workflow runs PostgreSQL/Redis/MinIO Server (Chainguard container)/API/Celery round-trip checks. This is an integration environment, not production deployment.
- Drafts prepared: docs/validation/RELEVANT_LAB_VALIDATION_PROTOCOL_FA.md and docs/validation/INDEPENDENT_REVIEW_PACKET_FA.md.
- Exact QS5 full-run export, relevant-laboratory execution, orthogonal reference method, independent reviewer sign-off, and production deployment review remain open.

**TRL decision remains 4.** See docs/evidence/trl5_gap_closure_status_2026-12-15_FA.md.


## Dated update ? 2026-12-15 QS5 example and infrastructure integration

- Retrieved the public QuantStudio 5 4Plex example workbook from the Benchling/Allotropy MIT fixture archive. It identifies QuantStudio 5, a 96-well block, a Mustang Purple passive reference, 40 cycles, 96 wells, four reporters, and 384 vendor AMP result rows. The workbook is a software example fixture, not proof of a physical target-lab run.
- In this file only, reporter/Mustang-Purple ratios reproduced vendor Rn to floating-point precision across 384 curves. A candidate-model exploratory replay on 192 FAM/VIC curves produced 100% AMP calls against 100% vendor AMP labels; because there are no negative curves, no specificity or negative-class performance can be inferred. Ct MAE was 1.3376 cycles for FAM and 0.0766 for VIC; this dye disparity blocks a blanket Ct-compatibility claim.
- Full report and source hashes: docs/evidence/quantstudio5_public_example_fixture_signal_validation_2026-12-15_FA.md.
- Infrastructure Integration Run #3 passed on commit e2d2577 using Silo, an S3-compatible MinIO fork; that run did not validate MinIO Server itself. Run #4 pulled Chainguard's MinIO Server image and started the server, but its container healthcheck remained unhealthy; API/worker and S3 round-trip checks were skipped. The health probe was changed to explicit IPv4 and failure diagnostics were added; the retry is pending. The local Docker Engine remains unavailable, and production deployment was not performed.
- Standard CI Run #147 on the same commit passed: 154 tests passed, 2 skipped; Lint, public archive audit and Docker build succeeded.

**TRL decision remains 4.** The QS5 file is an example fixture and the Cq values are vendor-generated, not orthogonal reference results. Physical instrument execution, independently reference-confirmed data, relevant-laboratory testing and independent reviewer sign-off remain open. The infrastructure test is a cloud CI integration environment, not a production deployment.


## Dated update â€” 2026-12-16 software/security/infrastructure readiness

The software and infrastructure baseline advanced after the historical notes above. On commit c2e4c25, CI Run #202 completed successfully with 210 passed, 2 skipped, and 1 non-blocking warning; Lint, public archive audit, dependency vulnerability audit, SPDX SBOM, Docker build, and the non-root runtime-image smoke test passed. Infrastructure Integration Run #58 completed successfully, including PostgreSQL/Redis/MinIO/API/Celery checks, migration 009 semantics and rollback/upgrade, and a disposable PostgreSQL backup/restore round-trip.

The qPCR predictor now marks the current Ct estimate as exploratory and returns ct_use_permitted=false. This is necessary because the public QS7 Pro benchmark showed MAE 2.2459 cycles and only 5.56% of estimates within Â±2 cycles. The QS5 public workbook remains an example fixture, not a physical device run; it contains no negative examples from which specificity can be estimated.

The independent-review packet was rewritten and the module-separation matrix now records the Ct limitation. Neither document is signed or approved. The laboratory protocol remains a draft and no partner laboratory or responsible laboratory professional has been appointed.

Full software/security/infrastructure evidence and the remaining external gates: docs/evidence/software_security_and_infrastructure_readiness_2026-12-16_FA.md.

**TRL decision remains 4.** Software/CI/infrastructure gates are substantially closed, but real target-device data, an independent reference method, execution in the relevant laboratory environment, final Intended Use/acceptance approval, independent review, and resolution of the Ct-estimation limitation remain open.


## Dated update â€” 2026-12-16 final software/infrastructure CI checkpoint

The subsequent checkpoint is commit `2d39010f3dbbfafa53f212d9580d32e591c0904d` on `development`. The standard GitHub Actions run `49779281858` completed successfully:

- Unit tests: **258 passed, 4 skipped, 1 non-blocking Starlette/httpx deprecation warning**.
- Lint, dependency vulnerability audit, SPDX SBOM generation, public qPCR archive audit, Docker image build, and non-root runtime-image/migration smoke test: passed.
- Infrastructure Integration run `49779282019` completed successfully. PostgreSQL, Redis, MinIO Server, API and Celery worker reached healthy status; migration upgrade/rollback semantics and PostgreSQL backup/restore round-trip passed. The ephemeral stack and volumes were removed after the run.
- Two local research-model HTTP smoke suites also passed against the packaged runtime artifacts: 20 public qPCR curves and 480 HIV standard-dilution rows; raw-input archival and audit-chain assertions passed. These are research software tests, not clinical-performance estimates.
- The local handoff ZIP was verified against all **274** manifest entries; the ZIP sidecar SHA-256 matched. The bundle includes both research model directories and `.env.example`, excludes `.env`, and records this exact source commit.

**Updated software/infrastructure decision:** the CI-hosted deployment-stack integration and current software quality gates are closed for this checkpoint. The four skipped tests are environment/model-artifact-dependent tests and are not counted as passing. The existing overall-product decision remains **TRL 4**: the main diagnostic model artifact is absent; Ct remains exploratory; exact target-instrument signal compatibility and independently reference-confirmed performance are not established; the intended-use/acceptance criteria and independent review are not approved. No software-only result is being used to claim TRL 5.


## Dated update â€” 2026-12-16 HIV raw-curve feature reconstruction audit

A reproducible candidate feature reconstruction was evaluated on all 480 public artus HIV standard-dilution runs. The implementation applies a centered 5-point smoother, the published cycle-by-cycle ratio, 0.01-cycle cubic-spline interpolation, and FCNA = FCN âˆ’ log2(MR). Results:

- HIV MR MAE 0.000566; FCNA MAE 3.134 cycles.
- Internal-control MR MAE 0.001218; FCNA MAE 2.803 cycles.
- All 480 standard references map to complete 50-cycle raw curves.

Although MR is reproduced closely, the FCNA discrepancy is material. The candidate does not reproduce the complete preprocessing chain and instrument-specific settings used to generate the published derived features; Cq is also not reconstructed. The original Shain et al. paper documents one Abbott m2000 implementation, but those settings cannot be assumed to be the exact settings used for the artus dataset. The implementation is deliberately isolated as an audit script and is **not** connected to the model or API. Do not use its outputs for inference.

Reproduction and metrics: `scripts/audit_hiv_raw_curve_feature_reconstruction.py`, `docs/evidence/hiv_raw_curve_feature_reconstruction_2026-12-16.md`, and the matching JSON file. This audit confirms the raw-to-reference mapping but does not close raw-feature equivalence or change the overall TRL 4 decision.


## Dated update — 2026-12-16 QuantStudio import-preview path

The QuantStudio text parser now retains Sample Setup, Raw Data, Amplification Data, Multicomponent Data and Results sections. An authenticated `POST /api/v1/import/quantstudio/preview` endpoint archives the exact source bytes, writes a hash-chained audit event, and returns a metadata-only preview. It does not persist sample records, expose sample names/raw signal values, invoke the model mapper, or run inference. Its response hard-codes signal compatibility as not established and diagnostic use as prohibited.

The parser and endpoint passed 16 focused synthetic-fixture tests and Ruff checks. This closes a software-side file-inspection gap only. No physical QuantStudio export was used, no model signal compatibility was approved, and overall product TRL remains 4.


## Dated update — 2026-12-16 QuantStudio signal-stage distinction

The official QuantStudio 3/5 export specification distinguishes unnormalized Raw Data filter-set fluorescence from Amplification Data Rn (normalized to passive reference) and optional Delta Rn (baseline-compensated). The preview API now returns the declared passive-reference dye and Amplification Data measurement-column names. The mapper documentation explicitly treats reporter/passive-reference division as a candidate transform, not a proven recreation of vendor Rn. No signal mapping or inference was enabled; overall TRL remains 4.

Reference: Thermo Fisher Scientific, *QuantStudio Design and Analysis desktop Software Command-Line Application Guide*, MAN0010409, pp. 27–34: https://documents.thermofisher.com/TFS-Assets/LSG/manuals/MAN0010409_QuantStudio_CLA_UG.pdf


## Dated update — 2026-12-16 FCNA method-convention audit and handoff controls

A second public-data experiment compared four FCNA conventions on the same 480 artus HIV standard-dilution runs. The qpcR manual describes FCNA using log base 2, while the published qpcR R source calls natural-log log() and rounds MR/FCN before calculation. Natural-log increased MAE from 3.1344 to 3.9779 cycles for HIV and from 2.8029 to 3.5275 cycles for IC; rounding alone had negligible impact. This does not resolve feature equivalence and no candidate is connected to inference.

Evidence: \`scripts/audit_hiv_maxratio_convention_variants.py\`, \`docs/evidence/hiv_maxratio_convention_comparison_2026-12-16.md\`, and the matching JSON.

Two reusable engineering controls were added:
- \`scripts/research_handoff_preflight.py\`: checks local research-model checksums, RUO boundaries, Ct prohibition, the expected empty diagnostic registry and unresolved QuantStudio/FCNA gates.
- \`scripts/verify_lab_handoff_package.py\`: checks ZIP sidecar SHA-256, all internal manifest hashes, manifest coverage, absence of .env secrets, and source-commit identity.

The overall product remains **TRL 4**. Main diagnostic artifact, physical QS5 export, exact signal semantics, FCNA method equivalence, independent reference cohort, approved acceptance criteria, relevant-environment execution, production deployment assurance, edge-target benchmark and independent sign-off remain unverified.
