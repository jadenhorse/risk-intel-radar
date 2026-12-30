"""Render a self-contained, read-only HTML dashboard from normalized data."""
from html import escape
from urllib.parse import urlsplit


def esc(value):
    return escape(str(value) if value is not None else "—", quote=True)


def fmt(value):
    return "—" if value is None else f"{value:.4f}".rstrip("0").rstrip(".")


def comparison_panel(comparison):
    if not comparison:
        return ""
    labels = {
        "new_period": "New period / 新观测期", "revised": "Revised / 同期修订",
        "unchanged": "Unchanged / 未变", "older_period": "Older period / 观测期回退",
        "new_series": "New to snapshot / 新出现", "missing_series": "Missing from snapshot / 当前缺失",
    }
    summary = " · ".join(f"{esc(labels[k])}: {esc(v)}" for k, v in comparison["counts"].items())
    rows = []
    for item in comparison["series"]:
        values = [labels[item["kind"]], item["source"], item["geography"], item["indicator"],
                  item["before_period"], fmt(item["before_value"]), item["after_period"],
                  fmt(item["after_value"]), fmt(item["delta"]) +
                  (" " + item["delta_unit"] if item["delta"] is not None else "")]
        rows.append("<tr>" + "".join(f"<td>{esc(value)}</td>" for value in values) + "</tr>")
    return f"""<div class="panel"><h2>Snapshot changes / 快照变化</h2>
<p><small>Baseline UTC: {esc(comparison["baseline_retrieved_at_utc"])} · baseline status:
{esc(comparison["baseline_status"])} · current status: {esc(comparison["current_status"])}</small></p>
<p>{summary}</p><table><thead><tr><th>Change type</th><th>Source</th><th>Market</th><th>Indicator</th>
<th>Baseline period</th><th>Baseline value</th><th>Current period</th><th>Current value</th>
<th>Snapshot delta</th></tr></thead><tbody>{"".join(rows)}</tbody></table>
<p><small>Snapshot delta is an absolute difference in reported values, not a period-on-period return.
Missing series may be unrequested or temporarily unavailable; no zero is inferred.</small></p></div>"""


def html_report(report):
    rows = []
    for item in report["observations"]:
        url = item["source_url"]
        link = (f'<a href="{esc(url)}" rel="noopener noreferrer">{esc(item["source"])}</a>'
                if urlsplit(url).scheme == "https" else esc(item["source"]))
        values = [item["geography"], item["indicator"], item["period"],
                  fmt(item["value"]) + " " + item["unit"],
                  item["previous_period"], fmt(item["previous_value"]), 
                  fmt(item["change"]) + (" " + item["change_unit"] if item["change"] is not None else ""),
                  item.get("source_updated"), item.get("observation_status"),
                  item.get("previous_observation_status")]
        rows.append("<tr>" + "".join(f"<td>{esc(value)}</td>" for value in values)
                    + f"<td>{link}</td></tr>")
    errors = "".join(f'<li>{esc(e["source"])} · {esc(e["indicator"])}: {esc(e["error"])}</li>'
                     for e in report["errors"]) or "<li>None / 无</li>"
    demo = ('<p class="demo" role="status">SYNTHETIC DEMO / 合成演示数据 — not live market data</p>'
            if report.get("data_mode") == "synthetic" else "")
    comparison = comparison_panel(report.get("comparison"))
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Risk Intel Radar</title>
<style>body{{font-family:system-ui,sans-serif;background:#f3f6fa;color:#14243b;margin:0}}main{{max-width:1200px;margin:auto;padding:24px}}h1{{font-size:clamp(1.8rem,4vw,3rem);margin:0}}.panel{{background:white;border:1px solid #dbe3ef;border-radius:14px;padding:16px;margin-top:18px;overflow-x:auto}}.status{{font-weight:700;color:#145a80}}.demo{{background:#fff4d6;color:#704500;padding:12px;border:1px solid #deb657;border-radius:10px;font-weight:700}}table{{border-collapse:collapse;width:100%;font-size:14px;min-width:840px}}th,td{{padding:12px;text-align:left;border-bottom:1px solid #e5eaf1}}th{{background:#e8f0f9}}a{{color:#005da8}}small{{color:#59677a}}</style></head>
<body><main><small>PUBLIC DATA / MACRO & FX</small><h1>Risk Intel Radar</h1><p>宏观经济与汇率观察 · Source-backed observations</p>
{demo}<p class="status">Data status: {esc(report["status"])} · {len(report["observations"])} observations</p>
<small>Retrieved UTC: {esc(report["retrieved_at_utc"])} · Annual and daily observations may have different dates.</small>
<div class="panel"><table><thead><tr><th>Market</th><th>Indicator</th><th>Period</th><th>Latest</th><th>Prior period</th><th>Prior value</th><th>Change</th><th>Source updated</th><th>Latest flag</th><th>Prior flag</th><th>Source</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
{comparison}
<div class="panel"><h2>Unavailable data / 缺失信息</h2><ul>{errors}</ul><p>FRED: {esc(report["sources"]["fred"])} · Additional official sources: {esc(report["sources"].get("extended", "not configured"))}</p></div>
<p><small>Reference statistics, not trading quotes, forecasts or credit decisions. Change is versus the preceding available observation, not necessarily the preceding calendar period. Source flags, where supplied, are provider codes; consult the linked data source. Eurostat data are attributed to the European Commission, Eurostat.</small></p>
</main></body></html>"""
