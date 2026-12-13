# QNX sepsis mesh · Milestone 1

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

## Constraints for the next milestone

Keep the 12-hour display ring separate from the complete 24-hour model
window. Preserve the last value and timestamp per field even when older,
and preserve episode state and the last processed sequence across restarts.
Use a generation identifier per encounter to reject stale worker responses.
Keep worker liveness separate from the age of the hourly observation.
An unavailable GCS leaves the mental-status criterion unknown.

QNX 8 [discontinued Qnet](https://www.qnx.com/developers/docs/relnotes8.0/com.qnx.doc.discontinuation_notice/topic/networking.html).
Keep local device paths and plan an authenticated io-sock connection to
a nurse-station proxy. QNX [deprecates HAM and recommends QPLMS](https://qnx.com/developers/docs/relnotes8.0/com.qnx.doc.discontinuation_notice/topic/general.html).
Neither the network nor the supervisor is part of this milestone.
