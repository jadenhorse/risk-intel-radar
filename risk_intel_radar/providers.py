"""Additional official, keyless macroeconomic data providers."""
from dataclasses import replace
from datetime import date, timedelta
from urllib.parse import urlencode

from .core import SourceError, add_observation, get_json, number, summarize
from .eurostat import eu_unemployment, eu_hicp

BLS_CPI = "CUUR0000SA0"  # all items, US city average, not seasonally adjusted
BLS_UNEMPLOYMENT = "LNS14000000"  # civilian unemployment rate, seasonally adjusted
TREASURY = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny"
BOC = "https://www.bankofcanada.ca/valet/observations/V39079/json"


def _date(raw):
    try:
        return date.fromisoformat(raw)
    except (ValueError, TypeError):
        return None


def _bls_rows(series_id, today, fetch):
    endpoint = f"https://api.bls.gov/publicAPI/v1/timeseries/data/{series_id}"
    payload = fetch(endpoint, {})
    if not isinstance(payload, dict) or payload.get("status") != "REQUEST_SUCCEEDED":
        raise SourceError("BLS request unsuccessful")
    results = payload.get("Results")
    series = results.get("series") if isinstance(results, dict) else None
    if not isinstance(series, list) or len(series) != 1 or not isinstance(series[0], dict):
        raise SourceError("unexpected BLS series response")
    if series[0].get("seriesID") != series_id or not isinstance(series[0].get("data"), list):
        raise SourceError("unexpected BLS series ID or data")
    values = {}
    for row in series[0]["data"]:
        if not isinstance(row, dict):
            continue
        period = row.get("period")
        year = row.get("year")
        if not isinstance(period, str) or len(period) != 3 or not period.startswith("M"):
            continue
        day = _date(f"{year}-{period[1:]}-01")
        val = number(row.get("value"))
        # M13 is an annual average rather than a month.
        if day is not None and day <= today and val is not None:
            add_observation(values, day.isoformat()[:7], val)
    return endpoint, values


def bls_cpi(today, fetch=get_json):
    url, values = _bls_rows(BLS_CPI, today, fetch)
    level = summarize("US BLS", "CPI-U all items (monthly, NSA)", "USA",
                      "index (1982–84=100)", values.items(), url)
    result = [replace(level, change_unit="index points")]
    # Compute YoY only when the exact same calendar month a year ago is present.
    yoy = []
    for month, value in values.items():
        year, mm = month.split("-")
        prior = values.get(f"{int(year)-1:04d}-{mm}")
        if prior is not None and prior > 0 and value > 0:
            yoy.append((month, (value / prior - 1) * 100))
    if yoy and max(p for p, _ in yoy) == level.period:
        result.append(summarize("US BLS", "CPI-U inflation (year-over-year, derived)",
                                "USA", "%", yoy, url))
    else:
        return result, ["CPI YoY missing same-month prior-year value"]
    return result, []


def bls_unemployment(today, fetch=get_json):
    url, values = _bls_rows(BLS_UNEMPLOYMENT, today, fetch)
    return summarize("US BLS", "Civilian unemployment rate (monthly, SA)",
                     "USA", "%", values.items(), url)


def treasury_debt(today, fetch=get_json):
    fields = {"tot_pub_debt_out_amt": "Total public debt outstanding",
              "debt_held_public_amt": "Debt held by the public"}
    params = {"fields": "record_date," + ",".join(fields),
              "filter": "record_date:lte:" + today.isoformat(),
              "sort": "-record_date", "page[size]": 10}
    payload = fetch(TREASURY, params)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise SourceError("unexpected Treasury response")
    result, missing = [], []
    for field, label in fields.items():
        values = []
        for row in payload["data"]:
            if not isinstance(row, dict):
                continue
            day = _date(row.get("record_date"))
            val = number(row.get(field))
            if day is not None and day <= today and val is not None and val >= 0:
                values.append((day.isoformat(), val / 1e9))
        if not values:
            missing.append(label)
            continue
        result.append(summarize("US Treasury", label + " (daily)", "USA",
                                "USD billions", values, TREASURY + "?" + urlencode(params)))
    if not result:
        raise SourceError("no valid Treasury debt observations")
    return result, missing


def boc_policy_rate(today, fetch=get_json):
    params = {"start_date": (today - timedelta(days=30)).isoformat(), "end_date": today.isoformat()}
    payload = fetch(BOC, params)
    if not isinstance(payload, dict) or not isinstance(payload.get("observations"), list):
        raise SourceError("unexpected Bank of Canada response")
    rows = []
    for row in payload["observations"]:
        if not isinstance(row, dict):
            continue
        day = _date(row.get("d"))
        val = row.get("V39079")
        if day is not None and day <= today and isinstance(val, dict):
            rows.append((day.isoformat(), val.get("v")))
    return summarize("Bank of Canada", "Target for overnight rate (business daily)",
                     "CAN", "%", rows, BOC + "?" + urlencode(params))


def collect_extended(today, fetch=get_json):
    """Return (signals, errors), preserving partial successes independently."""
    signals, errors = [], []
    providers = (
        ("US BLS", "CPI-U", lambda: bls_cpi(today, fetch)),
        ("US BLS", "Unemployment", lambda: ([bls_unemployment(today, fetch)], [])),
        ("US Treasury", "Debt to the Penny", lambda: treasury_debt(today, fetch)),
        ("Bank of Canada", "Overnight rate", lambda: ([boc_policy_rate(today, fetch)], [])),
        ("Eurostat", "EU unemployment", lambda: ([eu_unemployment(today, fetch)], [])),
        ("Eurostat", "EU HICP", lambda: ([eu_hicp(today, fetch)], [])),
    )
    for source, name, operation in providers:
        try:
            values, missing = operation()
            signals.extend(values)
            errors.extend({"source": source, "indicator": indicator, "error": "missing observation"}
                          for indicator in missing)
        except SourceError as exc:
            errors.append({"source": source, "indicator": name, "error": str(exc)})
    return signals, errors
