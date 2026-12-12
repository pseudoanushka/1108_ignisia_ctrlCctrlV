import tempfile
import unittest
from pathlib import Path

from validation.audit import audit
from validation.physionet2019 import HEADER


def fixture(path, age=50):
    rows = [dict.fromkeys(HEADER, "NaN"), dict.fromkeys(HEADER, "NaN")]
    rows[0].update(Age=age, ICULOS=1, SepsisLabel=0)
    rows[1].update(Age=age, ICULOS=2, HR=90, SepsisLabel=1)
    path.write_text("|".join(HEADER) + "\n" + "\n".join(
        "|".join(str(row[field]) for field in HEADER) for row in rows) + "\n", encoding="utf-8")


class AuditTests(unittest.TestCase):
    def test_report_is_aggregate_and_counts_labels(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "A").mkdir(); (root / "B").mkdir()
            fixture(root / "A" / "a.psv"); fixture(root / "B" / "b.psv")
            report = audit(root / "A", root / "B")
            self.assertEqual(report["sites"][0]["positive_rows"], 1)
            self.assertEqual(report["sites"][1]["positive_records"], 1)
            self.assertNotIn("record_id", report["sites"][0])

    def test_invalid_file_is_reported_without_patient_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root / "A").mkdir(); (root / "B").mkdir()
            fixture(root / "A" / "a.psv"); fixture(root / "B" / "b.psv")
            (root / "A" / "bad.psv").write_text("not a PSV\n", encoding="utf-8")
            report = audit(root / "A", root / "B")
            site = report["sites"][0]
            self.assertEqual(site["invalid_records"], 1)
            self.assertEqual(site["errors"][0]["file"], "bad.psv")


if __name__ == "__main__":
    unittest.main()
