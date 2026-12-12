"""A-tune interaction comparison for threshold, persistence and cooldown."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from validation.alerts import AlertConfig, workload
from validation.utility import normalized_utility

BASELINE_UTILITY = 0.013981068305649493
CONFIGS = ((0.05, 2, 12.0), (0.05, 3, 12.0), (0.075, 1, 12.0),
           (0.075, 2, 12.0), (0.10, 2, 6.0))


def analyze(path: Path) -> dict:
    source = json.loads(Path(path).read_bytes())
    if source.get("split") != "tune":
        raise ValueError("A tune evaluation required; B external is not accepted")
    grouped = defaultdict(list)
    for row in source["predictions"]:
        grouped[(row["site"], row["record_id"])].append(row)
    for rows in grouped.values():
        rows.sort(key=lambda row: row["hour"])
    ordered = sorted((row for key in grouped for row in grouped[key]),
                     key=lambda row: (row["site"], row["record_id"], row["hour"]))
    results = []
    for threshold, persistence, cooldown in CONFIGS:
        generated = workload(ordered, AlertConfig(threshold, persistence, cooldown))
        delivered = defaultdict(dict)
        for trace in generated["trace"]:
            delivered[(trace["site"], trace["record_id"])][trace["hour"]] = int(trace["delivered"])
        delivered_records, raw_records = [], []
        for key in sorted(grouped):
            rows = grouped[key]
            labels = [row["label"] for row in rows]
            delivered_records.append((labels, [delivered[key][row["hour"]] for row in rows]))
            raw_records.append((labels, [int(row["probability"] >= threshold) for row in rows]))
        delivered_utility = normalized_utility(delivered_records)["normalized_utility"]
        raw_utility = normalized_utility(raw_records)["normalized_utility"]
        counts = generated["aggregate"]
        results.append({"threshold": threshold, "persistence": persistence,
                        "cooldown_hours": cooldown,
                        "delivered_utility": delivered_utility,
                        "raw_threshold_utility": raw_utility,
                        "utility_retained_vs_original_percent": 100 * delivered_utility / BASELINE_UTILITY,
                        "delivered_alerts": counts["delivered"],
                        "alerts_per_1000_hourly_opportunities": counts["deliveries_per_1000_opportunities"],
                        "unique_alerted_records": counts["records_alerted"],
                        "alerted_record_percentage": 100 * counts["fraction_records_alerted"],
                        "repeat_deliveries": counts["repeat_deliveries"],
                        "repeat_delivery_percentage": 100 * counts["repeat_deliveries"] / counts["delivered"] if counts["delivered"] else 0,
                        "cooldown_suppressed_opportunities": counts["cooldown_suppressed"]})
    return {"analysis_version": "0.1.0", "split": "tune", "opportunities": len(ordered),
            "original_baseline_delivered_utility": BASELINE_UTILITY, "results": results}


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
    print(json.dumps(result["results"], indent=2))


if __name__ == "__main__":
    main()
