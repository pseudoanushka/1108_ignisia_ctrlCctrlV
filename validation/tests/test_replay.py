"""Research semantics tests with synthetic data, not clinical evidence."""

import json
import math
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from validation.physionet2019 import FEATURES, HEADER, ObservationRow, build_manifest, read_record, write_manifest
from validation.replay import CausalFeatureExtractor, FeatureConfig, export_features, feature_names, replay


def row(hour, **changes):
    fields = dict.fromkeys(FEATURES)
    fields["ICULOS"] = hour
    fields.update(changes)
    return ObservationRow(hour, tuple(fields[key] for key in FEATURES))


def fixture(path, heart_rate):
    lines = ["|".join(HEADER)]
    for hour in (1, 2):
        fields = dict.fromkeys(HEADER, "NaN")
        fields.update(ICULOS=hour, Age=50, HR=heart_rate, SepsisLabel=hour - 1)
        lines.append("|".join(str(fields[key]) for key in HEADER))
    path.write_text("\n".join(lines) + "\n")


class FeatureTests(unittest.TestCase):
    def mapping(self, rows, config=FeatureConfig()):
        return [dict(zip(feature_names(config), s.values)) for s in replay(rows, config)]

    def test_schema_unique_and_versioned(self):
        config = FeatureConfig()
        self.assertEqual(len(feature_names(config)), 522)
        self.assertEqual(len(set(feature_names(config))), 522)
        self.assertNotEqual(config.sha256, FeatureConfig((3,)).sha256)
        for invalid in [(), (0,), (2, 1), (2, 2), (1.5,), (True,), [6, 24]]:
            with self.assertRaises(ValueError):
                FeatureConfig(invalid)

    def test_prefix_invariance_future_mutation_and_truncation(self):
        rows = [row(1, HR=70), row(2), row(3, HR=90), row(4, HR=120)]
        expected = list(replay(rows[:2]))
        self.assertEqual(list(replay(rows))[:2], expected)
        changed = rows[:2] + [row(3, HR=999), row(4, HR=-999)]
        self.assertEqual(list(replay(changed))[:2], expected)

    def test_no_future_consumption(self):
        def stream():
            yield row(1, HR=80)
            raise AssertionError("future row consumed too early")
        iterator = replay(stream())
        self.assertEqual(next(iterator).hour, 1)

    def test_exact_window_statistics(self):
        config = FeatureConfig((2,))
        data = self.mapping([row(1, HR=10), row(2, HR=20), row(3, HR=30)], config)
        last = data[-1]
        self.assertEqual(last["HR.w2h.count"], 2)
        self.assertEqual(last["HR.w2h.mean"], 25)
        self.assertEqual(last["HR.w2h.std"], 5)
        self.assertEqual(last["HR.w2h.slope"], 10)
        self.assertEqual(last["HR.w2h.min"], 20)
        self.assertEqual(last["HR.w2h.max"], 30)

    def test_sparse_slope_uses_elapsed_hours(self):
        data = self.mapping([row(1, HR=10), row(2), row(3, HR=30)])[-1]
        self.assertEqual(data["HR.w6h.count"], 2)
        self.assertEqual(data["HR.w6h.slope"], 10)

    def test_missingness_and_history_age_without_freshness_claim(self):
        data = self.mapping([row(1, HR=80), row(2), row(3)], FeatureConfig((2,)))
        last = data[-1]
        self.assertEqual(last["HR.last"], 80)
        self.assertEqual(last["HR.age_hours"], 2)
        self.assertEqual(last["HR.observed_now"], 0)
        self.assertEqual(last["HR.w2h.count"], 0)
        self.assertIsNone(last["HR.w2h.mean"])
        self.assertIsNone(last["Temp.last"])
        self.assertIsNone(last["Temp.age_hours"])
        self.assertEqual(data[0]["HR.w2h.std"], 0)
        self.assertIsNone(data[0]["HR.w2h.slope"])

    def test_context_never_backfilled_or_forward_filled(self):
        data = self.mapping([row(1), row(2, Age=50), row(3)])
        self.assertIsNone(data[0]["Age.current"])
        self.assertEqual(data[1]["Age.current"], 50)
        self.assertIsNone(data[2]["Age.current"])
        self.assertEqual(data[2]["Age.missing"], 1)

    def test_encounter_isolation(self):
        list(replay([row(1, HR=99)]))
        self.assertIsNone(self.mapping([row(1)])[0]["HR.last"])

    def test_invalid_rows_do_not_advance_state(self):
        extractor = CausalFeatureExtractor()
        extractor.update(row(1, HR=80))
        for invalid in [row(3), row(1), row(2, HR=float("nan")), row(2, HR=float("inf")),
                        row(2, HR="80"), ObservationRow(2, (1,)),
                        ObservationRow(2, row(1).values), row(0), row(2.5)]:
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    extractor.update(invalid)
        self.assertEqual(extractor.update(row(2)).hour, 2)

    def test_overflow_fails_without_poisoning_state(self):
        extractor = CausalFeatureExtractor()
        extractor.update(row(1, HR=1e308))
        with self.assertRaises(ValueError):
            extractor.update(row(2, HR=-1e308))
        snapshot = extractor.update(row(2, HR=1e308))
        self.assertTrue(all(v is None or math.isfinite(v) for v in snapshot.values))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a, self.b = self.root / "A", self.root / "B"
        self.a.mkdir()
        self.b.mkdir()
        fixture(self.a / "a.psv", 80)
        fixture(self.b / "b.psv", 90)
        self.manifest = build_manifest(self.a, self.b)
        self.manifest_path = self.root / "manifest.json"
        write_manifest(self.manifest, self.manifest_path)
        self.output = self.root / "features.jsonl"

    def export(self, split="external_test"):
        return export_features(self.manifest_path, self.a, self.b, split, self.output)

    def test_label_invariance(self):
        record = read_record(self.a / "a.psv", "A")
        changed = replace(record, labels=(1, 1))
        self.assertEqual(list(replay(record.observations)), list(replay(changed.observations)))

    def test_export_metadata_and_no_label_features(self):
        self.assertEqual(self.export()["snapshots"], 2)
        lines = [json.loads(line) for line in self.output.read_text().splitlines()]
        self.assertEqual(lines[0]["split"], "external_test")
        self.assertEqual(len(lines[0]["feature_names"]), 522)
        self.assertEqual(len(lines[1]["values"]), 522)
        self.assertNotIn("SepsisLabel", self.output.read_text())
        self.assertEqual(lines[1]["record_id"], "b")
        before = self.output.read_bytes()
        with self.assertRaisesRegex(ValueError, "never overwritten"):
            self.export()
        self.assertEqual(before, self.output.read_bytes())

    def test_unselected_site_files_not_opened(self):
        (self.b / "b.psv").write_text("unreadable benchmark")
        split = self.manifest["records"][0]["split"]
        self.assertEqual(self.export(split)["records"], 1)

    def test_source_tampering_fails_without_partial_output(self):
        fixture(self.b / "b.psv", 91)
        with self.assertRaisesRegex(ValueError, "frozen manifest"):
            self.export()
        self.assertFalse(self.output.exists())

    def test_bad_manifests(self):
        original = json.dumps(self.manifest)
        for mutation in ("path", "split", "duplicate", "version", "rows", "hash"):
            manifest = json.loads(original)
            entry = manifest["records"][1]
            if mutation == "path":
                entry["record_id"] = "../outside"
            elif mutation == "split":
                entry["split"] = "train"
            elif mutation == "duplicate":
                manifest["records"].append(dict(entry))
            elif mutation == "version":
                manifest["adapter_version"] = "unsupported"
            elif mutation == "rows":
                entry["rows"] = 3
            else:
                entry["sha256"] = "bad"
            self.manifest_path.write_text(json.dumps(manifest))
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    self.export()
                self.assertFalse(self.output.exists())

    def test_cli_export(self):
        result = subprocess.run([sys.executable, "-m", "validation.replay",
            "--manifest", str(self.manifest_path), "--site-a", str(self.a),
            "--site-b", str(self.b), "--split", "external_test", "--output", str(self.output)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["snapshots"], 2)


if __name__ == "__main__":
    unittest.main()
