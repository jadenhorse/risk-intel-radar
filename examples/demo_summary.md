# Snapshot comparison / 快照变化演示

**Synthetic demo / 合成数据（不是真实行情）.**

Two deterministic snapshots, 2025-01-01 and 2025-01-02. The dates are illustrative.

| Indicator | Classification | Earlier period | Earlier value | Current period | Current value | Absolute delta |
|---|---|---|---:|---|---:|---:|
| Annual growth | revised | 2024 | 3.1 | 2024 | 3.3 | 0.2 |
| Annual inflation | unchanged | 2024 | 1.8 | 2024 | 1.8 | 0.0 |
| Reference rate | new_period | 2025-01-01 | 1.25 | 2025-01-02 | 1.3 | 0.05 |
| Sample employment | new_series | — | — | 2024 | 61.5 | — |
| Sample policy rate | missing_series | 2024-12-01 | 2.7 | — | — | — |

Percent-valued series use percentage points; the sample reference-rate difference is an absolute change, not a return. Missing series are not zeros.

[Self-contained HTML source / download](demo_report.html)

Reproduce with:

```bash
python -m risk_intel_radar --demo baseline --out reports/baseline.json
python -m risk_intel_radar --demo --compare reports/baseline.json --html reports/demo.html --out reports/demo.json
```
