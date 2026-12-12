"""Run the frozen public-data benchmark in its prespecified order."""

import argparse
import json
from pathlib import Path

from validation.audit import audit
from validation.baseline import train
from validation.calibration import calibrate
from validation.evaluate import evaluate
from validation.physionet2019 import build_manifest, write_manifest
from validation.replay import FeatureConfig, export_features

EXPECTED_FILES = {"A": 20_336, "B": 20_000}


def check_official_audit(report: dict) -> None:
    sites = {site["site"]: site for site in report["sites"]}
    for name, expected in EXPECTED_FILES.items():
        site = sites[name]
        if site["files"] != expected or site["valid_records"] != expected or site["invalid_records"]:
            raise ValueError(f"site {name}: expected {expected} valid official PSV files; "
                             f"found {site['files']} files, {site['valid_records']} valid")
        if site["duplicate_normalized_content_groups"]:
            raise ValueError(f"site {name}: duplicate normalized content detected")


def plan(output: Path) -> dict:
    output = Path(output)
    return {"audit": output / "public_data_audit.json",
            "manifest": output / "cohort_manifest.json",
            "features": {split: output / f"features_{split}.jsonl"
                         for split in ("train", "tune", "calibration", "external_test")},
            "model": output / "baseline_model.json",
            "calibrator": output / "sigmoid_calibrator.json",
            "evaluation": output / "external_evaluation.json"}


def run(site_a: Path, site_b: Path, output: Path, seed: str = "jeevan-v1") -> dict:
    site_a, site_b, output = Path(site_a), Path(site_b), Path(output)
    if not site_a.is_dir() or not site_b.is_dir():
        raise ValueError("both site directories must exist before benchmark execution")
    if output.exists() and any(output.iterdir()):
        raise ValueError("output directory must be new or empty; frozen artifacts are never overwritten")
    output.mkdir(parents=True, exist_ok=True)
    paths = plan(output)
    report = audit(site_a, site_b, seed)
    paths["audit"].write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    check_official_audit(report)
    manifest = build_manifest(site_a, site_b, seed)
    write_manifest(manifest, paths["manifest"])
    for split, destination in paths["features"].items():
        export_features(paths["manifest"], site_a, site_b, split, destination, FeatureConfig())
    train(paths["manifest"], site_a, paths["model"], FeatureConfig())
    calibrate(paths["model"], paths["manifest"], site_a, paths["calibrator"])
    evaluate(paths["model"], paths["manifest"], site_a, site_b, "external_test",
             paths["evaluation"], calibrator_path=paths["calibrator"])
    return {"output": str(output), "manifest": str(paths["manifest"]),
            "model": str(paths["model"]), "evaluation": str(paths["evaluation"]),
            "alert_policy": "not_frozen_threshold_required"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-a", required=True, type=Path)
    parser.add_argument("--site-b", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", default="jeevan-v1")
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    try:
        result = plan(args.output) if args.plan_only else run(args.site_a, args.site_b, args.output, args.seed)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Benchmark failed: {error}\n")
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
