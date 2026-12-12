"""A-tune cooldown comparison at fixed threshold and persistence."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from validation.alerts import AlertConfig, AlertState, workload
from validation.utility import normalized_utility

THRESHOLD = 0.05
PERSISTENCE = 1
COOLDOWNS = (6.0, 12.0, 18.0, 24.0, 36.0, 48.0)


def verify_cooldown_clock() -> dict:
    state = AlertState(AlertConfig(THRESHOLD, PERSISTENCE, 12.0))
    trace = [state.update(hour, .1) for hour in (1, 2, 13, 14)]
    statuses = [row["status"] for row in trace]
    if statuses != ["delivered", "cooldown_suppressed", "delivered", "cooldown_suppressed"]:
        raise AssertionError("cooldown was not measured from the last delivered alert")
    return {"measured_from_last_delivery": True, "synthetic_statuses": statuses}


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
    raw_records = []
    for key in sorted(grouped):
        rows = grouped[key]
        raw_records.append(([row["label"] for row in rows],
                            [int(row["probability"] >= THRESHOLD) for row in rows]))
    raw_utility = normalized_utility(raw_records)["normalized_utility"]
    results, decisions = [], {}
    baseline_utility = None
    for cooldown in COOLDOWNS:
        generated = workload(ordered, AlertConfig(THRESHOLD, PERSISTENCE, cooldown))
        decisions[cooldown] = [(x["site"], x["record_id"], x["hour"],
                                x["above_threshold"]) for x in generated["trace"]]
        delivered = defaultdict(dict)
        for item in generated["trace"]:
            delivered[(item["site"], item["record_id"])][item["hour"]] = int(item["delivered"])
        delivered_records = []
        for key in sorted(grouped):
            rows = grouped[key]
            delivered_records.append(([row["label"] for row in rows],
                                      [delivered[key][row["hour"]] for row in rows]))
        utility = normalized_utility(delivered_records)["normalized_utility"]
        if cooldown == 6.0:
            baseline_utility = utility
        counts = generated["aggregate"]
        results.append({"threshold": THRESHOLD, "persistence": PERSISTENCE,
                        "cooldown_hours": cooldown,
                        "delivered_utility": utility,
                        "utility_retained_vs_6h_percent": 100 * utility / baseline_utility if baseline_utility else None,
                        "raw_threshold_utility": raw_utility,
                        "delivered_alerts": counts["delivered"],
                        "alerts_per_1000_hourly_opportunities": counts["deliveries_per_1000_opportunities"],
                        "unique_alerted_records": counts["records_alerted"],
                        "alerted_record_percentage": 100 * counts["fraction_records_alerted"],
                        "repeat_deliveries": counts["repeat_deliveries"],
                        "repeat_delivery_percentage": 100 * counts["repeat_deliveries"] / counts["delivered"] if counts["delivered"] else 0,
                        "cooldown_suppressed_opportunities": counts["cooldown_suppressed"]})
    baseline_decisions = decisions[6.0]
    if any(decisions[cooldown] != baseline_decisions for cooldown in COOLDOWNS[1:]):
        raise AssertionError("cooldown changed threshold decisions or prediction ordering")
    return {"analysis_version": "0.1.0", "split": "tune", "opportunities": len(ordered),
            "threshold_fixed": THRESHOLD, "persistence_fixed": PERSISTENCE,
            "prediction_decisions_invariant": True,
            "cooldown_check": verify_cooldown_clock(), "results": results}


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
    print(json.dumps({"prediction_decisions_invariant": result["prediction_decisions_invariant"],
                      "cooldown_check": result["cooldown_check"], "results": result["results"]}, indent=2))


if __name__ == "__main__":
    main()
