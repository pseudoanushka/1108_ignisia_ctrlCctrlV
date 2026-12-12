"""Memory bounded, train-only logistic regression on the frozen A split."""

import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path

import numpy as np
import sklearn
from sklearn.linear_model import SGDClassifier

from validation.baseline import transform
from validation.physionet2019 import cohort_exclusion, read_record, write_manifest
from validation.replay import FeatureConfig, _manifest_entries, feature_names, replay

VERSION = "0.2.0"


def _batches(entries, root, config, batch_rows):
    chunks, labels, weights, count = [], [], [], 0
    total = sum(entry["rows"] for entry in entries)
    for entry in entries:
        if entry["site"] != "A":
            raise ValueError("training requires site A")
        record = read_record(root / (entry["record_id"] + ".psv"), "A")
        if (record.sha256 != entry["sha256"] or len(record.labels) != entry["rows"]
                or cohort_exclusion(record)):
            raise ValueError("training source differs from frozen adult manifest")
        weight = total / (len(entries) * len(record.labels))
        for snapshot, label in zip(replay(record.observations, config), record.labels):
            chunks.append([np.nan if value is None else value for value in snapshot.values])
            labels.append(label)
            weights.append(weight)
            count += 1
            if count == batch_rows:
                yield np.asarray(chunks, dtype=np.float64), np.asarray(labels), np.asarray(weights)
                chunks, labels, weights, count = [], [], [], 0
    if chunks:
        yield np.asarray(chunks, dtype=np.float64), np.asarray(labels), np.asarray(weights)


def train_streaming(manifest_path: Path, site_a: Path, output: Path,
                    config: FeatureConfig = FeatureConfig(), batch_rows: int = 512,
                    epochs: int = 2) -> dict:
    if Path(output).exists():
        raise ValueError("output exists; models are never overwritten")
    if type(batch_rows) is not int or batch_rows < 1 or type(epochs) is not int or epochs < 1:
        raise ValueError("batch_rows and epochs must be positive integers")
    raw = Path(manifest_path).read_bytes()
    entries = _manifest_entries(json.loads(raw), "train")
    names = list(feature_names(config))
    width = len(names)
    root = Path(site_a)
    sums, squares = np.zeros(width), np.zeros(width)
    positive = rows = 0
    weight_sum = 0.
    for x, y, weights in _batches(entries, root, config, batch_rows):
        filled = np.nan_to_num(x, nan=0.)
        sums += np.sum(filled * weights[:, None], axis=0)
        squares += np.sum(filled * filled * weights[:, None], axis=0)
        weight_sum += float(weights.sum())
        rows += len(y)
        positive += int(y.sum())
    if rows != sum(entry["rows"] for entry in entries) or positive == 0 or positive == rows:
        raise ValueError("training rows or classes are invalid")
    means = sums / weight_sum
    variance = np.maximum(squares / weight_sum - means * means, 0.)
    scales = np.sqrt(variance)
    scales[scales == 0] = 1.
    if not np.isfinite(means).all() or not np.isfinite(scales).all():
        raise ValueError("nonfinite training-only scaling state")
    state = {"median": [0.] * width, "mean": means.tolist(), "scale": scales.tolist(),
             "all_missing": [False] * width, "clip": 10.0}
    print(f"Preprocessing pass complete: {rows} rows, {len(entries)} records", file=sys.stderr, flush=True)
    # Zero imputation is explicit and consistent at training and inference time.
    model = SGDClassifier(loss="log_loss", penalty="l2", alpha=0.0001,
                          learning_rate="constant", eta0=0.001, random_state=0, average=True)
    for epoch in range(epochs):
        for x, y, weights in _batches(entries, root, config, batch_rows):
            model.partial_fit(transform(x, state), y, classes=np.array([0, 1]),
                              sample_weight=weights)
        print(f"Training epoch {epoch + 1}/{epochs} complete", file=sys.stderr, flush=True)
    if not np.isfinite(model.coef_).all() or not np.isfinite(model.intercept_).all():
        raise ValueError("nonfinite streamed model")
    provenance = {"manifest_sha256": hashlib.sha256(raw).hexdigest(),
                  "training_inventory_sha256": hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest(),
                  "feature_config": config.metadata(), "feature_config_sha256": config.sha256,
                  "feature_names": names}
    artifact = {"artifact_version": VERSION, "mode": "native_benchmark", "fit_split": "train",
                "calibrated": False, "clinical_use": False, "provenance": provenance,
                "preprocessor": state, "coefficients": model.coef_[0].tolist(),
                "intercept": float(model.intercept_[0]),
                "model_inputs": names + [name + ".missing_indicator" for name in names],
                "settings": {"algorithm": "SGDClassifier.partial_fit", "loss": "log_loss",
                             "penalty": "l2", "alpha": 0.0001, "learning_rate": "constant",
                             "eta0": 0.001, "feature_clip": 10.0,
                             "average": True, "seed": 0, "epochs": epochs,
                             "batch_rows": batch_rows, "imputation": "zero_train_only",
                             "scaling": "record_weighted_zero_imputed_moments"},
                "training": {"records": len(entries), "rows": rows, "positive_rows": positive},
                "versions": {"python": platform.python_version(), "numpy": np.__version__,
                             "scikit_learn": sklearn.__version__}}
    write_manifest(artifact, output)
    return artifact["training"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--site-a", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--batch-rows", type=int, default=512)
    parser.add_argument("--epochs", type=int, default=2)
    args = parser.parse_args()
    try:
        print(json.dumps(train_streaming(args.manifest, args.site_a, args.output,
                                         batch_rows=args.batch_rows, epochs=args.epochs)))
    except (ValueError, OSError) as error:
        parser.exit(2, f"Streaming training failed: {error}\n")


if __name__ == "__main__":
    main()
