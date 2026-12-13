# QNX 8 sepsis mesh

Offline replay prototype for two isolated x86-64 guests. See the
[deployment guide](DEPLOY.md) for building, staging and testing.
Do not use this prototype for patient care.

The read-only displays use frontend_stiched/icu_bedside_and_nurse.html.
The bedside view shows the current six measurements, risk, screening
criteria and trends. The nurse station also shows the hourly bed history.
Each display has a separate network interface, trust domain and gateway
configuration. See [display startup](DEPLOY.md#open-the-monitoring-displays).
No feed is selected by default.

## Model export

The C11 function in qnx_src/lgbm_model.c takes 522 ordered double features
and returns the raw positive-class probability and its calibrated score.
Use qnx_src/features.json for names and window definitions. Pass NaN for
missing features. The function accepts engineered inputs, not a raw PSV row.
It uses static tree tables and has no heap allocation. Link with libm.

From the repository root on the prepared Windows host with the original
.local_data/qnx_lightgbm_v01.zip, LightGBM 4.6.0, NumPy, SciPy, scikit-learn,
GCC, QNX SDP 8, QEMU and the existing synthetic monitor fixture, run

```powershell
$env:PYTHONPATH = ".local_data/lgb_deps"
python -B qnx-sepsis-mesh/ml_pipeline/export_lgbm_to_c.py
python -B qnx-sepsis-mesh/ml_pipeline/verify_parity.py --qnx
```

The verifier checks that the exported files reproduce the pinned model and
schema, then compares C with Python Booster.predict (binary positive class)
and the reserved sigmoid calibrator. It rejects errors above 1e-5 and
decision disagreements at 0.03 and 0.05. Omit --qnx for host only.

Both Windows GCC and the QNX 8 x86-64 QEMU guest passed 7,797 vectors.
Maximum absolute errors were 1.11022302463e-16 raw and 2.22044604925e-16
calibrated. Fixtures include 216 synthetic hourly snapshots, float32 values
around split thresholds, randomized missingness, all zeros and all NaNs.
These tests cover inference equivalence only. They do not establish
clinical accuracy or restart behavior.

## Runtime

The resource manager owns a 12-hour display ring, the preceding 24-hour
feature window, last observations and the v02 episode state. The worker
maps the ring read-only and recomputes the newest hour on restart.
The manager accepts only current-generation, current-hour answers and
treats identical replies as heartbeats. Hours skipped during downtime
remain unscored. A manager crash or reboot ends the encounter.

QNX 8 [discontinued Qnet](https://www.qnx.com/developers/docs/relnotes8.0/com.qnx.doc.discontinuation_notice/topic/networking.html).
A local nurse proxy exposes the requested risk path over mutually
authenticated TLS on io-sock. The installed SDK provides QPLMS for
[launch and recovery](https://qnx.com/developers/docs/8.0/com.qnx.doc.plms/topic/plms_migration_guide.html).
