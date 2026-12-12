# 5. Methods

## 5.1 Chronological replay and causal features (module 3)

Version 0.1, 12 December 2026. This implementation supports the native benchmark
contract in Section 4. It produces feature snapshots, not predictions or alerts.

### Information boundary

Replay consumes one `ObservationRow` at a time in increasing, consecutive ICULOS
order. At hour t, only the current and earlier rows affect the snapshot. Neither
SepsisLabel, record length, final diagnosis, site, nor file identity enters the
numeric feature vector. Labels remain in the separate source record for a future
evaluation join. Each encounter starts with fresh replay state.

This is causal **under the benchmark assumption that a row becomes available at
its ICULOS hour**. Actual specimen, result-release, and correction times are absent;
the implementation cannot establish prospective availability in a hospital. Reading
the full source file to validate it is not feature access: the extractor receives
only individual observation rows. It is an API boundary, not an adversarial sandbox.

### Feature definition

The first 34 source covariates (vitals and laboratories) are dynamic variables.
For each dynamic variable k at hour t, expose:

- `k.last`: latest observed value at or before t, or null if never observed.
- `k.age_hours`: elapsed benchmark hours since that value, or null if unknown.
- `k.observed_now`: 1 if a measurement is present in this row, otherwise 0.

`last` is explicitly a historical value, not a current/fresh measurement. There is
no implicit clinical freshness limit and no replacement of the source observations.
Age and missingness travel alongside it. A later clinical input gate must decide
whether it is usable; this module does not declare a patient assessable or low risk.

For each configured window w, retain observed samples with t-w < s <= t. Emit
`k.w{w}h.count`, `mean`, `std`, `min`, `max`, and `slope`. Missing observations do
not become zero samples. Empty windows yield count 0 and null statistics. Standard
deviation is population standard deviation (one sample gives 0). Slope requires at
least two observations at different hours and is ordinary least squares:

$$
\operatorname{slope}_{k,w}(t)=
\frac{\sum_{s\in S_{k,w}}(s-\bar s)(x_{k,s}-\bar x)}
{\sum_{s\in S_{k,w}}(s-\bar s)^2}.
$$

Age, Gender, Unit1, Unit2, HospAdmTime and ICULOS are emitted as current-row context
only, with a missing indicator. Values are not backfilled from later rows. Unit
flags and measurement patterns may encode workflow; they require ablation in later
model experiments. Source values/units remain unconverted and physiologically
unvalidated. This is a benchmark feature schema, not a ready clinical schema.

Default windows are 6 and 24 hours, chosen as **research configuration**, not
clinically validated lookbacks. Positive integer windows must be unique and sorted.
The configuration and exact feature order are versioned and hashed. With two
windows there are 34*(3+6*2)+6*2 = 522 numeric/missing feature positions.

### State and preprocessing

The extractor retains at most the longest window of observed dynamic values plus
one latest-value record per variable. It emits immutable snapshots. Missing values
are represented by null, not NaN or infinity. Arithmetic producing nonfinite output
fails explicitly. Chronology, row width and finite input checks apply even when the
extractor is called without the PSV adapter; rejected rows do not advance its state.

No dataset-wide statistics are computed. Imputation, scaling, feature selection,
calibration and learning are deferred to the baseline module, where fitting must be
restricted to training data. The absence of a fitter here avoids silently fitting
preprocessing on tuning or external records.

### Manifest-bound feature export

```powershell
python -m validation.replay --manifest .local_data/physionet2019/manifest.json --site-a .local_data/physionet2019/A --site-b .local_data/physionet2019/B --split train --output .local_data/physionet2019/train.features.jsonl
python -m unittest discover -s validation/tests -v
```

An explicit split is required. Only files in that split are opened. Validate each
selected record against its manifest SHA-256, row count, site and split assignment.
Reject duplicate manifest record keys and unsafe filenames. Checksums establish
consistency with the supplied manifest, not trust in its publisher. Hash the entire
manifest into the output header so later evaluations can pin the same artifact.

The first JSONL line records source-manifest hash, adapter and feature versions,
split, configuration hash, exact feature order, and the availability approximation.
Subsequent lines contain record key, hour and ordered feature values; no labels.
Feature files remain patient-level artifacts and belong in ignored local storage.
Outputs are exclusively created after processing into a temporary spool; existing
outputs are not overwritten. A failed export does not leave a usable partial file.
This is research file handling, not a crash-durable transactional storage system.

### Verification and limits

