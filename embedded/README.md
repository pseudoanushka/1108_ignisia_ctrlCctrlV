# Hourly sepsis risk inference for QNX 8 x86-64

Offline integration prototype only. Do not use for clinical alerts. The model,
preprocessing and calibration are embedded in weights.inc. The target needs
C99 and libm. No Python, JSON parser, cloud connection or training data is
needed on the target. This component returns probabilities only.

## Build and verify

From the repository root in a Windows shell initialized with QNX SDP 8,
run `embedded\build-qnx.cmd`. Link `embedded/build/librisk.a` and `-lm`
into your QNX process and include `risk.h`. Avoid fast-math because NaN
identifies absent measurements. See the [QNX compiler reference](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qcc.html).

Generate synthetic vectors on the development host in PowerShell with the
repository Python dependencies and the hash-matched local artifacts.

```powershell
python -m embedded.vectors ../baseline_model.json .local_data/streaming_calibrator_20261212.json | Set-Content -Encoding ascii .local_data/vectors.txt
```

Copy only the QNX risk_check executable and synthetic vectors.txt to the VM.
Run `./risk_check < vectors.txt` there. Require exit code 0 and 216 rows.
The harness checks both probabilities within 1e-9, 0.05 and 0.03 decisions,
duplicate hours and gaps. A host-only smoke test uses

```powershell
gcc -std=c99 -O2 -Wall -Wextra -Werror embedded/risk.c embedded/check.c -lm -o .local_data/risk_check.exe
Get-Content .local_data/vectors.txt | .\.local_data\risk_check.exe
```

## Process integration

Allocate one zero-initialized risk_state per encounter, serialize calls for
that encounter and clear the state at discharge. Never reuse a history across
patients. Supply a complete hourly grid with these 40 PhysioNet fields in order,
using benchmark units. Never append the sepsis label.

```
HR O2Sat Temp SBP MAP DBP Resp EtCO2 BaseExcess HCO3 FiO2 pH
PaCO2 SaO2 AST BUN Alkalinephos Calcium Chloride Creatinine
Bilirubin_direct Glucose Lactate Magnesium Phosphate Potassium
Bilirubin_total TroponinI Hct Hgb PTT WBC Fibrinogen Platelets
Age Gender Unit1 Unit2 HospAdmTime ICULOS
```

Use NAN for absent values. ICULOS must be a positive integer, advancing by
one per call. The interface expects validated inputs. It does not validate
medical ranges or units. Missing fields in an observed row differ from an
unavailable score. A missing row must be reconciled upstream before continuing.

```c
risk_state patient = {0}; /* persist across calls */
risk_result result;
int status = risk_step(&patient, fields, &result);
if (status == 0) {
    /* Consume result.calibrated. result.raw is the uncalibrated output. */
}
```

On -1 (input or sequence error) or -2 (arithmetic error), mark the score
unavailable. State and output are unchanged. Never reuse a stale result.
Memory is bounded with no heap allocation. The Windows build used 6,944
bytes per state. Budget additional stack for the state copy, feature array
and statistics. Verify stack, latency and numeric parity on the target.

## Provenance and limits

The exporter verifies both source hashes against the frozen B report.
Regenerate weights only with `python embedded/export.py ../baseline_model.json .local_data/streaming_calibrator_20261212.json`.
The model uses 6 h and 24 h histories, 522 features, 522 missing indicators
and a calibrated logistic prediction. No retraining is involved.

A Windows spot check on 8,292 A-tune rows (first 80 records plus records
reaching 0.05, deduplicated) matched both threshold decisions. Maximum
absolute errors were 1.75e-14 raw and 7.57e-7 calibrated (rounded up).
The calibrated output failed the 1e-9 numerical tolerance on that sample.
Do not assume identical escalation decisions or target performance.
The notification state machine, device input adapter and QNX service are
outside this library.

## LightGBM candidate for QNX 8 x86-64

Open `embedded/LightGBM_QNX8.ipynb` in a fresh Colab CPU runtime. Run all
cells and select `.local_data/lightgbm_A_colab.zip` at the upload prompt.
This private input archive contains 20,336 Site A benchmark files. Keep it
out of Git. Nothing is uploaded by the local packaging command. Rebuilding
with `python embedded/pack_colab.py` requires the original local manifest
and training_setA directory. For a newly built ZIP, verify the source and
update the notebook's archive digest using Get-FileHash. ZIP timestamps
can change the archive digest. The training code also checks the A-only
manifest digest and individual source hashes.

The trainer uses the existing causal feature definitions and native labels.
It fits 100 record-balanced boosting rounds on train only (depth at most 5,
up to 24 leaves per tree), then fits a new sigmoid on calibration only.
The tree path preserves missing values, zeros absolute values below 1e-10
and rounds inputs to float32. The disk-backed training matrix occupies
about 1.08 GiB, excluding LightGBM's own allocations. No GPU is required.

The downloaded `qnx_lightgbm_v01.zip` contains a text model, bound sigmoid,
aggregate report, C sources, generated numeric tree table and build script.
Export requires host GCC parity on every A-tune row for both probabilities
(absolute errors below 1e-9) and the 0.05 and 0.03 comparisons. Reported
utility uses hourly threshold decisions at 0.05. No alert policy is selected.
If a cell fails, retain the error and avoid using partial artifacts.

Unzip the output into its own folder. From a QNX SDP 8 Windows command
prompt run `build-trees.cmd` there. Link `build/librisk_trees.a` with libm
using the same risk_step API. Link only one risk implementation per binary.
The default build remains logistic. Host parity does not validate QNX
execution, target timing, notification performance or clinical use.
