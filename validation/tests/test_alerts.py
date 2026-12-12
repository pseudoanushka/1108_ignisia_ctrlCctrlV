"""Synthetic alert-policy semantics; no clinical outcome validation."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from validation.alerts import AlertConfig, AlertState, evaluate_workload, freeze_policy, workload


def rows(scores):
    return [{"site": "A", "record_id": "one", "hour": h, "probability": p, "label": 0}
            for h, p in enumerate(scores, 1)]


class PolicyTests(unittest.TestCase):
    def test_paper_example(self):
        result = workload(rows([.8] * 7), AlertConfig(.5, 2, 4))
        self.assertEqual([r["hour"] for r in result["trace"] if r["delivered"]], [2, 6])
        self.assertEqual(result["aggregate"]["repeat_deliveries"], 1)
        self.assertEqual(result["aggregate"]["cooldown_suppressed"], 4)

    def test_unavailable_resets_streak(self):
        result = workload(rows([.8, None, .8, .8, .8, .8, .8]), AlertConfig(.5, 2, 4))
        self.assertEqual([r["hour"] for r in result["trace"] if r["delivered"]], [4])
        self.assertEqual(result["aggregate"]["unavailable"], 1)
        self.assertAlmostEqual(result["aggregate"]["score_coverage"], 6/7)

    def test_exact_threshold_and_cooldown(self):
        state = AlertState(AlertConfig(.5, 1, 2))
        self.assertTrue(state.update(1, .5)["delivered"])
        self.assertEqual(state.update(2, .5)["status"], "cooldown_suppressed")
        self.assertTrue(state.update(3, .5)["delivered"])

    def test_gap_breaks_streak_without_clearing_cooldown(self):
        state = AlertState(AlertConfig(.5, 2, 10))
        state.update(1, .9)
        self.assertTrue(state.update(2, .9)["delivered"])
        event = state.update(5, .9)
        self.assertEqual(event["streak"], 1)
        self.assertEqual(event["missing_grid_hours"], 2)
        self.assertEqual(state.update(6, .9)["status"], "cooldown_suppressed")

    def test_crossings_distinguished_from_starts(self):
        result = workload(rows([.8, .1, .8, None, .8]), AlertConfig(.5, 1, 1))
        self.assertEqual(result["aggregate"]["crossings"], 1)
        self.assertEqual(result["aggregate"]["elevated_run_starts"], 3)

    def test_prefix_and_label_invariance(self):
        source = rows([.8, .8, .1, .9])
        config = AlertConfig(.5, 2, 4)
        original = workload(source, config)
        self.assertEqual(original["trace"][:2], workload(source[:2], config)["trace"])
        changed = [{**row, "label": 1} for row in source]
        self.assertEqual(original, workload(changed, config))

    def test_records_isolated_when_interleaved(self):
        source = rows([.9, .9])
        other = [{**row, "record_id": "two"} for row in source]
        result = workload([source[0], other[0], source[1], other[1]], AlertConfig(.5, 2, 4))
        self.assertEqual(result["aggregate"]["delivered"], 2)
        self.assertEqual(result["aggregate"]["repeat_deliveries"], 0)

    def test_no_patient_day_denominator_and_unavailable_opportunities_counted(self):
        result = workload(rows([.9, None]), AlertConfig(.5, 1, 1))
        self.assertEqual(result["aggregate"]["deliveries_per_1000_opportunities"], 500)
        self.assertNotIn("patient_days", result["aggregate"])

    def test_invalid_input_does_not_advance_state(self):
        state = AlertState(AlertConfig(.5, 2, 4))
        state.update(1, .9)
        for h, p in [(1, .9), (0, .9), (2.5, .9), (2, float("nan")), (2, 2), (2, True)]:
            with self.assertRaises(ValueError):
                state.update(h, p)
        self.assertTrue(state.update(2, .9)["delivered"])

    def test_invalid_configs(self):
        for args in [(-.1, 1, 1), (float("nan"), 1, 1), (.5, 0, 1), (.5, True, 1),
                     (.5, 1, 0), (.5, 1, float("inf"))]:
            with self.assertRaises(ValueError):
                AlertConfig(*args)


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.evaluation, self.policy, self.output = [root / name for name in
                                                   ("eval.json", "policy.json", "workload.json")]
        self.report = {"mode": "native_benchmark", "evaluator_version": "0.1.0", "split": "tune",
                       "calibrated": False, "all_selected_rows_scored": True,
                       "model_sha256": "a"*64, "manifest_sha256": "b"*64,
                       "feature_config_sha256": "c"*64, "calibrator_sha256": None,
                       "aggregate": {"rows": 3}, "predictions": rows([.8, .8, .8])}
        self.save()

    def save(self):
        self.evaluation.write_text(json.dumps(self.report))

    def freeze(self):
        return freeze_policy(self.evaluation, AlertConfig(.5, 2, 4), self.policy)

    def test_external_can_evaluate_but_cannot_select_policy(self):
        self.freeze()
        self.report["split"] = "external_test"
        self.save()
        evaluate_workload(self.evaluation, self.policy, self.output)
        result = json.loads(self.output.read_text())
        self.assertFalse(result["clinical_alert_metrics_computed"])
        self.assertFalse(result["labels_used_by_policy"])
        with self.assertRaisesRegex(ValueError, "tuning split"):
            freeze_policy(self.evaluation, AlertConfig(.5, 2, 4), self.policy.parent / "bad.json")

    def test_calibrated_score_binding_mismatch_rejected(self):
        self.freeze()
        self.report["calibrated"] = True
        self.report["calibrator_sha256"] = "d"*64
        self.save()
        with self.assertRaisesRegex(ValueError, "provenance"):
            evaluate_workload(self.evaluation, self.policy, self.output)
        self.assertFalse(self.output.exists())

    def test_invalid_chronology_and_metadata(self):
        self.freeze()
        self.report["predictions"][1]["hour"] = 1
        self.save()
        with self.assertRaises(ValueError):
            evaluate_workload(self.evaluation, self.policy, self.output)
        self.report["predictions"] = rows([.8, None, .8])
        self.save()
        with self.assertRaisesRegex(ValueError, "availability"):
            evaluate_workload(self.evaluation, self.policy, self.output)
        self.assertFalse(self.output.exists())

    def test_overwrite_protection(self):
        self.freeze()
        original = self.policy.read_bytes()
        with self.assertRaises(ValueError):
            self.freeze()
        self.assertEqual(original, self.policy.read_bytes())
        evaluate_workload(self.evaluation, self.policy, self.output)
        with self.assertRaises(ValueError):
            evaluate_workload(self.evaluation, self.policy, self.output)

    def test_cli(self):
        result = subprocess.run([sys.executable, "-m", "validation.alerts", "freeze",
            "--evaluation", str(self.evaluation), "--output", str(self.policy),
            "--threshold", ".5", "--persistence", "2", "--cooldown-hours", "4"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([sys.executable, "-m", "validation.alerts", "evaluate",
            "--evaluation", str(self.evaluation), "--policy", str(self.policy), "--output", str(self.output)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["delivered"], 1)


if __name__ == "__main__":
    unittest.main()
