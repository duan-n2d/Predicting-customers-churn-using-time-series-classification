import csv
import io
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from datetime import date
from temporal_audit import FIELDS, audit, day


class TemporalAuditTests(unittest.TestCase):
    train = ["synthetic-a", "train", "2026-01-01", "2026-01-15",
             "2026-01-15", "2026-01-22", "2026-01-23"]
    test = ["synthetic-a", "test", "2026-01-08", "2026-02-01",
            "2026-02-01", "2026-02-08", "2026-02-09"]

    def run_rows(self, *rows, header=FIELDS, cutoff="2026-02-10"):
        f = io.StringIO()
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
        f.seek(0)
        return audit(f, day(cutoff))

    def test_valid_same_customer_different_time(self):
        r = self.run_rows(self.train, self.test)
        self.assertTrue(r["passed"])
        self.assertEqual((r["train_rows"], r["test_rows"]), (1, 1))

    def test_future_feature(self):
        row = self.train.copy()
        row[3] = "2026-01-16"
        self.assertIn("invalid_temporal_order", self.run_rows(row, self.test)["errors"])

    def test_train_label_overlaps_test(self):
        row = self.train.copy()
        row[6] = "2026-02-01"
        self.assertIn("train_label_not_known_before_test", self.run_rows(row, self.test)["errors"])

    def test_test_label_not_mature(self):
        self.assertIn("label_not_available_at_evaluation",
                      self.run_rows(self.train, self.test, cutoff="2026-02-09")["errors"])

    def test_label_available_before_window_end(self):
        row = self.test.copy()
        row[6] = "2026-02-07"
        self.assertIn("invalid_temporal_order", self.run_rows(self.train, row)["errors"])

    def test_duplicate(self):
        self.assertIn("duplicate_customer_prediction",
                      self.run_rows(self.train, self.test, self.test)["errors"])

    def test_missing_test(self):
        self.assertIn("missing_train_or_test", self.run_rows(self.train)["errors"])

    def test_bad_header(self):
        self.assertIn("invalid_header", self.run_rows(self.train, header=FIELDS[::-1])["errors"])

    def test_bad_date(self):
        row = self.test.copy()
        row[4] = "20260201"
        self.assertIn("invalid_date", self.run_rows(self.train, row)["errors"])

    def test_unknown_split(self):
        row = self.test.copy()
        row[1] = "validation"
        self.assertIn("invalid_split", self.run_rows(self.train, row)["errors"])

    def test_missing_extra_fields(self):
        self.assertIn("invalid_row", self.run_rows(self.train, self.test[:-1])["errors"])
        self.assertIn("invalid_row", self.run_rows(self.train, self.test + ["extra"])["errors"])

    def test_examples_do_not_reveal_id(self):
        row = self.test.copy()
        row[0] = "PRIVATE_EXAMPLE"
        row[4] = "bad"
        self.assertNotIn("PRIVATE_EXAMPLE", str(self.run_rows(self.train, row)))

    def test_cli_integrity(self):
        script = Path(__file__).with_name("temporal_audit.py")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "case.csv"
            args = [sys.executable, "-B", str(script), str(path),
                    "--evaluation-as-of", "2026-02-10"]
            def cli():
                return subprocess.run(args, capture_output=True, text=True, timeout=10)
            self.assertEqual(cli().returncode, 2)
            f = io.StringIO()
            writer = csv.writer(f)
            writer.writerow(FIELDS)
            writer.writerows([self.train, self.test])
            path.write_text(f.getvalue(), encoding="utf-8")
            self.assertEqual(cli().returncode, 0)
            path.write_text(f.getvalue() + f.getvalue().splitlines()[2] + "\n", encoding="utf-8")
            r = cli()
            self.assertEqual(r.returncode, 1)
            self.assertIn("duplicate_customer_prediction", r.stdout)
            path.write_text(f.getvalue() + '"unterminated', encoding="utf-8")
            r = cli()
            self.assertEqual(r.returncode, 2)
            self.assertIn("unreadable_manifest", r.stdout)


if __name__ == "__main__":
    unittest.main()
