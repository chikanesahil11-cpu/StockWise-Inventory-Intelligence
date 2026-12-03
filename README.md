# StockWise — Inventory Intelligence & Replenishment

> **Synthetic Data Disclosure**: All entities, ledger movements, sales transactions, and procurement records in StockWise are **100% deterministic synthetic retail data** (`seed = 42`, **365 days** from `2025-01-01` to `2025-12-31` across **3 regional warehouses**, **10 suppliers**, and **90 SKUs**). No proprietary or customer data is used.

---

## 1. Executive Overview

**StockWise** is an end-to-end **Inventory Intelligence, Replenishment Optimization & BI Analytics Platform** built to unify operational SQLite accounting, statistical supply-chain diagnostics, automated Excel MIS reporting, a 4-page **Power BI Desktop** star-schema dashboard, and an executive **Streamlit + Plotly** web control tower.

Rather than duplicating formulas across tools, StockWise maintains a **single validated Python + SQLite analytical core** (`src/analytics/`) reconciled across every downstream deliverable:
- **Live Interactive Web App**: [StockWise Executive Control Tower (Streamlit Cloud)](https://stockwise-inventory-intelligence-qgithwqvnlxtv8v7pskxe8.streamlit.app/) (*Midnight Obsidian + Champagne Gold* 6-tab control tower with `As-Of Date`, `Lookback Window`, `Warehouse`, and `Category` filters)
- **Executive PDF Portfolio Report**: [`docs/StockWise_Executive_Report.pdf`](docs/StockWise_Executive_Report.pdf) (3-page shareable PDF summary with KPIs, FIFO & ABC diagnostics, Supplier Scorecard, and live screenshots)
- **Primary BI Deliverable**: [`powerbi/stockwise_dashboard.pbix`](powerbi/stockwise_dashboard.pbix) (4 report pages, star-schema model, live DAX measures)
- **Automated Executive Workbook**: [`outputs/mis_reports/stockwise_mis_report_2025-12-31.xlsx`](outputs/mis_reports/stockwise_mis_report_2025-12-31.xlsx) (6 formatted sheets, formulas, charts, AutoFilters, conditional formatting)
- **Web App Source**: [`dashboard/app.py`](dashboard/app.py)

---

## 2. Business Problem & Value Delivered

Multi-warehouse retail operations frequently struggle with fragmented spreadsheet definitions, hidden stockout-constrained demand, overly simplistic reorder buffers, and inaccurate stock-ageing proxies. StockWise addresses these gaps directly:

- **Ledger-First Balance Integrity**: Daily snapshots are materialized directly from an immutable `stock_movements` ledger, enforcing `0 <= quantity_reserved <= quantity_on_hand` and preventing silent drift.
- **Safety Stock Optimization (`MVP 7d` vs. `Statistical Z = 1.65`)**: Replaces flat 7-day demand buffers with demand-variability and actual supplier lead-time safety stock, reducing suggested reorder spend from **2,131,387.78 (653 units)** to **1,341,796.22 (487 units)** (`-789,591.56` cost delta across 270 evaluated warehouse-SKU pairs as of `2025-12-31`) while re-allocating buffer toward higher-variability items.
- **Exact FIFO Batch Ageing vs. Last-Receipt Proxy**: Replays cumulative inflows (`PO_RECEIPT`, `RETURN_RESTOCKABLE`, `ADJUSTMENT`) in chronological FIFO layers and reconciles `100%` of closing units (`11,834`), exposing distortions hidden by naive last-receipt ageing dates.
- **Stockout-Separated Demand Diagnostics**: Separates genuine slow-moving / declining demand from `STOCKOUT_CONSTRAINED_LOW_SALES` periods using `unfulfilled_qty` and zero-available stockout days.
- **History-Gated Supplier Scoring**: Evaluates suppliers with `>= 3` completed POs using a composite index (**50% OTD + 35% Fill Rate + 15% Delay Penalty**) while flagging low-history suppliers (`SUP-010`) as `INSUFFICIENT_HISTORY` rather than fabricating misleading scores.

---

## 3. System Architecture

```text
sql/schema.sql (12 normalized SQLite tables · PRAGMA foreign_keys = ON)
        │
        ▼
src/data_generation/synthetic_generator.py (seed=42 · 365 days · ledger-first movements)
        │
        ▼
src/validation/data_validator.py  [9 integrity, FK, duplicate & ledger-to-snapshot checks]
        │
        ├──► Core MVP Analytics (Phase 4)
        │      ├── inventory_overview.py      · On-hand, reserved, available, valuation, stockout %
        │      ├── stock_ageing.py            · Approximate last-receipt ageing & dead-stock flags
        │      ├── inventory_turnover.py      · Shipped COGS, avg daily inventory, ITR, DIO
        │      ├── reorder_engine.py          · Fixed 7-day buffer ROP & MOQ rounding
        │      ├── supplier_performance.py    · OTD %, fill rate %, avg delay, overdue open POs
        │      └── warehouse_performance.py   · Regional valuation, fill rate & stockout comparison
        │
        ├──► Advanced Analytics (Phase 5)
        │      ├── advanced_reorder.py        · Statistical Z=1.65 safety stock & lead-time history
        │      ├── reorder_comparison.py      · SKU-level & company MVP vs. Statistical delta
        │      ├── fifo_ageing.py             · Exact FIFO batch replay (270/270 pairs reconciled)
        │      ├── abc_classification.py      · Annual consumption Pareto A/B/C + Zero Consumption
        │      ├── demand_trends.py           · Prior vs. recent window + stockout separation
        │      └── supplier_scorecard.py      · Weighted composite 0–100 score + risk tiers
        │
        └──► Presentation & BI Layer
               ├── powerbi/stockwise_dashboard.pbix  ◄── outputs/powerbi_data/*.csv (Star Schema)
               ├── outputs/mis_reports/*.xlsx        ◄── src/reporting/mis_exporter.py
               └── dashboard/app.py                  ◄── Interactive Midnight Obsidian Web UI
```

---

## 4. Verified Dashboard Previews

### Interactive Executive Control Tower (Streamlit + Plotly)

Designed in the **Midnight Obsidian + Champagne Gold** enterprise system (`#0B0F14` canvas, `#131A22` surface cards, `#D6B875` accent, `#8FA9C4` secondary series):

| Company Overview & Turnover | Reorder Engine (MVP vs. Statistical) | Supplier Composite Scorecard |
| :---: | :---: | :---: |
| ![Streamlit Executive Overview](docs/screenshots/streamlit_overview.png) | ![Streamlit Reorder Engine](docs/screenshots/streamlit_reorder_engine.png) | ![Streamlit Supplier Scorecard](docs/screenshots/streamlit_supplier_scorecard.png) |

### Primary BI Deliverable — Power BI Desktop (4 Pages)

| Page 1: Executive Overview | Page 2: Inventory Intelligence |
| :---: | :---: |
| ![Power BI Page 1 Executive Overview](powerbi/screenshots/page1_executive_overview.png) | ![Power BI Page 2 Inventory Intelligence](powerbi/screenshots/page2_inventory_intelligence.png) |
| **Page 3: Replenishment & Demand** | **Page 4: Supplier Performance** |
| ![Power BI Page 3 Replenishment Demand](powerbi/screenshots/page3_replenishment_demand.png) | ![Power BI Page 4 Supplier Performance](powerbi/screenshots/page4_supplier_performance.png) |

---

## 5. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Language & Runtime** | Python `3.10+` (verified on Python `3.14.2`) |
| **Database & SQL** | SQLite 3 (12 normalized operational tables + analytical Star-Schema views) |
| **Data Processing** | `pandas`, `numpy` |
| **Business Intelligence** | Microsoft Power BI Desktop (`.pbix` / `.pbip` + DAX) |
| **Excel Automation** | `openpyxl` (formulas, AutoFilters, freeze panes, charts, conditional formatting) |
| **Web Application** | `streamlit`, `plotly` |
| **Quality Assurance** | `pytest`, `unittest`, `streamlit.testing.v1.AppTest` |

---

## 6. Reconciled Production KPI Baseline (`2025-12-31`)

All three reporting surfaces (SQLite Python analytics, Excel MIS workbook, Power BI `.pbix`, and Streamlit web app) reconcile on the full 365-day production dataset (`data/stockwise.db`):

| KPI | Verified Value (`2025-12-31`) |
| :--- | ---: |
| **Warehouse-SKU Pairs Evaluated** | `270` (`3` warehouses × `90` SKUs) |
| **Total On-Hand Stock** | `11,834` units |
| **Reserved Stock** | `50` units |
| **Available-to-Sell Stock** | `11,784` units |
| **Open Purchase Order Quantity** | `6,390` units |
| **Inventory Position** | `18,174` units |
| **Closing Inventory Valuation** | `19,948,314.73` |
| **90-Day Shipped COGS** | `100,899,670.94` |
| **90-Day Annualized Turnover / DIO** | `20.73x/yr` / `17.61` days |
| **MVP vs. Statistical (`Z=1.65`) Reorder Units** | `653` vs. `487` units (`12` SKUs each) |
| **FIFO Ageing Reconciliation** | `270 / 270` pairs (`11,834` units, 100% matched) |

---

## 7. Project Structure

```text
StockWise — Inventory Intelligence & Replenishment/
├── .streamlit/
│   └── config.toml                    # Midnight Obsidian Streamlit dark theme configuration
├── config/
│   └── settings.py                    # Central paths, KPI defaults, Z-score & ageing parameters
├── dashboard/
│   └── app.py                         # Interactive 6-tab Streamlit + Plotly executive control tower
├── docs/
│   ├── screenshots/                   # Verified Streamlit UI screenshots
│   ├── architecture.md                # Operational & star-schema architecture
│   ├── kpi_definitions.md             # Core MVP KPI formulas & accounting rules
│   ├── kpi_definitions_advanced.md    # Statistical SS, FIFO proxy & scorecard specs
│   └── interview_guide.md             # Trade-offs & engineering design notes
├── outputs/
│   └── mis_reports/
│       └── stockwise_mis_report_2025-12-31.xlsx  # 6-sheet automated Excel MIS workbook
├── powerbi/
│   ├── stockwise_dashboard.pbix       # Primary 4-page Power BI Desktop deliverable
│   ├── StockWise.pbip                 # Power BI Project source (SemanticModel + Report)
│   ├── dax_measures.md                # Validated DAX measure definitions
│   ├── pbix_build_guide.md            # Star-schema model & relationship build reference
│   ├── README.md                      # Power BI usage & metric summary
│   └── screenshots/                   # Genuine rendered Power BI screenshots (4 pages)
├── sql/
│   ├── schema.sql                     # Normalized SQLite DDL (12 tables)
│   └── star_schema_views.sql          # Star-schema views powering Power BI export
├── src/
│   ├── analytics/                     # Phase 4 MVP & Phase 5 Advanced analytical modules
│   ├── data_generation/               # Deterministic synthetic retail generator (seed=42)
│   ├── database/                      # SQLite connection & schema initializer
│   ├── reporting/                     # Power BI Star-Schema CSV & Excel MIS exporters
│   ├── utils/                         # Structured logging utilities
│   └── validation/                    # 9-point integrity & ledger reconciliation gate
├── tests/                             # Automated pytest / unittest regression suites
├── .env.example                       # Optional local configuration template
├── main.py                            # End-to-end validation, Star-Schema & MIS CLI pipeline
├── requirements.txt                   # Verified Python dependencies
└── run_stockwise.bat                  # Windows 1-click environment check & dashboard launcher
```

---

## 8. Quickstart & Local Execution

### 1. Clone & Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Initialize Database & Run Full Export Pipeline

*(Required once on a fresh clone to generate `data/stockwise.db`, `outputs/powerbi_data/*.csv`, and MIS exports. Never silently overwrites an existing database unless `--regenerate` is explicitly passed.)*

```bash
python main.py
```

Optional CLI flags:
- `python main.py --regenerate` — Rebuild `data/stockwise.db` cleanly from `seed=42`
- `python main.py --as-of 2025-12-31 --lookback-days 90` — Export for a specific anchor date/window
- `python -m src.validation.data_validator` — Run the 9-point SQLite integrity & ledger reconciliation gate
- `python -m src.analytics.run_mvp_analytics` / `python -m src.analytics.run_advanced_analytics` — Print CLI analytics summaries

### 3. Launch or Open the Interactive Web Dashboard

**Live Public Demo (Streamlit Community Cloud):**
Open [https://stockwise-inventory-intelligence-qgithwqvnlxtv8v7pskxe8.streamlit.app/](https://stockwise-inventory-intelligence-qgithwqvnlxtv8v7pskxe8.streamlit.app/) — automatically initializes the deterministic `seed=42` synthetic database on cloud startup with zero local setup required.

**Windows 1-Click Launcher:**
Double-click [`run_stockwise.bat`](run_stockwise.bat) (verifies Python, required libraries, and `data/stockwise.db`, then launches Streamlit).

**Command Line (Windows / macOS / Linux):**
```bash
python -m streamlit run dashboard/app.py
```
> **Cloud / Fresh-Environment Readiness**: When `dashboard/app.py` starts without an existing `data/stockwise.db` (such as on Streamlit Community Cloud), it automatically bootstraps the deterministic synthetic database (`seed=42`) on first run unless `STOCKWISE_REQUIRE_LOCAL_DB=1` is set in `.env`.

---

## 9. Using the Power BI & Excel Deliverables

- **Power BI Desktop**: Open [`powerbi/stockwise_dashboard.pbix`](powerbi/stockwise_dashboard.pbix) directly in Microsoft Power BI Desktop (`v2.160+`). The report includes an embedded data cache (`DataModel`), 8 star-schema tables with 1-to-many single-direction relationships (`dim_date` marked as date table), and validated DAX measures documented in [`powerbi/dax_measures.md`](powerbi/dax_measures.md). To refresh from newly generated local CSVs, update the `PowerBiDataFolder` parameter or point Power BI Desktop to `outputs/powerbi_data/`. See [`powerbi/README.md`](powerbi/README.md) for full details.
- **Excel MIS Workbook**: Open [`outputs/mis_reports/stockwise_mis_report_2025-12-31.xlsx`](outputs/mis_reports/stockwise_mis_report_2025-12-31.xlsx) in Excel or LibreOffice Calc to review all 6 sheets (`Executive Summary`, `Reorder Action Plan`, `Stock Ageing`, `ABC & Demand Trends`, `Supplier Scorecard`, `Warehouse & Turnover`) with live Excel totals/variances, conditional risk highlighting, and charts.

---

## 10. Automated Testing & Quality Assurance

Run the complete test suite (`tests/` uses isolated temporary databases and temporary output directories so production exports in `outputs/` are never overwritten):

```bash
python -m pytest -v
```

Coverage spans:
- Data integrity, foreign keys, negative/reserved bounds, and ledger-to-snapshot reconciliation (`test_validation.py`)
- Core MVP inventory, turnover, supplier, and warehouse KPIs (`test_analytics_mvp.py`)
- MVP reorder & safety stock calculations (`test_reorder_engine.py`)
- Exact FIFO layer replay vs. approximate ageing reconciliation (`test_fifo_ageing.py`)
- Statistical `Z=1.65` reorder, ABC Pareto, demand trend stockout separation, and scorecard history gates (`test_advanced_analytics.py`)
- Star-Schema CSV referential integrity, Excel MIS structure/formulas/charts, pipeline isolation, and Streamlit `AppTest` UI workflows (`test_reporting_and_star_schema.py`)

---

## 11. Known Analytical Caveats

- **Stock Ageing Proxy Disclosures**: `purchase_receipt_items` traces `PO_RECEIPT` layers directly, whereas `RETURN_RESTOCKABLE` and positive `ADJUSTMENT` inflows lack inbound purchase lot timestamps and are tracked explicitly as FIFO proxy units (`447` returns + `11` adjustments as of `2025-12-31`).
- **Low-History Supplier Exclusion**: `SUP-010` holds `< 3` completed POs and returns `INSUFFICIENT_HISTORY` (`NULL`/`BLANK()` composite score) in Python, Excel MIS, Power BI, and Streamlit rather than assigning an ungrounded reliability rating.
- **Power BI Unlinked Fact Scope**: `fact_reorder_recommendations` is snapshot-grain without `supplier_id` foreign-key slicing on supplier performance pages beyond its primary supplier attribute; relationships are documented in [`powerbi/pbix_build_guide.md`](powerbi/pbix_build_guide.md).

---

## 12. Future Roadmap

- Multi-echelon safety stock allocation and dynamic service-level (`Z`) tuning by ABC class (`A=98%`, `B=95%`, `C=90%`)
- Automated anomaly detection alerts for sudden supplier lead-time drift and stockout-constrained SKU spikes
- Containerized `Dockerfile` + GitHub Actions CI workflow running `pytest` on every pull request
