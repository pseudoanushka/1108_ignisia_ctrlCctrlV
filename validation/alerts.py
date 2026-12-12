"""Offline benchmark alert workload, not clinical event detection metrics."""

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from validation.physionet2019 import write_manifest

VERSION = "0.1.0"
BINDING = ("model_sha256", "manifest_sha256", "feature_config_sha256", "calibrator_sha256")
COUNTS = ("opportunities", "scored", "unavailable", "above_threshold", "crossings",
          "elevated_run_starts", "persistence_pending", "cooldown_suppressed",
          "delivered", "repeat_deliveries", "missing_grid_hours")


@dataclass(frozen=True)
class AlertConfig:
    threshold: float
    persistence: int
    cooldown_hours: float

    def __post_init__(self):
        if (type(self.threshold) not in (int, float) or not math.isfinite(self.threshold)
                or not 0 <= self.threshold <= 1):
            raise ValueError("threshold must be finite and in [0,1]")
        if type(self.persistence) is not int or self.persistence < 1:
            raise ValueError("persistence must be a positive integer")
        if (type(self.cooldown_hours) not in (int, float) or not math.isfinite(self.cooldown_hours)
                or self.cooldown_hours <= 0):
            raise ValueError("cooldown must be positive finite hours")


class AlertState:
    def __init__(self, config: AlertConfig):
        self.config = config
        self.hour = None
        self.previous_above = None
        self.streak = 0
        self.last_delivery = None

    def update(self, hour: int, probability: float | None) -> dict:
        if type(hour) is not int or hour < 1 or (self.hour is not None and hour <= self.hour):
            raise ValueError("alert hours must be positive, unique and increasing")
        if probability is not None and (type(probability) not in (int, float)
                or not math.isfinite(probability) or not 0 <= probability <= 1):
            raise ValueError("score must be null or a finite probability in [0,1]")
        gap = 0 if self.hour is None else hour - self.hour - 1
        previous = None if gap else self.previous_above
        above = None if probability is None else probability >= self.config.threshold
        streak = (self.streak + 1 if previous is True else 1) if above else 0
        eligible = streak >= self.config.persistence
        cooling = self.last_delivery is not None and hour - self.last_delivery < self.config.cooldown_hours
        delivered = eligible and not cooling
        status = ("unavailable" if above is None else "below_threshold" if not above
                  else "persistence_pending" if not eligible else "cooldown_suppressed" if cooling
                  else "delivered")
        trace = {"hour": hour, "probability": probability, "status": status, "streak": streak,
                 "above_threshold": above is True, "crossing": above is True and previous is False,
                 "elevated_run_start": above is True and previous is not True,
                 "delivered": delivered, "repeat_delivery": delivered and self.last_delivery is not None,
                 "missing_grid_hours": gap}
        self.hour, self.previous_above, self.streak = hour, above, streak
        if delivered:
            self.last_delivery = hour
        return trace


