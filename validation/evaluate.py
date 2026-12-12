"""Frozen native-label evaluation, separate from event/alert evaluation."""

import argparse
import hashlib
import json
import platform
from pathlib import Path

import numpy as np
import sklearn
from sklearn.metrics import average_precision_score, roc_auc_score

from validation.baseline import predict_probabilities
from validation.physionet2019 import cohort_exclusion, read_record, write_manifest
from validation.replay import FeatureConfig, SPLITS, _manifest_entries, feature_names, replay

VERSION = "0.1.0"
METRICS = ("prevalence", "auroc", "average_precision", "brier", "log_loss")


def probability_metrics(labels, probabilities, weights=None) -> dict:
    y, p = np.asarray(labels, dtype=float), np.asarray(probabilities, dtype=float)
    if (y.ndim != 1 or len(y) == 0 or p.shape != y.shape
            or not np.isfinite(y).all() or not np.isin(y, [0, 1]).all()
            or not np.isfinite(p).all() or (p < 0).any() or (p > 1).any()):
        raise ValueError("nonempty binary labels and finite probabilities in [0,1] required")
    w = np.ones(len(y)) if weights is None else np.asarray(weights, dtype=float)
    if w.shape != y.shape or not np.isfinite(w).all() or (w < 0).any() or not (w > 0).any():
        raise ValueError("metric weights must be finite, nonnegative and have positive support")
    keep = w > 0
    y, p, w = y[keep], p[keep], w[keep]
    # Scaling weights leaves these metrics invariant and avoids sum overflow.
    w = w / w.max()
    two_classes = len(np.unique(y)) == 2
    clipped = np.clip(p, 1e-15, 1 - 1e-15)
    return {
        "prevalence": float(np.average(y, weights=w)),
        "auroc": float(roc_auc_score(y, p, sample_weight=w)) if two_classes else None,
        "average_precision": float(average_precision_score(y, p, sample_weight=w)) if two_classes else None,
        "brier": float(np.average((p - y) ** 2, weights=w)),
        "log_loss": float(np.average(-y * np.log(clipped) - (1-y) * np.log1p(-clipped), weights=w)),
        "discrimination_unavailable_reason": None if two_classes else "single_class",
    }


def reliability(labels, probabilities, weights) -> list[dict]:
    # Called after probability_metrics has validated all inputs.
    y, p, w = map(np.asarray, (labels, probabilities, weights))
    bins = np.minimum((p * 10).astype(int), 9)
    results = []
    for index in range(10):
        mask = bins == index
        results.append({"lower": index / 10, "upper": (index+1) / 10,
                        "upper_inclusive": index == 9, "rows": int(mask.sum()),
                        "weight": float(w[mask].sum()),
                        "mean_probability": float(np.average(p[mask], weights=w[mask])) if mask.any() else None,
                        "positive_fraction": float(np.average(y[mask], weights=w[mask])) if mask.any() else None})
    return results


