"""Aggregate, privacy-preserving audit of the public PhysioNet records."""

import argparse
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

from validation.physionet2019 import FEATURES, SOURCE, VERSION, cohort_exclusion, read_record


def _finite_summary(values):
    if not values:
        return {"count": 0}
    return {"count": len(values), "min": min(values), "median": statistics.median(values),
            "max": max(values)}


def audit_site(root: Path, site: str) -> dict:
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"site {site}: input directory does not exist")
    paths = sorted(root.glob("*.psv"))
    if not paths:
        raise ValueError(f"site {site}: no direct PSV files found")
    records = rows = positive_rows = positive_records = 0
    excluded = Counter()
    hours, ages, first_positive = [], [], []
    missing = Counter()
    errors = []
    content_hashes = Counter()
    for path in paths:
        try:
            record = read_record(path, site)
        except ValueError as error:
            errors.append({"file": path.name, "error": str(error)})
            continue
        records += 1
        content_hashes[record.content_sha256] += 1
        rows += len(record.observations)
        positives = sum(record.labels)
        positive_rows += positives
        positive_records += int(positives > 0)
        if positives:
            first_positive.append(record.observations[record.labels.index(1)].hour)
        hours.append(len(record.observations))
        age_index = FEATURES.index("Age")
        age = next((row.values[age_index] for row in record.observations
                    if row.values[age_index] is not None), None)
        if age is not None:
            ages.append(age)
        exclusion = cohort_exclusion(record)
        if exclusion:
            excluded[exclusion] += 1
        for observation in record.observations:
            for feature, value in zip(FEATURES, observation.values):
                missing[feature] += int(value is None)
    duplicate_groups = sum(count > 1 for count in content_hashes.values())
    return {
        "site": site, "root_name": root.name, "files": len(paths),
        "valid_records": records, "invalid_records": len(errors), "errors": errors,
        "rows": rows, "record_hours": _finite_summary(hours),
        "positive_rows": positive_rows, "positive_records": positive_records,
        "first_positive_hour": _finite_summary(first_positive),
        "age": _finite_summary(ages), "excluded_by_cohort_reason": dict(excluded),
        "duplicate_normalized_content_groups": duplicate_groups,
        "missing_values_by_feature": dict(missing),
    }


def audit(site_a: Path, site_b: Path, seed: str = "jeevan-v1") -> dict:
    sites = [audit_site(site_a, "A"), audit_site(site_b, "B")]
    inventory = {site["site"]: {"files": site["files"], "valid": site["valid_records"]}
                for site in sites}
    payload = {"audit_version": "0.1.0", "adapter_version": VERSION, "source": SOURCE,
               "dataset_version": "1.0.0", "seed": seed,
               "clinical_onset_inferred": False, "availability_timestamps_known": False,
               "inventory_sha256": hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest(),
               "sites": sites}
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-a", required=True, type=Path)
    parser.add_argument("--site-b", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = audit(args.site_a, args.site_b)
        if args.output.exists():
            raise ValueError("output exists; audit reports are never overwritten")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(2, f"Audit failed: {error}\n")
    print(json.dumps({site["site"]: {"valid": site["valid_records"], "invalid": site["invalid_records"]}
                     for site in report["sites"]}))


if __name__ == "__main__":
    main()
