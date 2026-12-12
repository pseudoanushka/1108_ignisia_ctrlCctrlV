import json
import tempfile
import unittest
from pathlib import Path

from validation.threshold import select_threshold


class ThresholdTests(unittest.TestCase):
    def test_selects_development_report_and_binds_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "tune.json"
            rows = [{"site": "A", "record_id": "x", "hour": hour,
                     "label": int(hour >= 5), "probability": 0.9 if hour >= 5 else 0.1}
                    for hour in range(1, 9)]
            path.write_text(json.dumps({"split": "tune", "predictions": rows}), encoding="utf-8")
            artifact = select_threshold(path, step=0.1)
            self.assertEqual(artifact["source_split"], "tune")
            self.assertEqual(len(artifact["candidates"]), 11)
            self.assertEqual(len(artifact["source_evaluation_sha256"]), 64)

    def test_external_split_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "external.json"
            path.write_text(json.dumps({"split": "external_test", "predictions": [
                {"site": "B", "record_id": "x", "hour": 1, "label": 0, "probability": 0.1},
                {"site": "B", "record_id": "x", "hour": 2, "label": 1, "probability": 0.9}]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "development split"):
                select_threshold(path)


if __name__ == "__main__":
    unittest.main()
