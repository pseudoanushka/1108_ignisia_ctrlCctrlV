"""A-tune persistence comparison at fixed threshold and cooldown."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from validation.alerts import AlertConfig, AlertState, workload
from validation.utility import normalized_utility

THRESHOLD = 0.05
COOLDOWN_HOURS = 6.0
PERSISTENCES = (1, 2, 3, 4)


def verify_resets() -> dict:
    config = AlertConfig(THRESHOLD, 2, COOLDOWN_HOURS)
    below = AlertState(config)
    below_trace = [below.update(hour, score) for hour, score in
                   ((1, .1), (2, .01), (3, .1))]
    gap = AlertState(config)
    gap_trace = [gap.update(hour, score) for hour, score in
                 ((1, .1), (3, .1))]
    if [row["status"] for row in below_trace] != ["persistence_pending", "below_threshold", "persistence_pending"]:
        raise AssertionError("persistence did not reset after a below-threshold observation")
    if [row["status"] for row in gap_trace] != ["persistence_pending", "persistence_pending"]:
        raise AssertionError("persistence did not reset across a missing hour")
    return {"below_threshold_resets_streak": True, "missing_hour_resets_streak": True}


def analyze(path: Path) -> dict:
    source = json.loads(Path(path).read_bytes())
    if source.get("split") != "tune":
        raise ValueError("A tune evaluation required; B external is not accepted")
    predictions = source["predictions"]
    grouped = defaultdict(list)
    for row in predictions:
        grouped[(row["site"], row["record_id"])].append(row)
    for rows in grouped.values():
        rows.sort(key=lambda row: row["hour"])
    ordered = sorted((row for key in grouped for row in grouped[key]),
                     key=lambda row: (row["site"], row["record_id"], row["hour"]))
    results = []
    base_utility = None
    for persistence in PERSISTENCES:
        config = AlertConfig(THRESHOLD, persistence, COOLDOWN_HOURS)
        generated = workload(ordered, config)
        deliveries = defaultdict(dict)
        for item in generated["trace"]:
            deliveries[(item["site"], item["record_id"])][item["hour"]] = int(item["delivered"])
        delivered_records, raw_records = [], []
        for key in sorted(grouped):
            rows = grouped[key]
            labels = [row["label"] for row in rows]
            delivered_records.append((labels, [deliveries[key][row["hour"]] for row in rows]))
            raw_records.append((labels, [int(row["probability"] >= THRESHOLD) for row in rows]))
        delivered_utility = normalized_utility(delivered_records)
        if persistence == 1:
            base_utility = delivered_utility["normalized_utility"]
        counts = generated["aggregate"]
        results.append({
            "threshold": THRESHOLD, "persistence": persistence,
            "cooldown_hours": COOLDOWN_HOURS,
            "delivered_utility": delivered_utility["normalized_utility"],
            "raw_threshold_utility": normalized_utility(raw_records)["normalized_utility"],
            "utility_retained_vs_persistence_1_percent":
                100 * delivered_utility["normalized_utility"] / base_utility if base_utility else None,
            "delivered_alerts": counts["delivered"],
            "alerts_per_1000_hourly_opportunities": counts["deliveries_per_1000_opportunities"],
            "unique_alerted_records": counts["records_alerted"],
            "alerted_record_percentage": 100 * counts["fraction_records_alerted"],
            "repeat_deliveries": counts["repeat_deliveries"],
            "repeat_delivery_percentage": 100 * counts["repeat_deliveries"] / counts["delivered"] if counts["delivered"] else 0,
            "cooldown_suppressed_opportunities": counts["cooldown_suppressed"],
        })
    return {"analysis_version": "0.1.0", "split": "tune", "opportunities": len(ordered),
            "threshold_fixed": THRESHOLD, "cooldown_hours_fixed": COOLDOWN_HOURS,
            "reset_checks": verify_resets(), "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.exit(2, "output exists; refusing to overwrite\n")
    result = analyze(args.evaluation)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"reset_checks": result["reset_checks"], "results": result["results"]}, indent=2))


if __name__ == "__main__":
    main()
