# Frozen v02 notification policy on PhysioNet 2019 site B

Completed 2026-12-12T20:23:40.543858+00:00 at Git commit `5b5c0d07adbc438c869df54a2f678bf1f0425775`. The frozen policy ran once on B. Earlier policies had already been evaluated on B. No fitting, recalibration or policy selection used this run.

## Cohorts and raw hourly predictions

| Cohort | Records | Records with positive labels | Hours | Missing scores | Hours at or above 0.05 | Raw utility |
|---|---:|---:|---:|---:|---:|---:|
| A tune | 3,100 | 282 | 118,851 | 0 | 1,224 | 0.070320 |
| B external | 19,978 | 1,140 | 761,246 | 0 | 8,750 | 0.044481 |

## Notification comparison

| Cohort | Policy | Alerts | Per 1,000 h | Alerted records | Repeats (% of alerts) | Delivered utility | Active utility | Eta |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A tune | P2 / 6 h | 217 | 1.826 | 35 (1.13%) | 182 (83.87%) | 0.011859 | - | - |
| A tune | Frozen v02 | 45 | 0.379 | 35 (1.13%) | 10 (22.22%) | 0.001917 | 0.082332 | 0.001830 |
| B external | P2 / 6 h | 1,566 | 2.057 | 221 (1.11%) | 1,345 (85.89%) | 0.007973 | - | - |
| B external | Frozen v02 | 266 | 0.349 | 221 (1.11%) | 45 (16.92%) | 0.001189 | 0.067260 | 0.000253 |

## Frozen v02 episode events

| Cohort | Post-recovery onsets | In-episode escalations | Score recoveries | Timeout resets |
|---|---:|---:|---:|---:|
| A tune | 0 | 10 | 0 | 0 |
| B external | 0 | 45 | 0 | 0 |

## Interpretation

On B, v02 changed notification volume by -83.01% and delivered utility by -0.006784 relative to P2 with six-hour cooldown. Both policies alerted the same set of records. This agreement alone does not establish clinical sensitivity.

Each utility uses the same challenge labels and cohort normalization (observed minus inaction, divided by optimal minus inaction). Raw utility scores threshold-positive hours. Delivered utility scores only notifications. Active utility scores every active episode hour, including silent hours. These measure different binary outputs. Eta divides active utility by notification count and is descriptive only.

No episode reset occurred on either split. Once activated, the state stayed active until the record ended. The recovery and re-entry logic therefore received no empirical test here.

**Historical comparison.** The earlier B report quoted in the project discussion gave raw utility 0.164062. The model and calibrator bound to the frozen A-tune artifact yielded 0.044481 on B at 0.05. The discrepancy remains unresolved. Use the matched baseline computed here for within-run comparisons.

## Verification

All eight A-tune checks passed to six decimals or exact counts. The two cohorts shared zero record IDs. Source checksums and contiguous hourly rows matched the manifest. Utility uses zero-based positions within each record. No missing scores were forward-filled.

Both policies require two consecutive scores at or above 0.05. Frozen v02 uses a recovery threshold of 0.03 for two hours, zero gap tolerance, a six-hour missing timeout, episode-only six-hour cooldown and peak escalation of 0.05 with relapse disabled. Escalations can bypass cooldown.

- Model `baseline_model.json` SHA-256 `774ef80d0ed5c549f64326e17a36f1d86b1073a50b666e0b53be2c40f8940596`
- A-tune SHA-256 `d6720827313e649d72576bb7bddc337ba0224a9e60a7cae138f2905106fc1180`
- [Full aggregate metrics and provenance](b_external_confirmatory_v01.json). Only the separate manifest copy used for verification and inference had CRLF converted to LF.
