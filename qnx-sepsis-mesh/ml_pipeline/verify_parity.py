"""Compare binary-class positive probability and calibration on host and QNX."""
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from export_lgbm_to_c import ROOT, MESH, SRC, generate, load_model
from embedded.run_vm import run
from validation.calibration import apply_calibrator
from validation.physionet2019 import ObservationRow
from validation.replay import CausalFeatureExtractor

LOCAL = ROOT / ".local_data"
PIPE = MESH / "ml_pipeline"


def fixtures(booster):
    rows = []
    for line in (LOCAL / "monitor_synthetic.txt").read_text().splitlines():
        reset, *fields = line.split()
        if reset == "1":
            extractor = CausalFeatureExtractor()
        values = tuple(None if v == "NA" else float(v) for v in fields)
        rows.append(extractor.update(ObservationRow(int(values[-1]), values)).values)
    if len(rows) != 216:
        raise ValueError("expected 216 synthetic observations")
    # Exercise every split boundary with float32 neighbors, plus missing values.
    def splits(node):
        if "split_feature" in node:
            # Missing-value sentinel thresholds can exceed finite float32.
            limit = float(np.finfo(np.float32).max)
            yield node["split_feature"], np.float32(max(-limit, min(limit, node["threshold"])))
            yield from splits(node["left_child"])
            yield from splits(node["right_child"])
    for tree in booster.dump_model()["tree_info"]:
        for col, value in splits(tree["tree_structure"]):
            neighbors = [value]
            for direction in (-1, 1):
                endpoint = np.float32(direction * np.finfo(np.float32).max)
                if value != endpoint:
                    neighbors.append(np.nextafter(value, endpoint))
            for v in neighbors:
                x = np.full(522, np.nan)
                x[col] = v
                rows.append(x)
    rng = np.random.default_rng(73)
    noisy = rng.normal(0, 50, (1024, 522))
    noisy[rng.random(noisy.shape) < .45] = np.nan
    return np.vstack((np.asarray(rows, dtype=float), noisy, np.zeros(522), np.full(522, np.nan)))


def parse(text, count):
    match = re.search(r"PARITY (\d+) (\S+) (\S+)", text)
    if not match or int(match[1]) != count:
        raise ValueError("incomplete C parity run")
    errors = list(map(float, match.groups()[1:]))
    if not all(0 <= v <= 1e-5 for v in errors):
        raise ValueError("probability mismatch")
    return dict(rows=count, max_raw_error=errors[0], max_calibrated_error=errors[1])


def guest(folder):
    # A disposable diskless test image has no sensor, network or patient inputs.
    template = (ROOT / "embedded/monitor.build").read_text()
    image = template.split("test_monitor=./test_monitor")[0] + """parity=./parity
[perms=0444] vectors.bin=./vectors.bin
run-tests={
    cd /proc/boot || exit 1
    parity || exit 2
    echo MONITOR_COMPLETE
}
"""
    (folder / "test.build").write_text(image)
    (folder / "build.cmd").write_text(
        '@echo off\ncall "%USERPROFILE%\\qnx800\\qnxsdp-env.bat"\n'
        'qcc -Vgcc_ntox86_64 -std=c11 -O2 -Wall -Wextra -Werror '
        'lgbm_model.c parity.c -lm -o parity || exit /b 1\n'
        'mkifs test.build test.ifs || exit /b 1\n')
    subprocess.run(["cmd.exe", "/d", "/c", "build.cmd"], cwd=folder, check=True)
    return run(LOCAL / "qemu-local/qemu-system-x86_64.exe", folder / "test.ifs")


def main(qnx):
    source, schema = generate()
    if any((SRC / name).read_text().rstrip() != content.decode().rstrip()
           for name, content in [("lgbm_model.c", source), ("features.json", schema)]):
        raise ValueError("export does not match pinned model")
    booster, cal = load_model()
    x = fixtures(booster)
    cleaned = np.where(np.abs(x) < 1e-10, 0., x).astype(np.float32)
    raw = booster.predict(cleaned, num_threads=2)
    calibrated = apply_calibrator(cal, raw)
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        folder = Path(tmp)
        for path in (SRC/"lgbm_model.c", SRC/"lgbm_model.h", PIPE/"parity.c"):
            (folder/path.name).write_bytes(path.read_bytes())
        np.column_stack((x, raw, calibrated)).astype("<f8").tofile(folder/"vectors.bin")
        subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "lgbm_model.c", "parity.c", "-lm", "-o", "host.exe"], cwd=folder, check=True)
        result = subprocess.check_output([folder/"host.exe"], cwd=folder, text=True)
        print("Host", json.dumps(parse(result, len(x))), flush=True)
        if qnx:
            print("QNX", json.dumps(parse(guest(folder), len(x))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--qnx", action="store_true")
    main(parser.parse_args().qnx)
