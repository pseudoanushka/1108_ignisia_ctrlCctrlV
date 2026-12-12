"""Apply a frozen development threshold to one locked external evaluation."""

import argparse
import hashlib
import json
from pathlib import Path

from validation.utility import evaluate_report


def finalize(evaluation: Path, threshold_artifact: Path) -> dict:
    evaluation_raw = Path(evaluation).read_bytes()
    threshold_raw = Path(threshold_artifact).read_bytes()
    report = json.loads(evaluation_raw)
    threshold = json.loads(threshold_raw)
    if report.get("split") != "external_test":
        raise ValueError("finalization requires an external_test evaluation")
    if threshold.get("source_split") not in {"tune", "calibration"}:
        raise ValueError("frozen threshold must come from tune or calibration data")
    if not threshold.get("development_only"):
        raise ValueError("threshold artifact is not marked development_only")
    selected = threshold.get("selected_threshold")
    if not isinstance(selected, (int, float)) or not 0 <= selected <= 1:
        raise ValueError("invalid frozen threshold")
    utility = evaluate_report(evaluation, float(selected))
    return {"finalization_version": "0.1.0", "split": "external_test",
            "clinical_validation": False, "threshold": float(selected),
            "threshold_source_split": threshold["source_split"],
            "threshold_sha256": hashlib.sha256(threshold_raw).hexdigest(),
            "evaluation_sha256": hashlib.sha256(evaluation_raw).hexdigest(),
            "utility": utility}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", required=True, type=Path)
    parser.add_argument("--threshold", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("output exists; final reports are never overwritten")
        result = finalize(args.evaluation, args.threshold)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Finalization failed: {error}\n")
    print(json.dumps(result["utility"]))


if __name__ == "__main__":
    main()
