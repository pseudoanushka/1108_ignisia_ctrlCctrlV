import json
import tempfile
import unittest
from pathlib import Path

from validation.finalize import finalize


class FinalizeTests(unittest.TestCase):
    def files(self, root, split="external_test"):
        evaluation = root / "evaluation.json"
        evaluation.write_text(json.dumps({"split": split, "predictions": [
            {"site": "B", "record_id": "x", "hour": 1, "label": 0, "probability": 0.1},
            {"site": "B", "record_id": "x", "hour": 2, "label": 1, "probability": 0.9}]}), encoding="utf-8")
        threshold = root / "threshold.json"
        threshold.write_text(json.dumps({"source_split": "tune", "development_only": True,
                                         "selected_threshold": 0.5}), encoding="utf-8")
        return evaluation, threshold

    def test_binds_external_evaluation_and_threshold(self):
        with tempfile.TemporaryDirectory() as temp:
            evaluation, threshold = self.files(Path(temp))
            result = finalize(evaluation, threshold)
            self.assertEqual(result["split"], "external_test")
            self.assertEqual(result["threshold_source_split"], "tune")
            self.assertEqual(len(result["evaluation_sha256"]), 64)

    def test_development_evaluation_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            evaluation, threshold = self.files(Path(temp), "tune")
            with self.assertRaisesRegex(ValueError, "external_test"):
                finalize(evaluation, threshold)


if __name__ == "__main__":
    unittest.main()
