import tempfile
import unittest
from pathlib import Path

from validation.benchmark import check_official_audit, plan, run


class BenchmarkTests(unittest.TestCase):
    def test_partial_official_download_blocks_training(self):
        report = {"sites": [
            {"site": "A", "files": 20322, "valid_records": 20322,
             "invalid_records": 0, "duplicate_normalized_content_groups": 0},
            {"site": "B", "files": 20000, "valid_records": 20000,
             "invalid_records": 0, "duplicate_normalized_content_groups": 0}]}
        with self.assertRaisesRegex(ValueError, "site A"):
            check_official_audit(report)

    def test_plan_is_deterministic_and_lists_gates(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = plan(Path(temp) / "run")
            self.assertTrue(str(paths["evaluation"]).endswith("external_evaluation.json"))
            self.assertEqual(set(paths["features"]), {"train", "tune", "calibration", "external_test"})

    def test_run_requires_both_sites(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaisesRegex(ValueError, "both site"):
                run(root / "A", root / "B", root / "out")


if __name__ == "__main__":
    unittest.main()
