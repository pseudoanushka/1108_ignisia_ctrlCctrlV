"""Select and freeze a challenge-utility threshold using development data only."""

import argparse
import hashlib
import json
from pathlib import Path

from validation.utility import grouped_records, normalized_utility


def select_threshold(evaluation: Path, step: float = 0.01) -> dict:
    if not 0 < step <= 1:
        raise ValueError("step must be in (0, 1]")
    raw = Path(evaluation).read_bytes()
    report = json.loads(raw)
    if report.get("split") not in {"tune", "calibration"}:
        raise ValueError("threshold selection requires a development split, not external_test")
    labels, grouped = grouped_records(report.get("predictions", []))
    candidates = [round(index * step, 12) for index in range(int(1 / step) + 1)]
    scored = []
    for threshold in candidates:
        records = [(label, [int(row["probability"] >= threshold) for row in rows])
                   for label, rows in zip(labels, grouped)]
        scored.append({"threshold": threshold,
                       "normalized_utility": normalized_utility(records)["normalized_utility"]})
    best = max(scored, key=lambda item: (item["normalized_utility"], item["threshold"]))
    return {"threshold_version": "0.1.0",
            "selection_metric": "physionet_cinc_2019_normalized_utility",
            "source_split": report.get("split"),
            "source_evaluation_sha256": hashlib.sha256(raw).hexdigest(),
            "development_only": True, "candidate_step": step,
            "selected_threshold": best["threshold"],
            "selected_utility": best["normalized_utility"], "candidates": scored}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--step", type=float, default=0.01)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("output exists; threshold artifacts are never overwritten")
        artifact = select_threshold(args.evaluation, args.step)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(artifact, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Threshold selection failed: {error}\n")
    print(json.dumps({"selected_threshold": artifact["selected_threshold"],
                      "selected_utility": artifact["selected_utility"]}))


if __name__ == "__main__":
    main()
