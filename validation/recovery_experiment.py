"""Isolated A-tune recovery experiment; run with python -m validation.recovery_experiment."""
import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from validation.alerts import AlertConfig, workload
from validation.utility import normalized_utility


class RecoveryState:
    def __init__(self, recovery):
        self.recovery = recovery
        self.armed = True
        self.low = self.high = 0
        self.hour = self.last_delivery = None

    def update(self, hour, score):
        if type(hour) is not int or hour < 1 or (self.hour is not None and hour <= self.hour):
            raise ValueError('Hours must be positive, unique and increasing')
        if score is not None and (not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError('Invalid score')
        if self.hour is not None and hour != self.hour + 1:
            self.low = self.high = 0
        self.hour = hour
        rearmed = delivered = False
        if score is None:
            self.low = self.high = 0
        elif score < .10:
            self.high = 0
            if not self.armed:
                self.low += 1
                if self.low >= self.recovery:
                    self.armed = rearmed = True
                    self.low = 0
        else:
            self.low = 0
            self.high += 1
            if self.armed and self.high >= 2 and (self.last_delivery is None or hour-self.last_delivery >= 6):
                delivered = True
                self.last_delivery = hour
                self.armed = False
        return {'delivered': delivered, 'rearmed': rearmed}


def verify():
    s = RecoveryState(2)
    assert not s.update(1, .10)['delivered']
    assert s.update(2, .10)['delivered']
    s.update(3, .01); s.update(4, None)
    assert not s.update(5, .01)['rearmed']
    assert not s.update(7, .01)['rearmed']
    assert s.update(8, .01)['rearmed']
    s.update(9, .10); s.update(10, None)
    assert not s.update(11, .10)['delivered']
    assert s.update(12, .10)['delivered']
    s = RecoveryState(1)
    s.update(1, .10); s.update(2, .10); s.update(3, .01)
    for h in range(4, 8):
        assert not s.update(h, .10)['delivered']
        assert s.last_delivery == 2
    assert s.update(8, .10)['delivered']
    assert not any(s.update(h, .10)['delivered'] for h in range(9, 30))
    for hour in (29, 28):
        try:
            s.update(hour, .10)
        except ValueError:
            pass
        else:
            raise AssertionError('Non-increasing hour accepted')
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evaluation', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='New JSON path; CSV written beside it')
    args = parser.parse_args()
    csv_path = args.output.with_suffix('.csv')
    if args.output.exists() or csv_path.exists():
        raise ValueError('Refusing to overwrite outputs')
    raw = args.evaluation.read_bytes()
    source = json.loads(raw)
    assert source['split'] == 'tune'
    rows = source['predictions']
    assert rows and all(r['site'] == 'A' for r in rows)
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['record_id']].append(row)
    for record in grouped.values():
        assert all(a['hour'] < b['hour'] for a, b in zip(record, record[1:])), 'Duplicate or unordered hours'
        # Official utility uses row indices; require a complete hourly grid.
        assert all(b['hour']-a['hour'] == 1 for a,b in zip(record, record[1:]))
    ordered = [r for key in sorted(grouped) for r in grouped[key]]
    baseline = workload(ordered, AlertConfig(.10, 2, 6))['trace']
    baseline_times = defaultdict(list)
    for event in baseline:
        if event['delivered']:
            baseline_times[event['record_id']].append(event['hour'])
    raw_utility = normalized_utility([( [r['label'] for r in record], [int(r['probability'] is not None and r['probability'] >= .10) for r in record]) for _, record in sorted(grouped.items())])
    results = []
    for recovery in (None, 1, 2, 4):
        times = defaultdict(list)
        scored = []
        rearmed_count = 0
        for key, record in sorted(grouped.items()):
            state = RecoveryState(recovery) if recovery else None
            predictions = []
            for row in record:
                event = state.update(row['hour'], row['probability']) if state else {'delivered': row['hour'] in baseline_times.get(key, []), 'rearmed': False}
                predictions.append(int(event['delivered']))
                rearmed_count += event['rearmed']
                if event['delivered']:
                    times[key].append(row['hour'])
            scored.append(([r['label'] for r in record], predictions))
        assert {k:v[0] for k,v in times.items()} == {k:v[0] for k,v in baseline_times.items()}
        assert all(b-a >= 6 for hs in times.values() for a,b in zip(hs, hs[1:]))
        utility = normalized_utility(scored)
        total = sum(map(len, times.values()))
        repeats = total-len(times)
        top = sorted(times, key=lambda k: (-len(times[k]), k))[:5]
        top_repeats = sum(len(times[k])-1 for k in top)
        results.append({'recovery': recovery, 'delivered_utility': utility['normalized_utility'], 'raw_utility': raw_utility['normalized_utility'], 'alerts': total, 'alerts_per_1000': 1000*total/len(rows), 'unique_records': len(times), 'repeats': repeats, 'repeat_percentage': 100*repeats/total, 'rearmed_episodes': rearmed_count if recovery else None, 'retained_percent': 100*utility['normalized_utility']/ (results[0]['delivered_utility'] if results else utility['normalized_utility']), 'top5_repeats': top_repeats, 'top5_repeat_share_percent': 100*top_repeats/repeats if repeats else 0})
    assert results[0]['alerts'] == 112 and math.isclose(results[0]['delivered_utility'], .007109608977520133, abs_tol=1e-12)
    checks = {'synthetic_checks_passed': verify(), 'first_alerts_and_unique_records_match': True, 'chronology_and_duplicates_checked': True, 'complete_hourly_grid': True, 'minimum_delivery_gap_checked': True}
    output = {'source_sha256': hashlib.sha256(raw).hexdigest(), 'model_sha256': source['model_sha256'], 'split': 'A tune', 'records': len(grouped), 'opportunities': len(rows), 'threshold': .10, 'persistence': 2, 'cooldown_hours': 6, 'checks': checks, 'results': results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    with csv_path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]))
        writer.writeheader(); writer.writerows(results)
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
