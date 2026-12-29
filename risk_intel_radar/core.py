"""Fetch observations from documented public APIs and normalize their provenance."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
import json
import math
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class SourceError(Exception):
    """A source is unavailable or returned an unexpected response."""


@dataclass(frozen=True)
class Signal:
    source: str
    indicator: str
    geography: str
    unit: str
    period: str
    value: float
    previous_period: str | None
    previous_value: float | None
    change: float | None
    change_unit: str
    source_url: str
    source_updated: str | None = None
    observation_status: str | None = None
    previous_observation_status: str | None = None


def get_json(endpoint: str, params: dict, timeout: float = 12):
    url = endpoint + ("?" + urlencode(params) if params else "")
    try:
        with urlopen(Request(url, headers={"Accept": "application/json",
                                          "User-Agent": "risk-intel-radar/0.2"}), timeout=timeout) as response:
            payload = response.read(2_000_001)
        if len(payload) > 2_000_000:
            raise SourceError("response exceeds 2 MB")
        return json.loads(payload)
    except HTTPError as exc:
        # Never include request URLs: a FRED query may contain a credential.
        raise SourceError(f"HTTP {exc.code}") from None
    except (URLError, TimeoutError, OSError):
        raise SourceError("network error or timeout") from None
    except (ValueError, UnicodeError):
        raise SourceError("invalid JSON response") from None


def number(raw):
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def add_observation(values, period, value):
    """Identical duplicates are harmless; conflicting observations are ambiguous."""
    if period in values and values[period] != value:
        raise SourceError("conflicting duplicate observations")
    values[period] = value


def summarize(source, name, geography, unit, rows, url, relative=False, updated=None):
    values = {}
    for period, raw in rows:
        val = number(raw)
        if isinstance(period, str) and period and val is not None:
            add_observation(values, period, val)
    if not values:
        raise SourceError("no valid observations")
    latest, *older = sorted(values, reverse=True)
    previous = older[0] if older else None
    value, prior = values[latest], values.get(previous)
    if relative:
        change = (value / prior - 1) * 100 if prior is not None and prior > 0 else None
        change_unit = "%"
    else:
        change = value - prior if prior is not None else None
        change_unit = "percentage points" if unit == "%" else unit
    if change is not None and not math.isfinite(change):
        raise SourceError("change exceeds finite numeric range")
    return Signal(source, name, geography, unit, latest, value, previous, prior,
                  round(change, 6) if change is not None else None,
                  change_unit, url, updated)


WB_INDICATORS = {
    "NY.GDP.MKTP.KD.ZG": "GDP growth (annual)",
    "FP.CPI.TOTL.ZG": "Consumer price inflation (annual)",
    "SL.UEM.TOTL.ZS": "Unemployment (modeled ILO estimate)",
}


def world_bank(country, indicator, year, fetch=get_json):
    endpoint = f"https://api.worldbank.org/v2/country/{country}/indicator/{indicator}"
    params = {"format": "json", "date": f"{year - 8}:{year}", "per_page": 100}
    data = fetch(endpoint, params)
    if not (isinstance(data, list) and len(data) == 2 and
            isinstance(data[0], dict) and isinstance(data[1], list)):
        raise SourceError("unexpected World Bank response")
    if not data[1] or any(not isinstance(row, dict) for row in data[1]):
        raise SourceError("no valid World Bank records")
    if any(row.get("countryiso3code") != country or
           not isinstance(row.get("indicator"), dict) or row["indicator"].get("id") != indicator for row in data[1]):
        raise SourceError("unexpected country or indicator")
    rows = [(row.get("date"), row.get("value")) for row in data[1]
            if isinstance(row.get("date"), str) and re.fullmatch(r"\d{4}", row["date"])
            and int(row["date"]) <= year]
    return summarize("World Bank", WB_INDICATORS[indicator], country, "%", rows,
                     endpoint + "?" + urlencode(params), updated=data[0].get("lastupdated"))


def exchange_rates(base, quotes, today, fetch=get_json):
    endpoint = "https://api.frankfurter.dev/v2/rates"
    params = {"base": base, "quotes": ",".join(quotes),
              "from": (today - timedelta(days=14)).isoformat(), "to": today.isoformat()}
    data = fetch(endpoint, params)
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise SourceError("unexpected Frankfurter response")
    result, missing = [], []
    for quote in quotes:
        rows = []
        for row in data:
            if row.get("base") != base or row.get("quote") != quote:
                continue
            try:
                day = date.fromisoformat(row.get("date", ""))
            except (ValueError, TypeError):
                continue
            rate = number(row.get("rate"))
            if today - timedelta(days=14) <= day <= today and rate is not None and rate > 0:
                rows.append((day.isoformat(), rate))
        if not rows:
            missing.append(quote)
            continue
        result.append(summarize("Frankfurter", f"{base}/{quote}", f"{base}/{quote}",
                                f"{quote} per {base}", rows, endpoint + "?" + urlencode(params),
                                relative=True))
    if not result:
        raise SourceError("no valid FX observations for requested currencies")
    return result, missing


FRED_SERIES = {
    "FEDFUNDS": ("Effective federal funds rate (monthly)", "%"),
    "UNRATE": ("US unemployment rate (monthly)", "%"),
}


def fred(series_id, key, today, fetch=get_json):
    endpoint = "https://api.stlouisfed.org/fred/series/observations"
    params = {"series_id": series_id, "api_key": key, "file_type": "json",
              "sort_order": "desc", "limit": 12, "observation_end": today.isoformat()}
    data = fetch(endpoint, params)
    if not isinstance(data, dict) or not isinstance(data.get("observations"), list):
        raise SourceError("unexpected FRED response")
    rows = []
    for row in data["observations"]:
        if not isinstance(row, dict):
            continue
        try:
            day = date.fromisoformat(row.get("date", ""))
        except (ValueError, TypeError):
            continue
        if day <= today:
            rows.append((day.isoformat(), row.get("value")))
    name, unit = FRED_SERIES[series_id]
    # Use a public series page rather than including the credential-bearing URL.
    return summarize("FRED", name, "USA", unit, rows,
                     f"https://fred.stlouisfed.org/series/{series_id}")


def collect(countries, base, quotes, fred_key=None, fetch=get_json, today=None, extended=False):
    today = today or datetime.now(timezone.utc).date()
    signals, errors = [], []
    def attempt(source, indicator, operation):
        try:
            signals.append(operation())
        except SourceError as exc:
            errors.append({"source": source, "indicator": indicator, "error": str(exc)})

    for country in countries:
        for indicator in WB_INDICATORS:
            attempt("World Bank", f"{country}/{indicator}",
                    lambda: world_bank(country, indicator, today.year, fetch))
    try:
        results, missing = exchange_rates(base, quotes, today, fetch)
        signals.extend(results)
        errors.extend({"source": "Frankfurter", "indicator": f"{base}/{quote}",
                       "error": "missing quote"} for quote in missing)
    except SourceError as exc:
        errors.append({"source": "Frankfurter", "indicator": f"{base}/" + ",".join(quotes),
                       "error": str(exc)})
    if fred_key:
        for series_id in FRED_SERIES:
            attempt("FRED", series_id, lambda: fred(series_id, fred_key, today, fetch))
    if extended:
        from .providers import collect_extended
        additional, additional_errors = collect_extended(today, fetch)
        signals.extend(additional)
        errors.extend(additional_errors)
    return {"schema_version": "1.0", "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "requested_through": today.isoformat(), "status": "ok" if signals and not errors else
            "partial" if signals else "unavailable",
            "sources": {"fred": "configured" if fred_key else "not configured",
                        "extended": "enabled" if extended else "not configured"},
            "observations": [asdict(s) for s in signals], "errors": errors}
