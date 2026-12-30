import unittest
from dataclasses import asdict
from datetime import date

from risk_intel_radar.core import SourceError
from risk_intel_radar.eurostat import eu_hicp, eu_unemployment
from risk_intel_radar.providers import collect_extended
from risk_intel_radar.report import html_report
from test_providers import fixture

TODAY = date(2026, 12, 29)


def data(endpoint, params):
    filters = {k: v for k, v in params.items() if k not in {"lang", "lastTimePeriod"}}
    return {"version": "2.0", "class": "dataset", "source": "ESTAT",
            "id": ["time", *filters], "size": [5] + [1] * len(filters),
            "dimension": {
                "time": {"category": {"index": {
                    "2026-09": 2, "2026-11": 0, "2026-10": 1, "2026-12": 3, "2027-01": 4}}},
                **{k: {"category": {"index": [v]}} for k, v in filters.items()}},
            "updated": "synthetic-update", "value": {"0": 6.1, "1": 6.0, "4": 99},
            "status": {"0": "p", "1": "e"}}


class EurostatTest(unittest.TestCase):
    def test_sparse_values_dates_and_flags(self):
        s = eu_unemployment(TODAY, data)
        self.assertEqual((s.period, s.previous_period, s.value, s.change),
                         ("2026-11", "2026-10", 6.1, 0.1))
        self.assertEqual((s.observation_status, s.previous_observation_status), ("p", "e"))
        self.assertEqual(s.source_updated, "synthetic-update")
        self.assertIn("geo=EU27_2020", s.source_url)

    def test_html_preserves_and_escapes_source_flags(self):
        s = eu_unemployment(TODAY, data)
        item = asdict(s)
        item["observation_status"] = "<p>"
        html = html_report({"observations": [item], "errors": [], "status": "ok",
                            "retrieved_at_utc": "synthetic", "sources": {"fred": "not configured"}})
        self.assertIn("&lt;p&gt;", html)
        self.assertIn("<th>Prior flag</th>", html)
        self.assertIn("European Commission, Eurostat", html)

    def test_correct_current_hicp_dataset_and_unit(self):
        def fetch(endpoint, params):
            self.assertTrue(endpoint.endswith("/teicp000"))
            self.assertEqual(params["unit"], "PCH_M12")
            self.assertEqual(params["coicop18"], "TOTAL")
            p = data(endpoint, params)
            p["value"] = [-1.5, -2.0, None, None, None]
            return p
        s = eu_hicp(TODAY, fetch)
        self.assertEqual(s.value, -1.5)
        self.assertEqual(s.change, .5)
        self.assertEqual(s.change_unit, "percentage points")

    def test_wrong_dimensions_rejected(self):
        def wrong(endpoint, params):
            p = data(endpoint, params)
            p["dimension"]["geo"]["category"]["index"] = ["US"]
            return p
        with self.assertRaisesRegex(SourceError, "filter category"):
            eu_hicp(TODAY, wrong)

    def test_duplicate_indexes_and_bad_cells_rejected(self):
        def wrong_index(endpoint, params):
            p = data(endpoint, params)
            p["dimension"]["time"]["category"]["index"]["2026-09"] = 1
            return p
        with self.assertRaises(SourceError):
            eu_unemployment(TODAY, wrong_index)
        def out_of_bounds(endpoint, params):
            p = data(endpoint, params)
            p["value"]["5"] = 2
            return p
        with self.assertRaises(SourceError):
            eu_hicp(TODAY, out_of_bounds)

    def test_all_missing_not_zero(self):
        def empty(endpoint, params):
            p = data(endpoint, params)
            p["value"] = {}
            return p
        with self.assertRaisesRegex(SourceError, "no valid observations"):
            eu_hicp(TODAY, empty)

    def test_one_eurostat_failure_preserves_other_sources(self):
        def partial(endpoint, params):
            if endpoint.endswith("/teicp000"):
                raise SourceError("synthetic outage")
            return fixture(endpoint, params)
        rows, errors = collect_extended(TODAY, partial)
        self.assertEqual(len(rows), 7)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["source"], "Eurostat")
