"""Official PhysioNet/CinC 2019 utility score for frozen evaluation reports."""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

DT_EARLY, DT_OPTIMAL, DT_LATE = -12, -6, 3
MAX_U_TP, MIN_U_FN, U_FP, U_TN = 1.0, -2.0, -0.05, 0.0


def grouped_records(predictions):
    grouped = defaultdict(list)
    for row in predictions:
        probability = row["probability"]
        if not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("evaluation contains an invalid probability")
        grouped[(row["site"], row["record_id"])].append(row)
    labels, records = [], []
    for rows in grouped.values():
        rows.sort(key=lambda row: row["hour"])
        labels.append([row["label"] for row in rows])
        records.append(rows)
    return labels, records


def prediction_utility(labels, predictions) -> float:
    if len(labels) != len(predictions) or not labels:
        raise ValueError("labels and predictions must be nonempty and equally sized")
    if any(label not in (0, 1) for label in labels) or any(pred not in (0, 1) for pred in predictions):
        raise ValueError("labels and predictions must be binary")
    septic = any(labels)
    t_sepsis = labels.index(1) - DT_OPTIMAL if septic else math.inf
    m1 = MAX_U_TP / (DT_OPTIMAL - DT_EARLY)
    m2 = -MAX_U_TP / (DT_LATE - DT_OPTIMAL)
    m3 = MIN_U_FN / (DT_LATE - DT_OPTIMAL)
    total = 0.0
    for t, predicted in enumerate(predictions):
        if t > t_sepsis + DT_LATE:
            continue
        if septic and predicted:
            if t <= t_sepsis + DT_OPTIMAL:
                total += max(m1 * (t - t_sepsis) - m1 * DT_EARLY, U_FP)
            else:
                total += m2 * (t - t_sepsis) - m2 * DT_LATE
        elif septic and not predicted:
            if t > t_sepsis + DT_OPTIMAL:
                total += m3 * (t - t_sepsis) - m3 * DT_OPTIMAL
        elif not septic and predicted:
            total += U_FP
    return total


def normalized_utility(records: list[tuple[list[int], list[int]]]) -> dict:
    if not records:
        raise ValueError("at least one record is required")
    observed = best = inaction = 0.0
    for labels, predictions in records:
        observed += prediction_utility(labels, predictions)
        inaction_predictions = [0] * len(labels)
        inaction += prediction_utility(labels, inaction_predictions)
        best_predictions = [0] * len(labels)
        if any(labels):
            start = max(0, labels.index(1) - DT_OPTIMAL + DT_EARLY)
            stop = min(len(labels), labels.index(1) - DT_OPTIMAL + DT_LATE + 1)
            for index in range(start, stop):
                best_predictions[index] = 1
        best += prediction_utility(labels, best_predictions)
    denominator = best - inaction
    if denominator <= 0:
        raise ValueError("normalization denominator is not positive")
    return {"observed_utility": observed, "best_utility": best,
            "inaction_utility": inaction,
            "normalized_utility": (observed - inaction) / denominator,
            "records": len(records)}


def evaluate_report(evaluation: Path, threshold: float) -> dict:
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be in [0, 1]")
    report = json.loads(Path(evaluation).read_text(encoding="utf-8"))
    labels, grouped = grouped_records(report.get("predictions", []))
    records = [(label, [int(row["probability"] >= threshold) for row in rows])
               for label, rows in zip(labels, grouped)]
    return {"utility_version": "0.1.0", "source_evaluation": str(evaluation),
            "threshold": threshold, "metric": "physionet_cinc_2019_normalized_utility",
            **normalized_utility(records)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--threshold", required=True, type=float)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("output exists; utility artifacts are never overwritten")
        result = evaluate_report(args.evaluation, args.threshold)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Utility evaluation failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
