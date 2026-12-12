# Pre-registration: final v02 A-tune sensitivity sweep

Registered before execution. Dataset is the frozen A-tune prediction artifact
`streaming_tune_evaluation_20261212.json` (source hash will be recorded).
No B-external artifact will be read during this sweep.

Fixed settings: high threshold 0.05; P2; recovery 2; max missing gap 0;
missing timeout 6 hours; escalation delta 0.05; cooldown interval 6 hours;
complete ordered hourly grid required. Sweep alpha={0.60,0.70,0.80}, cooldown
mode={episode-only/no post-recovery gate, global gate on re-entry}, and
escalation={peak exceedance only, peak-or-relapse}. This is 12 variants.

Every variant reports episode-onset notifications after a prior alert separately
from in-episode escalations, including repeat fraction, unique records, delivered
utility, active-state utility and eta. Re-entry cooldown uses the last actual
delivery, persists across score recovery, gates episode-onset alerts only, and
never gates escalation. Episode-only mode has no post-recovery cooldown gate.

Selection: first require 100% unique-record recall relative to the corresponding
no-post-recovery-gate policy with identical alpha and relapse mode; then require
repeat deliveries / all deliveries <=25%; among eligible variants maximize
eta=normalized active-state utility / delivered alerts. Resolve ties by higher
active-state utility, then fewer delivered alerts, then fixed lexical parameter
order alpha ascending, mode episode-only first, relapse peak-only first.
If no variant meets both constraints, report that no candidate is selected; do
not relax constraints after seeing results. Freeze the selected exact settings
and source digest before any B-external access. B evaluation, if a candidate is
selected, is one confirmatory run only, with no retuning.

Limitations pre-specified: unique-record recall is relative to this matching
policy comparator, not clinical case sensitivity. Alert repeat fraction is a
workload statistic. Eta is descriptive only. The official hourly scorer is not a
validated episode-notification endpoint. The supplied equations' cooldown
definition is made operational here as an optional global re-entry gate; it does
not constrain escalation. Timeout-driven closure is distinct from score recovery.
