import unittest
from datetime import date

from risk_intel_radar.core import SourceError, collect
from risk_intel_radar.providers import (BLS_CPI, bls_cpi, bls_unemployment,
                                        boc_policy_rate, collect_extended, treasury_debt)

TODAY = date(2026, 12, 29)


def fixture(endpoint, params):
    if "bls.gov" in endpoint:
        series_id = endpoint.rsplit("/", 1)[-1]
        data = [{"year": "2026", "period": "M11", "value": "110"},
                {"year": "2026", "period": "M10", "value": "108"},
                {"year": "2025", "period": "M11", "value": "100"},
                {"year": "2025", "period": "M10", "value": "100"},
                {"year": "2026", "period": "M13", "value": "999"}]
        if series_id != BLS_CPI:
            data = [{"year": "2026", "period": "M11", "value": "4.0"},
                    {"year": "2026", "period": "M10", "value": "4.2"}]
        return {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"seriesID": series_id, "data": data}]}}
    if "treasury.gov" in endpoint:
        return {"data": [{"record_date": "2026-12-30", "tot_pub_debt_out_amt":"999"},
                         {"record_date": "2026-12-24", "tot_pub_debt_out_amt": "3000000000",
                          "debt_held_public_amt": "2000000000"},
                         {"record_date": "2026-12-23", "tot_pub_debt_out_amt": "2000000000",
                          "debt_held_public_amt": None}]}
    if "bankofcanada" in endpoint:
        return {"observations": [{"d": "2026-12-29", "V39079":{"v":"2.75"}},
                                 {"d": "2026-12-28", "V39079":{"v":"3.0"}},
                                 {"d": "2026-12-27", "V39079":{"v":None}}]}
    if "eurostat" in endpoint:
        dims = {k: v for k, v in params.items() if k not in {"lang", "lastTimePeriod"}}
        return {"version": "2.0", "class": "dataset", "source": "ESTAT",
                "id": [*dims, "time"], "size": [1] * len(dims) + [2],
                "dimension": {**{k: {"category": {"index": {v: 0}}} for k, v in dims.items()},
                              "time": {"category": {"index": {"2026-10": 0, "2026-11": 1}}}},
                "value": {"0": 5.0, "1": 5.1}}
    raise SourceError("offline fixture")


class ProviderTest(unittest.TestCase):
    def test_bls_cpi_calendar_yoy_and_ignore_annual_average(self):
        signals, errors = bls_cpi(TODAY, fixture)
        self.assertFalse(errors)
        level, yoy = signals
        self.assertEqual((level.period, level.value, level.change, level.change_unit),
                         ("2026-11", 110, 2, "index points"))
        self.assertAlmostEqual(yoy.value, 10)
        self.assertEqual(yoy.change, 2)
        self.assertEqual(yoy.change_unit, "percentage points")

    def test_bls_yoy_requires_latest_exact_year_ago(self):
        def missing(endpoint, params):
            result = fixture(endpoint, params)
            series = result["Results"]["series"][0]["data"]
            series[:] = [r for r in series if not (r["year"] == "2025" and r["period"] == "M11")]
            return result
        rows, errors = bls_cpi(TODAY, missing)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(errors), 1)

    def test_unemployment_difference_percentage_points(self):
        self.assertEqual(bls_unemployment(TODAY, fixture).change, -0.2)

    def test_conflicting_bls_month_rejected(self):
        def conflicting(endpoint, params):
            result = fixture(endpoint, params)
            result["Results"]["series"][0]["data"].append(
                {"year": "2026", "period": "M11", "value": "222"})
            return result
        with self.assertRaisesRegex(SourceError, "conflicting duplicate"):
            bls_cpi(TODAY, conflicting)

    def test_bad_bls_status(self):
        with self.assertRaises(SourceError):
            bls_cpi(TODAY, lambda *args: {"status": "REQUEST_NOT_PROCESSED"})

    def test_treasury_future_row_excluded_and_units(self):
        rows, missing = treasury_debt(TODAY, fixture)
        self.assertFalse(missing)
        self.assertEqual((rows[0].period, rows[0].value, rows[0].change, rows[0].unit),
                         ("2026-12-24", 3, 1, "USD billions"))
        self.assertIsNone(rows[1].change)

    def test_boc_overnight(self):
        self.assertEqual(boc_policy_rate(TODAY, fixture).change, -0.25)

    def test_partial_does_not_remove_other_signals(self):
        def partially_down(endpoint, params):
            if "treasury" in endpoint:
                raise SourceError("HTTP 503")
            return fixture(endpoint, params)
        rows, errors = collect_extended(TODAY, partially_down)
        self.assertEqual(len(rows), 6)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["source"], "US Treasury")

    def test_extended_collection_keeps_error_from_core(self):
        result = collect(["CHN"], "USD", ["CNY"], fetch=fixture, today=TODAY, extended=True)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["sources"]["extended"], "enabled")
        self.assertEqual(len(result["observations"]), 8)
