"""Synthetic frozen-model evaluation tests, not clinical validation."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from validation.baseline import train
from validation.evaluate import evaluate, probability_metrics, reliability, summarize
from validation.physionet2019 import HEADER, build_manifest, split_for, write_manifest
from validation.replay import FeatureConfig


def predictions():
    return [{"site": "A", "record_id": "negative", "label": 0, "probability": .2}] * 3 + [
        {"site": "A", "record_id": "positive", "label": 1, "probability": .8}]


def fixture(path, age, labels):
    lines = ["|".join(HEADER)]
    for hour, label in enumerate(labels, 1):
        fields = dict.fromkeys(HEADER, "NaN")
        fields.update(ICULOS=hour, Age=age, HR=age+hour, SepsisLabel=label)
        lines.append("|".join(str(fields[k]) for k in HEADER))
    path.write_text("\n".join(lines) + "\n")


class MetricTests(unittest.TestCase):
    def test_known_metrics(self):
        result = probability_metrics([0, 0, 1, 1], [.1, .4, .35, .8])
        self.assertAlmostEqual(result["auroc"], .75)
        self.assertAlmostEqual(result["average_precision"], 5/6)
        self.assertAlmostEqual(result["brier"], .158125)
        self.assertAlmostEqual(result["prevalence"], .5)
        self.assertAlmostEqual(result["log_loss"], -np.log([.9, .6, .35, .8]).mean())

    def test_single_class_and_probability_endpoints(self):
        for labels, probabilities in [([0, 0], [0, 1]), ([1, 1], [1, 0])]:
            metrics = probability_metrics(labels, probabilities)
            self.assertIsNone(metrics["auroc"])
            self.assertIsNone(metrics["average_precision"])
            self.assertEqual(metrics["discrimination_unavailable_reason"], "single_class")
            self.assertTrue(np.isfinite(metrics["log_loss"]))
            self.assertEqual(metrics["brier"], .5)

    def test_invalid_metric_inputs(self):
        for y, p, w in [([], [], None), ([0], [1.1], None), ([0], [np.nan], None),
                        ([2], [.1], None), ([0], [.1], [0]), ([0], [.1], [-1]),
                        ([0], [.1], [np.inf]), ([0, 1], [.1], None)]:
            with self.assertRaises(ValueError):
                probability_metrics(y, p, w)

    def test_zero_weight_rows_do_not_create_class_contrast(self):
        metrics = probability_metrics([0, 1], [.2, .8], [1, 0])
        self.assertIsNone(metrics["auroc"])
        self.assertEqual(metrics["prevalence"], 0)

    def test_reliability_boundary_and_empty_bins(self):
        bins = reliability([0, 1, 1], [0, .1, 1], [1., 1., 1.])
        self.assertEqual([bins[i]["rows"] for i in (0, 1, 9)], [1, 1, 1])
        self.assertEqual(bins[9]["mean_probability"], 1)
        self.assertTrue(bins[9]["upper_inclusive"])
        self.assertIsNone(bins[2]["positive_fraction"])

    def test_record_balance_differs_from_row_weighting(self):
        result = summarize(predictions(), bootstrap=0)
        self.assertEqual(result["estimands"]["row_weighted"]["metrics"]["prevalence"], .25)
        self.assertAlmostEqual(result["estimands"]["record_balanced"]["metrics"]["prevalence"], .5)
        self.assertEqual(result["records_with_positive_benchmark_label"], 1)

    def test_seeded_cluster_bootstrap_and_degenerate_replicates(self):
        result = summarize(predictions(), bootstrap=50, seed=8)
        self.assertEqual(result, summarize(predictions(), bootstrap=50, seed=8))
        intervals = result["estimands"]["row_weighted"]["record_bootstrap_95_percentile"]
        self.assertGreater(intervals["auroc"]["undefined_replicates"], 0)
        self.assertEqual(intervals["brier"]["valid_replicates"], 50)
        self.assertGreaterEqual(intervals["prevalence"]["lower"], 0)
        self.assertLessEqual(intervals["prevalence"]["upper"], 1)

    def test_bootstrap_unavailable_and_invalid_options(self):
        result = summarize(predictions()[:3], bootstrap=50)
        self.assertEqual(result["bootstrap"]["performed"], 0)
        interval = result["estimands"]["row_weighted"]["record_bootstrap_95_percentile"]["brier"]
        self.assertEqual(interval["unavailable_reason"], "fewer_than_two_records")
        for count in (-1, 1.5, 10001):
            with self.assertRaises(ValueError):
                summarize(predictions(), bootstrap=count)


class EvaluationIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a, self.b = self.root / "A", self.root / "B"
        self.a.mkdir()
        self.b.mkdir()
        self.ids = {split: next(f"p{i}" for i in range(100)
                   if split_for("A", f"p{i}", "jeevan-v1") == split)
                    for split in ("train", "tune", "calibration")}
        for age, (split, record_id) in enumerate(self.ids.items(), 40):
            fixture(self.a / (record_id + ".psv"), age, [0, 1])
        fixture(self.b / "b1.psv", 50, [0, 0])
        fixture(self.b / "b2.psv", 60, [1, 1])
        self.manifest, self.model = self.root / "manifest.json", self.root / "model.json"
        self.output = self.root / "evaluation.json"
        write_manifest(build_manifest(self.a, self.b), self.manifest)
        train(self.manifest, self.a, self.model, FeatureConfig((2,)))

    def run_evaluation(self, split="external_test", **kwargs):
        return evaluate(self.model, self.manifest, self.a, self.b, split, self.output,
                        bootstrap=kwargs.pop("bootstrap", 5), **kwargs)

    def test_frozen_prediction_alignment_and_no_refit(self):
        before = self.model.read_bytes()
        with patch("validation.baseline.fit_baseline", side_effect=AssertionError("refit")), \
             patch("validation.baseline.fit_preprocessor", side_effect=AssertionError("refit")):
            counts = self.run_evaluation()
        self.assertEqual(counts, {"split": "external_test", "records": 2, "rows": 4})
        report = json.loads(self.output.read_text())
        self.assertEqual([p["label"] for p in report["predictions"]], [0, 0, 1, 1])
        self.assertEqual([p["hour"] for p in report["predictions"]], [1, 2, 1, 2])
        self.assertFalse(report["clinical_alert_metrics_computed"])
        self.assertEqual(self.model.read_bytes(), before)

    def test_unselected_sources_not_opened(self):
        for path in self.a.glob("*.psv"):
            path.unlink()
        self.assertEqual(self.run_evaluation()["rows"], 4)

    def test_manifest_and_model_schema_tampering(self):
        original = self.model.read_text()
        for field in ("manifest_sha256", "training_inventory_sha256", "feature_config_sha256", "feature_names"):
            artifact = json.loads(original)
            artifact["provenance"][field] = "invalid"
            self.model.write_text(json.dumps(artifact))
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    self.run_evaluation()
                self.assertFalse(self.output.exists())

    def test_source_mismatch_and_limit_fail_without_output(self):
        with self.assertRaisesRegex(ValueError, "max_rows"):
            self.run_evaluation(max_rows=1)
        fixture(self.b / "b2.psv", 61, [1, 1])
        with self.assertRaisesRegex(ValueError, "frozen manifest"):
            self.run_evaluation()
        self.assertFalse(self.output.exists())

    def test_train_report_marked_resubstitution_and_overwrite_protected(self):
        self.run_evaluation(split="train")
        original = self.output.read_bytes()
        self.assertEqual(json.loads(original)["interpretation"], "resubstitution_not_generalization")
        with self.assertRaisesRegex(ValueError, "never overwritten"):
            self.run_evaluation()
        self.assertEqual(self.output.read_bytes(), original)

    def test_cli(self):
        result = subprocess.run([sys.executable, "-m", "validation.evaluate", "--model", str(self.model),
            "--manifest", str(self.manifest), "--site-a", str(self.a), "--site-b", str(self.b),
            "--split", "tune", "--output", str(self.output), "--bootstrap", "0"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["split"], "tune")
        self.assertNotIn("auroc", result.stdout)


if __name__ == "__main__":
    unittest.main()