Synthetic tests must establish prefix invariance under future-row mutation and
truncation, invariance to labels, exact window boundaries, slope and variability,
missingness and stale-history behavior, encounter isolation, row validation,
manifest tamper detection, split isolation, and output protection.

These tests demonstrate software semantics. They do not establish clinical validity,
absence of workflow-proxy leakage, acceptable alert fatigue, or real-time bounds.
Actual-data audit remains pending. The next module is training-only preprocessing
and a logistic-regression baseline, implemented in Section 5.2; event metrics and
clinical alerts remain later.

## 5.2 Training-only preprocessing and logistic regression (module 4)

The training entry point selects only `train` records from the frozen manifest.
It checks source checksums, row counts and adult-cohort eligibility, then regenerates
features using the versioned replay implementation. Labels are joined by the same
source row, never shifted or inferred. Tuning, calibration and external files are
not opened. This model estimates the native challenge label, including its
post-onset positives; it does not yet implement the incident-event estimand.

For each input feature, fit a median on observed training rows. An entirely missing
training column is marked unsupported and its numeric channel stays zero even if
it is observed later. Append a missing indicator for every column so the schema
does not change between datasets. The default 522-column schema becomes 1044 model
inputs. Missingness indicators are not clinical validity flags or an abstention gate.

Impute before fitting weighted training means and population standard deviations.
Constant numeric channels use scale 1. Standardize only numeric channels; append
unscaled 0/1 missing indicators. Training medians are row-weighted; scaling and the
loss use encounter-balanced weights. These differing estimands are deliberate and
must remain recorded in the artifact. Transformation never refits statistics.

With N training rows, I records, and n_i rows in record i, set

$$w_{it}=\frac{N}{I n_i}.$$

Each record has equal total weight N/I and the average row weight is one. This is
the encounter-balanced objective of Section 3 with an explicit overall normalization;
regularization strength depends on that normalization. Fit scikit-learn logistic
regression with L2 regularization, LBFGS, C=1, tolerance 1e-4 and at most 1000
iterations by default. These are research defaults, not tuned clinical settings.
There is no class balancing, oversampling, hyperparameter search or calibration.
Single-class training sets and nonconvergence fail rather than exporting a model.

Persist a JSON model containing preprocessing arrays, coefficients, intercept,
feature order/configuration, manifest hash, selected-record inventory digest,
sample-weight policy, solver settings, package versions and aggregate training
counts. No pickle deserialization is needed. The prediction helper checks the
schema and uses frozen parameters. Outputs are uncalibrated benchmark probabilities,
not sepsis diagnoses or deployable alarm thresholds. No outcome metrics are claimed.

Use Python 3.11+ for the pinned offline baseline dependencies (tested here on
Python 3.14). These requirements are separate from the application backend.

```powershell
python -m pip install -r validation/requirements.txt
python -m validation.baseline --manifest .local_data/physionet2019/manifest.json --site-a .local_data/physionet2019/A --output .local_data/physionet2019/baseline.json
python -m unittest discover -s validation/tests -v
```

The baseline is in-memory. A default 100,000-row limit fails before allocating the
matrix, with no automatic truncation or subsampling; full-cohort work may require
an explicitly larger `--max-rows` and sufficient RAM or a later memory-mapped
implementation. Multiple dense matrices are used during preprocessing and fitting.
Artifacts belong in ignored local storage and existing outputs are never overwritten.

Synthetic verification checks frozen preprocessing, missing/constant columns,
record weights, training-split isolation, label alignment, schema checks, convergence
failure, finite probabilities, JSON round-trip equivalence and CLI behavior. Real-data
training, calibration, discrimination evaluation and alert evaluation remain pending.

