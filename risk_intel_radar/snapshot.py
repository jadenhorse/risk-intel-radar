"""Offline comparisons between independent macro snapshots, not consecutive observations."""
from datetime import date, datetime
import json
import math
import re
from pathlib import Path

MAX_BYTES = 5_000_000
KEYS = ("source", "indicator", "geography", "unit")
KINDS = ("new_period", "revised", "unchanged", "older_period", "new_series", "missing_series")


class SnapshotError(ValueError):
    """Input is not an unambiguous supported radar snapshot."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SnapshotError("duplicate JSON field")
        result[key] = value
    return result


def load_snapshot(path: Path):
    """Load bounded UTF-8 JSON locally; reject ambiguous duplicate keys."""
    try:
        with path.open("rb") as file:
            raw = file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise SnapshotError("snapshot exceeds 5 MB")
        report = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SnapshotError("cannot read snapshot JSON") from exc
    _index(report)
    return report


def _period(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
        raise SnapshotError("invalid observation period")
    try:
        date.fromisoformat(value + ("-01-01" if len(value) == 4 else "-01" if len(value) == 7 else ""))
    except ValueError as exc:
        raise SnapshotError("invalid observation period") from exc
    return value


def _index(report):
    if not isinstance(report, dict) or report.get("schema_version") != "1.0":
        raise SnapshotError("expected radar macro snapshot schema 1.0")
    mode = report.get("data_mode", "live")
    if mode not in ("live", "synthetic"):
        raise SnapshotError("unrecognized data mode")
    if report.get("status") not in ("ok", "partial", "unavailable"):
        raise SnapshotError("invalid snapshot status")
    try:
        through = date.fromisoformat(report["requested_through"])
        retrieved = datetime.fromisoformat(report["retrieved_at_utc"].replace("Z", "+00:00"))
        if retrieved.utcoffset() is None:
            raise ValueError("missing timezone")
    except (KeyError, AttributeError, TypeError, ValueError) as exc:
        raise SnapshotError("invalid snapshot dates") from exc
    observations = report.get("observations")
    if not isinstance(observations, list):
        raise SnapshotError("observations must be a list")
    if bool(observations) == (report["status"] == "unavailable"):
        raise SnapshotError("snapshot status conflicts with observations")
    indexed = {}
    for entry in observations:
        if not isinstance(entry, dict):
            raise SnapshotError("invalid observation")
        identity = tuple(entry.get(k) for k in KEYS)
        if any(not isinstance(v, str) or not v.strip() for v in identity):
            raise SnapshotError("invalid series identity")
        if identity in indexed:
            raise SnapshotError("duplicate series identity")
        period = _period(entry.get("period"))
        number = entry.get("value")
        try:
            finite = type(number) in (int, float) and math.isfinite(number)
        except OverflowError:
            finite = False
        if not finite:
            raise SnapshotError("invalid observation value")
        indexed[identity] = (period, number)
    return mode, through, retrieved, indexed


def compare_snapshots(before, after):
    """Compare latest reported values by source + indicator + geography + unit.

    Values from unlike units or different reporting granularity are never mixed.
    A missing series is not a zero and does not imply an underlying economic change.
    """
    old_mode, old_through, old_retrieved, old = _index(before)
    new_mode, new_through, new_retrieved, new = _index(after)
    if old_mode != new_mode:
        raise SnapshotError("cannot compare synthetic and live snapshots")
    if old_through > new_through or old_retrieved > new_retrieved:
        raise SnapshotError("baseline snapshot must not be newer than current snapshot")
    counts = dict.fromkeys(KINDS, 0)
    rows = []
    for identity in sorted(set(old) | set(new)):
        previous, current = old.get(identity), new.get(identity)
        delta = None
        if previous is None:
            kind = "new_series"
        elif current is None:
            kind = "missing_series"
        else:
            old_period, old_value = previous
            new_period, new_value = current
            if len(old_period) != len(new_period):
                raise SnapshotError("series reporting frequency changed")
            if new_period > old_period:
                kind = "new_period"
            elif new_period < old_period:
                kind = "older_period"
            else:
                kind = "revised" if new_value != old_value else "unchanged"
            if kind != "older_period":
                delta = new_value - old_value
                try:
                    finite_delta = math.isfinite(delta)
                except OverflowError:
                    finite_delta = False
                if not finite_delta:
                    raise SnapshotError("comparison delta exceeds finite numeric range")
                delta = round(delta, 6)
        counts[kind] += 1
        rows.append({**dict(zip(KEYS, identity)), "kind": kind,
                     "before_period": previous[0] if previous else None,
                     "before_value": previous[1] if previous else None,
                     "after_period": current[0] if current else None,
                     "after_value": current[1] if current else None,
                     "delta": delta,
                     "delta_unit": "percentage points" if identity[-1] == "%" else identity[-1]})
    return {"baseline_retrieved_at_utc": before["retrieved_at_utc"],
            "baseline_requested_through": old_through.isoformat(),
            "baseline_status": before["status"], "current_status": after["status"],
            "counts": counts, "series": rows}
