"""Synthetic calibration boundaries; these are not clinical performance tests."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from validation.baseline import train
from validation.calibration import apply_calibrator, calibrate, fit_sigmoid
from validation.evaluate import evaluate
from validation.physionet2019 import build_manifest, split_for, write_manifest
from validation.replay import FeatureConfig
from validation.tests.test_baseline import fixture


def predictions():
    return [{"site": "A", "record_id": str(i // 2), "label": label, "probability": p}
            for i, (label, p) in enumerate([(0, .1), (0, .3), (1, .6), (1, .9), (0, .8), (1, .4)])]


class SigmoidTests(unittest.TestCase):
    def test_monotone_and_json_roundtrip(self):
        artifact = fit_sigmoid(predictions(), "calibration")
        self.assertGreaterEqual(artifact["slope"], 0)
        grid = np.linspace(0, 1, 101)
        q = apply_calibrator(artifact, grid)
        self.assertTrue(np.isfinite(q).all())
        self.assertTrue((np.diff(q) >= 0).all())
        np.testing.assert_array_equal(q, apply_calibrator(json.loads(json.dumps(artifact)), grid))

    def test_wrong_splits_rejected(self):
        for split in ("train", "tune", "external_test"):
            with self.assertRaisesRegex(ValueError, "reserved"):
                fit_sigmoid(predictions(), split)

    def test_degenerate_cohorts_rejected(self):
        datasets = [[{**r, "label": 0} for r in predictions()],
                    [{**r, "record_id": "same"} for r in predictions()],
                    [{**r, "probability": .5} for r in predictions()], []]
        for rows in datasets:
            with self.assertRaises(ValueError):
                fit_sigmoid(rows, "calibration")

    def test_bad_parameters_and_failed_optimization(self):
        with self.assertRaises(ValueError):
            fit_sigmoid(predictions(), "calibration", weighting="unknown")
        with patch("validation.calibration.minimize", return_value=SimpleNamespace(success=False)):
            with self.assertRaisesRegex(ValueError, "optimization failed"):
                fit_sigmoid(predictions(), "calibration")
        artifact = fit_sigmoid(predictions(), "calibration")
        for field, value in [("slope", -1), ("intercept", float("nan")), ("epsilon", .01)]:
            with self.assertRaises(ValueError):
                apply_calibrator({**artifact, field: value}, [.5])

    def test_weighting_changes_target(self):
        rows = predictions() + [predictions()[0]] * 20
        balanced = fit_sigmoid(rows, "calibration", "record_balanced")
        per_row = fit_sigmoid(rows, "calibration", "row_weighted")
        self.assertNotAlmostEqual(balanced["intercept"], per_row["intercept"], places=4)


class CalibrationIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a, self.b = self.root / "A", self.root / "B"
        self.a.mkdir()
        self.b.mkdir()
        self.ids = {}
        for split, count in [("train", 1), ("tune", 1), ("calibration", 2)]:
            self.ids[split] = [f"p{i}" for i in range(100)
                              if split_for("A", f"p{i}", "jeevan-v1") == split][:count]
        age = 40
        for ids in self.ids.values():
            for record_id in ids:
                fixture(self.a / (record_id + ".psv"), age, [0, 0, 1, 1])
                age += 1
        fixture(self.b / "external.psv", 60, [0, 1])
        self.manifest, self.model = self.root / "manifest.json", self.root / "baseline.json"
        self.output, self.report = self.root / "calibrator.json", self.root / "report.json"
        write_manifest(build_manifest(self.a, self.b), self.manifest)
        train(self.manifest, self.a, self.model, FeatureConfig((2,)))

    def fit(self):
        return calibrate(self.model, self.manifest, self.a, self.output)

    def test_only_calibration_sources_used_and_baseline_unchanged(self):
        baseline = self.model.read_bytes()
        for split in ("train", "tune"):
            (self.a / (self.ids[split][0] + ".psv")).unlink()
        (self.b / "external.psv").unlink()
        with patch("validation.baseline.fit_baseline", side_effect=AssertionError("base refit")), \
             patch("validation.baseline.fit_preprocessor", side_effect=AssertionError("preprocessing refit")):
            result = self.fit()
        self.assertEqual(result["records"], 2)
        self.assertEqual(self.model.read_bytes(), baseline)
        artifact = json.loads(self.output.read_text())
        self.assertEqual(artifact["fit_diagnostics"]["interpretation"],
                         "calibration_fit_resubstitution_not_generalization")

    def test_external_evaluation_preserves_raw_and_mapped_probabilities(self):
        self.fit()
        evaluate(self.model, self.manifest, self.a, self.b, "external_test", self.report,
                 bootstrap=0, calibrator_path=self.output)
        report = json.loads(self.report.read_text())
        self.assertTrue(report["calibrated"])
        self.assertIsNotNone(report["uncalibrated_aggregate"])
        rows = report["predictions"]
        mapped = apply_calibrator(json.loads(self.output.read_text()),
                                  [r["uncalibrated_probability"] for r in rows])
        np.testing.assert_allclose(mapped, [r["probability"] for r in rows])

    def test_calibration_evaluation_marked_resubstitution(self):
        self.fit()
        evaluate(self.model, self.manifest, self.a, self.b, "calibration", self.report,
                 bootstrap=0, calibrator_path=self.output)
        self.assertEqual(json.loads(self.report.read_text())["interpretation"],
                         "calibration_fit_resubstitution_not_generalization")

    def test_binding_tamper_and_overwrite_protection(self):
        self.fit()
        original = self.output.read_bytes()
        with self.assertRaisesRegex(ValueError, "never overwritten"):
            self.fit()
        self.assertEqual(self.output.read_bytes(), original)
        for key in ("model_sha256", "manifest_sha256", "selected_inventory_sha256"):
            artifact = json.loads(original)
            artifact["provenance"][key] = "wrong"
            self.output.write_text(json.dumps(artifact))
            with self.assertRaises(ValueError):
                evaluate(self.model, self.manifest, self.a, self.b, "external_test", self.report,
                         bootstrap=0, calibrator_path=self.output)
            self.assertFalse(self.report.exists())

    def test_changed_calibration_source_fails_without_output(self):
        fixture(self.a / (self.ids["calibration"][0] + ".psv"), 80, [0, 1])
        with self.assertRaisesRegex(ValueError, "frozen manifest"):
            self.fit()
        self.assertFalse(self.output.exists())

    def test_cli(self):
        result = subprocess.run([sys.executable, "-m", "validation.calibration", "--model", str(self.model),
            "--manifest", str(self.manifest), "--site-a", str(self.a), "--output", str(self.output)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["records"], 2)


if __name__ == "__main__":
    unittest.main()
