# Changelog

## 1.0.0 — Initial web port
- Preserved original `MX_Global_Database.zip` logic unchanged (`check_part_usage.py`).
- Added Streamlit form, root facility filtering, Limble location overrides, tabular preview and Excel download.
- Added secure Windows Server + IIS + Scheduled Task deployment instructions.
- Added Rancher Desktop/Docker Compose and GitHub Actions/GHCR configuration.
- Added optional Prefect 3 GitHub-pull batch reporting flow.
- Added offline unit tests; live Oracle/MX/OEE DB connections not yet tested.

## v1.1.0 — Single Excel download UI
- Make one Excel (.xlsx) download explicit, with BOM / Documents / Equipment worksheets.
- Validate workbook sheet names before download.
- Preserve original report logic, formatting, DB connectors, Prefect and IIS settings.
