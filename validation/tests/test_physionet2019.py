"""Synthetic inputs only; these tests provide no clinical evidence."""

import tempfile
import unittest
import json
import subprocess
import sys
from pathlib import Path

from validation.physionet2019 import (
    FEATURES, HEADER, build_manifest, cohort_exclusion, read_record,
    split_for, write_manifest,
)


def fixture(path, rows):
    lines = ["|".join(HEADER)]
    for updates in rows:
        row = dict.fromkeys(HEADER, "NaN")
        row.update(Age=50, ICULOS=1, SepsisLabel=0)
        row.update(updates)
        lines.append("|".join(str(row[field]) for field in HEADER))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class AdapterTests(unittest.TestCase):
    def test_manifest_serialization_uses_platform_independent_newlines(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "manifest.json"
            payload = {"records": [{"site": "A", "record_id": "example"}]}
            write_manifest(payload, path)
            self.assertEqual(path.read_bytes(),
                             (json.dumps(payload, indent=2, allow_nan=False) + "\n").encode("utf-8"))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "sample.psv"

    def test_preserves_missingness_and_separates_labels(self):
        fixture(self.path, [{}, {"ICULOS": 2, "HR": 90, "SepsisLabel": 1}])
        record = read_record(self.path, "A")
        self.assertEqual(record.labels, (0, 1))
        self.assertEqual(len(record.observations[0].values), 40)
        self.assertNotIn("SepsisLabel", FEATURES)
        self.assertIsNone(record.observations[0].values[0])
        self.assertEqual(record.observations[1].values[0], 90)

    def test_positive_at_entry_is_kept_without_onset_inference(self):
        fixture(self.path, [{"SepsisLabel": 1}])
        record = read_record(self.path, "A")
        self.assertEqual(record.labels, (1,))
        self.assertIsNone(cohort_exclusion(record))
        self.assertFalse(hasattr(record, "onset"))

    def test_invalid_values(self):
        for update in [{"HR": "inf"}, {"HR": "bad"}, {"SepsisLabel": "NaN"},
                       {"SepsisLabel": 2}, {"ICULOS": "NaN"}, {"ICULOS": 1.5},
                       {"ICULOS": 0}]:
            with self.subTest(update=update):
                fixture(self.path, [update])
                with self.assertRaises(ValueError):
                    read_record(self.path, "A")

    def test_chronology_label_and_age_consistency(self):
        for rows in [[{}, {"ICULOS": 3}], [{}, {"ICULOS": 1}],
                     [{"SepsisLabel": 1}, {"ICULOS": 2}],
                     [{}, {"ICULOS": 2, "Age": 60}]]:
            with self.subTest(rows=rows):
                fixture(self.path, rows)
                with self.assertRaises(ValueError):
                    read_record(self.path, "A")

    def test_header_width_and_empty_records(self):
        for text in ["", "HR|SepsisLabel\n80|0\n", "|".join(HEADER) + "\n",
                     "|".join(HEADER) + "\n1|2\n"]:
            self.path.write_text(text)
            with self.assertRaises(ValueError):
                read_record(self.path, "A")

    def test_adult_cohort_and_no_age_backfill(self):
        for age, reason in [(17, "under_18"), ("NaN", "unknown_age"), (18, None),
                            (100, None)]:
            fixture(self.path, [{"Age": age}])
            self.assertEqual(cohort_exclusion(read_record(self.path, "A")), reason)
        fixture(self.path, [{"Age": "NaN"}, {"ICULOS": 2}])
        record = read_record(self.path, "A")
        self.assertIsNone(record.observations[0].values[FEATURES.index("Age")])

    def sites(self):
        a, b = self.root / "A", self.root / "B"
        a.mkdir()
        b.mkdir()
        fixture(a / "a.psv", [{"HR": 80}])
        fixture(b / "b.psv", [{"HR": 81}])
        return a, b

    def test_manifest_determinism_holdout_and_inventory(self):
        a, b = self.sites()
        first = build_manifest(a, b)
        self.assertEqual(first, build_manifest(a, b))
        self.assertEqual(first["records"][1]["split"], "external_test")
        fixture(a / "c.psv", [{"HR": 82}])
        second = build_manifest(a, b)
        self.assertEqual(first["records"][0]["split"], second["records"][0]["split"])
        self.assertNotEqual(first["inventory_sha256"], second["inventory_sha256"])
        self.assertFalse(first["person_identity_verified"])
        self.assertNotIn("labels", first["records"][0])

    def test_duplicate_normalized_content_rejected(self):
        a, b = self.sites()
        duplicate = (a / "a.psv").read_text().replace("80", "80.0")
        (b / "duplicate.psv").write_text(duplicate)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_manifest(a, b)

    def test_missing_and_overlapping_sites(self):
        a, b = self.sites()
        for left, right in [(a, a), (self.root, a), (a, b / "missing")]:
            with self.subTest(left=left, right=right):
                with self.assertRaises(ValueError):
                    build_manifest(left, right)

    def test_exclusions_recorded_and_empty_site_cohort_rejected(self):
        a, b = self.sites()
        fixture(a / "excluded.psv", [{"Age": 17}])
        self.assertEqual(build_manifest(a, b)["excluded_by_site_reason"], {"A:under_18": 1})
        fixture(b / "b.psv", [{"Age": "NaN"}])
        with self.assertRaisesRegex(ValueError, "adult cohort"):
            build_manifest(a, b)

    def test_manifest_cannot_overwrite(self):
        a, b = self.sites()
        output = self.root / "private" / "manifest.json"
        write_manifest(build_manifest(a, b), output)
        before = output.read_bytes()
        with self.assertRaises(FileExistsError):
            write_manifest({}, output)
        self.assertEqual(output.read_bytes(), before)

    def test_invalid_site_rejected(self):
        fixture(self.path, [{}])
        with self.assertRaises(ValueError):
            read_record(self.path, "Unit1")
        with self.assertRaises(ValueError):
            split_for("unknown", "id", "seed")

    def test_cli_success_and_no_overwrite(self):
        a, b = self.sites()
        output = self.root / "manifest.json"
        command = [sys.executable, "-m", "validation.physionet2019",
                   "--site-a", str(a), "--site-b", str(b), "--output", str(output)]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["included"]["external_test"], 1)
        self.assertEqual(json.loads(output.read_text())["mode"], "native_benchmark")
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("never overwritten", result.stderr)

    def test_cli_failure_does_not_write_partial_manifest(self):
        a, b = self.sites()
        (b / "b.psv").write_text("invalid")
        output = self.root / "manifest.json"
        result = subprocess.run(
            [sys.executable, "-m", "validation.physionet2019", "--site-a", str(a),
             "--site-b", str(b), "--output", str(output)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
