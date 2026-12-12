# Predictor feasibility protocol

Status: draft research protocol; public datasets only. No clinical validation,
trained predictor, or deployment approval is implied by this document.

Implementation entry point: [data/cohort specification and usage](../research/04_data_and_cohort.md).
The native-benchmark adapter, manifest builder, replay, feature exporter,
training-only logistic baseline, frozen evaluator, reserved-split calibrator and
offline alert policy/workload evaluator
are implemented with synthetic tests. Real-data audit, real-data fitting,
calibration-quality assessment and clinical evaluation remain pending.
Incident-event outcome reconstruction is not implemented. See
[methods and usage](../research/05_methods.md). The offline baseline environment
requires Python 3.11+ and `pip install -r validation/requirements.txt`; application
runtime dependencies are unchanged.

Alert-policy usage is documented in [Methods Section 5.5](../research/05_methods.md).
Workload rates count supplied prediction opportunities, not patient-days. No
clinical true/false alert classification is inferred from benchmark labels.

## Decision to support

Determine whether a predictor offers useful advance warning at a tolerable alert
burden and merits a hospital partnership. Public-data results cannot establish
local clinical utility, clinician acceptance, or improved patient outcomes.
VLM, multilingual generation, and production QNX integration are deferred until
the retrospective feasibility gate is assessed. Basic data security remains required.

## Freeze before training

- Define the adult ICU cohort, exclusions, prediction horizon, minimum useful
  lead time, observation period, first eligible prediction, and handling of
  sepsis already present at entry, discharge, death, and incomplete follow-up.
- Version the outcome definition and distinguish physiological onset, label onset,
  first documented suspicion, and first treatment. No timestamp is automatically
  ground truth. Record the uncertainty and missingness of each.
- Define incident sepsis prediction separately from recognition of existing
  sepsis. Do not mix their performance claims.
- Specify which features are available in the intended deployment. Record both
  measurement time and when the result became available to the system.
- Freeze preprocessing, patient/site/time splits, evaluation windows, threshold
  selection, calibration, alert persistence, repeat suppression, and reset rules.
- Leave clinically acceptable sensitivity, alert burden, and lead time unresolved
  until agreed with a clinical partner. Exploratory tradeoff curves are allowed;
  invented acceptance thresholds are not.

## Initial data route

Start with PhysioNet/CinC 2019 after verifying access terms and the data dictionary:
https://physionet.org/content/challenge-2019/1.0.0/

Its public hospital A/B data supports a cross-hospital research comparison. It does
not represent validation at the eventual deployment hospital. Each row represents
an hour; do not infer subsecond monitoring performance from it. The supplied
SepsisLabel is already shifted six hours before the defined onset. Preserve its
documented semantics rather than shifting it again. Do not reconstruct missing
clinical suspicion or availability timestamps as though they were observed.

Use a prespecified development/calibration split within hospital A and lock
hospital B for one external evaluation. Keep all records of the same identifiable
patient together. Record when cross-encounter identity or calendar-time splits
cannot be verified. Do not tune on hospital B after viewing its results and still
describe it as untouched external validation. A later reverse-direction experiment
must be declared exploratory or separately prespecified.

## Leakage and label audit

- Replay only information available at each prediction time; never backfill later
  lab results or interpolate using future observations.
- Fit imputation, scaling, feature selection, and calibration only within their
  designated training/calibration partitions.
- Exclude explicit outcome labels, future diagnoses, discharge information, and
  post-prediction events from model inputs.
- Audit treatment, culture orders, testing frequency, and missingness patterns as
  possible proxies for clinician recognition. Availability before prediction does
  not make a feature evidence of independent early warning.
- Where source data permits, evaluate before first clinical suspicion/treatment,
  and perform ablations removing treatment and workflow proxies. Where it does
  not, mark incremental warning over clinicians as unmeasurable.
- Examine alternative defensible label definitions and onset windows only when
  underlying source fields permit them. Do not manufacture such sensitivity
  analyses from a dataset containing only a supplied binary label.

## Baselines and evaluation

Compare logistic regression and a bounded LightGBM candidate using identical
cohorts, available information, prediction times, and alert policies. Add a clinical
score comparator only when its required inputs and intended population are supported;
never substitute normal values for missing score components.

Report:

- Event-level timely sensitivity, false negatives, alert-episode precision, and
  false alert episodes per 100 eligible patient-days.
- Total alert episodes per 100 patient-days, repeat alerts, and patients alerted.
- Lead time distribution for detected cases alongside the fraction never detected;
  no detected-cases-only headline suggesting all patients received early warning.
- AUPRC, AUROC, calibration, prevalence, and prediction coverage/abstention.
- Per-site and supported subgroup estimates with patient-clustered confidence
  intervals. Count independent events and patients, not rows, as evidence volume.
- The full sensitivity-versus-alert-burden tradeoff, with thresholds chosen using
  development/calibration data only.

Specify how alert episodes match outcomes, how repeats are grouped, and how
preexisting sepsis and post-onset observation time are excluded. Predictions too
near the end of follow-up to observe the target outcome require an explicit
censoring policy; they are not automatically negatives. Report both raw threshold
crossings and delivered alerts after suppression so suppression cannot hide burden.

Use the official challenge utility score as an additional benchmark metric, not
as a substitute for clinical utility or alert-workflow evaluation.

## Gates and permissible claims

1. Data audit: reproducible cohort, label semantics, provenance, and limitations.
2. Retrospective feasibility: locked evaluation and baseline comparisons. If gains
   vanish under leakage checks or external evaluation, revise or stop the predictive
   claim rather than proceed to product integration.
3. Clinical partnership: agree intended use, actionable lead time, alert budget,
   baseline workflow, study design, and sample size/precision requirements.
4. Approved prospective silent validation: freeze model and thresholds, test live
   availability and drift, and establish performance without showing predictions
   to clinicians. Silent validation cannot establish actual alert fatigue or
   treatment benefit.
5. Approved interventional/workflow study: assess clinician response, burden,
   unintended actions, and patient outcomes using an appropriate comparative design.

With public data only, gates 3-5 remain unavailable. Success at gate 2 means
"promising retrospective research prototype", not "clinically validated early
warning system". If the predictive claim fails, monitoring infrastructure may be
evaluated under a separately defined claim; this does not rescue the prediction claim.

## First implementation backlog

1. Data adapter and manifest with checksums, source version, and label documentation.
2. Patient/site split manifest and chronology/feature-availability audit.
3. Streaming replay and tests against future-value contamination.
4. Logistic regression baseline with train-only preprocessing.
5. Alert-episode evaluator with tests for repeats, censoring, onset, and denominators.
6. LightGBM candidate, calibration, locked evaluation, and uncertainty report.

Do not download patient data into tracked repository paths or commit patient-level
records, predictions, identifiers, or credentials. Keep reproducible code and
nonidentifying aggregate evaluation artifacts under version control.

## Supporting evidence

- External validation of a widely implemented sepsis model (2021):
  https://jamanetwork.com/journals/jamainternalmedicine/fullarticle/2781307
- Multicenter prospective validation of an updated model (2026):
  https://jamanetwork.com/journals/jamanetworkopen/fullarticle/2845595

These studies motivate external and prospective evaluation; they do not estimate
Jeevan's performance.
