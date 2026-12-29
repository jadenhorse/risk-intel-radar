import io
import unittest
from datetime import date, timedelta
from unittest.mock import patch
from urllib.error import HTTPError

from risk_intel_radar.ashare import Bar, DataError, analyze, parse_day, read_csv
from risk_intel_radar.tushare import load_bars, post_tushare

HEADER = "date,open,high,low,close,volume,adjusted_close,symbol\n"


def parse(text):
    return read_csv(io.StringIO(text, newline=""))


def bar(i, price, adjusted=None):
    return Bar(date(2026, 1, 1) + timedelta(days=i), price, price, price, price, 1000, adjusted)


class AShareTest(unittest.TestCase):
    def test_sort_bom_chinese_header_and_adjusted(self):
        bars, symbol = parse("日期,开盘价,最高价,最低价,收盘价,成交量,复权收盘价,证券代码\n"
                             "20260102,10,11,9,10,100,15,000001.SZ\n"
                             "2026-01-01,10,11,9,10,100,10,000001.SZ\n")
        self.assertEqual(symbol, "000001.SZ")
        result = analyze(bars, symbol)
        self.assertEqual(result["first_date"], "2026-01-01")
        self.assertEqual(result["price_basis"], "adjusted")
        self.assertEqual(result["return_pct"]["1"], 50)
        self.assertIsNone(result["moving_average"]["5"])

    def test_moving_average_return_volatility_and_drawdown(self):
        bars = [bar(i, float(i+1)) for i in range(21)]
        result = analyze(bars)
        self.assertEqual(result["moving_average"]["5"], 19.0)
        self.assertEqual(result["return_pct"]["20"], 2000.0)
        self.assertEqual(result["max_drawdown_pct"], 0)
        self.assertIsNotNone(result["annualized_volatility_20d_pct"])
        self.assertEqual(result["volume_ratio_to_prior_20"], 1)
        self.assertIsNone(result["return_pct"]["60"])
        self.assertEqual(analyze([bar(0, 10), bar(1, 20), bar(2, 5)])["max_drawdown_pct"], -75)

    def test_partial_adjustment_refused_unless_raw_explicit(self):
        bars = [bar(0, 100, 100), bar(1, 101)]
        for basis in ("auto", "adjusted"):
            with self.assertRaises(DataError):
                analyze(bars, price_basis=basis)
        self.assertEqual(analyze(bars, price_basis="raw")["return_pct"]["1"], 1)

    def test_duplicate_dates_rejected(self):
        row = "20260101,10,11,9,10,100,10,000001.SZ\n"
        with self.assertRaisesRegex(DataError, "duplicate"):
            parse(HEADER + row * 2)

    def test_multiple_symbols_rejected(self):
        with self.assertRaisesRegex(DataError, "one security"):
            parse(HEADER + "20260101,10,11,9,10,100,10,000001.SZ\n"
                  "20260102,10,11,9,10,100,10,000002.SZ\n")

    def test_invalid_ohlcv_and_dates(self):
        for row in ("20260230,10,11,9,10,100,10,000001.SZ\n",
                    "20260101,10,9,8,10,100,10,000001.SZ\n",
                    "20260101,10,11,9,10,-1,10,000001.SZ\n",
                    "20260101,NaN,11,9,10,100,10,000001.SZ\n"):
            with self.assertRaises(DataError):
                parse(HEADER + row)

    def test_through_filter_and_insufficient_data(self):
        result = analyze([bar(0, 100), bar(1, 10), bar(2, 20)], through=parse_day("20260101"))
        self.assertEqual(result["observations"], 1)
        self.assertIsNone(result["max_drawdown_pct"])
        self.assertIsNone(result["annualized_volatility_20d_pct"])

    def test_tushare_adjustment_and_volume(self):
        def fake(api, token, params, fields):
            self.assertEqual(token, "fixture-token")
            if api == "daily":
                return [{"ts_code": "000001.SZ", "trade_date":"20260102", "open":5,
                         "high":6, "low":4, "close":5, "vol":10},
                        {"ts_code": "000001.SZ", "trade_date":"20260101", "open":10,
                         "high":11, "low":9, "close":10, "vol":10}]
            return [{"ts_code":"000001.SZ","trade_date":"20260102","adj_factor":2},
                    {"ts_code":"000001.SZ","trade_date":"20260101","adj_factor":1}]
        bars = load_bars("000001.SZ", parse_day("20260101"), parse_day("20260102"),
                         "fixture-token", post=fake)
        self.assertEqual([b.adjusted_close for b in bars], [5, 5])
        self.assertEqual([b.volume for b in bars], [1000, 1000])

    def test_tushare_missing_factors_refused(self):
        def fake(api, token, params, fields):
            return [{"ts_code": "000001.SZ", "trade_date":"20260101", "open":10,
                     "high":11, "low":9, "close":10, "vol":10}] if api == "daily" else []
        with self.assertRaisesRegex(DataError, "incomplete"):
            load_bars("000001.SZ", parse_day("20260101"), parse_day("20260102"),
                      "fixture-token", post=fake)

    def test_tushare_error_excludes_token(self):
        with patch("risk_intel_radar.tushare.build_opener") as opener:
            opener.return_value.open.side_effect = HTTPError(
                "https://api.tushare.pro", 403, "fixture-token", {}, None)
            with self.assertRaisesRegex(DataError, "^Tushare HTTP 403$"):
                post_tushare("daily", "fixture-token", {}, ("ts_code",))
