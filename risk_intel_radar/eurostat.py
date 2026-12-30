"""European Commission Eurostat JSON-stat 2.0, one explicitly filtered series."""
from dataclasses import replace
from datetime import date
import re
from urllib.parse import urlencode

from .core import SourceError, get_json, number, summarize

API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
EU = "EU27_2020"


def _index(category, size):
    if not isinstance(category, dict):
        raise SourceError("unexpected Eurostat category")
    indexes = category.get("index")
    if isinstance(indexes, list) and all(isinstance(k, str) for k in indexes):
        if len(set(indexes)) != len(indexes):
            raise SourceError("duplicate Eurostat category")
        indexes = {key: i for i, key in enumerate(indexes)}
    if (not isinstance(indexes, dict) or len(indexes) != size
            or any(not isinstance(k, str) or type(v) is not int for k, v in indexes.items())
            or set(indexes.values()) != set(range(size))):
        raise SourceError("unexpected Eurostat category indexes")
    return indexes


def _cells(raw, size):
    if isinstance(raw, list):
        if len(raw) != size:
            raise SourceError("unexpected Eurostat cell count")
        return dict(enumerate(raw))
    if not isinstance(raw, dict):
        raise SourceError("unexpected Eurostat cells")
    cells = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not re.fullmatch(r"0|[1-9][0-9]{0,5}", key):
            raise SourceError("unexpected Eurostat cell index")
        index = int(key)
        if index >= size:
            raise SourceError("unexpected Eurostat cell index")
        cells[index] = value
    return cells


def eurostat_monthly(dataset, filters, name, today, fetch=get_json):
    endpoint = API + dataset
    params = {**filters, "lastTimePeriod": 6, "lang": "en"}
    payload = fetch(endpoint, params)
    if (not isinstance(payload, dict) or payload.get("class") != "dataset"
            or payload.get("version") != "2.0" or payload.get("source") != "ESTAT"):
        raise SourceError("unexpected Eurostat JSON-stat response")
    ids, sizes, dimensions = payload.get("id"), payload.get("size"), payload.get("dimension")
    if (not isinstance(ids, list) or not all(isinstance(k, str) for k in ids)
            or len(ids) != len(set(ids)) or set(ids) != set(filters) | {"time"}
            or not isinstance(sizes, list) or len(sizes) != len(ids)
            or not isinstance(dimensions, dict)):
        raise SourceError("unexpected Eurostat dimensions")
    time_index = None
    for dimension, size in zip(ids, sizes):
        info = dimensions.get(dimension)
        if (not isinstance(info, dict) or type(size) is not int or size < 1
                or (size > 6 if dimension == "time" else size != 1)):
            raise SourceError("unexpected Eurostat dimension size")
        indexes = _index(info.get("category"), size)
        if dimension == "time":
            time_index = indexes
        elif indexes != {filters[dimension]: 0}:
            raise SourceError("unexpected Eurostat filter category")
    # All non-time dimensions are singletons, so the flattened index is time.
    size = len(time_index)
    cells = _cells(payload.get("value"), size)
    raw_flags = payload.get("status")
    flags = _cells(raw_flags, size) if raw_flags is not None else {}
    status = {}
    observations = []
    for month, index in time_index.items():
        if not re.fullmatch(r"\d{4}-\d{2}", month):
            raise SourceError("unexpected Eurostat time period")
        try:
            day = date.fromisoformat(month + "-01")
        except ValueError:
            raise SourceError("invalid Eurostat time period") from None
        if day > today:
            continue
        flag = flags.get(index)
        if flag is not None and not isinstance(flag, str):
            raise SourceError("unexpected Eurostat observation flag")
        status[month] = flag
        value = number(cells.get(index))
        if value is not None:
            observations.append((month, value))
    updated = payload.get("updated")
    signal = summarize("Eurostat", name, filters["geo"], "%", observations,
                       endpoint + "?" + urlencode(params),
                       updated=updated if isinstance(updated, str) else None)
    return replace(signal, observation_status=status.get(signal.period),
                   previous_observation_status=status.get(signal.previous_period))


def eu_unemployment(today, fetch=get_json):
    return eurostat_monthly("une_rt_m",
                            {"freq": "M", "s_adj": "SA", "age": "TOTAL",
                             "unit": "PC_ACT", "sex": "T", "geo": EU},
                            "Unemployment rate (monthly, SA)", today, fetch)


def eu_hicp(today, fetch=get_json):
    # Use the current ECOICOP v2 aggregate rather than the archived 1997–2025
    # prc_hicp_manr series. PCH_M12 is the published annual change.
    return eurostat_monthly("teicp000",
                            {"freq": "M", "coicop18": "TOTAL", "unit": "PCH_M12", "geo": EU},
                            "HICP all items (annual change, monthly)", today, fetch)
