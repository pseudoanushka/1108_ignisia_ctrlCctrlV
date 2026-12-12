"""Extract a locked, record-clustered uncertainty report from evaluation output."""

import argparse
import hashlib
import json
from pathlib import Path


def build_report(evaluation: Path) -> dict:
    raw = Path(evaluation).read_bytes()
    source = json.loads(raw)
    if source.get("split") != "external_test":
        raise ValueError("uncertainty report requires external_test evaluation")
    bootstrap = source.get("aggregate", {}).get("bootstrap", {})
    if bootstrap.get("performed", 0) < 1:
        raise ValueError("evaluation must contain record-clustered bootstrap replicates")
    estimands = source["aggregate"].get("estimands", {})
    selected = {}
    for weighting, report in estimands.items():
        intervals = report.get("record_bootstrap_95_percentile", {})
        selected[weighting] = {}
        for metric, interval in intervals.items():
            if interval.get("valid_replicates", 0) < 1:
                selected[weighting][metric] = {"estimate": report["metrics"].get(metric), **interval}
            else:
                selected[weighting][metric] = {"estimate": report["metrics"].get(metric),
                                               "lower": interval["lower"], "upper": interval["upper"],
                                               "valid_replicates": interval["valid_replicates"]}
    return {"uncertainty_version": "0.1.0", "split": "external_test",
            "source_evaluation_sha256": hashlib.sha256(raw).hexdigest(),
            "records": source["aggregate"]["records"], "rows": source["aggregate"]["rows"],
            "bootstrap": bootstrap, "unit": "record_not_verified_person",
            "interval": "percentile_95_record_clustered",
            "clinical_validation": False, "estimands": selected}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("output exists; uncertainty artifacts are never overwritten")
        result = build_report(args.evaluation)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Uncertainty report failed: {error}\n")
    print(json.dumps({"records": result["records"], "bootstrap": result["bootstrap"]}))


if __name__ == "__main__":
    main()
