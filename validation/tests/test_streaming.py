"""Synthetic integration checks for the bounded logistic trainer."""

import json
import tempfile
import unittest
from pathlib import Path

from validation.baseline import predict_probabilities, transform
from validation.evaluate import _validate_model
from validation.physionet2019 import HEADER, build_manifest, split_for, write_manifest
from validation.streaming import train_streaming


def fixture(path, positive, offset=0):
    lines = ["|".join(HEADER)]
    for hour in (1, 2, 3):
        values = dict.fromkeys(HEADER, "NaN")
        values.update(Age=60, ICULOS=hour, HR=(120 if positive else 70) + offset,
                      SepsisLabel=int(positive and hour == 3))
        lines.append("|".join(str(values[field]) for field in HEADER))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class StreamingTests(unittest.TestCase):
    def test_feature_clip_applies_at_inference_too(self):
        state = {"median": [0.], "mean": [0.], "scale": [1.],
                 "all_missing": [False], "clip": 10.}
        self.assertEqual(transform([[100.], [-100.]], state)[:, 0].tolist(), [10., -10.])
        with self.assertRaisesRegex(ValueError, "clip"):
            transform([[1.]], {**state, "clip": 0})

    def test_trains_full_manifest_and_evaluator_accepts_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            a, b = root / "A", root / "B"
            a.mkdir(); b.mkdir()
            ids = [f"p{i:06d}" for i in range(1, 100)
                   if split_for("A", f"p{i:06d}", "jeevan-v1") == "train"][:4]
            for j, record_id in enumerate(ids):
                fixture(a / (record_id + ".psv"), j % 2 == 0, j)
            fixture(b / "p100001.psv", False)
            manifest_path = root / "manifest.json"
            write_manifest(build_manifest(a, b), manifest_path)
            model_path = root / "model.json"
            result = train_streaming(manifest_path, a, model_path, batch_rows=2, epochs=1)
            self.assertEqual(result["rows"], 12)
            artifact = json.loads(model_path.read_text())
            self.assertEqual(artifact["preprocessor"]["clip"], 10.0)
            self.assertEqual(artifact["settings"]["eta0"], 0.001)
            _validate_model(artifact, manifest_path.read_bytes(), json.loads(manifest_path.read_text()))
            self.assertEqual(len(predict_probabilities(artifact, [[None] * 522],
                                                        artifact["provenance"]["feature_names"])), 1)

    def test_existing_output_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "existing.json"
            path.write_text("do not replace")
            with self.assertRaisesRegex(ValueError, "exists"):
                train_streaming(path, Path(temp), path)


if __name__ == "__main__":
    unittest.main()
