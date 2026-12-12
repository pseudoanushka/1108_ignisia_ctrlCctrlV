"""Isolated v02 peak/nadir experiment. Existing evaluation modules are unchanged."""
from dataclasses import dataclass
import math

from validation.utility import normalized_utility


@dataclass(frozen=True)
class Config:
    high: float = .05
    alpha: float = .70
    delta: float = .05
    high_bins: int = 2
    low_bins: int = 2
    max_gap: int = 0
    timeout: int = 6
    cooldown: int = 6
    relapse: bool = False

    def __post_init__(self):
        if not (0 < self.high <= 1 and .60 <= self.alpha <= .80 and 0 < self.delta <= 1):
            raise ValueError('Invalid threshold, alpha or delta')
        if any(type(x) is not int for x in (self.high_bins, self.low_bins, self.max_gap, self.timeout, self.cooldown)):
            raise ValueError('Counts must be integers')
        if self.high_bins < 1 or self.low_bins not in (1, 2) or self.max_gap not in (0, 1) or self.timeout <= self.max_gap or self.cooldown < 1:
            raise ValueError('Invalid streak, gap, timeout or cooldown')


class State:
    def __init__(self, config=Config()):
        self.config = config
        self.active = False
        self.high = self.low = self.missing = 0
        self.hour = self.previous = self.peak = self.nadir = self.last_delivery = None

    def _step(self, hour, score):
        c = self.config
        valid = score is not None
        self.missing = 0 if valid else self.missing+1
        if valid:
            self.high = self.high+1 if score >= c.high else 0
            self.low = self.low+1 if score < c.alpha*c.high else 0
        elif self.missing > c.max_gap:
            self.high = self.low = 0
        recovered = self.active and valid and self.low >= c.low_bins
        timed_out = self.active and self.missing >= c.timeout
        if recovered or timed_out:
            self.active = False
            self.peak = self.nadir = self.last_delivery = None
        was_active = self.active
        cooling = was_active and self.last_delivery is not None and hour-self.last_delivery < c.cooldown
        qualified = valid and self.high >= c.high_bins
        # Compare against PRE-observation memory, before updating peak/nadir.
        peak_jump = valid and self.peak is not None and score-self.peak >= c.delta
        relapse_jump = (c.relapse and valid and self.nadir is not None
                        and self.nadir < c.high and score-self.nadir >= c.delta)
        escalation = bool(was_active and qualified and self.previous is not None
                          and score > self.previous and (peak_jump or relapse_jump))
        if was_active and valid:
            self.peak = max(self.peak, score)
            self.nadir = min(self.nadir, score)
        delivered = bool((qualified and not was_active) or escalation)
        if delivered:
            if not was_active:
                self.peak = score
            self.nadir = score
            self.last_delivery = hour
            self.active = True
        self.hour, self.previous = hour, score
        return dict(hour=hour, delivered=delivered, active=self.active,
                    escalation=escalation, score_recovery=bool(recovered), timeout_reset=bool(timed_out),
                    cooling=bool(cooling), high_streak=self.high, low_streak=self.low,
                    missing_streak=self.missing, peak=self.peak, nadir=self.nadir,
                    last_delivery=self.last_delivery)

    def update(self, hour, score):
        if type(hour) is not int or hour < 1 or (self.hour is not None and hour <= self.hour):
            raise ValueError('Hours must be positive, unique and increasing')
        if score is not None and (type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError('Score must be null or a finite probability')
        # Missing grid hours must advance timeout as well as gap tolerance.
        gaps = []
        if self.hour is not None:
            for missing_hour in range(self.hour+1, hour):
                gaps.append(self._step(missing_hour, None))
        event = self._step(hour, score)
        event['implicit_missing_events'] = gaps
        return event


def evaluate(source, config=Config()):
    """Score delivery/state binaries using the unchanged official utility.

    Require a complete labeled hourly grid; do not compress missing timestamps
    or invent labels. Null scores on that grid are supported by the state machine.
    """
    if source.get('split') != 'tune' or not source.get('predictions'):
        raise ValueError('A tune predictions required')
    groups = {}
    for row in source['predictions']:
        if row['site'] != 'A':
            raise ValueError('Only site A is permitted')
        groups.setdefault(row['record_id'], []).append(row)
    deliveries, states = [], []
    alerts = records_alerted = recovery_count = timeout_count = 0
    for key in sorted(groups):
        rows = groups[key]
        if any(b['hour']-a['hour'] != 1 for a,b in zip(rows, rows[1:])):
            raise ValueError('Evaluation requires unique ordered contiguous labeled hours')
        state = State(config)
        trace = [state.update(r['hour'], r['probability']) for r in rows]
        labels = [r['label'] for r in rows]
        ds = [int(e['delivered']) for e in trace]
        deliveries.append((labels, ds))
        states.append((labels, [int(e['active']) for e in trace]))
        alerts += sum(ds)
        records_alerted += any(ds)
        recovery_count += sum(e['score_recovery'] for e in trace)
        timeout_count += sum(e['timeout_reset'] for e in trace)
    ud, us = normalized_utility(deliveries), normalized_utility(states)
    return {'delivered_utility': ud, 'state_utility': us, 'alerts': alerts,
            'unique_alerted_records': records_alerted, 'score_recoveries': recovery_count,
            'timeout_resets': timeout_count,
            'eta': us['normalized_utility']/alerts if alerts else None}
