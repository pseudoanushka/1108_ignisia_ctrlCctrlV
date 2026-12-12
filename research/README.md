# Jeevan-RT research manuscript and progress

This directory develops the project in research-paper order. Documents are
versioned specifications, not claims of completed experiments or clinical approval.
The intended first study uses public adult ICU data only.

| Paper section / module | Deliverable | Status |
| --- | --- | --- |
| 1. Introduction and research questions | Intended use, contribution, falsifiable hypotheses | Outline below |
| 2. Background and related work | MATERIAL, sepsis prediction, external validation, QNX | Pending synthesis |
| 3. Mathematical formulation | Information, outcomes, predictions, alerts, evaluation, execution contracts | [Draft v0.1](03_mathematical_model.md) |
| 4. Data and cohort construction | Dataset audit, label adapter, split manifest | [Specification and native-benchmark adapter implemented](04_data_and_cohort.md); [audit module](06_public_data_audit.md) ready; actual-data audit pending |
| 5. Methods | Replay, baselines, calibration, alert policy | [Offline pipeline and benchmark alert workload implemented](05_methods.md); real-data experiments and clinical event evaluation pending |
| 6. Experimental design | Locked evaluation, uncertainty, ablations | Protocol exists; experiments not run |
| 7. Results | Clinical prediction and runtime measurements, reported separately | No results |
| 8. Discussion and limitations | Generalization, missing timestamps, clinical applicability | To expand from model limitations |
| 9. Conclusion and reproducibility | Supported claims, artifacts, next evidence gates | Pending results |

## Research questions

1. Does a model trained using only available-at-prediction information retain
   useful performance on a held-out hospital relative to a simple baseline?
2. What sensitivity, warning-time, coverage, and alert-burden tradeoffs result from
   an explicitly defined alert policy?
3. Which apparent gains depend on outcome definitions, missingness, or clinical
   workflow proxies, and which can the available dataset actually investigate?
4. Later: can a QNX implementation preserve the frozen predictor's numerical and
   alert behavior while satisfying measured and analyzed execution requirements?

RQ1-RQ3 precede production QNX, VLM, and multilingual integration. Failure to
support the prediction claim is a valid research result, not a reason to conceal
negative findings behind other features.

## Module 1 acceptance boundary

The mathematical draft must distinguish causal information availability from
retrospective outcome knowledge, censoring from negatives, risk from alert policy,
and clinical utility from runtime performance. Unresolved clinical parameters
remain explicitly unset. Review the formulation before implementing the data adapter.

See also the [feasibility protocol](../validation/README.md).

## Module 2 implementation status

The [PhysioNet adapter](../validation/physionet2019.py) validates local labeled
records, separates covariates from labels, applies an explicit adult-record cohort
rule, and builds reproducible site-aware manifests. Fourteen synthetic tests pass,
including command-line success/failure and overwrite protection. No real cohort
has been processed. Person-level independence, prospective availability and clinical
onset remain unverified.

## Module 3 implementation status

The [replay module](../validation/replay.py) processes one observation row at a time,
retains explicit missingness and measurement age, and computes historical window
statistics without accessing future rows or labels. Exports are bound to a selected
manifest split and verified source hashes. The default versioned schema contains
522 features; this is a research configuration, not a clinically validated feature
set. This module contributes 16 tests alongside 14 adapter tests.

No imputation or scaling is fitted here. Actual-data auditing and prospective
availability remain unresolved. Training-only preprocessing is implemented in
module 4 below. No clinical performance results or alerts have been generated.

## Module 4 implementation status

The [baseline module](../validation/baseline.py) verifies frozen training sources,
replays inputs, fits training-only median imputation and weighted scaling, and
trains encounter-balanced logistic regression. A JSON artifact preserves schema,
preprocessing, coefficients and provenance without pickle. Calibration and clinical
deployment are explicitly disabled as claims. Synthetic tests exercise held-out
isolation, weights, label alignment, nonconvergence and prediction equivalence.

The baseline contributes 13 tests alongside 14 adapter and 16 replay/export tests. Baseline
dependencies are isolated in `validation/requirements.txt` and require Python 3.11+.
The trainer is in-memory with an explicit row limit; it never silently subsamples.
Only synthetic fits have been run. Actual-data audit and real-data fitting remain
pending. Frozen evaluation and reserved-partition calibration are implemented below.
Neither step establishes clinical utility.

## Module 5 implementation status

The [evaluator](../validation/evaluate.py) predicts using frozen artifacts and
verified sources from an explicit split. Reports include row-weighted and
record-balanced probability metrics, reliability bins and record-clustered bootstrap
intervals. Native-label metrics are distinct from clinical event and alert metrics.
Fourteen evaluator tests cover reference calculations, split isolation, source and
schema checks, undefined metrics and output protection.

## Module 6 implementation status

