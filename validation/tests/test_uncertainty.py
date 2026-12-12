import json
import tempfile
import unittest
from pathlib import Path

from validation.uncertainty import build_report


def evaluation(path, split="external_test", performed=10):
    source = {"split": split, "aggregate": {"records": 2, "rows": 4,
        "bootstrap": {"requested": performed, "performed": performed, "seed": 0,
                       "unit": "record_not_verified_person"},
        "estimands": {"record_balanced": {"metrics": {"auroc": 0.8},
            "record_bootstrap_95_percentile": {"auroc": {"lower": 0.6, "upper": 0.9,
                                                            "valid_replicates": performed}}}}}}
    path.write_text(json.dumps(source), encoding="utf-8")


class UncertaintyTests(unittest.TestCase):
    def test_extracts_external_clustered_interval(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "evaluation.json"; evaluation(path)
            report = build_report(path)
            self.assertEqual(report["unit"], "record_not_verified_person")
            self.assertEqual(report["estimands"]["record_balanced"]["auroc"]["estimate"], 0.8)

    def test_requires_external_bootstrap(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "evaluation.json"; evaluation(path, "tune", 10)
            with self.assertRaisesRegex(ValueError, "external_test"):
                build_report(path)
            evaluation(path, "external_test", 0)
            with self.assertRaisesRegex(ValueError, "bootstrap"):
                build_report(path)


if __name__ == "__main__":
    unittest.main()
