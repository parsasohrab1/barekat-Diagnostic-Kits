# Local real qPCR datasets

This directory is reserved for immutable source datasets downloaded with:

```bash
python scripts/download_public_datasets.py --source all
```

The downloader writes raw files and a SHA-256 retrieval manifest here. Do not edit raw files. Processed/normalized data must be written to a separate derived-data directory with a reproducible script and source-to-output lineage.

Raw research datasets are intentionally excluded from Git. Arizona SARS-CoV-2 row-level data is excluded from the downloader until its reuse terms and data-governance requirements are confirmed.

Current QPCR-CURVE research files are under `qpcr_amp_call/`:

- `raw_training.csv` and `qpcr_training_data.csv` — TAC training/reference dataset.
- `niger_final.csv` — 108,680 real curve rows with 40 cycles, FAM/VIC reporters, `truth` and `Ct`; used only as an exploratory secondary benchmark until independent run/sample provenance is established.

The source files and retrieval SHA-256 values are recorded in `metadata/download_manifest.json`. The raw files are local-only and must not be committed.

See [docs/DATASET_INVENTORY.md](../../docs/DATASET_INVENTORY.md).


Archive and ingestion verification (2026-12-15): both available ZIP archives passed CRC/member-safety checks. The TAC raw training file was reconstructed into 76,800 40-cycle curves; 56,539 labelled rows matched one-to-one, with 20,261 raw curves left unlabelled and excluded from the labelled feature matrix. Focused software tests: 25 passed. This verifies archive/data ingestion and software behavior, not instrument compatibility or relevant-laboratory performance. See `docs/evidence/qpcr_public_data_ingestion_validation.md` and its JSON result.
