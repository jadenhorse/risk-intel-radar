"""Command-line interface for Risk Intel Radar."""
import argparse
import json
import os
from pathlib import Path
import re

from .core import collect
from .report import html_report


def codes(raw, label):
    values = list(dict.fromkeys(x.strip().upper() for x in raw.split(",")))
    if not values or any(not re.fullmatch(r"[A-Z]{3}", x) for x in values):
        raise argparse.ArgumentTypeError(f"{label}: use comma-separated three-letter codes")
    if len(values) > 10:
        raise argparse.ArgumentTypeError(f"{label}: at most 10 codes")
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(description="Refresh public macroeconomic and FX indicators.")
    parser.add_argument("--countries", default="CHN,USA", help="World Bank ISO3 country codes")
    parser.add_argument("--base", default="USD", help="FX base currency")
    parser.add_argument("--quotes", default="CNY,EUR,JPY", help="FX quote currencies")
    parser.add_argument("--core-only", action="store_true", help="omit BLS, US Treasury, Bank of Canada and Eurostat")
    parser.add_argument("--out", type=Path, help="write JSON to this path")
    parser.add_argument("--html", type=Path, help="write a self-contained report")
    try:
        args = parser.parse_args(argv)
        countries, bases, quotes = codes(args.countries, "countries"), codes(args.base, "base"), codes(args.quotes, "quotes")
        if len(bases) != 1 or bases[0] in quotes:
            parser.error("base must be a single currency and must differ from all quotes")
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))
    report = collect(countries, bases[0], quotes, os.environ.get("FRED_API_KEY"),
                     extended=not args.core_only)
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(html_report(report), encoding="utf-8")
    return 0 if report["status"] == "ok" else 1 if report["status"] == "partial" else 2


if __name__ == "__main__":
    raise SystemExit(main())
