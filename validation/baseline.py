
import argparse
import hashlib
import json
import platform
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import scipy
import sklearn
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from validation.physionet2019 import cohort_exclusion, read_record, write_manifest
from validation.replay import FeatureConfig, _manifest_entries, feature_names, replay

VERSION = "0.1.0"


@dataclass(frozen=True)
class TrainingData:
    x: np.ndarray
    y: np.ndarray
    weights: np.ndarray
    record_count: int
    provenance: dict
    split: str = "train"


def load_training(manifest_path: Path, site_a: Path, config: FeatureConfig,
                  max_rows: int = 100_000) -> TrainingData:
    if type(max_rows) is not int or max_rows < 1:
        raise ValueError("max_rows must be a positive integer")
    raw = Path(manifest_path).read_bytes()
    entries = _manifest_entries(json.loads(raw), "train")
    total = sum(entry["rows"] for entry in entries)
    if total > max_rows:
        raise ValueError("training exceeds max_rows; increase the explicit memory budget, never truncate")
    names = feature_names(config)
    x = np.empty((total, len(names)), dtype=np.float64)
    y = np.empty(total, dtype=np.int64)
    weights = np.empty(total, dtype=np.float64)
    offset = 0
    for entry in entries:
        if entry["site"] != "A":
            raise ValueError("training requires hospital A records")
        record = read_record(Path(site_a) / (entry["record_id"] + ".psv"), "A")
        size = len(record.observations)
        if record.sha256 != entry["sha256"] or size != entry["rows"]:
            raise ValueError("training source does not match the frozen manifest")
        if cohort_exclusion(record):
            raise ValueError("training record is outside the adult cohort")
        for j, snapshot in enumerate(replay(record.observations, config)):
            x[offset + j] = [np.nan if v is None else v for v in snapshot.values]
            y[offset + j] = record.labels[j]
        weights[offset:offset + size] = total / (len(entries) * size)
        offset += size
    provenance = {
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "training_inventory_sha256": hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest(),
        "feature_config": config.metadata(), "feature_config_sha256": config.sha256,
        "feature_names": list(names),
    }
    return TrainingData(x, y, weights, len(entries), provenance)


def _matrix(values, width=None) -> np.ndarray:
    try:
        x = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError) as error:
        raise ValueError("features must be a rectangular numeric matrix") from error
    if x.ndim != 2 or x.shape[0] == 0 or x.shape[1] == 0:
        raise ValueError("a nonempty two-dimensional feature matrix is required")
    if width is not None and x.shape[1] != width:
        raise ValueError("feature width mismatch")
    if np.isinf(x).any():
        raise ValueError("infinite features are not supported")
    return x


def fit_preprocessor(x, weights) -> dict:
    x = _matrix(x)
    w = np.asarray(weights, dtype=float)
    if w.shape != (len(x),) or not np.isfinite(w).all() or (w <= 0).any():
        raise ValueError("positive finite row weights are required")
    all_missing = np.isnan(x).all(axis=0)
    medians = np.zeros(x.shape[1])
    for j in np.flatnonzero(~all_missing):
        medians[j] = np.median(x[~np.isnan(x[:, j]), j])
    filled = np.where(np.isnan(x), medians, x)
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        try:
            means = np.average(filled, axis=0, weights=w)
            scales = np.sqrt(np.average((filled - means) ** 2, axis=0, weights=w))
        except FloatingPointError as error:
            raise ValueError("preprocessing exceeded finite numeric range") from error
    scales[scales == 0] = 1
    if not all(np.isfinite(a).all() for a in (medians, means, scales)):
        raise ValueError("nonfinite preprocessing parameters")
    return {"median": medians.tolist(), "mean": means.tolist(), "scale": scales.tolist(),
            "all_missing": all_missing.tolist()}


def transform(x, state: dict) -> np.ndarray:
    if not isinstance(state, dict):
        raise ValueError("preprocessing state is required")
    arrays = []
    for key in ("median", "mean", "scale"):
        try:
            value = np.asarray(state[key], dtype=float)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("invalid preprocessing state") from error
        if value.ndim != 1 or not len(value) or not np.isfinite(value).all():
            raise ValueError("invalid preprocessing parameters")
        arrays.append(value)
    median, mean, scale = arrays
    width = len(median)
    flags = state.get("all_missing")
    if (len(mean) != width or len(scale) != width or (scale <= 0).any()
            or not isinstance(flags, list) or len(flags) != width
            or any(type(flag) is not bool for flag in flags)):
        raise ValueError("invalid preprocessing schema")
    x = _matrix(x, width)
    missing = np.isnan(x)
    filled = np.where(missing, median, x)
    filled[:, flags] = 0
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        try:
            z = (filled - mean) / scale
        except FloatingPointError as error:
            raise ValueError("transformation exceeded finite numeric range") from error
    if not np.isfinite(z).all():
        raise ValueError("nonfinite transformed features")
    clip = state.get("clip")
    if clip is not None:
        if type(clip) not in (int, float) or not np.isfinite(clip) or clip <= 0:
            raise ValueError("invalid preprocessing clip")
        z = np.clip(z, -clip, clip)
    return np.concatenate((z, missing.astype(float)), axis=1)


