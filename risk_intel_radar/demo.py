"""Deterministic invented sample data; no network calls, credentials or live claims."""
from dataclasses import asdict
from .core import summarize


def demo_report(stage="current"):
    if stage not in ("baseline", "current"):
        raise ValueError("unknown demo stage")
    baseline = stage == "baseline"
    date = "2025-01-01" if baseline else "2025-01-02"
    sample = [
        ("Annual growth", "Example economy", "%", [("2023", 2.0), ("2024", 3.1 if baseline else 3.3)]),
        ("Reference rate", "AAA/BBB", "BBB per AAA",
         [("2024-12-31", 1.2), ("2025-01-01", 1.25)] if baseline else
         [("2025-01-01", 1.25), ("2025-01-02", 1.3)]),
        ("Annual inflation", "Example economy", "%", [("2023", 1.4), ("2024", 1.8)]),
    ]
    if baseline:
        sample.append(("Sample policy rate", "Example economy", "%", [("2024-12-01", 2.7)]))
    else:
        sample.append(("Sample employment", "Example economy", "%", [("2024", 61.5)]))
    observations = [asdict(summarize("Synthetic fixture", indicator, geography, unit, rows, ""))
                    for indicator, geography, unit, rows in sample]
    return {"schema_version": "1.0", "data_mode": "synthetic",
            "retrieved_at_utc": date + "T12:00:00+00:00", "requested_through": date,
            "status": "ok",
            "sources": {"fred": "not configured", "extended": "not configured"},
            "observations": observations, "errors": []}
