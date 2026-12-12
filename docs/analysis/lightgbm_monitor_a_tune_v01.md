# LightGBM monitor on Site A tune

The [aggregate JSON](lightgbm_monitor_a_tune_v01.json) from commit
`25643f7f` covers 3,100 records and 118,851 hourly observations. Both
policies used the same calibrated scores. The raw utility at 0.05 was
0.435910. This is a development evaluation.

| Metric | P2 and six-hour cooldown | v02 episode policy |
|---|---:|---:|
| Delivered notifications | 4,672 | 2,408 |
| Notifications per 1,000 hours | 39.310 | 20.261 |
| Records alerted | 1,487 (47.97%) | 1,487 (47.97%) |
| Repeats | 3,185 (68.17%) | 921 (38.25%) |
| Delivered utility | 0.076338 | 0.028507 |
| Active-state utility | — | 0.422053 |

Subtracting the first alert per alerted record gives the repeat count.
Relative to P2, v02 removed 2,264 notifications (48.46% of all deliveries
and 71.08% of repeats). The repeat fraction still exceeded the earlier
25% target. The 921 repeats comprised 260 re-entries and 661 escalations.
There were 1,210 score recoveries and zero timeout resets.

Both policies reached the same records. Of 282 records with positive
challenge labels, 244 (86.52%) received an alert at some point. The other
38 received none. Of 1,487 alerted records, 1,243 had no positive label.
These counts do not establish timely detection. Active utility also scores
silent active hours and cannot substitute for delivered utility.

The full Windows replay matched all six Python event flags at every hour.
Maximum absolute errors were 1.11e-16 raw and 2.22e-16 calibrated.
The host unit test reported 6,992 bytes per monitor state, excluding stack
and model storage. See the [reproduction instructions](../../embedded/MONITOR.md).
