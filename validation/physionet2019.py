"""Strict native-benchmark ingestion; no onset inference or model training."""

import argparse
import csv
import hashlib
import io
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

VERSION = "0.1.0"
SOURCE = "https://physionet.org/content/challenge-2019/1.0.0/"
FEATURES = tuple("HR O2Sat Temp SBP MAP DBP Resp EtCO2 BaseExcess HCO3 FiO2 pH "
                 "PaCO2 SaO2 AST BUN Alkalinephos Calcium Chloride Creatinine "
                 "Bilirubin_direct Glucose Lactate Magnesium Phosphate Potassium "
                 "Bilirubin_total TroponinI Hct Hgb PTT WBC Fibrinogen Platelets "
                 "Age Gender Unit1 Unit2 HospAdmTime ICULOS".split())
HEADER = FEATURES + ("SepsisLabel",)


@dataclass(frozen=True)
class ObservationRow:
    """Only covariates; time is the benchmark row clock, not availability time."""

    hour: int
    values: tuple[float | None, ...]


@dataclass(frozen=True)
class BenchmarkRecord:
    site: str
    record_id: str
    sha256: str
    content_sha256: str
    observations: tuple[ObservationRow, ...]
    labels: tuple[int, ...]  # Evaluation-only, never a feature column.


def read_record(path: Path, site: str) -> BenchmarkRecord:
    path = Path(path)
    if site not in {"A", "B"}:
        raise ValueError("site must be A or B")
    if path.is_symlink():
        raise ValueError(f"{path.name}: symlinked records are not supported")
    raw = path.read_bytes()
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter="|")
    if tuple(next(reader, ())) != HEADER:
        raise ValueError(f"{path.name}: expected the exact labeled benchmark header")
    observations, labels = [], []
    known_age = None
    for line, cells in enumerate(reader, start=2):
        if len(cells) != len(HEADER):
            raise ValueError(f"{path.name}: row {line}: incorrect column count")
        values = []
        for field, cell in zip(HEADER, cells):
            try:
                value = float(cell)
            except ValueError:
                raise ValueError(f"{path.name}: row {line}: invalid numeric {field}") from None
            if math.isnan(value):
                value = None
            elif not math.isfinite(value):
                raise ValueError(f"{path.name}: row {line}: nonfinite {field}")
            values.append(value)
        label = values[-1]
        if label not in (0, 1):
            raise ValueError(f"{path.name}: row {line}: nonbinary SepsisLabel")
        if labels and label < labels[-1]:
            raise ValueError(f"{path.name}: row {line}: decreasing SepsisLabel")
        hour = values[FEATURES.index("ICULOS")]
        if hour is None or hour < 1 or not hour.is_integer():
            raise ValueError(f"{path.name}: row {line}: invalid ICULOS")
        if observations and hour != observations[-1].hour + 1:
            raise ValueError(f"{path.name}: row {line}: nonconsecutive ICULOS")
        age = values[FEATURES.index("Age")]
        if age is not None:
            if known_age is not None and known_age != age:
                raise ValueError(f"{path.name}: row {line}: changing Age")
            known_age = age
        observations.append(ObservationRow(int(hour), tuple(values[:-1])))
        labels.append(int(label))
    if not observations:
        raise ValueError(f"{path.name}: empty record")
    # Normalized content catches duplicate files with different whitespace/encoding.
    canonical = json.dumps([row.values + (label,) for row, label in
                            zip(observations, labels)], allow_nan=False)
    return BenchmarkRecord(site, path.stem, hashlib.sha256(raw).hexdigest(),
                           hashlib.sha256(canonical.encode()).hexdigest(),
                           tuple(observations), tuple(labels))


def cohort_exclusion(record: BenchmarkRecord) -> str | None:
    ages = [row.values[FEATURES.index("Age")] for row in record.observations]
    known = next((age for age in ages if age is not None), None)
    if known is None:
        return "unknown_age"
    return "under_18" if known < 18 else None


def split_for(site: str, record_id: str, seed: str) -> str:
    if site not in {"A", "B"}:
        raise ValueError("site must be A or B")
    if site == "B":
        return "external_test"
    key = json.dumps([seed, site, record_id], ensure_ascii=True).encode()
    bucket = int.from_bytes(hashlib.sha256(key).digest(), "big")
    scale = 1 << 256
    if bucket * 100 < 70 * scale:
        return "train"
    if bucket * 100 < 85 * scale:
        return "tune"
    return "calibration"


def build_manifest(site_a: Path, site_b: Path, seed: str = "jeevan-v1") -> dict:
    roots = [Path(site_a).resolve(), Path(site_b).resolve()]
    if roots[0] == roots[1] or any(a in b.parents for a, b in
                                 [(roots[0], roots[1]), (roots[1], roots[0])]):
        raise ValueError("site roots must be distinct and non-overlapping")
    entries, inventory = [], []
    seen = set()
    included, excluded = Counter(), Counter()
    for site, root in zip(("A", "B"), roots):
        if not root.is_dir():
            raise ValueError(f"site {site}: input directory does not exist")
        paths = sorted(root.glob("*.psv"))
        if not paths:
            raise ValueError(f"site {site}: no direct PSV files found")
        for path in paths:
            record = read_record(path, site)
            if record.content_sha256 in seen:
                raise ValueError("duplicate normalized record content; investigate source overlap")
            seen.add(record.content_sha256)
            reason = cohort_exclusion(record)
            inventory.append([site, record.record_id, record.sha256])
            if reason:
                excluded[f"{site}:{reason}"] += 1
                continue
            split = split_for(site, record.record_id, seed)
            included[split] += 1
            entries.append({"site": site, "record_id": record.record_id,
                            "sha256": record.sha256, "rows": len(record.observations),
                            "split": split})
    if not entries or not any(e["site"] == "A" for e in entries) or not any(
            e["site"] == "B" for e in entries):
        raise ValueError("adult cohort must contain at least one record from each site")
    return {
        "adapter_version": VERSION, "source": SOURCE, "dataset_version": "1.0.0",
        "mode": "native_benchmark", "seed": seed,
        "split_algorithm": "sha256-json-seed-site-id-70-15-15-v1",
        "person_identity_verified": False,
        "availability_timestamps_known": False,
        "clinical_onset_inferred": False,
        "inventory_sha256": hashlib.sha256(json.dumps(inventory).encode()).hexdigest(),
        "inventory": inventory,
        "included_by_split": dict(included), "excluded_by_site_reason": dict(excluded),
        "records": entries,
    }


def write_manifest(manifest: dict, output: Path) -> None:
    # Exclusive creation protects frozen manifests; validate/serialize first.
    payload = json.dumps(manifest, indent=2, allow_nan=False) + "\n"
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-a", required=True, type=Path)
    parser.add_argument("--site-b", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", default="jeevan-v1")
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("output exists; frozen manifests are never overwritten")
        manifest = build_manifest(args.site_a, args.site_b, args.seed)
        write_manifest(manifest, args.output)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Audit failed: {error}\n")
    print(json.dumps({"included": manifest["included_by_split"],
                      "excluded": manifest["excluded_by_site_reason"]}))


if __name__ == "__main__":
    main()