def summarize(predictions: list[dict], bootstrap: int = 200, seed: int = 0) -> dict:
    if type(bootstrap) is not int or not 0 <= bootstrap <= 10_000:
        raise ValueError("bootstrap must be an integer from 0 to 10000")
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    if not predictions:
        raise ValueError("no predictions to evaluate")
    y = np.array([row["label"] for row in predictions])
    p = np.array([row["probability"] for row in predictions])
    keys = [(row["site"], row["record_id"]) for row in predictions]
    unique = sorted(set(keys))
    lookup = {key: i for i, key in enumerate(unique)}
    groups = np.array([lookup[key] for key in keys])
    counts = np.bincount(groups)
    schemes = {"row_weighted": np.ones(len(y)), "record_balanced": 1 / counts[groups]}
    reports = {}
    for name, weights in schemes.items():
        reports[name] = {"metrics": probability_metrics(y, p, weights),
                         "reliability_bins": reliability(y, p, weights)}
    samples = {name: {metric: [] for metric in METRICS} for name in schemes}
    reason = "disabled" if bootstrap == 0 else "fewer_than_two_records" if len(unique) < 2 else None
    if reason is None:
        rng = np.random.default_rng(seed)
        for _ in range(bootstrap):
            multiplicity = rng.multinomial(len(unique), np.full(len(unique), 1 / len(unique)))
            for name, base in schemes.items():
                metrics = probability_metrics(y, p, base * multiplicity[groups])
                for metric in METRICS:
                    if metrics[metric] is not None:
                        samples[name][metric].append(metrics[metric])
    for name in schemes:
        intervals = {}
        for metric, values in samples[name].items():
            bounds = np.percentile(values, [2.5, 97.5]) if values else (None, None)
            intervals[metric] = {
                "lower": None if bounds[0] is None else float(bounds[0]),
                "upper": None if bounds[1] is None else float(bounds[1]),
                "valid_replicates": len(values),
                "undefined_replicates": bootstrap - len(values) if reason is None else 0,
                "unavailable_reason": reason if reason else None if values else "no_defined_replicates",
            }
        reports[name]["record_bootstrap_95_percentile"] = intervals
    return {"records": len(unique), "rows": len(y), "positive_rows": int(y.sum()),
            "records_with_positive_benchmark_label": len({keys[i] for i in range(len(y)) if y[i] == 1}),
            "bootstrap": {"requested": bootstrap, "performed": bootstrap if reason is None else 0,
                          "seed": seed, "unit": "record_not_verified_person"},
            "estimands": reports}


def _validate_model(artifact: dict, raw_manifest: bytes, manifest: dict) -> FeatureConfig:
    if not isinstance(artifact, dict) or artifact.get("calibrated") is not False or artifact.get("clinical_use") is not False:
        raise ValueError("only uncalibrated research baseline artifacts are supported")
    provenance = artifact.get("provenance")
    if not isinstance(provenance, dict) or provenance.get("manifest_sha256") != hashlib.sha256(raw_manifest).hexdigest():
        raise ValueError("model and manifest hash mismatch")
    train_entries = _manifest_entries(manifest, "train")
    digest = hashlib.sha256(json.dumps(train_entries, sort_keys=True).encode()).hexdigest()
    if provenance.get("training_inventory_sha256") != digest:
        raise ValueError("model training inventory mismatch")
    metadata = provenance.get("feature_config")
    if not isinstance(metadata, dict) or not isinstance(metadata.get("windows_hours"), list):
        raise ValueError("model feature configuration is missing")
    config = FeatureConfig(tuple(metadata["windows_hours"]))
    if (metadata != json.loads(json.dumps(config.metadata()))
            or provenance.get("feature_config_sha256") != config.sha256):
        raise ValueError("unsupported or inconsistent feature configuration")
    names = list(feature_names(config))
    if provenance.get("feature_names") != names or artifact.get("model_inputs") != names + [n + ".missing_indicator" for n in names]:
        raise ValueError("model feature schema mismatch")
    # Validate numeric state before opening selected records. No fitting occurs.
    predict_probabilities(artifact, [[None] * len(names)], names)
    return config


def predict_split(model_path: Path, manifest_path: Path, site_a: Path, site_b: Path | None,
                  split: str, max_rows: int = 100_000) -> tuple[list[dict], dict]:
    """Generate frozen predictions from one verified split without fitting or writing."""
    if type(max_rows) is not int or max_rows < 1:
        raise ValueError("max_rows must be positive")
    raw_model, raw_manifest = Path(model_path).read_bytes(), Path(manifest_path).read_bytes()
    artifact, manifest = json.loads(raw_model), json.loads(raw_manifest)
    config = _validate_model(artifact, raw_manifest, manifest)
    entries = _manifest_entries(manifest, split)
    if sum(entry["rows"] for entry in entries) > max_rows:
        raise ValueError("evaluation exceeds max_rows; no automatic subsampling")
    roots = {"A": Path(site_a).resolve()}
    if site_b is not None:
        roots["B"] = Path(site_b).resolve()
    if any(entry["site"] not in roots for entry in entries):
        raise ValueError("a source root is required for each selected site")
    if "B" in roots and (roots["A"] == roots["B"] or roots["A"] in roots["B"].parents
                        or roots["B"] in roots["A"].parents):
        raise ValueError("site roots must be distinct and non-overlapping")
    predictions = []
    for entry in entries:
        record = read_record(roots[entry["site"]] / (entry["record_id"] + ".psv"), entry["site"])
        if record.sha256 != entry["sha256"] or len(record.observations) != entry["rows"]:
            raise ValueError("evaluation source does not match the frozen manifest")
        if cohort_exclusion(record):
            raise ValueError("evaluation record is outside the adult cohort")
        snapshots = list(replay(record.observations, config))
        p = predict_probabilities(artifact, [s.values for s in snapshots], list(feature_names(config)))
        for snapshot, label, probability in zip(snapshots, record.labels, p):
            predictions.append({"site": record.site, "record_id": record.record_id,
                                "hour": snapshot.hour, "label": label, "probability": float(probability)})
    return predictions, {"model_sha256": hashlib.sha256(raw_model).hexdigest(),
                         "manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
                         "feature_config_sha256": config.sha256,
                         "selected_inventory_sha256": hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()}


