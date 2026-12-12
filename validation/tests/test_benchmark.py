import tempfile
import unittest
from pathlib import Path

from validation.benchmark import plan, run


class BenchmarkTests(unittest.TestCase):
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
