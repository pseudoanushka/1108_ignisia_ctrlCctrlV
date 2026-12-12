"""Monotone sigmoid recalibration on a reserved partition, never the external set."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import scipy
from scipy.optimize import minimize
from scipy.special import expit

from validation.evaluate import predict_split, summarize
from validation.physionet2019 import write_manifest
from validation.replay import _manifest_entries

VERSION = "0.1.0"
EPSILON = 1e-12
REGULARIZATION = 1e-6


def _probabilities(values) -> np.ndarray:
    p = np.asarray(values, dtype=float)
    if p.ndim != 1 or not len(p) or not np.isfinite(p).all() or (p < 0).any() or (p > 1).any():
        raise ValueError("finite probability vector in [0,1] required")
    return p


def fit_sigmoid(predictions: list[dict], split: str, weighting: str = "record_balanced",
                max_iter: int = 1000) -> dict:
    if split != "calibration":
        raise ValueError("calibrator fitting requires the reserved calibration split")
    if weighting not in ("record_balanced", "row_weighted") or type(max_iter) is not int or max_iter < 1:
        raise ValueError("invalid calibration weighting or iteration limit")
    p = _probabilities([row["probability"] for row in predictions])
    y = np.asarray([row["label"] for row in predictions], dtype=float)
    if y.shape != p.shape or not np.isfinite(y).all() or set(np.unique(y)) != {0, 1}:
        raise ValueError("calibration requires both binary classes")
    keys = [(row["site"], row["record_id"]) for row in predictions]
    unique = sorted(set(keys))
    if len(unique) < 2:
        raise ValueError("calibration requires at least two records; this is not a clinical adequacy test")
    lookup = {key: j for j, key in enumerate(unique)}
    groups = np.array([lookup[key] for key in keys])
    counts = np.bincount(groups)
    weights = 1 / counts[groups] if weighting == "record_balanced" else np.ones(len(y))
    weights /= weights.sum()
    clipped = np.clip(p, EPSILON, 1-EPSILON)
    z = np.log(clipped) - np.log1p(-clipped)
    if np.ptp(z) <= 1e-12:
        raise ValueError("constant baseline scores cannot identify sigmoid slope")

    def objective(parameters):
        a, b = parameters
        scores = a * z + b
        residual = (expit(scores) - y) * weights
        loss = np.sum(weights * (np.logaddexp(0, scores) - y * scores))
        loss += REGULARIZATION * (a - 1)**2 / 2
        gradient = np.array([np.dot(residual, z) + REGULARIZATION * (a - 1), residual.sum()])
        return loss, gradient

    result = minimize(objective, np.array([1., 0.]), method="L-BFGS-B", jac=True,
                      bounds=[(0, None), (None, None)], options={"maxiter": max_iter, "ftol": 1e-12})
    if not result.success or not np.isfinite(result.x).all() or not np.isfinite(result.fun) or result.x[0] < 0:
        raise ValueError("calibration optimization failed; no artifact generated")
    return {"artifact_version": VERSION, "kind": "monotone_logit_sigmoid", "fit_split": "calibration",
            "mode": "native_benchmark", "clinical_use": False,
            "slope": float(result.x[0]), "intercept": float(result.x[1]), "epsilon": EPSILON,
            "weighting": weighting, "settings": {"method": "L-BFGS-B", "max_iter": max_iter,
            "ftol": 1e-12, "slope_penalty": REGULARIZATION, "initial": [1., 0.]},
            "fit": {"records": len(unique), "rows": len(y), "positive_rows": int(y.sum()),
                    "iterations": int(result.nit), "objective": float(result.fun)},
            "versions": {"numpy": np.__version__, "scipy": scipy.__version__}}


def apply_calibrator(artifact: dict, probabilities) -> np.ndarray:
    if (not isinstance(artifact, dict) or artifact.get("artifact_version") != VERSION
            or artifact.get("kind") != "monotone_logit_sigmoid"
            or artifact.get("fit_split") != "calibration" or artifact.get("mode") != "native_benchmark"
            or artifact.get("clinical_use") is not False):
        raise ValueError("unsupported calibrator artifact")
    a, b, epsilon = (artifact.get(key) for key in ("slope", "intercept", "epsilon"))
    if (any(type(v) not in (int, float) or not np.isfinite(v) for v in (a, b, epsilon))
            or a < 0 or epsilon != EPSILON):
        raise ValueError("invalid calibrator parameters")
    p = np.clip(_probabilities(probabilities), epsilon, 1-epsilon)
    with np.errstate(over="raise", invalid="raise"):
        try:
            scores = a * (np.log(p) - np.log1p(-p)) + b
        except FloatingPointError as error:
            raise ValueError("calibration arithmetic exceeded finite range") from error
    return expit(scores)


def validate_binding(artifact: dict, provenance: dict, manifest: dict) -> None:
    apply_calibrator(artifact, [.5])
    binding = artifact.get("provenance")
    if not isinstance(binding, dict):
        raise ValueError("calibrator provenance is missing")
    for field in ("model_sha256", "manifest_sha256", "feature_config_sha256"):
        if binding.get(field) != provenance.get(field):
            raise ValueError("calibrator model/manifest/feature binding mismatch")
    entries = _manifest_entries(manifest, "calibration")
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
    if binding.get("selected_inventory_sha256") != digest:
        raise ValueError("calibrator reserved inventory mismatch")


def calibrate(model: Path, manifest: Path, site_a: Path, output: Path,
              weighting: str = "record_balanced", max_rows: int = 100_000,
              max_iter: int = 1000) -> dict:
    if Path(output).exists():
        raise ValueError("output exists; calibrators are never overwritten")
    predictions, provenance = predict_split(model, manifest, site_a, None, "calibration", max_rows)
    artifact = fit_sigmoid(predictions, "calibration", weighting, max_iter)
    artifact["provenance"] = provenance
    q = apply_calibrator(artifact, [row["probability"] for row in predictions])
    transformed = [{**row, "probability": float(value)} for row, value in zip(predictions, q)]
    artifact["fit_diagnostics"] = {"interpretation": "calibration_fit_resubstitution_not_generalization",
                                   "before": summarize(predictions, bootstrap=0),
                                   "after": summarize(transformed, bootstrap=0)}
    write_manifest(artifact, output)
    return artifact["fit"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "manifest", "site-a", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--weighting", choices=("record_balanced", "row_weighted"), default="record_balanced")
    parser.add_argument("--max-rows", type=int, default=100_000)
    parser.add_argument("--max-iter", type=int, default=1000)
    args = parser.parse_args()
    try:
        result = calibrate(args.model, args.manifest, args.site_a, args.output,
                           args.weighting, args.max_rows, args.max_iter)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Calibration failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
