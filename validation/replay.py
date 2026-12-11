"""Prefix-only benchmark features; no labels, fitted preprocessing or predictions."""

import argparse
import hashlib
import json
import math
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

from validation.physionet2019 import (
    FEATURES, VERSION as ADAPTER_VERSION, ObservationRow, cohort_exclusion,
    read_record, split_for,
)

VERSION = "0.1.0"
DYNAMIC = FEATURES[:34]
CONTEXT = FEATURES[34:]
STATS = ("count", "mean", "std", "min", "max", "slope")
SPLITS = ("train", "tune", "calibration", "external_test")
AVAILABILITY = "benchmark_row_time_assumption_not_verified_result_availability"


@dataclass(frozen=True)
class FeatureConfig:
    windows: tuple[int, ...] = (6, 24)

    def __post_init__(self):
        if (not isinstance(self.windows, tuple) or not self.windows
                or any(type(w) is not int or w <= 0 for w in self.windows)
                or tuple(sorted(set(self.windows))) != self.windows):
            raise ValueError("windows must be a nonempty sorted tuple of unique positive integers")

    def metadata(self) -> dict:
        return {"version": VERSION, "windows_hours": self.windows,
                "interval": "(t-w,t]", "availability": AVAILABILITY}

    @property
    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.metadata(), sort_keys=True).encode()).hexdigest()


def feature_names(config: FeatureConfig) -> tuple[str, ...]:
    names = []
    for field in DYNAMIC:
        names.extend(f"{field}.{part}" for part in ("last", "age_hours", "observed_now"))
        for window in config.windows:
            names.extend(f"{field}.w{window}h.{stat}" for stat in STATS)
    for field in CONTEXT:
        names.extend((f"{field}.current", f"{field}.missing"))
    return tuple(names)


@dataclass(frozen=True)
class FeatureSnapshot:
    hour: int
    values: tuple[float | int | None, ...]


def _statistics(samples: list[tuple[int, float]]) -> tuple:
    n = len(samples)
    if not n:
        return (0, None, None, None, None, None)
    xs = [x for _, x in samples]
    mean = math.fsum(x / n for x in xs)
    std = math.sqrt(math.fsum(((x - mean) ** 2) / n for x in xs))
    slope = None
    if n > 1:
        # Relative hours avoid losing precision for large absolute hour offsets.
        times = [hour - samples[0][0] for hour, _ in samples]
        center = math.fsum(times) / n
        denominator = math.fsum((t - center) ** 2 for t in times)
        slope = math.fsum((t - center) * (x - mean) for t, x in zip(times, xs)) / denominator
    return (n, mean, std, min(xs), max(xs), slope)


class CausalFeatureExtractor:
    """One encounter per instance. Failed updates do not commit internal state."""

    def __init__(self, config: FeatureConfig = FeatureConfig()):
        self.config = config
        self.names = feature_names(config)
        self._hour = None
        self._history = [[] for _ in DYNAMIC]
        self._last = [None for _ in DYNAMIC]

    def update(self, row: ObservationRow) -> FeatureSnapshot:
        if type(row.hour) is not int or row.hour < 1:
            raise ValueError("row hour must be a positive integer")
        if self._hour is not None and row.hour != self._hour + 1:
            raise ValueError("replay requires consecutive increasing hours")
        if len(row.values) != len(FEATURES):
            raise ValueError("observation width does not match the benchmark schema")
        for value in row.values:
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise ValueError("observations must be finite numbers or None")
        if row.values[-1] != row.hour:
            raise ValueError("ICULOS must equal the row hour")

        histories, latest, output = [], [], []
        try:
            for index, _ in enumerate(DYNAMIC):
                value = row.values[index]
                samples = [(t, x) for t, x in self._history[index]
                           if t > row.hour - self.config.windows[-1]]
                last = self._last[index]
                if value is not None:
                    samples.append((row.hour, value))
                    last = (row.hour, value)
                histories.append(samples)
                latest.append(last)
                output.extend((last[1] if last else None,
                               row.hour - last[0] if last else None,
                               int(value is not None)))
                for window in self.config.windows:
                    output.extend(_statistics([(t, x) for t, x in samples
                                               if t > row.hour - window]))
            for value in row.values[len(DYNAMIC):]:
                output.extend((value, int(value is None)))
            if any(x is not None and not math.isfinite(x) for x in output):
                raise ValueError("nonfinite feature output")
        except (OverflowError, ZeroDivisionError) as error:
            raise ValueError("feature arithmetic exceeded finite numeric range") from error

        self._hour, self._history, self._last = row.hour, histories, latest
        return FeatureSnapshot(row.hour, tuple(output))


