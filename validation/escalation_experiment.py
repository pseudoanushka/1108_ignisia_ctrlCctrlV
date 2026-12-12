"""Exploratory A-tune hysteresis/delta policies and suppression-adjusted score.

Run with python -m validation.escalation_experiment. No clinical utility claim.
"""
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from validation.alerts import AlertConfig, workload
from validation.utility import normalized_utility, prediction_utility, DT_OPTIMAL, DT_EARLY, DT_LATE


class EscalationState:
    def __init__(self, high, delta):
        self.threshold, self.delta = high, delta
        self.active = False
        self.high = self.low = 0
        self.hour = self.last_hour = self.last_score = self.previous_score = None

    def update(self, hour, score):
        if type(hour) is not int or hour < 1 or (self.hour is not None and hour <= self.hour):
            raise ValueError('Non-increasing or invalid hour')
        if score is not None and (not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError('Invalid probability')
        if self.hour is not None and hour != self.hour + 1:
            self.high = self.low = 0
            self.previous_score = None
        self.hour = hour
        rearmed = False
        if score is None:
            self.high = self.low = 0
        else:
            self.high = self.high + 1 if score >= self.threshold else 0
            self.low = self.low + 1 if score < .025 else 0
            if self.active and self.low >= 2:
                self.active = False
                rearmed = True
        eligible = self.high >= 2
        cooling = self.last_hour is not None and hour-self.last_hour < 6
        # Require a current rise as well as the absolute delta; declining scores
        # cannot trigger a delayed escalation after a persistence reset.
        surge = (eligible and self.last_score is not None and self.previous_score is not None
                 and score > self.previous_score and score-self.last_score >= self.delta)
        escalation = bool(surge and (self.active or cooling))
        delivered = bool(eligible and ((not self.active and not cooling) or escalation))
        if delivered:
            self.last_hour, self.last_score, self.active = hour, score, True
        self.previous_score = score
        return {'delivered': delivered, 'suppressed': eligible and not delivered,
                'escalation': escalation, 'rearmed': rearmed}


def adjustment(labels, hours, events):
    """Neutralize negative no-alert contributions only during qualifying coverage.

    Coverage starts at a delivered alert with strictly positive official TP
    contribution, lasts <6 elapsed hours, and applies only to policy-suppressed
    eligible observations. Official normalization anchors remain fixed.
    """
    if not any(labels):
        return 0., 0
    onset = labels.index(1)-DT_OPTIMAL
    last_tp = None
    credit = 0.
    count = 0
    for t, (hour, event) in enumerate(zip(hours, events)):
        positive_window = onset+DT_EARLY < t < onset+DT_LATE
        if event['delivered'] and positive_window:
            last_tp = hour
        if (event['suppressed'] and last_tp is not None and 0 < hour-last_tp < 6
                and onset+DT_OPTIMAL < t <= onset+DT_LATE):
            # Obtain the exact existing no-alert contribution by prefix difference.
            penalty = (prediction_utility(labels[:t+1], [0]*(t+1))
                       - prediction_utility(labels[:t], [0]*t))
            credit -= penalty
            count += 1
    return credit, count


def verify():
    s = EscalationState(.05, .05)
    assert not s.update(1, .05)['delivered']
    assert s.update(2, .05)['delivered']
    assert not s.update(3, .05)['delivered']
    assert s.update(4, .11)['escalation']
    assert s.last_hour == 4
    assert not s.update(10, .11)['delivered']
    s.update(11, .01); s.update(12, None)
    assert not s.update(13, .01)['rearmed']
    assert not s.update(15, .01)['rearmed']
    assert s.update(16, .01)['rearmed']
    assert not s.update(17, .05)['delivered']
    assert s.update(18, .05)['delivered']
    for h in (18, 17):
        try:
            s.update(h, .1)
        except ValueError:
            pass
        else:
            raise AssertionError('Bad chronology accepted')
    labels = [0]*6+[1]*12
    events = [{'delivered': i == 6, 'suppressed': i > 6} for i in range(18)]
    credit, n = adjustment(labels, list(range(18)), events)
    assert n == 5 and math.isclose(credit, 10/3)
    assert adjustment([0]*18, list(range(18)), events) == (0., 0)


def main():
    verify()
    source_path = Path('.local_data/streaming_tune_evaluation_20261212.json')
    output = Path('docs/analysis/escalation_a_tune_v01.json')
    csv_path = output.with_suffix('.csv')
    if output.exists() or csv_path.exists():
        raise ValueError('Outputs already exist')
    data = source_path.read_bytes()
    source = json.loads(data)
    assert source['split'] == 'tune'
    groups = defaultdict(list)
    for row in source['predictions']:
        assert row['site'] == 'A'
        groups[row['record_id']].append(row)
    for rows in groups.values():
        assert all(b['hour']-a['hour'] == 1 for a,b in zip(rows, rows[1:]))
    ordered = [r for key in sorted(groups) for r in groups[key]]
    results = []
    for threshold in (.05, .075):
        reference_first = None
        for delta in (None, .05, .10):
            traces = defaultdict(list)
            if delta is None:
                for event in workload(ordered, AlertConfig(threshold, 2, 6))['trace']:
                    traces[event['record_id']].append({**event, 'suppressed': event['status']=='cooldown_suppressed', 'escalation': False, 'rearmed': False})
            else:
                for key, rows in groups.items():
                    state = EscalationState(threshold, delta)
                    traces[key] = [state.update(r['hour'], r['probability']) for r in rows]
            scored, raw_scored, counts, first = [], [], {}, {}
            credit = neutralized = escalations = rearms = 0
            for key in sorted(groups):
                rows, events = groups[key], traces[key]
                labels = [r['label'] for r in rows]
                hours = [r['hour'] for r in rows]
                delivered = [int(e['delivered']) for e in events]
                scored.append((labels, delivered))
                raw_scored.append((labels, [int(r['probability'] >= threshold) for r in rows]))
                c, n = adjustment(labels, hours, events)
                credit += c; neutralized += n
                escalations += sum(e['escalation'] for e in events)
                rearms += sum(e['rearmed'] for e in events)
                if any(delivered):
                    counts[key] = sum(delivered)
                    first[key] = hours[delivered.index(1)]
            if delta is None:
                reference_first = first
            assert first == reference_first
            official = normalized_utility(scored)
            alerts = sum(counts.values())
            repeats = alerts-len(counts)
            results.append({'threshold': threshold, 'delta': delta, 'raw_utility': normalized_utility(raw_scored)['normalized_utility'], 'delivered_utility': official['normalized_utility'], 'exploratory_adjusted_utility': official['normalized_utility']+credit/(official['best_utility']-official['inaction_utility']), 'neutralized_hours': neutralized, 'alerts': alerts, 'alerts_per_1000': 1000*alerts/len(ordered), 'unique_records': len(counts), 'repeats': repeats, 'repeat_percent': 100*repeats/alerts, 'escalations': escalations, 'rearms': rearms})
    report = {'source_sha256': hashlib.sha256(data).hexdigest(), 'split': 'A tune', 'persistence': 2, 'cooldown': 6, 'low_threshold': .025, 'recovery_bins': 2, 'records': len(groups), 'opportunities': len(ordered), 'checks': 'synthetic transitions and metric checks passed; first alerts identical to matched baseline; consecutive unique hours verified', 'adjusted_score_definition': adjustment.__doc__, 'results': results}
    output.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    with csv_path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]))
        writer.writeheader(); writer.writerows(results)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
