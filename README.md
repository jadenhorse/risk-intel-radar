# Risk Intel Radar

**Public data, transparent signals. / 公开数据驱动的风险情报雷达**

A lightweight Python toolkit that turns public macroeconomic statistics and foreign exchange reference rates into traceable JSON and a self-contained HTML report. Version 0.2 adds four official data providers and local A-share OHLCV analysis. No runtime dependencies or required API keys for the default macro report or CSV mode.

## Quick start / 快速开始

```bash
git clone https://github.com/jadenhorse/risk-intel-radar.git
cd risk-intel-radar
python -m risk_intel_radar --countries CHN,USA --base USD --quotes CNY,EUR,JPY --out reports/latest.json --html reports/latest.html
```

Open `reports/latest.html` in your browser. Both outputs report observation dates, previous available observations, changes, provenance links and source failures.

Python 3.10+ is required. Optional installation: `python -m pip install .`; then use the `risk-intel-radar` command.

## Live sources / 数据来源

| Data source | Coverage | Access |
|---|---|---|
| [World Bank Indicators API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation) | Annual GDP growth, CPI inflation, modeled ILO unemployment; selectable countries | No API key |
| [Frankfurter v2](https://frankfurter.dev/) | Recent daily exchange reference rates and changes | No API key |
| [US Bureau of Labor Statistics v1](https://www.bls.gov/developers/api_signature.htm) | Monthly CPI-U, derived YoY inflation, civilian unemployment | No API key; public API limits apply |
| [US Treasury Fiscal Data](https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/) | Daily outstanding debt and debt held by the public (USD billions) | No API key |
| [Bank of Canada Valet](https://www.bankofcanada.ca/valet/docs) | Business-day target overnight policy rate (V39079) | No API key |
| [Eurostat Statistics API](https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access/api-detailed-guidelines/api-statistics) | EU-27 monthly seasonally adjusted unemployment and all-items HICP annual inflation | No API key |
| [FRED](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) | Monthly US federal funds rate and unemployment | Optional registered API key |

The CLI enables the four new sources by default; pass `--core-only` to use the v0.1 source set. In custom Python callers, explicitly pass `extended=True` to `collect` so the original four positional parameters and default behavior remain compatible.

Set the `FRED_API_KEY` environment variable locally to enable FRED. Obtain your key [here](https://fred.stlouisfed.org/docs/api/api_key.html). Never commit API keys or upload private data. Errors and output URLs intentionally omit credentials.

## Method / 计算口径

- Each macroeconomic value uses the latest non-null observation for the selected country and indicator. Differences in percent-valued indicators are expressed in percentage points.
- FX rates are quoted as units of quote currency per base currency. Change is the relative percentage difference between the latest and preceding available dates within a 14-day window.
- Missing data are never replaced with zero or invented values. Identical duplicates are deduplicated; conflicting period values and non-finite changes are treated as source errors rather than emitting ambiguous or invalid JSON. A partial response is reported as `partial`; when all providers fail, status is `unavailable`.
- Exit codes: 0 = complete, 1 = partial data, 2 = unavailable or invalid CLI arguments.
- BLS CPI year-over-year inflation uses the exact same month one year earlier; an absent comparison remains missing. Treasury debt is expressed in USD billions. World Bank data may lag and be revised; Frankfurter reference rates are not real-time executable prices. FRED series may have separate usage terms. Consult providers' data licensing and attribution requirements.

Eurostat uses the current EU27_2020 aggregate, [unemployment series](https://ec.europa.eu/eurostat/databrowser/product/page/UNE_RT_M)
and [all-items HICP series](https://ec.europa.eu/eurostat/databrowser/product/page/TEICP000)
with the 2026 ECOICOP v2 classification and published annual-change unit `PCH_M12`.
The newest non-missing value is shown; a recent empty month is not zero.
The JSON and HTML preserve source update times and available latest/prior
observation flags (e.g. provisional or estimated). Source: European Commission,
Eurostat. Changes in percentage points are computed by this tool; see
[Eurostat reuse terms](https://ec.europa.eu/eurostat/help/copyright-notice).
Data may be revised and the dates are observation periods, not publication dates.

## A-share technical analysis / A 股走势研究

Use daily OHLCV data you have permission to access. This is a local, one-symbol research tool, **not** a real-time quote feed by default. It reports the last trading observation, MA5/10/20/60, 1/5/20/60-session returns, annualized 20-session volatility, full-sample drawdown and volume versus the previous 20 sessions. Metrics with insufficient data are null.

```bash
# Example only: the bundled six rows are explicitly synthetic.
python -m risk_intel_radar.ashare --csv examples/ashare_synthetic.csv
# Your own licensed historical file:
python -m risk_intel_radar.ashare --csv daily.csv --symbol 600519.SH --price-basis adjusted --out reports/ashare.json
```

Required CSV columns: `date,open,high,low,close,volume` (UTF-8, YYYY-MM-DD or YYYYMMDD). Optional `adjusted_close` and `symbol`; equivalent common Chinese header names are supported. Use consistent price/volume units and one symbol only. Dates are sorted, duplicate dates and malformed OHLCV are rejected. By default the tool uses a complete adjusted-close column if present; incomplete adjustment is not silently mixed with raw closes. Use `--price-basis raw` explicitly to analyze unadjusted prices. Corporate actions can distort raw-price returns. `--end` limits observations through that date.

**Optional Tushare Pro:** use a registered token only if your account has the required data and adjustment-factor permissions. The tool never asks you to pay or embeds credentials. Set `TUSHARE_TOKEN` in your local environment outside version control and run:

```bash
python -m risk_intel_radar.ashare --tushare 000001.SZ --start 20260101 --end 20261201 --price-basis adjusted
```

The adapter uses the documented [HTTPS REST interface](https://tushare.pro/document/1?doc_id=130), [daily](https://tushare.pro/document/2?doc_id=27) and [adj_factor](https://tushare.pro/document/2?doc_id=28), not unauthenticated market scraping. It computes forward-adjusted closes anchored to the latest returned trading date; incomplete factors are rejected. Tushare volume lots are converted to shares. If permissions or credentials are missing, use CSV instead; live Tushare access is not asserted without a permitted token. Comply with data licensing, do not redistribute quotes without authorization.

Macro and stock reports are intentionally separate. They do not imply that macro changes predict a specific stock.

## Test / 测试

```bash
python -m unittest discover -s tests -v
```

Offline tests use explicit synthetic fixtures and do not require keys or network. Run the quick-start command separately to verify current live availability.

For contributors, install build tools once (`python -m pip install "setuptools>=77" wheel`), then run:

```bash
python scripts/check_release.py
```

This command runs the offline suite, builds a wheel with package-index access disabled, installs that wheel into a fresh virtual environment, checks dependency and license metadata, and exercises both installed CLI entry points from outside the checkout. The bundled CSV is synthetic. GitHub Actions runs the same check for Python 3.10, 3.12 and 3.13; only the runner setup and initial build-tool installation require network access.

## Roadmap

- Additional licensed providers, configurable source selection, and rate-limit-aware local caching.
- Data snapshots, audit history, local caching and monitoring.
- User-configurable change thresholds and alert review, without opaque credit scores.

Research and educational tool; not a recommendation to trade, lend, discriminate or make an automated credit decision.