def replay(rows: Iterable[ObservationRow], config: FeatureConfig = FeatureConfig()
           ) -> Iterator[FeatureSnapshot]:
    extractor = CausalFeatureExtractor(config)
    for row in rows:
        yield extractor.update(row)


def _manifest_entries(manifest: dict, split: str) -> list[dict]:
    if not isinstance(manifest, dict) or manifest.get("mode") != "native_benchmark":
        raise ValueError("a native_benchmark manifest is required")
    if manifest.get("adapter_version") != ADAPTER_VERSION or manifest.get("dataset_version") != "1.0.0":
        raise ValueError("unsupported manifest adapter/dataset version")
    if not isinstance(manifest.get("seed"), str) or not isinstance(manifest.get("records"), list):
        raise ValueError("manifest seed and records are required")
    if manifest.get("split_algorithm") != "sha256-json-seed-site-id-70-15-15-v1":
        raise ValueError("unsupported split algorithm")
    if split not in SPLITS:
        raise ValueError("unsupported split")
    seen, selected = set(), []
    for entry in manifest["records"]:
        if not isinstance(entry, dict):
            raise ValueError("invalid manifest entry")
        site, record_id = entry.get("site"), entry.get("record_id")
        if site not in ("A", "B") or not isinstance(record_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", record_id):
            raise ValueError("invalid site or unsafe record ID")
        if (site, record_id) in seen:
            raise ValueError("duplicate manifest record key")
        seen.add((site, record_id))
        if entry.get("split") != split_for(site, record_id, manifest["seed"]):
            raise ValueError("manifest split assignment mismatch")
        if (type(entry.get("rows")) is not int or entry["rows"] < 1
                or not isinstance(entry.get("sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])):
            raise ValueError("invalid row count or SHA-256")
        if entry["split"] == split:
            selected.append(entry)
    if not selected:
        raise ValueError("requested split contains no records")
    return sorted(selected, key=lambda entry: (entry["site"], entry["record_id"]))


def export_features(manifest_path: Path, site_a: Path, site_b: Path, split: str,
                    output: Path, config: FeatureConfig = FeatureConfig()) -> dict:
    output = Path(output)
    if output.exists():
        raise ValueError("output exists; feature exports are never overwritten")
    raw_manifest = Path(manifest_path).read_bytes()
    entries = _manifest_entries(json.loads(raw_manifest), split)
    roots = {"A": Path(site_a).resolve(), "B": Path(site_b).resolve()}
    if (roots["A"] == roots["B"] or roots["A"] in roots["B"].parents
            or roots["B"] in roots["A"].parents):
        raise ValueError("site roots must be distinct and non-overlapping")
    header = {"type": "metadata", "mode": "native_benchmark",
              "feature_version": VERSION, "adapter_version": ADAPTER_VERSION,
              "manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
              "split": split, "config": config.metadata(), "config_sha256": config.sha256,
              "feature_names": feature_names(config)}
    count = 0
    output.parent.mkdir(parents=True, exist_ok=True)
    # The spool closes automatically on success or failure; only validated work
    # is copied to the exclusively-created destination.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", dir=output.parent) as spool:
        spool.write(json.dumps(header, allow_nan=False) + "\n")
        for entry in entries:
            path = roots[entry["site"]] / (entry["record_id"] + ".psv")
            record = read_record(path, entry["site"])
            if record.sha256 != entry["sha256"] or len(record.observations) != entry["rows"]:
                raise ValueError("source file does not match the frozen manifest")
            if cohort_exclusion(record):
                raise ValueError("manifest includes a record outside the adult cohort")
            for snapshot in replay(record.observations, config):
                spool.write(json.dumps({"type": "features", "site": record.site,
                                       "record_id": record.record_id, "hour": snapshot.hour,
                                       "values": snapshot.values}, allow_nan=False) + "\n")
                count += 1
        spool.seek(0)
        # Do not delete a preexisting file if exclusive creation fails.
        destination = output.open("x", encoding="utf-8")
        try:
            with destination:
                shutil.copyfileobj(spool, destination)
        except BaseException:
            output.unlink()
            raise
    return {"records": len(entries), "snapshots": count, "split": split}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--site-a", required=True, type=Path)
    parser.add_argument("--site-b", required=True, type=Path)
    parser.add_argument("--split", required=True, choices=SPLITS)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--windows", nargs="+", type=int, default=[6, 24])
    args = parser.parse_args()
    try:
        result = export_features(args.manifest, args.site_a, args.site_b, args.split,
                                 args.output, FeatureConfig(tuple(args.windows)))
    except (ValueError, OSError) as error:
        parser.exit(2, f"Replay failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
