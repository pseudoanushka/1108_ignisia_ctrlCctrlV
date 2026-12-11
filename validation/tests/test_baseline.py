"""Synthetic baseline tests; no clinical performance claims."""

import json
import subprocess
import sys
import tempfile
import unittest
import warnings
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from validation.baseline import (TrainingData, fit_baseline, fit_preprocessor,
    load_training, predict_probabilities, train, transform)
from validation.physionet2019 import HEADER, build_manifest, split_for, write_manifest
from validation.replay import FeatureConfig


def small_training():
    x = np.array([[0., np.nan], [1., np.nan], [2., 2.], [3., 4.], [4., 4.], [5., 6.]])
    return TrainingData(x, np.array([0, 0, 0, 1, 1, 1]), np.ones(6), 2,
                        {"feature_names": ["x", "y"]})


def fixture(path, age, labels):
    lines = ["|".join(HEADER)]
    for hour, label in enumerate(labels, 1):
        fields = dict.fromkeys(HEADER, "NaN")
        fields.update(ICULOS=hour, Age=age, HR=70 + age / 10 + hour, SepsisLabel=label)
        lines.append("|".join(str(fields[key]) for key in HEADER))
    path.write_text("\n".join(lines) + "\n")


class PreprocessingTests(unittest.TestCase):
    def test_training_statistics_and_frozen_transform(self):
        x = [[1, None, 7], [3, None, 7]]
        state = fit_preprocessor(x, [1, 1])
        self.assertEqual(state["median"], [2, 0, 7])
        self.assertEqual(state["scale"], [1, 1, 1])
        before = json.dumps(state)
        z = transform([[None, 999, 7], [100, None, 7]], state)
        self.assertEqual(z[0].tolist(), [0, 0, 0, 1, 0, 0])
        self.assertEqual(z[1, 0], 98)
        self.assertEqual(json.dumps(state), before)

    def test_weighted_scaling(self):
        state = fit_preprocessor([[0], [10]], [3, 1])
        self.assertEqual(state["median"], [5])
        self.assertEqual(state["mean"], [2.5])
        self.assertAlmostEqual(state["scale"][0], np.sqrt(18.75))

    def test_invalid_matrices_and_weights(self):
        for x, weights in [([], []), ([[np.inf]], [1]), ([[1], [2]], [1]),
                           ([[1]], [0]), ([[1]], [np.nan]), ([[1]], [-1])]:
            with self.subTest(x=x, weights=weights):
                with self.assertRaises(ValueError):
                    fit_preprocessor(x, weights)

    def test_bad_transform_schema_and_numeric_overflow(self):
        state = fit_preprocessor([[1], [2]], [1, 1])
        with self.assertRaises(ValueError):
            transform([[1, 2]], state)
        with self.assertRaises(ValueError):
            transform([[1]], {**state, "scale": [0]})
        with self.assertRaises(ValueError):
            fit_preprocessor([[1e308], [-1e308]], [1, 1])


class ModelTests(unittest.TestCase):
    def test_json_predictions_match_sklearn(self):
        data = small_training()
        actual_model = LogisticRegression(solver="lbfgs", C=1., max_iter=1000, tol=1e-4)
        with patch("validation.baseline.LogisticRegression", return_value=actual_model):
            artifact = fit_baseline(data)
        loaded = json.loads(json.dumps(artifact, allow_nan=False))
        values = [[0, None], [5, 6]]
        got = predict_probabilities(loaded, values, ["x", "y"])
        expected = actual_model.predict_proba(transform(values, artifact["preprocessor"]))[:, 1]
        np.testing.assert_allclose(got, expected, rtol=1e-12, atol=1e-12)
        self.assertLess(got[0], got[1])
        self.assertFalse(loaded["calibrated"])
        self.assertFalse(loaded["clinical_use"])

    def test_nontraining_splits_and_single_class_rejected(self):
        data = small_training()
        for split in ("tune", "calibration", "external_test"):
            with self.assertRaisesRegex(ValueError, "training split"):
                fit_baseline(replace(data, split=split))
        with self.assertRaisesRegex(ValueError, "both binary"):
            fit_baseline(replace(data, y=np.zeros(6)))

    def test_nonconvergence_rejected(self):
        def fail(*args, **kwargs):
            warnings.warn("synthetic nonconvergence", ConvergenceWarning)
        with patch("validation.baseline.LogisticRegression.fit", side_effect=fail):
            with self.assertRaisesRegex(ValueError, "did not converge"):
                fit_baseline(small_training())

    def test_invalid_parameters_and_feature_order(self):
        data = small_training()
        for c in (0, -1, np.inf, np.nan):
            with self.assertRaises(ValueError):
                fit_baseline(data, c=c)
        artifact = fit_baseline(data)
        with self.assertRaisesRegex(ValueError, "schema"):
            predict_probabilities(artifact, [[1, 2]], ["y", "x"])
        broken = {**artifact, "coefficients": [np.inf] * 4}
        with self.assertRaises(ValueError):
            predict_probabilities(broken, [[1, 2]], ["x", "y"])

    def test_large_logits_have_finite_probabilities(self):
        artifact = fit_baseline(small_training())
        artifact["coefficients"] = [0] * 4
        for intercept, expected in [(1000, 1), (-1000, 0), (0, .5)]:
            artifact["intercept"] = intercept
            result = predict_probabilities(artifact, [[1, 2]], ["x", "y"])
            self.assertEqual(result[0], expected)


class TrainingIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a, self.b = self.root / "A", self.root / "B"
        self.a.mkdir()
        self.b.mkdir()
        self.ids = {}
        for split, count in [("train", 2), ("tune", 1), ("calibration", 1)]:
            self.ids[split] = [f"p{i}" for i in range(100)
                              if split_for("A", f"p{i}", "jeevan-v1") == split][:count]
        fixture(self.a / (self.ids["train"][0] + ".psv"), 40, [0, 1])
        fixture(self.a / (self.ids["train"][1] + ".psv"), 50, [0, 0, 0, 1])
        fixture(self.a / (self.ids["tune"][0] + ".psv"), 60, [0, 1])
        fixture(self.a / (self.ids["calibration"][0] + ".psv"), 70, [0, 1])
        fixture(self.b / "external.psv", 80, [0, 1])
        self.manifest = self.root / "manifest.json"
        write_manifest(build_manifest(self.a, self.b), self.manifest)
        self.output = self.root / "model.json"

    def test_weights_and_label_alignment(self):
        data = load_training(self.manifest, self.a, FeatureConfig((2,)))
        self.assertEqual(data.record_count, 2)
        self.assertAlmostEqual(data.weights.sum(), 6)
        entries = sorted(self.ids["train"])
        length = 2 if entries[0] == self.ids["train"][0] else 4
        self.assertAlmostEqual(data.weights[:length].sum(), 3)
        self.assertAlmostEqual(data.weights[length:].sum(), 3)
        self.assertEqual(data.y[:length].tolist(), [0] * (length - 1) + [1])
        self.assertEqual(data.y[length:].tolist(), [0] * (6 - length - 1) + [1])

    def test_heldout_files_are_not_opened_or_used(self):
        before = load_training(self.manifest, self.a, FeatureConfig((2,)))
        for split in ("tune", "calibration"):
            (self.a / (self.ids[split][0] + ".psv")).write_text("corrupted heldout")
        (self.b / "external.psv").unlink()
        after = load_training(self.manifest, self.a, FeatureConfig((2,)))
        np.testing.assert_equal(before.x, after.x)
        self.assertEqual(fit_baseline(before), fit_baseline(after))

    def test_memory_budget_and_changed_source_rejected(self):
        with self.assertRaisesRegex(ValueError, "max_rows"):
            load_training(self.manifest, self.a, FeatureConfig(), max_rows=1)
        fixture(self.a / (self.ids["train"][0] + ".psv"), 41, [0, 1])
        with self.assertRaisesRegex(ValueError, "frozen manifest"):
            train(self.manifest, self.a, self.output)
        self.assertFalse(self.output.exists())

    def test_cli_and_overwrite_protection(self):
        command = [sys.executable, "-m", "validation.baseline", "--manifest", str(self.manifest),
                   "--site-a", str(self.a), "--output", str(self.output), "--windows", "2"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["rows"], 6)
        artifact = json.loads(self.output.read_text())
        self.assertEqual(artifact["fit_split"], "train")
        original = self.output.read_bytes()
        with self.assertRaisesRegex(ValueError, "never overwritten"):
            train(self.manifest, self.a, self.output)
        self.assertEqual(original, self.output.read_bytes())


if __name__ == "__main__":
    unittest.main()
