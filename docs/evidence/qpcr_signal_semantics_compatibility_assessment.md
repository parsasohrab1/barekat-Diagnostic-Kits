# QPCR-CURVE signal-semantics and QuantStudio 5 compatibility assessment

Assessment date: 2026-12-15  
Scope: provenance and measurement semantics of the public TAC training curves; comparison with QuantStudio 5 export fields. This is a documentary/software assessment only. No clinical validation or wet-laboratory experiment was performed.

## Executive decision

**Signal compatibility is not established. The QuantStudio 5 mapper must remain gated and research inference must not be activated on the basis of the current evidence.**

The public qPCR-amp-call paper describes reporter fluorescence standardization against ROX followed by per-curve minimum normalization. The upstream training script, however, applies the per-curve minimum shift to `raw_training.csv` without an explicit ROX division in that training path. The file schema contains cycle, card, dye and 384 well-position signal columns, but no separate ROX column. The upstream EQA evaluation path does explicitly divide FAM/VIC by ROX before applying the same minimum shift. This leaves an unresolved provenance question: whether the released training file already contains ROX-standardized values, or whether an undocumented preprocessing step or code/paper discrepancy exists.

Because the exact representation of the training input cannot be established from the available file schema and upstream script alone, it would be unsafe to assert that QuantStudio 5 raw fluorescence, Rn, or Delta Rn is equivalent to the model's training features.

## Evidence reviewed

### 1. Published qPCR-amp-call method

The paper reports that raw FAM and VIC values were standardized by dividing by the corresponding cycle's ROX reference-dye value, followed by the transformation:

`F_norm = F_stand - (F_min - 1)`

where `F_min` is the minimum standardized fluorescence across the 40 cycles.

Source: Brintz et al., *Automated post-run analysis of arrayed quantitative PCR amplification curves using machine learning* (2025), DOI: https://doi.org/10.12688/gatesopenres.16313.1  
Full text: https://pmc.ncbi.nlm.nih.gov/articles/PMC11756513/

### 2. Upstream training code and data schema

The upstream repository is https://github.com/bbrintz/qPCR-amp-call.

In `qPCR-amp-call_xgboost.R`, the training path:
- reads `raw_training.csv` and `qpcr_training_data.csv`;
- reshapes cycle values and joins labels by card, position and dye;
- retains labelled rows;
- performs a per-curve minimum shift;
- does not explicitly divide training values by ROX in that code path.

The released `raw_training.csv` schema has 387 columns: `cycle`, `card`, `dye`, and 384 well-position signal columns. There is no separate ROX field in this table.

By contrast, the same upstream script's external EQA path explicitly computes `value / ROX` before applying the per-curve minimum shift. This shows that the authors' EQA input contained a separate ROX measurement and that ROX division was part of that input's preprocessing.

**Interpretation:** the available evidence is consistent with the training file already containing standardized values, but does not prove that interpretation. The repository README does not document the training file's ROX preprocessing lineage. This is a source-data traceability gap, not a basis for guessing or silently modifying the pipeline.

### 3. QuantStudio 5 export semantics

The Applied Biosystems QuantStudio 5 user guide (MAN0010409) distinguishes:
- **Raw Data:** raw fluorescence measurements before passive-reference normalization.
- **Amplification Data:** processed amplification values, including `Rn` and, where available, `Delta Rn`.

Manual: https://documents.thermofisher.com/TFS-Assets/LSG/manuals/MAN0010409_QuantStudio_CLA_UG.pdf

The model's TAC training representation is not yet proven equivalent to either QuantStudio 5 Raw Data or its processed `Rn`/`Delta Rn` fields. The existence of an ROX channel on an instrument, or a matching FAM/VIC label, is not sufficient evidence of equivalent preprocessing, scaling, chemistry or optical measurement semantics.

### 4. Current project implementation boundary

The project reconstructs 40-cycle TAC curves and applies the documented per-curve minimum shift. The QuantStudio parser and mapper have synthetic-fixture tests, but no real QuantStudio 5 export has been supplied or validated.

The mapper's explicit compatibility flag and reference string are caller attestations. They are not independent scientific proof. Therefore:
- do not set compatibility to confirmed for a real run without reviewed evidence;
- do not use raw fluorescence as a substitute for ROX-normalized training input;
- do not assume `Rn` or `Delta Rn` is interchangeable with the model input;
- do not promote or deploy the model for QuantStudio 5 inference yet.

## Evidence required to close the gap

1. Obtain the source authors' explicit confirmation or a reproducible preprocessing artifact documenting whether `raw_training.csv` is already ROX-standardized, including the exact per-cycle formula and handling of missing/invalid ROX values.
2. Obtain a genuine QuantStudio 5 export from the intended assay/workflow, preserving the original file and its SHA-256. Include the relevant raw fluorescence and processed amplification fields and instrument/software metadata.
3. Have a qualified laboratory reviewer establish the correspondence between the training representation and the QuantStudio 5 field(s), including passive-reference handling and any baseline correction. Do not infer dye identity from filter-set names.
4. Implement the conversion only after the mapping is supported by documentary and empirical evidence, then test it against independently reviewed reference runs. Keep source values and transformed features traceable.

## TRL impact

This assessment closes a documentary investigation task, not the instrument-compatibility gate. It does not demonstrate an integrated prototype in a relevant laboratory environment. **Formal product TRL remains 4.** The current evidence does not justify a TRL 5 claim, QuantStudio 5 compatibility claim, or clinical/diagnostic claim.


## Additional cross-platform evidence — 2026-12-15

A public QuantStudio 7 Pro EDS file with 40 cycles, FAM reporter, and ROX passive reference was examined. The cycle-wise FAM/ROX ratio reproduced the vendor Rn values with median Pearson correlation 0.9999999999878 and maximum absolute difference 2.385e-7. The locked QPCR classifier matched the same-run vendor AmpStatus on 293 unambiguous wells when given FAM/ROX or vendor Rn; raw FAM without ROX performed poorly. The Ct regressor did not pass: MAE 2.2459 cycles, with only 5.56% within ±2 cycles.

This is cross-platform evidence for the reporter/passive-reference transform on QuantStudio 7 Pro, not a QS5 compatibility proof or an independent laboratory reference. The paper's qPCR-amp-call method also describes FAM/VIC-to-ROX normalization, while the published training script does not expose that step in the raw_training.csv path. The original training archive's exact signal provenance therefore remains unresolved.

A separate PCRedux set contained 384 40-cycle curves with unanimous labels from three human raters, but its RDML files did not identify instrument, reporter dye, passive reference, or signal processing. The model's unadjusted input was approximately 232 times the training median curve maximum and produced all-positive calls. This was recorded as a signal-domain stress test and not counted as formal validation.

The QuantStudio mapper now supports an explicitly supplied passive-reference filter set. It divides reporter by passive reference only when the caller selects that channel, records the transformation in provenance, and rejects non-positive or missing passive-reference values. It does not infer filter-set mappings or activate inference automatically. Exact QS5 raw export validation remains open.
