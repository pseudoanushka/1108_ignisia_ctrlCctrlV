"""Run a synthetic or bounded Site A replay inside a diskless QNX guest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

mesh = Path(__file__).resolve().parents[1]
root = mesh.parent
local = root / ".local_data"
build = mesh / "build"
sys.path.insert(0, str(root))
from validation.replay import _manifest_entries
from embedded.run_vm import run


def site_a():
    with zipfile.ZipFile(local / "lightgbm_A_colab.zip") as kit:
        manifest = kit.read("manifest.json")
    if hashlib.sha256(manifest).hexdigest() != "4eb25da6ff2c225a3413350f212e278994d8d0a36e3719da8f5b4f1c84c93b1b":
        raise ValueError("Unexpected A manifest")
    entry = _manifest_entries(json.loads(manifest), "tune")[0]
    path = root / "physionet2019/training/training_setA" / (entry["record_id"] + ".psv")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("Unexpected A input")
    lines = raw.splitlines()[:13]
    assert len(lines) == 13
    return lines


def synthetic():
    from validation.physionet2019 import HEADER
    lines = ["|".join(HEADER).encode()]
    inputs = (mesh / "tests/fixtures/monitor_synthetic.txt").read_text().splitlines()
    for hour, line in enumerate(inputs[:12], 1):
        reset, *values = line.split()
        assert int(reset) == (hour == 1) and len(values) == 40 and int(values[-1]) == hour
        # The replay parser requires a binary label and discards it before ingest.
        fields = ["NaN" if x == "NA" else x for x in values]
        lines.append("|".join(fields + ["0"]).encode())
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true", help="Use a fresh test build only")
    args = parser.parse_args()
    if args.synthetic and any((build / f).exists() for f in ("sample.psv", "capture.json", "monitor")):
        parser.error("Use a clean build directory to protect existing replay and deployment files")
    lines = synthetic() if args.synthetic else site_a()
    (build / "sample.psv").write_bytes(b"\n".join(lines) + b"\n")
    template = (mesh / "tests/components.build").read_text().split("\nplms\n")[0]
    (build / "capture.build").write_text(template + """
sepsis_rm=./sepsis_rm
ml_predictor=./ml_predictor
telemetry_sim=./telemetry_sim
capture=./capture
[perms=0444] sample.psv=./sample.psv
check={
    sepsis_rm &
    capture ready || exit 1
    ml_predictor &
    telemetry_sim /proc/boot/sample.psv 0.75 || exit 2
    capture
    echo MONITOR_COMPLETE
}
""")
    (build / "capture.cmd").write_text(
        '@echo off\ncall "%USERPROFILE%\\qnx800\\qnxsdp-env.bat"\n'
        'qcc -Vgcc_ntox86_64 -std=c11 -D_QNX_SOURCE -Wall -Wextra -Werror '
        '../tests/capture.c -o capture || exit /b 1\nmkifs capture.build capture.ifs\n')
    subprocess.run(["cmd.exe", "/d", "/q", "/c", r".\capture.cmd"], cwd=build, check=True)
    qemu = Path(os.environ.get("QNX_MESH_QEMU", local / "qemu-local/qemu-system-x86_64.exe"))
    log = run(qemu, build / "capture.ifs")
    data = json.loads(log.split("SNAPSHOT ")[1].splitlines()[0])
    assert len(data["history"]) == 12
    for row, point in zip(lines[1:], data["history"], strict=True):
        values = row.split(b"|")
        assert point["icu_hour"] == int(float(values[39]))
        for k, i in (("hr", 0), ("map", 4)):
            assert point[k] == (None if values[i] == b"NaN" else float(values[i]))
        assert point["ml_risk"] is not None
    if args.synthetic:
        expected = (mesh / "tests/fixtures/monitor_expected.txt").read_text().splitlines()
        for point, ref in zip(data["history"], expected[:12], strict=True):
            assert abs(point["ml_risk"] - float(ref.split()[1])) < 1e-9
        print("Synthetic hour 3 | QNX score %.8f | reference %.8f" %
              (data["history"][2]["ml_risk"], float(expected[2].split()[1])))
    (build / "capture.json").write_text(json.dumps(data, allow_nan=False))
    print("QNX guest verified 12 ordered hours and scores on", "synthetic inputs" if args.synthetic else "Site A")


if __name__ == "__main__":
    main()