def workload(rows: list[dict], config: AlertConfig) -> dict:
    if not isinstance(rows, list) or not rows:
        raise ValueError("nonempty prediction rows are required")
    states, counts, trace = {}, {}, []
    for row in rows:
        if not isinstance(row, dict) or row.get("site") not in ("A", "B"):
            raise ValueError("invalid prediction site")
        record_id = row.get("record_id")
        if not isinstance(record_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", record_id):
            raise ValueError("invalid record identity")
        if "probability" not in row:
            raise ValueError("probability must be explicit, including null when unavailable")
        key = (row["site"], record_id)
        if key not in states:
            states[key], counts[key] = AlertState(config), Counter(dict.fromkeys(COUNTS, 0))
        event = states[key].update(row.get("hour"), row["probability"])
        count = counts[key]
        count["opportunities"] += 1
        count["scored"] += event["status"] != "unavailable"
        count["unavailable"] += event["status"] == "unavailable"
        count["above_threshold"] += event["above_threshold"]
        count["crossings"] += event["crossing"]
        count["elevated_run_starts"] += event["elevated_run_start"]
        for status in ("persistence_pending", "cooldown_suppressed", "delivered"):
            count[status] += event["status"] == status
        count["repeat_deliveries"] += event["repeat_delivery"]
        count["missing_grid_hours"] += event["missing_grid_hours"]
        trace.append({"site": key[0], "record_id": key[1], **event})
    total = {name: sum(c[name] for c in counts.values()) for name in COUNTS}
    alerted = sum(c["delivered"] > 0 for c in counts.values())
    return {"aggregate": {**total, "records": len(counts), "records_alerted": alerted,
                          "fraction_records_alerted": alerted / len(counts),
                          "score_coverage": total["scored"] / total["opportunities"],
                          "deliveries_per_1000_opportunities": 1000 * total["delivered"] / total["opportunities"]},
            "records": [{"site": key[0], "record_id": key[1], **counts[key]} for key in sorted(counts)],
            "trace": trace}


def _load_evaluation(path: Path) -> tuple[dict, str]:
    raw = Path(path).read_bytes()
    report = json.loads(raw)
    if (not isinstance(report, dict) or report.get("mode") != "native_benchmark"
            or report.get("evaluator_version") != "0.1.0"
            or report.get("split") not in ("train", "tune", "calibration", "external_test")
            or type(report.get("calibrated")) is not bool
            or type(report.get("all_selected_rows_scored")) is not bool):
        raise ValueError("unsupported evaluation artifact")
    for field in BINDING:
        value = report.get(field)
        if field == "calibrator_sha256" and report["calibrated"] is False:
            if value is not None:
                raise ValueError("uncalibrated report cannot reference a calibrator")
        elif not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("evaluation provenance hash is missing or invalid")
    rows = report.get("predictions")
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
        raise ValueError("evaluation predictions are required")
    if report["all_selected_rows_scored"] and any(row.get("probability") is None for row in rows):
        raise ValueError("score availability conflicts with evaluation metadata")
    aggregate = report.get("aggregate")
    if not isinstance(aggregate, dict) or aggregate.get("rows") != len(rows):
        raise ValueError("evaluation row count mismatch")
    return report, hashlib.sha256(raw).hexdigest()


def freeze_policy(evaluation: Path, config: AlertConfig, output: Path) -> dict:
    if Path(output).exists():
        raise ValueError("output exists; frozen policies are never overwritten")
    report, digest = _load_evaluation(evaluation)
    if report["split"] != "tune":
        raise ValueError("freeze a research policy from the tuning split only")
    workload(report["predictions"], config)  # Validate chronology; do not optimize.
    policy = {"policy_version": VERSION, "kind": "persistence_cooldown",
              "config": asdict(config), "clinical_use": False, "selection_split": "tune",
              "selection_evaluation_sha256": digest,
              "binding": {field: report.get(field) for field in BINDING}}
    write_manifest(policy, output)
    return {"selection_split": "tune", "config": asdict(config)}


def evaluate_workload(evaluation: Path, policy_path: Path, output: Path) -> dict:
    if Path(output).exists():
        raise ValueError("output exists; workload reports are never overwritten")
    report, digest = _load_evaluation(evaluation)
    raw = Path(policy_path).read_bytes()
    policy = json.loads(raw)
    if (not isinstance(policy, dict) or policy.get("policy_version") != VERSION
            or policy.get("kind") != "persistence_cooldown" or policy.get("clinical_use") is not False
            or policy.get("selection_split") != "tune"):
        raise ValueError("unsupported alert policy")
    if policy.get("binding") != {field: report.get(field) for field in BINDING}:
        raise ValueError("policy and score provenance do not match")
    selection = policy.get("selection_evaluation_sha256")
    if not isinstance(selection, str) or not re.fullmatch(r"[0-9a-f]{64}", selection):
        raise ValueError("policy selection provenance is missing")
    settings = policy.get("config")
    if not isinstance(settings, dict) or set(settings) != {"threshold", "persistence", "cooldown_hours"}:
        raise ValueError("invalid policy configuration")
    config = AlertConfig(**settings)
    result = workload(report["predictions"], config)
    artifact = {"workload_version": VERSION, "mode": "native_benchmark_full_record_workload",
                "split": report["split"], "evaluation_sha256": digest,
                "policy_sha256": hashlib.sha256(raw).hexdigest(), "binding": policy["binding"],
                "config": asdict(config), "clinical_alert_metrics_computed": False,
                "patient_day_exposure_computed": False, "labels_used_by_policy": False,
                "interpretation": "research_workload_not_clinical_alert_validation", **result}
    write_manifest(artifact, output)
    return {"split": report["split"], **result["aggregate"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--threshold", required=True, type=float)
    freeze.add_argument("--persistence", required=True, type=int)
    freeze.add_argument("--cooldown-hours", required=True, type=float)
    run = commands.add_parser("evaluate")
    run.add_argument("--policy", required=True, type=Path)
    for command in (freeze, run):
        command.add_argument("--evaluation", required=True, type=Path)
        command.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "freeze":
            result = freeze_policy(args.evaluation,
                                   AlertConfig(args.threshold, args.persistence, args.cooldown_hours), args.output)
        else:
            result = evaluate_workload(args.evaluation, args.policy, args.output)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Alert workload failed: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