def fit_baseline(data: TrainingData, c: float = 1.0, max_iter: int = 1000) -> dict:
    if data.split != "train":
        raise ValueError("only the training split may fit preprocessing or a model")
    if not np.isfinite(c) or c <= 0 or type(max_iter) is not int or max_iter < 1:
        raise ValueError("C and max_iter must be positive")
    x = _matrix(data.x)
    y = np.asarray(data.y)
    if y.shape != (len(x),) or set(np.unique(y)) != {0, 1}:
        raise ValueError("training requires both binary label classes")
    names = data.provenance.get("feature_names")
    if (not isinstance(names, list) or len(names) != x.shape[1]
            or any(not isinstance(name, str) for name in names)
            or len(set(names)) != len(names)):
        raise ValueError("feature schema mismatch")
    state = fit_preprocessor(x, data.weights)
    z = transform(x, state)
    model = LogisticRegression(solver="lbfgs", C=c, max_iter=max_iter, tol=1e-4)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", ConvergenceWarning)
            model.fit(z, y, sample_weight=data.weights)
    except ConvergenceWarning as error:
        raise ValueError("baseline did not converge; no artifact generated") from error
    if not np.isfinite(model.coef_).all() or not np.isfinite(model.intercept_).all():
        raise ValueError("nonfinite fitted model")
    return {
        "artifact_version": VERSION, "mode": "native_benchmark", "fit_split": "train",
        "calibrated": False, "clinical_use": False,
        "provenance": data.provenance, "preprocessor": state,
        "coefficients": model.coef_[0].tolist(), "intercept": float(model.intercept_[0]),
        "model_inputs": names + [name + ".missing_indicator" for name in names],
        "settings": {"solver": "lbfgs", "regularization": "L2", "C": c,
                     "max_iter": max_iter, "tol": 1e-4, "class_weight": None},
        "weighting": "N/(record_count*record_rows); median=row-weighted; scale=encounter-balanced",
        "training": {"records": data.record_count, "rows": len(x),
                     "positive_rows": int(np.sum(y)), "iterations": int(model.n_iter_[0])},
        "versions": {"python": platform.python_version(), "numpy": np.__version__,
                     "scipy": scipy.__version__, "scikit_learn": sklearn.__version__},
    }


def predict_probabilities(artifact: dict, values, names: list[str]) -> np.ndarray:
    if (not isinstance(artifact, dict) or artifact.get("artifact_version") not in {VERSION, "0.2.0"}
            or artifact.get("mode") != "native_benchmark" or artifact.get("fit_split") != "train"):
        raise ValueError("unsupported baseline artifact")
    if names != artifact.get("provenance", {}).get("feature_names"):
        raise ValueError("feature order/schema mismatch")
    z = transform(values, artifact.get("preprocessor"))
    coef = np.asarray(artifact.get("coefficients"), dtype=float)
    intercept = artifact.get("intercept")
    if (coef.shape != (z.shape[1],) or not np.isfinite(coef).all()
            or type(intercept) not in (int, float) or not np.isfinite(intercept)):
        raise ValueError("invalid model parameters")
    with np.errstate(over="raise", invalid="raise"):
        try:
            scores = z @ coef + intercept
        except FloatingPointError as error:
            raise ValueError("inference exceeded finite numeric range") from error
    probabilities = np.empty_like(scores)
    positive = scores >= 0
    probabilities[positive] = 1 / (1 + np.exp(-scores[positive]))
    exp_scores = np.exp(scores[~positive])
    probabilities[~positive] = exp_scores / (1 + exp_scores)
    return probabilities


def train(manifest: Path, site_a: Path, output: Path, config: FeatureConfig = FeatureConfig(),
          max_rows: int = 100_000, c: float = 1.0, max_iter: int = 1000) -> dict:
    if Path(output).exists():
        raise ValueError("output exists; baseline artifacts are never overwritten")
    data = load_training(manifest, site_a, config, max_rows)
    artifact = fit_baseline(data, c, max_iter)
    write_manifest(artifact, output)
    return artifact["training"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--site-a", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--windows", nargs="+", type=int, default=[6, 24])
    parser.add_argument("--max-rows", type=int, default=100_000)
    parser.add_argument("--c", type=float, default=1.0)
    parser.add_argument("--max-iter", type=int, default=1000)
    args = parser.parse_args()
    try:
        result = train(args.manifest, args.site_a, args.output, FeatureConfig(tuple(args.windows)),
                       args.max_rows, args.c, args.max_iter)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Training failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
