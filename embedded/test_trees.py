"""End-to-end integration test on generated records only."""
import random
import tempfile
import unittest
from pathlib import Path

from embedded.train_trees import run, sha
from validation.physionet2019 import HEADER


class TreeTest(unittest.TestCase):
    def test_export(self):
        rng = random.Random(5)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            splits = {}
            for split, size in [("train", 32), ("calibration", 10), ("tune", 12)]:
                entries = splits[split] = []
                for i in range(size):
                    name = f"{split}{i}"
                    lines = ["|".join(HEADER)]
                    for t in range(1, 41):
                        label = int(i % 2 and t >= 22)
                        hr = rng.randint(60, 110) + 15 * label
                        row = [hr] + [rng.uniform(2, 50) if rng.random() < .3 else "NaN"
                                      for _ in range(33)]
                        row += [51, i % 2, "NaN", "NaN", -1, t, label]
                        lines.append("|".join(map(str, row)))
                    raw = ("\n".join(lines)+"\n").encode()
                    (root/(name+".psv")).write_bytes(raw)
                    entries.append(dict(site="A", record_id=name, rows=40, sha256=sha(raw)))
            result = run(root, splits, root/"output")
            self.assertIn("rows 480,", result["host_parity"])
            self.assertGreater(result["export"]["nodes"], 100)
            print(result["host_parity"])


if __name__ == "__main__":
    unittest.main()
