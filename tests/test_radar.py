import unittest
import json
from datetime import date
from unittest.mock import patch
from urllib.error import HTTPError

from risk_intel_radar.core import (SourceError, collect, exchange_rates, fred, get_json,
                                  number, summarize, world_bank)
from risk_intel_radar.report import html_report


TODAY = date(2026, 12, 29)


def wb_rows(country, indicator):
    return [{"countryiso3code": country, "indicator": {"id": indicator}, "date": year, "value": value}
            for year, value in [("2024", 5.0), ("2026", None), ("2025", 4.0)]]


def fixture(endpoint, params):
    if "worldbank" in endpoint:
        country, indicator = endpoint.split("/")[-3], endpoint.split("/")[-1]
        return [{"lastupdated": "2026-12-01"}, wb_rows(country, indicator)]
    if "frankfurter" in endpoint:
        return [{"base": "USD", "quote": "CNY", "date": day, "rate": value}
                for day, value in [("2026-12-28", 7.0), ("2026-12-29", 7.07)]]
    return {"observations": [{"date":"2026-11-01","value":"4.0"},{"date":"2026-10-01","value":"."},
                              {"date":"2026-09-01","value":"4.5"}]}


class RadarTest(unittest.TestCase):
    def test_world_bank_skips_null_and_sorts(self):
        s = world_bank("CHN", "NY.GDP.MKTP.KD.ZG", 2026, fixture)
        self.assertEqual((s.period, s.previous_period, s.value, s.change), ("2025", "2024", 4.0, -1.0))
        self.assertEqual(s.change_unit, "percentage points")

    def test_fx_change_and_missing(self):
        xs, missing = exchange_rates("USD", ["CNY", "EUR"], TODAY, fixture)
        self.assertEqual(missing, ["EUR"])
        self.assertEqual(xs[0].change, 1.0)

    def test_fred_skips_missing_and_redacts_key(self):
        x = fred("FEDFUNDS", "test-secret", TODAY, fixture)
        self.assertEqual(x.change, -0.5)
        self.assertNotIn("test-secret", x.source_url)

    def test_partial(self):
        data = collect(["CHN"], "USD", ["CNY", "EUR"], fetch=fixture, today=TODAY)
        self.assertEqual(data["status"], "partial")
        self.assertEqual(len(data["observations"]), 4)
        self.assertEqual(len(data["errors"]), 1)

    def test_complete_without_key(self):
        data = collect(["CHN"], "USD", ["CNY"], fetch=fixture, today=TODAY)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["sources"]["fred"], "not configured")

    def test_optional_fred(self):
        data = collect(["CHN"], "USD", ["CNY"], fred_key="test-key", fetch=fixture, today=TODAY)
        self.assertEqual(len(data["observations"]), 6)
        self.assertNotIn("test-key", str(data))

    def test_total_failure(self):
        def fail(*args):
            raise SourceError("timeout")
        data = collect(["CHN"], "USD", ["CNY"], fetch=fail, today=TODAY)
        self.assertEqual(data["status"], "unavailable")
        self.assertEqual(len(data["errors"]), 4)
        self.assertFalse(data["observations"])

    def test_invalid_number(self):
        for v in [None, True, "NaN", ".", float("inf"), 10 ** 1000]:
            self.assertIsNone(number(v))

    def test_single_observation_no_change(self):
        s = summarize("test", "metric", "USA", "%", [("2025", 4)], "https://example.com")
        self.assertIsNone(s.change)

    def test_conflicting_duplicate_period_rejected(self):
        with self.assertRaisesRegex(SourceError, "conflicting duplicate"):
            summarize("test", "metric", "USA", "%", [("2025", 2), ("2025", 3)],
                      "https://example.com")

    def test_identical_duplicate_period_is_safe(self):
        s = summarize("test", "metric", "USA", "%", [("2025", 2), ("2025", 2), ("2024", 1)],
                      "https://example.com")
        self.assertEqual(s.change, 1)

    def test_relative_change_overflow_does_not_break_report(self):
        def extreme(endpoint, params):
            if "frankfurter" in endpoint:
                return [{"base": "USD", "quote": "CNY", "date": day, "rate": value}
                        for day, value in [("2026-12-28", 1e-308), ("2026-12-29", 1e308)]]
            return fixture(endpoint, params)
        report = collect(["CHN"], "USD", ["CNY"], fetch=extreme, today=TODAY)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(len(report["observations"]), 3)
        self.assertIn("finite numeric range", report["errors"][0]["error"])
        json.dumps(report, allow_nan=False)

    def test_absolute_change_overflow_rejected(self):
        with self.assertRaisesRegex(SourceError, "finite numeric range"):
            summarize("test", "metric", "USA", "%", [("2025", 1e308), ("2024", -1e308)],
                      "https://example.com")

    def test_wrong_country_rejected(self):
        with self.assertRaises(SourceError):
            world_bank("CHN", "NY.GDP.MKTP.KD.ZG", 2026,
                       lambda *a: [{}, wb_rows("USA", "NY.GDP.MKTP.KD.ZG")])

    def test_secret_not_in_http_error(self):
        with patch("risk_intel_radar.core.urlopen",
                   side_effect=HTTPError("https://example.com/?api_key=secret", 403, "Denied", {}, None)):
            with self.assertRaisesRegex(SourceError, "^HTTP 403$"):
                get_json("https://example.com/", {"api_key": "secret"})

    def test_html_escapes_text(self):
        data = collect(["CHN"], "USD", ["CNY"], fetch=fixture, today=TODAY)
        data["observations"][0]["indicator"] = "<script>alert('x')</script>"
        html = html_report(data)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("Data status: ok", html)


if __name__ == "__main__":
    unittest.main()
