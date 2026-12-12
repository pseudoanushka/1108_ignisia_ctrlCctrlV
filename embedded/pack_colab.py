"""Build a private, local-only Colab input archive. No network operations."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

LOCAL = Path(".local_data")
ROOT = Path("physionet2019/training/training_setA")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    raw = (LOCAL/"cohort_manifest_20261212.json").read_bytes().replace(b"\r\n", b"\n")
    if digest(raw) != "170f446db21f01d8a357ff2b879fab81176af90f0f964f588bc2913ac4938bcc":
        raise ValueError("incorrect manifest")
    original = json.loads(raw)
    subset = {k: original[k] for k in ("adapter_version", "mode", "dataset_version",
                                       "seed", "split_algorithm")}
    subset["records"] = [e for e in original["records"] if e["site"] == "A"]
    data = json.dumps(subset, sort_keys=True).encode()
    if digest(data) != "4eb25da6ff2c225a3413350f212e278994d8d0a36e3719da8f5b4f1c84c93b1b":
        raise ValueError("incorrect A projection")
    target = LOCAL/"lightgbm_A_colab.zip"
    temp = target.with_suffix(".partial")
    if target.exists():
        raise FileExistsError(target)
    with ZipFile(temp, "x", ZIP_DEFLATED, compresslevel=2) as archive:
        archive.writestr("manifest.json", data)
        for name in ("__init__", "baseline", "evaluate", "physionet2019", "replay",
                     "calibration", "streaming", "utility"):
            archive.write(f"validation/{name}.py")
        for name in ("risk.h", "risk.c", "check.c", "build-trees.cmd", "trees.py",
                     "train_trees.py", "test_trees.py"):
            archive.write("embedded/"+name)
        for i, e in enumerate(subset["records"], 1):
            path = ROOT/(e["record_id"]+".psv")
            raw = path.read_bytes()
            if digest(raw) != e["sha256"]:
                raise ValueError(f"record {i} does not match manifest")
            archive.writestr("training_setA/"+path.name, raw)
            if i % 5000 == 0:
                print(i, flush=True)
    temp.rename(target)
    print(target, target.stat().st_size)


if __name__ == "__main__":
    main()
