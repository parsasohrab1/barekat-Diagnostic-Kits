# BRS – Business Requirements Specification (barekat-Diagnostic-Kits)

Derived from the README goal, `docs/TRL_ASSESSMENT.md` and the abstract submitted to IOCH 2027.

## 1. Business problem
Raw data of diagnostic kits (qPCR curves, ELISA and spectroscopy readings) are interpreted with fixed rules that differ between kits, instruments and lots. Laboratories need faster, consistent interpretation with an automatic statement of when the data are not reliable, and kit manufacturers need evidence of how a kit behaves across instruments and lots.

## 2. Business objectives
| ID | Objective |
|----|-----------|
| BO-1 | Turn a raw kit measurement into a positive or negative result with a confidence estimate, a short explanation and a report |
| BO-2 | Detect unreliable data automatically (quality control) and never silently fall back to a different rule |
| BO-3 | Show the performance across instruments and kit lots with confidence intervals, not a single accuracy figure |
| BO-4 | Run in the laboratory (API, database, queue) and offline or on an edge device, with versioned models |
| BO-5 | Keep an auditable record of what has been validated, with what data, and what has not |

## 3. Stakeholders
Laboratory scientists and quality managers, kit manufacturers, laboratory IT, regulators (for any diagnostic claim).

## 4. Scope
In scope: qPCR (main use case), ELISA and spectroscopy kit definitions, quality control, classification, explanation, report, API, offline and ONNX edge mode, model registry, fleet update. Out of scope: assay chemistry, instrument control, any claim of clinical performance or regulatory approval.

## 5. Constraints and assumptions
- Real patient or instrument data are not part of the repository; the validation uses a simulator, and the pilot file has no documented origin and is perfectly separable by a Ct cut-off.
- A diagnostic claim needs a reference-method comparison on at least 100 specimens (at least 30 positives) on at least two instruments and two reagent lots.
- A patent attorney must review before method details are published.

## 6. Success measures (on real data, not yet measured)
Sensitivity and specificity with Wilson 95% intervals on a held-out instrument and held-out lots against a reference method, false-alarm rate of template-free wells, share of samples flagged by quality control, and agreement between laboratories.
