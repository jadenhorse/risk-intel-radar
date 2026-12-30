"""Descriptive A-share analysis from a one-symbol local CSV or licensed Tushare data."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
from statistics import mean, stdev
import sys

from .core import number


class DataError(ValueError):
    """Invalid or insufficient price data."""


@dataclass(frozen=True)
class Bar:
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    adjusted_close: float | None = None


def parse_day(raw):
    if not isinstance(raw, str):
        raise DataError("date must be YYYY-MM-DD or YYYYMMDD")
    raw = raw.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}|\d{8}", raw):
        raise DataError("date must be YYYY-MM-DD or YYYYMMDD")
    try:
        return date.fromisoformat(raw if "-" in raw else f"{raw[:4]}-{raw[4:6]}-{raw[6:]}")
    except ValueError:
        raise DataError("invalid calendar date") from None


def _positive(raw, name, zero_ok=False):
    value = number(raw)
    # Guard absurd data before arithmetic; typical quotes/volume fit comfortably.
    if value is None or value < 0 or (value == 0 and not zero_ok) or value > 1e15:
        raise DataError(f"invalid {name}")
    if not zero_ok and value < 1e-12:
        raise DataError(f"invalid {name}")
    return value


def parse_bar(row):
    op, hi, lo, close = (_positive(row.get(k), k) for k in ("open", "high", "low", "close"))
    if lo > min(op, close) or hi < max(op, close) or lo > hi:
        raise DataError("inconsistent OHLC prices")
    volume = _positive(row.get("volume"), "volume", zero_ok=True)
    adjusted = row.get("adjusted_close")
    if adjusted not in (None, ""):
        adjusted = _positive(adjusted, "adjusted_close")
    else:
        adjusted = None
    return Bar(parse_day(row.get("date")), op, hi, lo, close, volume, adjusted)


ALIASES = {
    "date": ("date", "trade_date", "日期", "交易日期"),
    "open": ("open", "开盘", "开盘价"),
    "high": ("high", "最高", "最高价"),
    "low": ("low", "最低", "最低价"),
    "close": ("close", "收盘", "收盘价"),
    "volume": ("volume", "vol", "成交量"),
    "adjusted_close": ("adjusted_close", "adj_close", "复权收盘价"),
    "symbol": ("symbol", "ts_code", "股票代码", "证券代码"),
}


def _headers(fieldnames):
    if not fieldnames:
        raise DataError("CSV requires a header")
    normalized = [s.strip().lower() for s in fieldnames]
    if len(normalized) != len(set(normalized)):
        raise DataError("duplicate CSV columns")
    mapping = {}
    for name, aliases in ALIASES.items():
        hits = [original for original, norm in zip(fieldnames, normalized) if norm in aliases]
        if len(hits) > 1:
            raise DataError(f"ambiguous CSV columns for {name}")
        if hits:
            mapping[name] = hits[0]
        elif name not in {"adjusted_close", "symbol"}:
            raise DataError(f"missing CSV column: {name}")
    return mapping


def read_csv(file):
    """Read UTF-8 CSV with one security and one row per trading observation."""
    reader = csv.DictReader(file)
    mapping = _headers(reader.fieldnames)
    bars, symbols = [], set()
    for index, row in enumerate(reader, start=2):
        if index > 100_001:
            raise DataError("CSV exceeds 100,000 observations")
        if None in row or any(row.get(col) is None for col in mapping.values()):
            raise DataError(f"row {index}: wrong field count")
        data = {key: row[col].strip() for key, col in mapping.items()}
        if "symbol" in mapping:
            if not data["symbol"]:
                raise DataError(f"row {index}: empty symbol")
            symbols.add(data["symbol"].upper())
            if len(symbols) > 1:
                raise DataError("CSV must contain exactly one security")
        try:
            bars.append(parse_bar(data))
        except DataError as exc:
            raise DataError(f"row {index}: {exc}") from None
    return ordered_bars(bars), next(iter(symbols), None)


def ordered_bars(bars, through=None):
    ordered = sorted(bars, key=lambda b: b.date)
    if len({b.date for b in ordered}) != len(ordered):
        raise DataError("duplicate trading dates")
    if through is not None:
        ordered = [b for b in ordered if b.date <= through]
    if not ordered:
        raise DataError("no observations in selected range")
    return ordered


def analyze(bars, symbol=None, price_basis="auto", through=None, source="user CSV", source_sha256=None):
    bars = ordered_bars(bars, through)
    if price_basis not in {"auto", "adjusted", "raw"}:
        raise DataError("invalid price basis")
    adjusted_count = sum(b.adjusted_close is not None for b in bars)
    if price_basis == "auto":
        if 0 < adjusted_count < len(bars):
            raise DataError("partially missing adjusted_close; use complete adjusted data or explicitly select raw")
        price_basis = "adjusted" if adjusted_count == len(bars) else "raw"
    if price_basis == "adjusted" and adjusted_count != len(bars):
        raise DataError("adjusted_close required for every observation")
    prices = [b.adjusted_close if price_basis == "adjusted" else b.close for b in bars]
    returns = [curr / prev - 1 for prev, curr in zip(prices, prices[1:])]

    def rounded(value):
        return round(value, 6) if value is not None else None

    def trailing_return(n):
        return rounded((prices[-1] / prices[-n-1] - 1) * 100) if len(prices) > n else None

    peak = prices[0]
    worst_drawdown = 0.0
    for price in prices:
        peak = max(peak, price)
        worst_drawdown = min(worst_drawdown, price / peak - 1)

    last = bars[-1]
    avg_volume = mean([b.volume for b in bars[-21:-1]]) if len(bars) > 20 else None
    return {
        "schema_version": "1.0",
        "source": source,
        "source_sha256": source_sha256,
        "symbol": symbol,
        "price_basis": price_basis,
        "currency": "CNY (assumed for A-share input)",
        "first_date": bars[0].date.isoformat(),
        "last_date": last.date.isoformat(),
        "observations": len(bars),
        "latest": {"open": last.open, "high": last.high, "low": last.low,
                   "close": last.close, "volume": last.volume,
                   "analysis_close": prices[-1]},
        "moving_average": {str(n): rounded(mean(prices[-n:])) if len(prices) >= n else None
                           for n in (5, 10, 20, 60)},
        "return_pct": {str(n): trailing_return(n) for n in (1, 5, 20, 60)},
        "annualized_volatility_20d_pct": rounded(stdev(returns[-20:]) * math.sqrt(252) * 100)
        if len(returns) >= 20 else None,
        "max_drawdown_pct": rounded(worst_drawdown * 100) if len(prices) > 1 else None,
        "volume_ratio_to_prior_20": rounded(last.volume / avg_volume) if avg_volume else None,
        "cautions": [
            "Uses observed sessions, not exchange-calendar validation; missing sessions are not filled.",
            "Annualized volatility uses sample standard deviation of 20 daily simple returns and sqrt(252).",
            "Maximum drawdown is peak-to-trough over the supplied close series, not intraday.",
            "Raw prices can contain jumps from dividends or corporate actions." if price_basis == "raw"
            else "Adjusted close is used for return and trend metrics; displayed OHLC is raw as supplied.",
            "Descriptive historical statistics, not a forecast or buy/sell recommendation.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyze licensed or user-supplied A-share OHLCV histories.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--csv", type=Path)
    source.add_argument("--tushare", metavar="SYMBOL", help="requires a permitted TUSHARE_TOKEN")
    parser.add_argument("--symbol", help="CSV label; checked against any symbol column")
    parser.add_argument("--price-basis", choices=("auto", "raw", "adjusted"), default="auto")
    parser.add_argument("--start", help="Tushare start date")
    parser.add_argument("--end", help="Tushare end date, or last date to analyze in a CSV")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        through = parse_day(args.end) if args.end else None
        if args.csv:
            if args.start:
                raise DataError("--start is only supported by Tushare")
            if args.csv.stat().st_size > 50_000_000:
                raise DataError("CSV exceeds 50 MB")
            # Hash the exact local bytes to identify the input without publishing the path.
            raw = args.csv.read_bytes()
            from io import StringIO
            bars, csv_symbol = read_csv(StringIO(raw.decode("utf-8-sig"), newline=""))
            supplied_symbol = args.symbol.upper() if args.symbol else None
            if csv_symbol and supplied_symbol and csv_symbol != supplied_symbol:
                raise DataError("CSV symbol does not match --symbol")
            report = analyze(bars, csv_symbol or supplied_symbol, args.price_basis, through,
                             source_sha256=hashlib.sha256(raw).hexdigest())
        else:
            if args.symbol or not args.start or not through:
                raise DataError("Tushare needs --start and --end, not --symbol")
            from .tushare import load_bars
            token = os.environ.get("TUSHARE_TOKEN")
            if not token:
                raise DataError("TUSHARE_TOKEN is not configured")
            basis = "adjusted" if args.price_basis == "auto" else args.price_basis
            ticker = args.tushare.upper()
            bars = load_bars(ticker, parse_day(args.start), through, token, basis)
            report = analyze(bars, ticker, basis, through, "Tushare Pro daily + adj_factor"
                             if basis == "adjusted" else "Tushare Pro daily")
        report["retrieved_at_utc"] = datetime.now(timezone.utc).isoformat()
        result = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(result, encoding="utf-8")
        else:
            print(result, end="")
        return 0
    except (DataError, OSError, UnicodeError) as exc:
        # Network errors in the adapter deliberately omit content and secrets.
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
