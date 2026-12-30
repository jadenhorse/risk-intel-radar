# Contributing / 贡献指南

Thank you for helping build a transparent public-data toolkit.

## Good first contributions

- Improve a documented, credential-free public provider.
- Add a reproducible fixture for a changed or missing source response.
- Improve a report's readability, attribution, or observation-date handling.
- Share a concrete research workflow that the existing CLI cannot support.

## Development
1. Fork and create a branch from `main`.
2. Run `python -m unittest discover -s tests -v`.
3. With setuptools ≥77 and wheel installed, run `python scripts/check_release.py`.
4. Open a PR and describe the user problem, change, regression tests, and source/license implications.

Use synthetic fixtures in tests. Never include API credentials, private account data, licensed quotes, or proprietary data in issues, commits, artifacts or examples. For provider additions, link the official API documentation, describe access limits, units, reporting periods, missing-value behavior and applicable data reuse terms. No scraping, misleading real-time claims, or opaque consumer-credit scores.

中文：欢迎提交数据源、质量校验、报告体验和研究工作流方面的改进。测试请使用明确标识的合成数据，保留来源、日期、单位和缺失信息，不要上传密钥、私人数据或未获授权的行情。
