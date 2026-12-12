"""Consolidate previously recorded A-tune alert-policy experiments.

This module intentionally reads result artifacts only; it does not replay alerts or
change model, calibration, utility, or state-machine implementations.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def load_results(paths: list[Path]) -> list[dict]:
    rows: dict[tuple[float, int, float], dict] = {}
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for item in payload["results"]:
            key = (float(item["threshold"]), int(item["persistence"]), float(item["cooldown_hours"]))
            delivered = item["delivered_utility"]
            utility = delivered["normalized_utility"] if isinstance(delivered, dict) else delivered
            raw = item["raw_threshold_utility"]
            raw = raw["normalized_utility"] if isinstance(raw, dict) else raw
            row = {
                "threshold": key[0], "persistence": key[1], "cooldown_hours": key[2],
                "delivered_utility": utility, "raw_threshold_utility": raw,
                "delivered_alerts": item["delivered_alerts"],
                "alerts_per_1000": item.get("alerts_per_1000_opportunities", item.get("alerts_per_1000_hourly_opportunities")),
                "unique_alerted_records": item["unique_alerted_records"],
                "alerted_record_percentage": item["alerted_record_percentage"],
                "repeat_deliveries": item["repeat_deliveries"],
                "repeat_delivery_percentage": item.get("repeat_delivery_percentage", 100 * item["repeat_deliveries"] / item["delivered_alerts"]),
                "cooldown_suppressed_opportunities": item.get("cooldown_suppressed_opportunities"),
            }
            if key in rows:
                prior = rows[key]
                invariant = ("delivered_utility", "raw_threshold_utility", "delivered_alerts", "unique_alerted_records", "repeat_deliveries")
                if any(abs(float(prior[k]) - float(row[k])) > 1e-12 for k in invariant):
                    raise ValueError(f"Conflicting duplicate configuration {key}: {path}")
                # Independent reports omit different workload fields; retain the richest row.
                for field, value in row.items():
                    if prior.get(field) is None and value is not None:
                        prior[field] = value
            else:
                rows[key] = row
    return list(rows.values())


def pareto(rows: list[dict], x: str = "delivered_alerts") -> list[dict]:
    # Maximize utility, minimize x. Equal points are retained once.
    frontier = []
    for row in rows:
        dominated = any(other["delivered_utility"] >= row["delivered_utility"] and other[x] <= row[x]
                        and (other["delivered_utility"] > row["delivered_utility"] or other[x] < row[x])
                        for other in rows)
        if not dominated:
            frontier.append(row)
    return sorted(frontier, key=lambda r: (r[x], -r["delivered_utility"]))


def write_csv(path: Path, rows: list[dict]) -> None:
    fields = list(rows[0])
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.data_dir / name for name in ("a_tune_pareto_v01.json", "a_tune_persistence_v01.json", "a_tune_cooldown_v01.json", "a_tune_interactions_v01.json")]
    rows = sorted(load_results(paths), key=lambda r: (r["delivered_alerts"], -r["delivered_utility"]))
    baseline = next(r for r in rows if (r["threshold"], r["persistence"], r["cooldown_hours"]) == (0.05, 1, 6.0))
    for row in rows:
        row["utility_retained_vs_baseline_percent"] = 100 * row["delivered_utility"] / baseline["delivered_utility"]
        row["status"] = "non-dominated" if row in pareto(rows) else "dominated"
    frontier = pareto(rows)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(args.out_dir / "a_tune_unified_v01.csv", rows)
    write_csv(args.out_dir / "a_tune_pareto_frontier_v01.csv", frontier)
    (args.out_dir / "a_tune_unified_v01.json").write_text(json.dumps({"baseline": baseline, "results": rows, "frontier": frontier}, indent=2), encoding="utf-8")
    try:
        import matplotlib.pyplot as plt
        for x, name, xlabel in (("delivered_alerts", "utility_vs_delivered_alerts", "Delivered alerts"), ("unique_alerted_records", "utility_vs_unique_records", "Unique alerted records")):
            fig, ax = plt.subplots(figsize=(7, 5))
            dominated = [r for r in rows if r["status"] == "dominated"]
            nondom = [r for r in rows if r["status"] == "non-dominated"]
            ax.scatter([r[x] for r in dominated], [r["delivered_utility"] for r in dominated], label="Dominated", alpha=.65)
            ax.scatter([r[x] for r in nondom], [r["delivered_utility"] for r in nondom], label="Non-dominated", marker="D", s=45)
            ax.set_xlabel(xlabel); ax.set_ylabel("Delivered-alert utility"); ax.grid(alpha=.25); ax.legend(); fig.tight_layout()
            fig.savefig(args.out_dir / f"{name}.png", dpi=180); plt.close(fig)
    except ImportError:
        pass
    print(json.dumps({"configurations": len(rows), "frontier": len(frontier), "frontier_configs": [f"{r['threshold']:.3g}/{r['persistence']}/{r['cooldown_hours']:.0f}" for r in frontier]}, indent=2))


if __name__ == "__main__":
    main()
