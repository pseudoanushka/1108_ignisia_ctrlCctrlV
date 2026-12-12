"""Boot a local diskless QNX image, compare serial output and stop the guest."""
import argparse
import hashlib
import json
import math
import re
import subprocess
import time
from pathlib import Path

LOCAL = Path(".local_data")


def run(qemu, image):
    args = [qemu, "-L", qemu.parent/"share", "-machine", "pc,accel=tcg",
            "-cpu", "max", "-m", "512", "-smp", "1", "-nodefaults",
            "-display", "none", "-nic", "none", "-no-reboot", "-kernel", image]
    with (image.parent/"serial.log").open("wb") as serial:
        proc = subprocess.Popen(args + ["-serial", "stdio"], stdin=subprocess.DEVNULL,
                                stdout=serial, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                log = (image.parent/"serial.log").read_text(errors="replace")
                if "MONITOR_COMPLETE\n" in log:
                    return log
                if proc.poll() is not None:
                    break
                time.sleep(.2)
            raise RuntimeError("Guest did not finish. Check serial.log")
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


def check(log, expected):
    if "GUEST QNX 8." not in log or "MONITOR_COMPLETE" not in log:
        raise ValueError("incomplete QNX 8 run")
    rows = log.split("BEGIN_REPLAY\n")[1].split("END_REPLAY\n")[0].splitlines()
    if len(rows) != 216:
        raise ValueError("incomplete replay")
    errors = [0., 0.]
    deliveries = 0
    for i, (actual, reference) in enumerate(zip(rows, expected.splitlines(), strict=True)):
        a, b = actual.split(), reference.split()
        if len(a) != 8 or a[2:] != b[2:]:
            raise ValueError(f"event mismatch at row {i+1}")
        deliveries += int(a[2])
        for j in range(2):
            error = abs(float(a[j])-float(b[j]))
            if not math.isfinite(error) or error >= 1e-9:
                raise ValueError(f"probability mismatch at row {i+1}")
            errors[j] = max(errors[j], error)
    calls, alerts, ns = map(int, re.search(r"BENCH (\d+) (\d+) (\d+)", log).groups())
    if calls != 20*len(rows) or alerts != deliveries*20 or ns <= 0:
        raise ValueError("invalid benchmark")
    return dict(guest=re.search("GUEST (.+)", log)[1], synthetic_rows=len(rows),
                event_mismatches=0, max_raw_error=errors[0], max_calibrated_error=errors[1],
                state_bytes=int(re.search(r"Monitor tests passed. State bytes: (\d+)", log)[1]),
                warmup_rows=216, measured_rows=calls, guest_elapsed_ns=ns,
                guest_mean_us_per_row=ns/calls/1000)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--qemu", type=Path, default=LOCAL/"qemu-local/qemu-system-x86_64.exe")
    parser.add_argument("--image", type=Path, default=LOCAL/"qnx8-vm/monitor.ifs")
    parser.add_argument("--expected", type=Path, default=LOCAL/"monitor_expected.txt")
    args = parser.parse_args()
    summary = check(run(args.qemu, args.image), args.expected.read_text())
    summary["image_sha256"] = hashlib.sha256(args.image.read_bytes()).hexdigest()
    summary["emulator"] = subprocess.check_output([args.qemu, "--version"], text=True).splitlines()[0]
    print(json.dumps(summary, indent=2))
