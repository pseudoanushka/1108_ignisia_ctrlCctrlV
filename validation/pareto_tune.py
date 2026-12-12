"""Controlled A-tune alert utility versus delivered-alert burden analysis."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from validation.alerts import AlertConfig, workload
from validation.utility import normalized_utility

CONFIGS = ((0.05, 1, 6.0), (0.075, 1, 6.0), (0.10, 1, 6.0),
           (0.15, 1, 6.0), (0.20, 1, 6.0))


def analyze(path: Path) -> dict:
    report = json.loads(Path(path).read_bytes())
    if report.get("split") != "tune":
        raise ValueError("A tune evaluation is required; external data is not accepted")
    predictions = report["predictions"]
    labels_by_record = defaultdict(list)
    for row in predictions:
        labels_by_record[(row["site"], row["record_id"])].append(row)
    ordered = {}
    for key, rows in labels_by_record.items():
        rows.sort(key=lambda row: row["hour"])
        ordered[key] = rows
    results = []
    for threshold, persistence, cooldown in CONFIGS:
        config = AlertConfig(threshold, persistence, cooldown)
        generated = workload(predictions, config)
        delivered_by_key = defaultdict(dict)
        for trace in generated["trace"]:
            delivered_by_key[(trace["site"], trace["record_id"])][trace["hour"]] = int(trace["delivered"])
        delivered_records, raw_records = [], []
        for key, rows in ordered.items():
            labels = [row["label"] for row in rows]
            raw_records.append((labels, [int(row["probability"] >= threshold) for row in rows]))
            delivery = delivered_by_key[key]
            delivered_records.append((labels, [delivery[row["hour"]] for row in rows]))
        alert_counts = generated["aggregate"]
        results.append({"threshold": threshold, "persistence": persistence,
                        "cooldown_hours": cooldown,
                        "delivered_utility": normalized_utility(delivered_records),
                        "raw_threshold_utility": normalized_utility(raw_records),
                        "delivered_alerts": alert_counts["delivered"],
                        "alerts_per_1000_opportunities": alert_counts["deliveries_per_1000_opportunities"],
                        "unique_alerted_records": alert_counts["records_alerted"],
                        "alerted_record_percentage": 100 * alert_counts["fraction_records_alerted"],
                        "repeat_deliveries": alert_counts["repeat_deliveries"]})
    return {"analysis_version": "0.1.0", "split": "tune",
            "source_evaluator_version": report["evaluator_version"],
            "source_model_sha256": report["model_sha256"],
            "source_manifest_sha256": report["manifest_sha256"],
            "opportunities": len(predictions), "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.exit(2, "output already exists; refusing to overwrite\n")
    result = analyze(args.evaluation)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(result["results"], indent=2))


if __name__ == "__main__":
    main()
