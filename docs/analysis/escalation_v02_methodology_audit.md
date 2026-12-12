# v02 A-tune evaluation methodology audit

This document describes the implementation in `validation/escalation_v02.py` and
the existing A-tune run. It does not change code or select a policy.

## Scores and labels

For each A-tune record, both channels use the same ordered challenge label vector
`y[0:T]`, the same official `prediction_utility` function, and the same cohort
normalization anchors. The official scorer uses the first positive label as the
sepsis onset and applies the PhysioNet/CinC 2019 time-dependent utility. The
normalized score is

`U_norm = (U_observed - U_inaction) / (U_best - U_inaction)`.

The anchors `U_inaction` and `U_best` depend on the labels, not the policy, so they
are identical between delivery and state channels for this cohort.

**Delivered utility** scores the binary interrupt series `D_t`: one only in an
hour when the policy sends a notification. Every other hour is zero. The utility
function therefore treats suppressed hours as no alert and applies its usual
missed-event/false-positive terms.

**Active-state utility** scores the post-transition binary episode state `A_t`:
one in every hour after a qualifying alert starts an episode, through hours where
the episode remains active, and zero after score recovery or missing timeout.
The v02 implementation constructs this vector directly from `event['active']`;
it is not a count of alerts and it does not mean a clinician was continuously
watching the patient. It applies the same hourly challenge utility to a different
prediction vector.

Neither score is inherently a clinical lower or upper bound. Delivered utility
matches the official scoring rule applied to interruptions. Active-state utility
represents a hypothetical continuous surveillance signal. Their ordering does
not establish clinical benefit, and comparing state utility directly with
delivered-alert utility from earlier policies is not an apples-to-apples policy
comparison. Earlier results scored alert binaries, whereas state utility scores
episode occupancy. Delivered utility can be compared as the common channel when
the labels, cohort, normalization, and utility version are identical.

## State transitions and parameter effects

With high threshold `theta_H`, alpha `alpha`, and low threshold
`theta_L = alpha * theta_H`, the implementation updates consecutive valid-hour
streaks as follows:

```text
valid high (p >= theta_H): H += 1; otherwise H = 0
valid low  (p <  theta_L): L += 1; otherwise L = 0
missing: M += 1; H and L freeze while M <= m_max, then reset
valid observation: M = 0
```

The experiment used alpha=0.70, so `theta_L` was 0.035 for `theta_H=0.05`, and
0.0525 for `theta_H=0.075`. Alpha affects only the state transition: it sets how
far risk must fall and for how many low observations (recovery=2) before an active
episode closes. It does not directly change the challenge labels, utility
formula, or alert score. In this run, `max_gap=0`: any missing observation resets
unfinished high/low streaks. Six consecutive missing hours reset active state,
peak, nadir, and the last-delivery timestamp. This timeout reset is not evidence
of physiologic recovery.

P2 means a new episode can start only at a valid hour with two consecutive scores
at or above `theta_H`. Missing scores do not count toward P2. After recovery,
active state is cleared before evaluating the current hour; the current valid
hour can contribute to a new high streak.

For delta escalation, the score must be in an already active episode, satisfy
P2, have a valid immediately preceding hourly score with positive momentum, and
exceed the **pre-update episode peak** by at least delta:

`E_t = A_pre AND Q_t AND V_(t-1) AND (p_t > p_(t-1)) AND (p_t - P_(t-1) >= delta)`.

The peak is updated with each valid score while active, including suppressed
hours. Thus a gradual monotonic climb advances the peak and does not repeatedly
escalate unless a single increase over the prior peak is at least delta. Delta
changes notification eligibility, not the active-state vector. Optional relapse
logic can compare against the post-alert nadir, but was disabled in the A-tune
run.

The delivered alert rule is `(Q_t AND NOT A_pre) OR E_t`. Although a six-hour
cooldown flag is calculated and reported, it does not gate this delivery rule.
Therefore an escalation may be delivered within six hours; cooldown has no
operative suppression effect in this implementation. Each actual delivery
updates the timestamp and resets nadir. Score recovery clears the timestamp so a
new episode is not held by the previous episode's cooldown.

Strict missing-hour handling means `max_gap=0`; an omitted grid hour is advanced
through the state machine as a missing observation. The evaluation routine itself
requires contiguous labeled rows, so such implicit gaps are not present in the
reported tune cohort. Null scores on present rows are supported by the state
machine, but a score-null row still has an observed challenge label for scoring.

## Eta and comparability

The implementation defines

`eta = U_state_norm / N_alerts`, where `N_alerts` is the total delivered
notifications across the cohort. It is a descriptive ratio, not a calibrated
efficiency measure or causal estimate of clinical value. It depends on cohort
size, normalization, and alert count; it can be negative, undefined at zero
alerts, and its units are normalized utility per alert. It should not be
interpreted as utility retained per patient or as a clinical endpoint.

The prior A-tune v01 and v02 delivered-alert utilities use the same official
scorer in principle, but direct numerical comparisons require matching threshold,
cohort/input version, labels, and policy outputs. The v02 active-state score has
no corresponding v01 notification-only value. Raw threshold utilities are also
threshold-specific and do not by themselves measure ranking discrimination.

## A-tune run context

The reported run used A tune, high thresholds 0.05 and 0.075, deltas 0.05 and
0.10, alpha 0.70, P2, two low recovery bins, `max_gap=0`, timeout=6, and relapse
disabled. It reported 3,100 records and 118,851 hourly opportunities. The four
configurations produced 56, 47, 37, and 30 deliveries respectively. The earlier
run output is descriptive of this implementation and cohort; B external was not
used for tuning or accessed for this audit.
