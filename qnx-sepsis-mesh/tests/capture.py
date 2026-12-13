"""Run a bounded Site A tune replay inside a diskless, network-free guest."""
import hashlib
import json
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


def main():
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
    subprocess.run(["cmd.exe", "/d", "/q", "/c", "capture.cmd"], cwd=build, check=True)
    log = run(local / "qemu-local/qemu-system-x86_64.exe", build / "capture.ifs")
    data = json.loads(log.split("SNAPSHOT ")[1].splitlines()[0])
    assert len(data["history"]) == 12
    for row, point in zip(lines[1:], data["history"], strict=True):
        values = row.split(b"|")
        assert point["icu_hour"] == int(float(values[39]))
        for k, i in (("hr", 0), ("map", 4)):
            assert point[k] == (None if values[i] == b"NaN" else float(values[i]))
        assert point["ml_risk"] is not None
    (build / "capture.json").write_text(json.dumps(data, allow_nan=False))
    print("QNX guest: 12 Site A hours, ordered vitals and 12 scores verified")


if __name__ == "__main__":
    main()
