"""Site A only. Fixed training, reserved calibration, then held-out development metrics."""
import argparse
import gc
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import lightgbm as lgb
import numpy as np

from embedded.trees import export
from validation.calibration import fit_sigmoid, apply_calibrator
from validation.evaluate import probability_metrics
from validation.physionet2019 import read_record
from validation.replay import FeatureConfig, _manifest_entries, feature_names
from validation.streaming import _batches
from validation.utility import normalized_utility

MANIFEST = "170f446db21f01d8a357ff2b879fab81176af90f0f964f588bc2913ac4938bcc"
A_ONLY = "4eb25da6ff2c225a3413350f212e278994d8d0a36e3719da8f5b4f1c84c93b1b"
COUNTS = {"train": (14257, 556515), "calibration": (2979, 114849), "tune": (3100, 118851)}
CONFIG = FeatureConfig()
PARAMS = dict(objective="binary", learning_rate=.05, max_depth=5, num_leaves=24,
              min_data_in_leaf=100, max_bin=63, lambda_l2=2., feature_fraction=.85,
              seed=73, deterministic=True, force_col_wise=True, num_threads=2,
              verbosity=-1, histogram_pool_size=128)
ROUNDS = 100


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf8")


def matrix(entries, site, path):
    n = sum(e["rows"] for e in entries)
    x = np.memmap(path, dtype="float32", mode="w+", shape=(n, 522))
    y, weights = np.empty(n, dtype="int8"), np.empty(n)
    start = 0
    for values, labels, w in _batches(entries, site, CONFIG, 512):
        stop = start + len(labels)
        # Suppress numerical residue around zero identically in C.
        values[np.abs(values) < 1e-10] = 0
        with np.errstate(over="raise"):
            x[start:stop] = values
        y[start:stop], weights[start:stop] = labels, w
        start = stop
        if stop % 51200 == 0 or stop == n:
            print(f"Features {stop}/{n}", flush=True)
    if start != n:
        raise ValueError("row count mismatch")
    return x, y, weights


def groups(entries):
    start = 0
    for e in entries:
        yield e, slice(start, start + e["rows"])
        start += e["rows"]


def verify(site, entries, raw, calibrated, package, tmp):
    exe = tmp / "check.exe"
    subprocess.run(["gcc", "-O2", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-DRISK_LIGHTGBM", f"-DEXPECT_ROWS={len(raw)}", package/"risk.c",
                    package/"check.c", "-lm", "-o", exe], check=True)
    # Stream observations to the host executable. No patient vectors in the export.
    with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as proc:
        for e, span in groups(entries):
            record = read_record(site / (e["record_id"] + ".psv"), "A")
            if record.sha256 != e["sha256"]:
                raise ValueError("source changed")
            for i, row in enumerate(record.observations):
                j = span.start + i
                print(int(i == 0), *("NA" if v is None else v for v in row.values),
                      raw[j], calibrated[j], file=proc.stdin)
        result, _ = proc.communicate()
        if proc.returncode:
            raise ValueError(f"C parity failed ({proc.returncode}): {result}")
    return result.strip()


def run(site, splits, out):
    out.mkdir(parents=True, exist_ok=False)
    report = dict(clinical_use=False, lightgbm=lgb.__version__, numpy=np.__version__,
                  params=PARAMS, rounds=ROUNDS, feature_sha256=CONFIG.sha256,
                  preprocessing="522 features, abs(x)<1e-10 to zero, float32, NaN preserved",
                  splits={})
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        for split in ("train", "calibration", "tune"):
            entries = splits[split]
            print(split, flush=True)
            x, y, w = matrix(entries, site, tmp / "features.dat")
            report["splits"][split] = dict(records=len(entries), rows=len(y),
                positives=int(y.sum()), inventory_sha256=sha(json.dumps(entries, sort_keys=True).encode()))
            if split == "train":
                data = lgb.Dataset(x, label=y, weight=w, feature_name=list(feature_names(CONFIG)))
                booster = lgb.train(PARAMS, data, num_boost_round=ROUNDS)
                del data
                model = booster.model_to_string().encode()
                (out/"model.txt").write_bytes(model)
                report["model_sha256"] = sha(model)
                booster = lgb.Booster(model_str=model.decode())
            else:
                raw = booster.predict(x, num_threads=2)
            del x
            gc.collect()
            (tmp/"features.dat").unlink()
            if split == "calibration":
                rows = [dict(site="A", record_id=e["record_id"], label=int(y[i]),
                             probability=float(raw[i])) for e, span in groups(entries)
                        for i in range(span.start, span.stop)]
                cal = fit_sigmoid(rows, split)
                del rows
                cal["model_sha256"] = report["model_sha256"]
                write(out/"calibration.json", cal)
                report["export"] = export(booster, cal, out/"trees.inc")

        p = apply_calibrator(cal, raw)
        report["tune_record_balanced"] = probability_metrics(y, p, w)
        report["tune_raw_threshold_005"] = normalized_utility([
            (y[s].tolist(), (p[s] >= .05).astype(int).tolist()) for _, s in groups(entries)])
        for name in ("risk.h", "risk.c", "check.c", "build-trees.cmd"):
            shutil.copyfile(Path(__file__).with_name(name), out/name)
        report["host_parity"] = verify(site, entries, raw, p, out, tmp)
        report["files_sha256"] = {f.name: sha(f.read_bytes()) for f in sorted(out.iterdir())}
        return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("site_a", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = args.manifest.read_bytes().replace(b"\r\n", b"\n")
    if sha(raw) not in (MANIFEST, A_ONLY) or lgb.__version__ != "4.6.0":
        raise ValueError("expected frozen manifest and LightGBM 4.6.0")
    splits = {k: _manifest_entries(json.loads(raw), k) for k in COUNTS}
    for k, entries in splits.items():
        if (any(e["site"] != "A" for e in entries) or
                (len(entries), sum(e["rows"] for e in entries)) != COUNTS[k]):
            raise ValueError("unexpected site or split size")
    out = args.output.resolve()
    if Path(str(out)+".zip").exists():
        raise FileExistsError("archive exists")
    report = run(args.site_a, splits, out)
    report["manifest_sha256"] = sha(raw)
    report["source_manifest_sha256"] = MANIFEST
    write(out/"report.json", report)
    print(json.dumps(report, indent=2))
    print(shutil.make_archive(str(out), "zip", out))


if __name__ == "__main__":
    main()
