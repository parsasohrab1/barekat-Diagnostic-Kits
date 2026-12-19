# Parsel-Diagnostic-Kits

Goal: develop a research-use-only (RUO) software platform for importing, quality-checking, and analyzing selected qPCR research data. Current QPCR-CURVE and HIV-DILUTION modules do not make disease diagnoses.

> **Current validation boundary — Research Use Only (RUO):** The current models are not clinically validated. Do not use them for screening, diagnosis, treatment decisions, patient reports, or patient viral-load estimation. The legacy /diagnosis/* and advanced DSS APIs are enabled only in local development. Staging and production must set LEGACY_DIAGNOSTIC_API_ENABLED=false and LEGACY_DSS_API_ENABLED=false; configuration validation rejects enabling them outside development. These routes describe legacy prototype/roadmap capabilities, not approved clinical functionality.

## Infrastructure Architecture

                    ┌─────────────┼─────────────┐
                    ▼             ▼             ▼
             ┌──────────┐  ┌──────────┐  ┌─────────────┐
             │  Celery  │  │  MinIO Server (Chainguard container)    │  │  ML Model   │
             │  Worker  │  │  (S3)    │  │  (sklearn)  │
             └──────────┘  └──────────┘  └─────────────┘

## Docker Compose development stack

The Compose stack starts PostgreSQL, Redis, MinIO Server (Chainguard-maintained container distribution), the API, and the Celery worker. A one-shot migration service applies Alembic migrations before the API and worker start. The API readiness endpoint is /api/v1/health/ready.

For a fresh development checkout, copy .env.example to .env and review every development-only credential before starting the stack. If .env already exists, do not overwrite it blindly. Start with docker compose up --build. The dedicated GitHub Actions workflow also starts this stack and verifies database migrations, Redis round trips, S3-compatible object upload/download, API readiness, and Celery worker responsiveness.

The container image is Chainguard's maintained distribution of MinIO Server, not an upstream-published MinIO image or a MinIO fork. The MinIO server software is licensed under AGPL-3.0; review license obligations before redistribution or production use. This Compose configuration is for development and CI integration only. It is not a production deployment profile. Production requires unique secrets, pinned container image digests, TLS, backups, access policies, retention controls, and an environment-specific security review. The command docker compose down -v removes persistent development volumes and their contents.

## Research model runtime bundles

Runtime model bundle packaging, checksum verification, API paths and smoke-test commands: [docs/RESEARCH_MODEL_BUNDLES_FA.md](docs/RESEARCH_MODEL_BUNDLES_FA.md).

## Research handoff package

After committing all development changes and preparing the two local runtime model bundles, build the versioned RUO handoff in one command:

```bash
python scripts/build_lab_handoff_package.py
```

The builder requires a clean Git worktree, runs the software preflight, snapshots the exact commit, adds the local model bundles, creates internal SHA-256 checksums and a ZIP sidecar, then runs the package verifier. Output is written to `artifacts/lab_handoff/`. A successful package build proves software/package integrity only; it does not establish clinical validity, laboratory validation, production readiness, or TRL 5.

## Pre-laboratory software readiness

The current RUO scope, engineering evidence, explicit out-of-scope items, and consolidated laboratory-validation gate are documented in [docs/evidence/PRELAB_SOFTWARE_READINESS_AND_LAB_GATE_2026-12-19_FA.md](docs/evidence/PRELAB_SOFTWARE_READINESS_AND_LAB_GATE_2026-12-19_FA.md). Product TRL remains 4 until the relevant-environment evaluation is completed and independently reviewed.
