from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr
from io import StringIO

from risk_intel_radar.__main__ import main
from risk_intel_radar.demo import demo_report
from risk_intel_radar.report import html_report
from risk_intel_radar.snapshot import SnapshotError, compare_snapshots, load_snapshot


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.before = demo_report("baseline")
        self.after = demo_report()

    def row(self, kind):
        return next(r for r in compare_snapshots(self.before, self.after)["series"] if r["kind"] == kind)

    def test_demo_deterministic_and_labeled(self):
        self.assertEqual(self.after, demo_report())
        self.assertEqual(self.after["data_mode"], "synthetic")
        self.assertIn("SYNTHETIC DEMO", html_report(self.after))

    def test_expected_comparison_counts(self):
        self.assertEqual(compare_snapshots(self.before, self.after)["counts"],
                         {"new_period":1, "revised":1, "unchanged":1, "older_period":0,
                          "new_series":1, "missing_series":1})

    def test_revised_percentage_points(self):
        row = self.row("revised")
        self.assertEqual((row["delta"], row["delta_unit"]), (.2, "percentage points"))

    def test_new_period_absolute_fx_delta(self):
        row = self.row("new_period")
        self.assertEqual((row["delta"], row["delta_unit"]), (.05, "BBB per AAA"))

    def test_missing_and_new_are_not_zero(self):
        missing, new = self.row("missing_series"), self.row("new_series")
        self.assertIsNone(missing["after_value"])
        self.assertIsNone(missing["delta"])
        self.assertIsNone(new["before_value"])
        self.assertIsNone(new["delta"])

    def test_older_period_no_delta(self):
        self.after["observations"][0]["period"] = "2023"
        row = self.row("older_period")
        self.assertIsNone(row["delta"])

    def test_unavailable_snapshot(self):
        self.after["status"] = "unavailable"
        self.after["observations"] = []
        result = compare_snapshots(self.before, self.after)
        self.assertEqual(result["counts"]["missing_series"], 4)
        self.assertTrue(all(r["delta"] is None for r in result["series"]))

    def test_mixed_live_and_synthetic_rejected(self):
        self.before.pop("data_mode")
        with self.assertRaisesRegex(SnapshotError, "synthetic and live"):
            compare_snapshots(self.before, self.after)

    def test_old_live_schema_compatible(self):
        self.before.pop("data_mode")
        self.after["data_mode"] = "live"
        self.assertEqual(compare_snapshots(self.before, self.after)["counts"]["new_period"], 1)

    def test_reverse_chronology_rejected(self):
        with self.assertRaisesRegex(SnapshotError, "must not be newer"):
            compare_snapshots(self.after, self.before)

    def test_duplicate_series_rejected(self):
        self.before["observations"].append(deepcopy(self.before["observations"][0]))
        with self.assertRaisesRegex(SnapshotError, "duplicate series"):
            compare_snapshots(self.before, self.after)

    def test_changed_unit_not_compared(self):
        self.after["observations"][0]["unit"] = "index"
        counts = compare_snapshots(self.before, self.after)["counts"]
        self.assertEqual(counts["revised"], 0)
        self.assertEqual(counts["new_series"], 2)

    def test_frequency_mismatch_rejected(self):
        self.after["observations"][0]["period"] = "2024-01"
        with self.assertRaisesRegex(SnapshotError, "frequency"):
            compare_snapshots(self.before, self.after)

    def test_nonfinite_rejected(self):
        self.after["observations"][0]["value"] = float("nan")
        with self.assertRaisesRegex(SnapshotError, "value"):
            compare_snapshots(self.before, self.after)

    def test_overflow_delta_rejected(self):
        self.before["observations"][0]["value"] = -1e308
        self.after["observations"][0]["value"] = 1e308
        with self.assertRaisesRegex(SnapshotError, "finite numeric range"):
            compare_snapshots(self.before, self.after)

    def test_html_escapes_comparison_fields(self):
        self.before["observations"][0]["indicator"] = "<script>alert(1)</script>"
        self.after["comparison"] = compare_snapshots(self.before, self.after)
        html = html_report(self.after)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)

    def test_json_duplicate_field_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "bad.json"
            p.write_text('{"schema_version":"1.0","schema_version":"2.0"}')
            with self.assertRaisesRegex(SnapshotError, "duplicate JSON"):
                load_snapshot(p)

    def test_cli_demo_comparison_offline(self):
        with tempfile.TemporaryDirectory() as directory, patch(
                "risk_intel_radar.__main__.collect", side_effect=AssertionError("network called")):
            baseline = Path(directory) / "before.json"
            result = Path(directory) / "report.json"
            html = Path(directory) / "report.html"
            self.assertEqual(main(["--demo", "baseline", "--out", str(baseline)]), 0)
            self.assertEqual(main(["--demo", "--compare", str(baseline),
                                   "--out", str(result), "--html", str(html)]), 0)
            data = json.loads(result.read_text())
            self.assertEqual(data["comparison"]["counts"]["revised"], 1)
            self.assertIn("Snapshot changes", html.read_text())

    def test_cli_does_not_overwrite_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            baseline = Path(directory) / "baseline.json"
            baseline.write_text(json.dumps(self.before))
            original = baseline.read_bytes()
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(["--demo", "--compare", str(baseline), "--out", str(baseline)])
            self.assertEqual(baseline.read_bytes(), original)

    def test_cli_rejects_same_output_path(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(["--demo", "--out", str(output), "--html", str(output)])
            self.assertFalse(output.exists())

    def test_cli_rejects_mixed_baseline_before_network(self):
        with tempfile.TemporaryDirectory() as directory, patch(
                "risk_intel_radar.__main__.collect", side_effect=AssertionError("network called")):
            baseline = Path(directory) / "baseline.json"
            baseline.write_text(json.dumps(self.before))
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                main(["--compare", str(baseline)])
            self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
