# 4. Data and cohort construction

Version 0.1, 12 December 2026. This module implements a local public-benchmark
adapter and reproducible record-level split manifest. No dataset has been
downloaded or audited, and no clinical cohort performance is claimed.

## 4.1 Source and supported task

Initial source: [PhysioNet/CinC 2019, version 1.0.0](https://physionet.org/content/challenge-2019/1.0.0/).
The input is a labeled PSV record with the official 40 covariates and SepsisLabel.
NaN denotes a missing measurement. Labels are preserved without shifting.

Only **native benchmark** mode is implemented. The incident-event estimand in
Section 3 requires information this adapter cannot establish. It neither creates
an onset timestamp nor claims independent warning before clinician recognition.

## 4.2 Mapping to the mathematical model

| Mathematical quantity | Adapter representation | Limitation |
| --- | --- | --- |
| Encounter i | Explicit site plus file stem | Record identity; not verified person identity |
| Site s(i) | Caller-supplied A/B archive directory | Never inferred from Unit1/Unit2 or filename |
| Prediction grid | ICULOS, validated as positive consecutive integer hours | Does not establish prospective availability |
| x and missingness | Original finite numeric value or None | No imputation, clipping or unit conversion |
| u, v | Unavailable | Row-time availability is only a later replay approximation |
| Quality q | Structural validation only | No physiological validity claim |
| Provenance z | Dataset version, record SHA-256, adapter version | Checksums identify input bytes, not publisher authenticity |
| Clinical onset, suspicion, treatment | Unavailable | Not reconstructed from SepsisLabel |
| Outcome target | Separate immutable benchmark-label tuple | Never included in observation values |
| c and patient-days | Not derived | Last row is not proof of outcome coverage or exact exposure |
| Revision identifier | Unavailable | No correction history can be reconstructed |

Source units remain those of the pinned data dictionary. Before feature engineering,
audit unit conventions (including FiO2 and laboratory fields); do not apply live
hospital thresholds or assume that benchmark units match clinical feeds.

## 4.3 Structural checks and cohort policy

Fail the run on missing/extra/reordered columns, empty records, wrong row width,
invalid numerics, infinity, nonbinary labels, a decreasing label sequence, missing
or nonconsecutive ICULOS, or changing nonmissing Age. Unexpected data is investigated,
not silently repaired. An error identifies the filename, row and field but does not
echo the measurement value. Missing covariates stay missing.

The initial adult-benchmark cohort accepts records whose known, consistent Age is
at least 18. Unknown-age and under-18 records are counted as exclusions. No minimum
record length, completeness or positive-label filter is applied. These choices
avoid selectively removing difficult records without evidence. Age is used for
retrospective cohort selection and is not backfilled into earlier input rows.

Records positive at entry remain in the native benchmark. Their exact onset and
incident-event eligibility remain unresolved. The parser's monotone-label rule is
a benchmark consistency check, not a physiological assumption about recovery.

## 4.4 Split construction

Hospital A is assigned deterministically to training (70%), tuning (15%) and
calibration (15%) using SHA-256(seed, site, record ID). These are hash-bucket
probabilities, not guaranteed sample counts. Hospital B is assigned external_test.
Model choices use training/tuning; calibration is reserved for calibration and
prespecified policy fitting. External results must not select parameters.

The manifest stores the algorithm version, seed, threshold fractions, source hashes,
and a sorted input-inventory digest. Stable records retain their assignment when
other records are added; the inventory digest changes. Freeze the complete manifest
before training. The manifest contains no outcome prevalences or per-record labels.

An identical normalized record under multiple filenames or sites fails the run;
this detects exact content duplicates, not patient identity. Without a reliable
person key, independence across encounters cannot be proved. Report record-level
separation and this limitation, rather than claiming verified person-level splits.
Archive A/B provenance must be checked by the operator; no code can certify a
misnamed directory's hospital origin. Overlapping roots and symlinked input files
are rejected to reduce accidental source overlap.

## 4.5 Local operation

Use Python's standard library; no new training dependencies are required. Place
source files and generated manifests under the repository's ignored `.local_data/`
directory or a separately protected location. Verify source access terms before
obtaining data. Do not commit patient-level source files or manifests.

```powershell
python -m validation.physionet2019 --site-a .local_data/physionet2019/A --site-b .local_data/physionet2019/B --output .local_data/physionet2019/manifest.json
python -m unittest discover -s validation/tests -v
```

Input directories contain PSV files directly (not nested archive directories).
The command validates all inputs before writing, refuses to overwrite an existing
manifest, and prints only aggregate inclusion/exclusion counts. Structural checks
read labels for validation; this is not performance evaluation of the held-out site.

## 4.6 Acceptance and next boundary

Synthetic tests cover malformed inputs, missing values, label isolation, chronology,
cohort exclusions, deterministic splits, duplicate detection and protected output.
They validate software behavior only. Actual source-file auditing remains pending
until data is available locally. Do not treat synthetic test counts as cohort counts.

Chronological replay and causal feature extraction are now implemented in
[Section 5.1](05_methods.md), with an explicit row-time availability approximation
and prefix-only input processing. Learned preprocessing remains deferred and must
be fitted on training data only. Training, incident-event metrics, and QNX deployment
are outside this data/cohort module.
