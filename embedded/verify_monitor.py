"""Recompute fixed LightGBM A-tune references and check every native decision."""
import argparse
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

import lightgbm as lgb
import numpy as np

from embedded.train_trees import A_ONLY, sha, matrix, groups
from validation.calibration import apply_calibrator
from validation.physionet2019 import read_record
from validation.preregistered_sweep import metrics, SweepState
from validation.escalation_v02 import Config
from validation.replay import _manifest_entries
from validation.alerts import AlertState, AlertConfig
from validation.utility import normalized_utility

LOCAL = Path(".local_data")
MODEL = "e23dcf284db2738b341d359d4e8f2478b6bf1c5f414d1f6b941f7b89fac29290"
SITE = Path("physionet2019/training/training_setA")


def reference(folder):
    with zipfile.ZipFile(LOCAL/"lightgbm_A_colab.zip") as kit:
        manifest = kit.read("manifest.json")
    with zipfile.ZipFile(LOCAL/"qnx_lightgbm_v01.zip") as package:
        model = package.read("model.txt")
        cal = package.read("calibration.json")
    if (sha(manifest) != A_ONLY or sha(model) != MODEL or
            sha(cal) != "c75cf92621a9de6a678547e3937bdd11497d15f1a4181e5a04cbae1238e1961b"):
        raise ValueError("incorrect inputs")
    entries = _manifest_entries(json.loads(manifest), "tune")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        x, y, _ = matrix(entries, SITE, Path(tmp)/"features.dat")
        raw = lgb.Booster(model_str=model.decode()).predict(x, num_threads=2)
        del x
    p = apply_calibrator(json.loads(cal), raw)
    records = {}
    baseline, hourly = [], []
    with (folder/"inputs.txt").open("x") as inp, (folder/"expected.txt").open("x") as expected:
        for e, span in groups(entries):
            record = read_record(SITE/(e["record_id"]+".psv"), "A")
            if record.sha256 != e["sha256"]:
                raise ValueError("source changed")
            rows = records[e["record_id"]] = []
            state = SweepState(Config(alpha=.60), False, False)
            base = AlertState(AlertConfig(.05, 2, 6))
            delivered = []
            for i, obs in enumerate(record.observations):
                j = span.start+i
                prob = float(p[j])
                rows.append(dict(hour=obs.hour, probability=prob, label=int(y[j])))
                event = state.update(obs.hour, prob)
                delivered.append(int(base.update(obs.hour, prob)["delivered"]))
                print(int(i == 0), *("NA" if v is None else v for v in obs.values), file=inp)
                print(raw[j], prob, *(int(event[k]) for k in
                      ("delivered", "active", "post_recovery_onset_alert", "escalation",
                       "recovery", "timeout")), file=expected)
            baseline.append((y[span].tolist(), delivered))
            hourly.append((y[span].tolist(), (p[span] >= .05).astype(int).tolist()))
    v = metrics(records, .60, False, False)
    ids = v.pop("_alerted")
    base_ids = {key for key, (_, d) in zip(records, baseline) if any(d)}
    if ids != base_ids:
        raise ValueError("alerted records differ")
    positive = [key for key, (labels, _) in zip(records, baseline) if any(labels)]
    return dict(model_sha256=MODEL, split="A tune", records=len(entries), hours=len(p),
                positive_records=len(positive), alerted_positive_records=len(ids.intersection(positive)),
                threshold_utility=normalized_utility(hourly)["normalized_utility"],
                baseline_alerts=sum(sum(d) for _, d in baseline), baseline_unique=len(base_ids),
                baseline_delivered_utility=normalized_utility(baseline)["normalized_utility"], v02=v)


def verify(exe, folder):
    with (folder/"inputs.txt").open() as inp, (folder/"actual.txt").open("w") as actual:
        subprocess.run([exe], stdin=inp, stdout=actual, check=True)
    a = np.loadtxt(folder/"actual.txt")
    b = np.loadtxt(folder/"expected.txt")
    if a.shape != (118851, 8) or b.shape != a.shape:
        raise ValueError("incomplete replay")
    errors = np.abs(a[:, :2]-b[:, :2]).max(axis=0)
    if not (errors < 1e-9).all() or not np.array_equal(a[:, 2:], b[:, 2:]):
        raise ValueError(f"native mismatch {errors}, events {np.count_nonzero(a[:, 2:] != b[:, 2:])}")
    return dict(max_raw_error=errors[0], max_calibrated_error=errors[1], event_mismatches=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        report = reference(Path(tmp))
        report["host_parity"] = verify(args.executable.resolve(), Path(tmp))
        print(json.dumps(report, indent=2))