def evaluate(model_path: Path, manifest_path: Path, site_a: Path, site_b: Path,
             split: str, output: Path, bootstrap: int = 200, seed: int = 0,
             max_rows: int = 100_000, calibrator_path: Path | None = None) -> dict:
    if Path(output).exists():
        raise ValueError("output exists; evaluation artifacts are never overwritten")
    if type(bootstrap) is not int or not 0 <= bootstrap <= 10_000 or type(seed) is not int or seed < 0:
        raise ValueError("invalid bootstrap count or seed")
    predictions, provenance = predict_split(model_path, manifest_path, site_a, site_b, split, max_rows)
    raw_aggregate = summarize(predictions, bootstrap, seed)
    calibrator_digest = None
    if calibrator_path is not None:
        from validation.calibration import apply_calibrator, validate_binding
        raw_calibrator = Path(calibrator_path).read_bytes()
        calibrator = json.loads(raw_calibrator)
        manifest = json.loads(Path(manifest_path).read_bytes())
        validate_binding(calibrator, provenance, manifest)
        calibrated = apply_calibrator(calibrator, [p["probability"] for p in predictions])
        predictions = [{**p, "uncalibrated_probability": p["probability"], "probability": float(q)}
                       for p, q in zip(predictions, calibrated)]
        calibrator_digest = hashlib.sha256(raw_calibrator).hexdigest()
    aggregate = summarize(predictions, bootstrap, seed) if calibrator_path is not None else raw_aggregate
    interpretation = {"train": "resubstitution_not_generalization",
                      "tune": "development_diagnostics",
                      "calibration": "development_diagnostics_not_independent_calibration_validation",
                      "external_test": "held_out_benchmark_not_clinical_validation"}[split]
    if split == "calibration" and calibrator_path is not None:
        interpretation = "calibration_fit_resubstitution_not_generalization"
    report = {"evaluator_version": VERSION, "mode": "native_benchmark", "split": split,
              "interpretation": interpretation, **provenance,
              "calibrated": calibrator_path is not None, "calibrator_sha256": calibrator_digest,
              "uncalibrated_aggregate": raw_aggregate if calibrator_path is not None else None,
              "clinical_alert_metrics_computed": False, "official_challenge_utility_computed": False,
              "all_selected_rows_scored": True, "aggregate": aggregate,
              "versions": {"python": platform.python_version(), "numpy": np.__version__,
                           "scikit_learn": sklearn.__version__}, "predictions": predictions}
    write_manifest(report, output)
    return {"split": split, "records": aggregate["records"], "rows": aggregate["rows"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "manifest", "site-a", "site-b", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--split", required=True, choices=SPLITS)
    parser.add_argument("--calibrator", type=Path)
    parser.add_argument("--bootstrap", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-rows", type=int, default=100_000)
    args = parser.parse_args()
    try:
        result = evaluate(args.model, args.manifest, args.site_a, args.site_b, args.split,
                          args.output, args.bootstrap, args.seed, args.max_rows, args.calibrator)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Evaluation failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
