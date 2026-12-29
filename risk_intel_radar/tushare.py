"""Optional Tushare Pro HTTPS adapter. Access is subject to the user's permissions."""
from dataclasses import replace
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .ashare import DataError, ordered_bars, parse_bar, parse_day
from .core import number

URL = "https://api.tushare.pro"


class NoRedirect(HTTPRedirectHandler):
    """Do not forward a credential-bearing request to another URL."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post_tushare(api_name, token, params, fields):
    body = json.dumps({"api_name": api_name, "token": token, "params": params,
                       "fields": ",".join(fields)}).encode("utf-8")
    req = Request(URL, data=body, headers={"Content-Type": "application/json",
                                           "Accept": "application/json",
                                           "User-Agent": "risk-intel-radar/0.2"}, method="POST")
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            content = response.read(8_000_001)
        if len(content) > 8_000_000:
            raise DataError("Tushare response exceeds 8 MB")
        payload = json.loads(content)
    except HTTPError as exc:
        raise DataError(f"Tushare HTTP {exc.code}") from None
    except (URLError, TimeoutError, OSError):
        raise DataError("Tushare network error or timeout") from None
    except DataError:
        raise
    except (ValueError, UnicodeError):
        raise DataError("invalid Tushare JSON response") from None
    if not isinstance(payload, dict):
        raise DataError("unexpected Tushare response")
    if payload.get("code") != 0:
        # Never echo provider text, which may contain credentials or request details.
        code = payload.get("code")
        code = code if isinstance(code, int) else "unknown"
        raise DataError(f"Tushare rejected request (code {code}); verify token, permissions and rate limits")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise DataError("unexpected Tushare data")
    received, items = data.get("fields"), data.get("items")
    if (not isinstance(received, list) or not all(isinstance(f, str) for f in received)
            or len(received) != len(set(received)) or not set(fields).issubset(received)
            or not isinstance(items, list)):
        raise DataError("unexpected Tushare fields or records")
    rows = []
    for row in items:
        if not isinstance(row, list) or len(row) != len(received):
            raise DataError("Tushare row length mismatch")
        rows.append(dict(zip(received, row)))
    return rows


def load_bars(symbol, start, end, token, price_basis="adjusted", post=post_tushare):
    if not token or not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", symbol):
        raise DataError("Tushare requires token and a six-digit .SH/.SZ/.BJ symbol")
    if start > end or (end - start).days > 1827:
        raise DataError("Tushare date range must be ordered and no longer than five years")
    if price_basis not in {"adjusted", "raw"}:
        raise DataError("invalid Tushare price basis")
    params = {"ts_code": symbol, "start_date": start.strftime("%Y%m%d"),
              "end_date": end.strftime("%Y%m%d")}
    fields = ("ts_code", "trade_date", "open", "high", "low", "close", "vol")
    rows = post("daily", token, params, fields)
    bars = []
    for row in rows:
        if row.get("ts_code") != symbol:
            raise DataError("unexpected Tushare symbol")
        bar = parse_bar({"date": row.get("trade_date"), "open": row.get("open"),
                         "high": row.get("high"), "low": row.get("low"),
                         "close": row.get("close"), "volume": number(row.get("vol"))})
        if not start <= bar.date <= end:
            raise DataError("Tushare trading date outside requested range")
        # Tushare daily volume is in lots of 100 shares.
        bars.append(replace(bar, volume=bar.volume * 100))
    bars = ordered_bars(bars)
    if price_basis == "raw":
        return bars
    factors = {}
    for row in post("adj_factor", token, params, ("ts_code", "trade_date", "adj_factor")):
        if row.get("ts_code") != symbol:
            raise DataError("unexpected Tushare factor symbol")
        day = parse_day(row.get("trade_date"))
        factor = number(row.get("adj_factor"))
        if day in factors or not start <= day <= end or factor is None or not 1e-12 <= factor <= 1e15:
            raise DataError("invalid Tushare adjustment factor")
        factors[day] = factor
    if any(bar.date not in factors for bar in bars):
        raise DataError("Tushare adjustment factors incomplete; cannot calculate adjusted prices")
    # Forward-adjusted at the most recent returned trading day (not today's market date).
    anchor = factors[bars[-1].date]
    return [replace(bar, adjusted_close=bar.close * factors[bar.date] / anchor)
            for bar in bars]