Implementation references: [LogisticRegression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html)
and [StandardScaler](https://scikit-learn.org/stable/modules/generated/sklearn.preprocessing.StandardScaler.html).

## 5.3 Frozen prediction and benchmark evaluation (module 5)

The evaluator requires an explicit manifest split. It never calls fit, updates
preprocessing, selects a threshold, or infers clinical onset. It verifies the exact
manifest hash, training-inventory digest, feature configuration/version and column
order recorded in the model. Only selected split files are read and their hashes,
row counts and cohort eligibility are checked. Training-set evaluation, if selected,
is labeled resubstitution; it is not evidence of generalization. Calibration-set
reports are development diagnostics, not independent evaluation of a future
calibrator fitted on those records.

Each prediction retains site, record key, ICULOS hour, unchanged benchmark label
and probability. This artifact contains patient-level information and must stay in
ignored local storage. The aggregate report and predictions share one exclusively
created JSON artifact, written only after inference and metric calculation succeed.
No held-out performance is printed automatically beyond counts and split identity.

Report native-label prevalence, AUROC, average precision (AP), Brier score and
binary log loss. AP uses the non-interpolated recall-increment-weighted precision
definition; it is not labeled trapezoidal PR-AUC. Log loss clips probabilities to
[1e-15, 1-1e-15] solely for numerical logarithms. Brier score uses unmodified
probabilities. Single-class samples have null AUROC/AP with a reason; prevalence,
Brier and log loss remain defined. No accuracy or arbitrary 0.5-threshold alarm
metrics are used.

Provide two explicitly separate estimands: equal weight per prediction row, and
equal total weight per record (row weight 1/n_i). Report record and row counts,
records containing positive benchmark labels, and fixed ten-bin reliability data.
Reliability bins are [0,.1), ... [.9,1], including empty bins with null means.
These are descriptive calibration diagnostics, not fitted calibration maps.

Optional seeded percentile bootstrap (default 200 replicates) resamples complete
records with replacement, retaining all their rows. Repeated draws duplicate that
record's weight; row and record-balanced metrics are recomputed. Report 2.5/97.5
percentiles, valid-replicate counts, and undefined replicates for each metric. With
fewer than two records, intervals are unavailable. These exploratory intervals do
not establish nominal coverage for rare outcomes; 200 draws is a development
default, not a precision-based clinical sample-size plan. Person identities are
unverified, so intervals are record-clustered rather than claimed person-clustered.

```powershell
python -m validation.evaluate --model .local_data/physionet2019/baseline.json --manifest .local_data/physionet2019/manifest.json --site-a .local_data/physionet2019/A --site-b .local_data/physionet2019/B --split tune --output .local_data/physionet2019/tune.evaluation.json
```

Use external_test only after freezing model/policy decisions. No software guard
can prevent interpreting repeated external evaluations as tuning; retain evaluation
history and disclose adaptations. A 100,000-row limit is explicit and never silently
subsamples. Bootstrap count and seed are saved, as are model/manifest hashes,
evaluator and package versions. Existing artifacts cannot be overwritten.

All rows receive scores if evaluation completes; this is computational coverage,
not clinical assessability. Failed records abort the run rather than disappearing
from metrics. Native-label discrimination is not timely event sensitivity, alerts
per patient-day, lead time, official challenge utility, or clinical benefit. Those
require separate evaluators and, for incident outcomes, adequate source data.

Reference: [average_precision_score](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html).
The next module is fitting a calibration map on the designated calibration split
while keeping its fit diagnostics separate from independent evaluation.

## 5.4 Reserved-split probability calibration (module 6)

Fit a separate monotone sigmoid map to frozen baseline probabilities generated
directly from verified calibration-partition records. Training, tuning and external
source files are not opened. Neither the classifier nor preprocessing is refitted.
For baseline probability p, define z=logit(clip(p,1e-12,1-1e-12)) and

$$q=\operatorname{sigmoid}(a z+b),\qquad a\ge0.$$

Fit a,b by minimizing weighted mean binary log loss plus
1e-6*(a-1)^2/2, using bounded L-BFGS-B from initial (1,0). The small slope penalty
is an explicit research regularizer, not standard unpenalized Platt scaling.
Nonnegative slope prevents reversed rankings; zero slope yields a constant map.
Clipping can introduce ties at saturation. No improvement in calibration or
discrimination is guaranteed by fitting this map.

Default weights give equal total weight to each record, normalized to sum one;
row-weighted fitting is an explicit alternative. Record the choice rather than
assuming the resulting probabilities match a hospital's sampling distribution.
Require both label classes and at least two records as minimal computational checks;
these are not adequate clinical sample-size criteria. Constant predictor scores
and failed/nonfinite optimization are rejected. Small cohorts can still overfit.

The separate JSON calibrator records map parameters, clipping epsilon, solver
settings, weighting, baseline/manifest hashes, calibration-inventory digest and
package versions. Fit diagnostics show before/after scores on calibration data with
bootstrap disabled; these are resubstitution diagnostics, not evidence of improved
generalization. It contains no fitted classifier and does not replace the baseline.

```powershell
python -m validation.calibration --model .local_data/physionet2019/baseline.json --manifest .local_data/physionet2019/manifest.json --site-a .local_data/physionet2019/A --output .local_data/physionet2019/calibrator.json
python -m validation.evaluate --model .local_data/physionet2019/baseline.json --calibrator .local_data/physionet2019/calibrator.json --manifest .local_data/physionet2019/manifest.json --site-a .local_data/physionet2019/A --site-b .local_data/physionet2019/B --split external_test --output .local_data/physionet2019/external.calibrated.json
```

External evaluation is appropriate only after model, calibration and policy choices
are frozen. The evaluator checks the map's exact model, manifest and reserved-split
inventory binding. It preserves raw probabilities and reports raw and transformed
metrics on the same records. Separate bootstrap intervals are not a paired test of
improvement. A calibration-split report with the map applied is explicitly marked
calibration-fit resubstitution. `calibrated: true` means a fitted map was applied,
not that calibration quality or clinical suitability has been established.

Calibration does not repair wrong labels, workflow leakage or site shift. This
module does not select alarm thresholds or calculate event/alert metrics. The next
module is an explicit alert policy and workload evaluator with careful benchmark
versus incident-event boundaries.

Reference: [Probability calibration](https://scikit-learn.org/stable/modules/calibration.html).

## 5.5 Alert policy and benchmark workload (module 7)

This offline state machine implements the persistence/cooldown policy from Section
3.6. It consumes only hour and probability, never labels. Each record has independent
state. Threshold, required consecutive samples, and cooldown hours are explicit
research inputs; no clinical defaults or optimized threshold are supplied.

At each increasing integer benchmark hour, a finite score at or above the threshold
increments the consecutive-positive streak. A gap resets the streak before the new
sample; a missing score (null) resets it and records technical unavailability.
Below-threshold scores also reset it. Deliver when persistence is satisfied and the
time since the last delivery is at least the cooldown. Preserve the last-delivery
time across gaps, unavailable scores and below-threshold periods. Persistently high
scores can therefore re-alert after cooldown. This is not an acknowledgement,
latching, escalation or bedside annunciation implementation.

Count actual below-to-above crossings only when adjacent scores are available.
An initially elevated score, or elevation following a gap/unavailable score, is
instead an elevated-run start. Report both, plus above-threshold samples, waiting-
for-persistence samples, cooldown-suppressed opportunities, deliveries, repeat
deliveries, unavailable scores, missing grid hours and records alerted. A suppressed
opportunity requires persistence already satisfied; it is not every high score.

Workload rates use **1000 supplied prediction opportunities**, including unavailable
ones in the denominator. No row-count-to-patient-day conversion is made. Missing
grid hours are reported separately and are not fabricated prediction opportunities.
Benchmark records may contain post-onset observations: this is full-record workload,
not the pre-onset exposure or clinical false-alert rate defined in Section 3.7.
Labels at delivery are not used to call an alert true or false.

Freeze a policy from a tuning evaluation artifact with explicit parameters. The
policy contains baseline, calibrator, manifest and feature-configuration hashes,
and the tuning artifact's hash. Workload evaluation rejects mismatched score
provenance, preventing reuse of a raw-score threshold on calibrated probabilities.
The freeze command accepts only tune artifacts, not external-test or calibration
fit results. This enforces a workflow boundary, not proof against manual tampering
or repeated tuning after inspecting external results. No automatic threshold search.

```powershell
# Illustrative research parameters only; not validated clinical thresholds.
python -m validation.alerts freeze --evaluation .local_data/physionet2019/tune.evaluation.json --threshold 0.5 --persistence 2 --cooldown-hours 4 --output .local_data/physionet2019/policy.json
python -m validation.alerts evaluate --evaluation .local_data/physionet2019/external.evaluation.json --policy .local_data/physionet2019/policy.json --output .local_data/physionet2019/external.workload.json
```

Input artifacts and row chronology are validated; no sorting repairs out-of-order
observations. Interleaved records are supported with separate state. Invalid or
duplicate hours abort the run, and existing outputs are never overwritten. Reports
include a per-opportunity trace, record-level counts, aggregate counts/rates and
input/policy hashes. Keep these patient-level artifacts in ignored local storage.

Tests cover exact threshold and cooldown boundaries, the mathematical examples,
unavailability, gaps, prefixes, label invariance, record isolation, provenance and
command-line behavior. No real patient data has been evaluated. Clinical sensitivity,
lead time, false-alert rate and utility remain uncomputed. The next work should be
an actual public-data audit and reproducible benchmark run before adding predictive
complexity; incident-event evaluation still requires identifiable outcomes/exposure.
