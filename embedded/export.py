"""Export only the hash-bound, research-only model. No patient data required."""
import hashlib
import json
import sys
from pathlib import Path


def load(path, expected):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Unexpected artifact digest for {path}")
    return json.loads(raw)


def main(model_path, calibration_path):
    reference = Path(__file__).resolve().parents[1] / "docs/analysis/b_external_confirmatory_v01.json"
    spec = json.loads(reference.read_bytes())
    model = load(model_path, spec["model_sha256"])
    cal = load(calibration_path, spec["calibrator_sha256"])
    if cal["provenance"]["model_sha256"] != spec["model_sha256"]:
        raise ValueError("Calibration binding failed")
    lines = [f"/* Research only. {key} = {spec[key]} */"
             for key in ("model_sha256", "calibrator_sha256")]
    state = model["preprocessor"]
    if state.get("clip") is not None:
        raise ValueError("Clipping not supported")
    for name, values in [("weights", model["coefficients"]),
                         *((key, state[key]) for key in ("median", "mean", "scale", "all_missing"))]:
        if len(values) != (1044 if name == "weights" else 522):
            raise ValueError(name)
        lines.append(f"static const double {name}[] = {{")
        for i in range(0, len(values), 5):
            lines.append("    " + ", ".join(repr(float(x)) for x in values[i:i+5]) + ",")
        lines.append("};")
    lines.append(f"static const double bias = {model['intercept']};")
    for key in ("slope", "intercept", "epsilon"):
        lines.append(f"static const double cal_{key} = {cal[key]};")
    Path(__file__).with_name("weights.inc").write_bytes(("\n".join(lines)+"\n").encode())


if __name__ == "__main__":
    main(*sys.argv[1:])
