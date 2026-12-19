# QuantStudio 5 Export Parser Implementation Plan

> **For agentic workers:** Execute this plan task-by-task with test-first changes.

**Goal:** Parse the documented QuantStudio 3/5 tab-delimited export sections without inventing missing measurements or claiming instrument validation.

**Architecture:** Add a standalone importer that extracts documented header metadata, Raw data, and Amplification data into typed tabular structures. Keep model mapping and diagnostic inference out of scope until signal equivalence and the training preprocessing contract are established.

**Tech Stack:** Python 3.10+, csv, dataclasses, pandas, pytest.

**Spec:** `docs/instruments/QUANTSTUDIO_5_ADAPTER_PROFILE_FA.md`; Thermo Fisher MAN0010409, Chapter 3, pages 26–33.

## Global Constraints

- Preserve the source file and its provenance outside the parser; do not modify source measurements.
- Do not zero-fill missing values.
- Do not infer that Filter Set names equal dye names.
- Do not map QuantStudio data to the 40-cycle model schema in this increment.
- Do not claim validation against a real instrument export; fixtures are synthetic and specification-derived.
- Do not change intended use or clinical claims.

## Review Focus

- Missing or malformed tabular headers must fail explicitly.
- Duplicate well/cycle keys must not silently overwrite measurements.
- Non-numeric or non-finite fluorescence values must not be coerced into fabricated values.
- Missing Delta Rn must remain missing, not zero.
- Unsupported or summary-only exports must not be mistaken for raw curves.

---

### Task 1: Documented QuantStudio export parser

**Files:**
- Create: `src/parsel_diagnostics/importers/quantstudio.py`
- Modify: `src/parsel_diagnostics/importers/__init__.py`
- Test: `tests/test_quantstudio_export.py`
- Modify: `docs/instruments/QUANTSTUDIO_5_ADAPTER_PROFILE_FA.md`

**Interfaces:**
- Produces: `QuantStudioExport`, `parse_quantstudio_export(content: bytes | str) -> QuantStudioExport`.
- `QuantStudioExport.header` is a metadata dictionary.
- `QuantStudioExport.raw_data` and `amplification_data` are pandas DataFrames or `None`.

- [ ] Add synthetic specification-derived tests first and confirm CI fails because the parser is absent.
- [ ] Implement explicit section detection, tabular parsing, numeric validation, and duplicate-key rejection.
- [ ] Export the parser from the importers package.
- [ ] Update the profile with the documented fields and parser limitations.
- [ ] Verify lint, unit tests, archive audit, and Docker build on the resulting commit.
