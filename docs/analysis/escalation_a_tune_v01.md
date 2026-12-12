# A-tune delta escalation and hysteresis

Run: `python -m validation.escalation_experiment` (refuses existing output files).

Uses only the saved A-tune predictions (3,100 records, 118,851 observations).
All configurations use persistence 2 and cooldown 6 hours. Experimental variants
use low threshold 0.025, recovery of two consecutive valid hourly bins, high
thresholds 0.05/0.075, and absolute score deltas 0.05/0.10. Matched cooldown-only
baselines are included for both high thresholds.

An active episode suppresses ordinary repeat notifications. An eligible score
can escalate when it rises from the previous valid consecutive observation and
exceeds the last actually alerted score by at least the delta. Escalation can
bypass cooldown. Every actual delivery updates the alert score and timestamp.
Recovery returns the record to eligibility; ordinary subsequent alerts still
respect cooldown. Missing hours/scores reset unfinished high/low streaks without
resetting the active episode. Equality to the high threshold counts as high;
equality to the low threshold does not count as recovery.

The exploratory suppression-adjusted score keeps official normalization anchors.
Only a delivered alert in the strictly positive official TP utility window starts
six hours of coverage. During coverage, negative no-alert contributions at
eligible, policy-suppressed hours become zero. Missing, below-threshold, and
persistence-pending hours do not qualify. Delivered false-positive penalties are
unchanged. This uses labels retrospectively for scoring only, never policy state.
It is not the official benchmark, a validated clinical utility, or a proof of a
clinical lower bound. Thresholded official utility is not a discrimination metric.

Synthetic checks cover plateau suppression, escalation within cooldown, actual
delivery timestamps, missing hours/scores, hysteresis reset, duplicate/out-of-order
rejection, and adjustment arithmetic including nonseptic records. Actual records
have consecutive unique hours; first alerts match each corresponding baseline.

All variants reduce workload but lose both delivered and adjusted utility versus
their matched baselines. Repeat percentages remain 30–53%. There are zero
completed hysteresis recovery events: this run evaluates escalation within
persistent episodes, but provides no empirical evidence about subsequent episodes
after recovery at this low threshold. No final policy is selected; no B artifacts
were accessed. See adjacent JSON/CSV for exact results and source hash.
