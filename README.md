# Risk Intel Radar

**Public data, transparent signals. / 公开数据驱动的风险情报雷达**

A lightweight Python toolkit that turns public macroeconomic statistics and foreign exchange reference rates into traceable JSON and a self-contained HTML report. No runtime dependencies or required API keys.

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
| [FRED](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) | Monthly US federal funds rate and unemployment | Optional registered API key |

Set the `FRED_API_KEY` environment variable locally to enable FRED. Obtain your key [here](https://fred.stlouisfed.org/docs/api/api_key.html). Never commit API keys or upload private data. Errors and output URLs intentionally omit credentials.

## Method / 计算口径

- Each macroeconomic value uses the latest non-null observation for the selected country and indicator. Differences in percent-valued indicators are expressed in percentage points.
- FX rates are quoted as units of quote currency per base currency. Change is the relative percentage difference between the latest and preceding available dates within a 14-day window.
- Missing data are never replaced with zero or invented values. A partial response is reported as `partial`; when all providers fail, status is `unavailable`.
- Exit codes: 0 = complete, 1 = partial data, 2 = unavailable or invalid CLI arguments.
- World Bank data may lag and be revised; Frankfurter reference rates are not real-time executable prices. FRED series may have separate usage terms. Consult providers' data licensing and attribution requirements.

## Test / 测试

```bash
python -m unittest discover -s tests -v
```

Offline tests use explicit synthetic fixtures and do not require keys or network. Run the quick-start command separately to verify current live availability.

## Roadmap

- More provider adapters with authenticated configuration and rate-limit handling.
- Data snapshots, audit history, local caching and monitoring.
- User-configurable change thresholds and alert review, without opaque credit scores.

Research and educational tool; not a recommendation to trade, lend, discriminate or make an automated credit decision.
