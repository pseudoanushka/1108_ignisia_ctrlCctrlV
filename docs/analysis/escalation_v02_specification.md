# Escalation v02 implementation

Implementation: `validation/escalation_v02.py`. Synthetic verification:
`python -m unittest validation.tests.test_escalation_v02`.

Implements the supplied v02 equations in a separate experimental module. v01
code, results, and official utility/state-machine modules remain unchanged.

Configurable parameters: high threshold, alpha (0.60–0.80), escalation delta,
high persistence, low recovery bins (1 or 2), tolerated missing hours (0 or 1),
missing timeout, cooldown, optional relapse. Constructor defaults are high=0.05,
alpha=0.70, delta=0.05, high_bins=2, low_bins=2, max_gap=0, timeout=6,
cooldown=6, relapse=False. These defaults are implementation conveniences, not
selected or validated policies. No v02 dataset experiment has been run.

Low threshold equals alpha times high threshold. Missing scores freeze streaks
within gap tolerance, then reset them; they never increment high/low streaks.
Implicit missing hourly timestamps advance the same transitions as explicit null
scores. Six missing hours reset an active episode by default. Timeout resets are
recorded separately from score recovery; missingness does not prove recovery or
discharge. Upward momentum requires a valid immediately preceding hour even when
streaks tolerate a gap.

Recovery clears peak, nadir, and last-delivery time. Escalation compares the
current score with the PRE-observation peak; the peak then updates on every valid
active observation, including suppressed observations. New episodes initialize
peak and nadir. Every delivery resets nadir and last-delivery time. The optional
relapse comparison uses the pre-observation nadir and is disabled by default.

As written in the supplied specification, cooldown is diagnostic only: delivery
is a qualified new episode OR an escalation. Cooldown has no influence on the
delivery decision and is not a minimum repeat interval. A rebound below the
previous peak cannot qualify under the peak-only rule; that needs optional relapse.

The evaluator returns official normalized utility on delivered binaries and on
post-decision active-state binaries, plus state utility divided by total alerts
(null when there are zero alerts). The same official scorer and normalization are
used for both channels. These are distinct benchmark views, not established lower
and upper bounds on clinical usefulness. State utility can incur false-positive
costs while a record remains active. Eta is cohort-dependent and is not validated
clinical benefit per interruption.

Evaluation accepts only A tune and requires ordered, unique, contiguous labeled
hours to avoid compressing time in the official scorer. Null scores on that grid
are permitted. State-machine gap behavior is independently testable without
inventing labels for absent hourly rows. B external has not been accessed.
