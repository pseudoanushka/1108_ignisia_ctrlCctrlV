"""Create synthetic tests from the Python reference. Run as python -m embedded.vectors."""
import json
import random
import sys
from pathlib import Path

from validation.baseline import predict_probabilities
from validation.calibration import apply_calibrator
from validation.physionet2019 import ObservationRow
from validation.replay import CausalFeatureExtractor


def generate(model, cal):
    rng = random.Random(73)
    for start in (1, 37, 101):
        extractor = CausalFeatureExtractor()
        for t in range(72):
            fields = [None] * 34
            if start != 101:
                for i, base in enumerate((85, 97, 37, 115, 75, 60, 18)):
                    if rng.random() > .25:
                        fields[i] = base * rng.uniform(.95, 1.05)
                if t % 12 == 0:
                    fields[15], fields[22] = 20, 2
            if start == 1:
                fields[0] = 80 if t == 0 else None
            fields.extend([65, 0, None, None, -2, start+t])
            features = extractor.update(ObservationRow(start+t, tuple(fields)))
            raw = predict_probabilities(model, [features.values], list(extractor.names))[0]
            calibrated = apply_calibrator(cal, [raw])[0]
            print(int(t == 0), *('NA' if x is None else x for x in fields), raw, calibrated)


if __name__ == "__main__":
    generate(*(json.loads(Path(p).read_bytes()) for p in sys.argv[1:]))