The [calibration module](../validation/calibration.py) fits a separate nonnegative-
slope sigmoid map on the calibration partition, preserving the baseline. Model,
manifest and reserved-inventory hashes bind the map to its inputs. Evaluation can
apply the map while retaining raw probabilities and both sets of metrics. Reports
on the fitting partition explicitly identify resubstitution.

All 68 validation tests pass: 14 adapter, 16 replay/export, 13 baseline,
14 evaluation and 11 calibration tests. This is software verification on synthetic
inputs, not evidence of predictive or clinical performance.

Only synthetic data has been used. Real-data auditing, fitting and prospective
evidence remain pending. Do not infer incident-event sensitivity or patient-day
exposure from shifted benchmark labels.

## Module 7 implementation status

The [alert module](../validation/alerts.py) adds explicit threshold persistence,
cooldown, unavailable-score handling and record-isolated state. A policy can be
frozen from a tuning evaluation and is bound to the model/calibrator/manifest/feature
hashes. Workload reports count deliveries, repeats, suppressed opportunities,
missing scores and gaps, with rates per supplied prediction opportunity.

These are offline full-record workload measures, not clinical false-alert rates,
timely sensitivity, lead time or bedside alarm delivery. Fifteen synthetic tests
cover the mathematical examples, boundaries, prefix/label invariance, isolation,
artifact checks and CLI. Next: actual public-data audit and a reproducible benchmark
run before more model complexity. Clinical event metrics require better outcome
and exposure information than the current shifted-label adapter establishes.

## Module 8 implementation status

The [public-data audit](06_public_data_audit.md) is implemented as an aggregate
quality gate. It reports valid and malformed records, missingness, cohort exclusions,
label counts and record-length summaries per site without exporting patient-level
values. No local public dataset is present in this repository, so no real-data audit
or benchmark result is claimed yet.

## Module 9 implementation status

The [benchmark runner](../validation/benchmark.py) now encodes the frozen execution
order: aggregate audit, native cohort manifest, causal feature exports, training-only
logistic baseline, reserved-split calibration, and one held-out external evaluation.
It refuses missing sites and non-empty output directories. Alert thresholds remain a
separate clinical-policy input and are intentionally not invented by the runner.
Execution is pending the public dataset.

## Module 10 implementation status

The [official utility evaluator](../validation/utility.py) reproduces the
PhysioNet/CinC 2019 normalized utility from a frozen evaluation report. It uses the
challenge's hourly binary predictions, early/optimal/late windows, false-positive
penalty, inaction baseline and best-window normalization. It is reported separately
from AUROC, calibration and Jeevan alert workload; utility is a challenge metric, not
clinical validation. Threshold selection remains restricted to development data.

## Module 11 implementation status

The [threshold selector](../validation/threshold.py) searches a fixed, deterministic
candidate grid on tune/development predictions, binds the selected value to the
source-evaluation hash, and uses a conservative higher-threshold tie-break. Its CLI
rejects external-test selection. The selected value is a research policy parameter,
not a clinically approved alarm threshold.

## Module 12 implementation status

The [finalizer](../validation/finalize.py) applies a development-frozen threshold to
exactly one `external_test` evaluation. It binds the threshold and evaluation hashes,
records the source split, and explicitly labels the result as non-clinical validation.
This is the final retrospective benchmark gate; execution awaits the public records.

## Module 13 implementation status

The [uncertainty reporter](../validation/uncertainty.py) extracts the evaluator's
record-clustered percentile intervals for the locked external split and binds the
source evaluation hash. It reports the unit as record-level rather than verified
patient-level evidence; no clinical confidence claim is made.

## Initial public dataset inspection

The [first aggregate audit and completed-download follow-up](07_first_public_data_audit.md)
now cover all 20,336 site A and 20,000 site B records. The frozen local manifest
contains 556,515 training rows. The current full-matrix trainer cannot fit this
split under the observed memory budget; training and benchmark results are pending.

## Memory-bounded training option

The [streaming logistic trainer](../validation/streaming.py) replays the entire
frozen A training split in bounded batches. Its first pass computes training-only
record-weighted mean and variance after explicit zero imputation; subsequent passes
fit an averaged, L2-regularized logistic SGD model. It uses the same feature schema,
manifest binding, and prediction artifact interface as the full-matrix baseline.
This is a different optimizer and preprocessing rule, so it must be reported as a
separate model. A GPU is not used. Synthetic integration tests verify that every
training row is processed and the existing evaluator accepts the resulting artifact.
The first real-data fitting attempt completed, but the model did not pass its
development diagnostics.

The first full-data streaming fit and [development diagnostics](08_first_model_diagnostics.md)
revealed saturated probabilities and a large loss of discrimination after
calibration. The trainer has been revised; a new fit and tune check are pending.
The locked site B evaluation has not been run.
