"""Export the pinned LightGBM candidate and its ordered feature contract."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

MESH = Path(__file__).resolve().parents[1]
ROOT = MESH.parent
SRC = MESH / "qnx_src"
sys.path.insert(0, str(ROOT))

import lightgbm as lgb
from embedded.trees import export
from validation.replay import FeatureConfig, feature_names

MODEL = "e23dcf284db2738b341d359d4e8f2478b6bf1c5f414d1f6b941f7b89fac29290"
CAL = "c75cf92621a9de6a678547e3937bdd11497d15f1a4181e5a04cbae1238e1961b"


def load_model():
    with zipfile.ZipFile(ROOT / ".local_data/qnx_lightgbm_v01.zip") as bundle:
        model, calibration = bundle.read("model.txt"), bundle.read("calibration.json")
    if hashlib.sha256(model).hexdigest() != MODEL or hashlib.sha256(calibration).hexdigest() != CAL:
        raise ValueError("unexpected LightGBM model or calibration")
    booster = lgb.Booster(model_str=model.decode())
    cal = json.loads(calibration)
    if cal["model_sha256"] != MODEL or booster.feature_name() != list(feature_names(FeatureConfig())):
        raise ValueError("model binding or ordered feature contract changed")
    return booster, cal


def generate():
    booster, cal = load_model()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "trees.inc"
        stats = export(booster, cal, path)
        tables = path.read_text(encoding="ascii")
    if stats != {"trees": 100, "nodes": 4472}:
        raise ValueError("unexpected model structure")
    body = (MESH / "ml_pipeline/predict.c.in").read_text(encoding="ascii")
    source = body.replace("/* TREE_TABLES */", tables.rstrip())
    schema = dict(model_sha256=MODEL, calibration_sha256=CAL,
                  config=FeatureConfig().metadata(), features=booster.feature_name(), **stats)
    return source.encode("ascii"), (json.dumps(schema, indent=2)+"\n").encode()


if __name__ == "__main__":
    source, schema = generate()
    SRC.mkdir(exist_ok=True)
    (SRC / "lgbm_model.c").write_bytes(source)
    (SRC / "features.json").write_bytes(schema)
    print("Exported 522 features, 100 trees and 4472 nodes")
