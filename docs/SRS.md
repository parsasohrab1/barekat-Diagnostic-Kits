# SRS – Software Requirements Specification (barekat-Diagnostic-Kits)

Reconstructed from the repository code, tests and evidence report; each requirement names its evidence.

| ID | Requirement | Evidence |
|----|-------------|----------|
| FR-01 | Import raw curves and kit data from instrument exports | `src/barekat_diagnostics/importers` |
| FR-02 | Pre-process curves (noise removal, baseline subtraction) | `pipeline/preprocessing.py` |
| FR-03 | Estimate Ct by threshold detection on the baseline-subtracted curve; return "not amplified" when the threshold is not crossed | `pipeline/feature_extraction.py`; `tests/test_feature_extraction.py`, `test_curve_validation.py` |
| FR-04 | Quality control of curves and samples; flag unreliable data | `pipeline/qc.py`; `tests/test_qc.py` |
| FR-05 | Classify positive or negative with a confidence estimate (random forest, optional SVM; curve model) | `ml/classifier.py`, `ml/curve_model.py`; `tests/test_evaluation.py` |
| FR-06 | Raise an error when the model's feature names do not match the pipeline's; never zero-fill silently | `ml/` ; `tests/test_curve_validation.py` |
| FR-07 | Explain a result and generate a report | `pipeline/clinical_explain.py`, `pipeline/report.py`, `ml/explainability.py`; `tests/test_explainability.py`, `test_report.py` |
| FR-08 | Kit definitions for qPCR, ELISA and spectroscopy | `kits/`; `tests/test_kits.py` |
| FR-09 | Model registry with content hashes and quality gates | `ml/registry.py`; `tests/test_registry.py` |
| FR-10 | REST API for samples and diagnoses, asynchronous jobs | `api/`, `tasks/`; `tests/test_async_jobs.py`, `test_health.py` |
| FR-11 | Offline mode and ONNX export for edge devices, with fleet update | `edge/`, `ml/onnx_export.py`; `tests/test_offline.py`, `test_onnx.py`, `test_phase3_edge_fleet.py` |
| FR-12 | Synthetic curve generator for development and validation | `data/`; `tests/test_synthetic*.py` |
| NFR-REP-01 | Reproducible validation: fixed seeds, identical re-run | `scripts/trl5_validation.py` (criterion A9) |
| NFR-PERF-01 | 95th-percentile latency of the chain at most 100 ms (measured on a desktop computer) | `docs/evidence/trl5_report.md` (A8) |
| NFR-DEP-01 | Docker Compose deployment (PostgreSQL, Redis, MinIO, API) | `docker-compose.yml`, `Dockerfile` |

Out of scope: clinical claims, instrument control, regulatory approval.
Acceptance: the 14 measures of `scripts/trl5_validation.py` on simulated data (met: see `docs/evidence/trl5_report.md`); acceptance on real specimens is not yet available (see `docs/TRL_ASSESSMENT.md`, open items).
