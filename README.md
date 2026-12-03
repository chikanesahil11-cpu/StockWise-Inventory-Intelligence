# StockWise — Inventory & Supply Chain Intelligence

> *"Transform inventory data into actionable business decisions."*

> **Synthetic Data Disclosure**: Default demo metrics in StockWise are **100% deterministic synthetic retail data** (`seed = 42`, **365 days** from `2025-01-01` to `2025-12-31` across **3 regional warehouses**, **10 suppliers**, and **90 SKUs**). Never present synthetic metrics as live company performance. Users may also upload their own validated `.csv` or `.xlsx` datasets into isolated storage via the **Import Data** workflow.

---

## 1. Executive Overview

**StockWise** is a full-stack **Business Intelligence and Decision Intelligence Platform** built for Data, BI, MIS, and Supply Chain Analysts. Rather than duplicating KPI logic across disconnected tools, StockWise maintains a **single validated Python + SQLite analytical core** (`src/analytics/`) that reconciles 1:1 across four synchronized deliverables:

| Layer | Deliverable | Role |
| :--- | :--- | :--- |
| **Enterprise Web App (Live)** | [Live React + FastAPI BI App](https://stockwise-intelligence.onrender.com) · [`frontend/`](frontend/) · [`backend/`](backend/) | Interactive 5-module BI workspace + 7-step CSV/Excel Data Import wizard (*Dark & Light themes*, persistent theme toggle, ambient cursor glow, lazy route chunking) |
| **Primary BI File** | [`powerbi/stockwise_dashboard.pbix`](powerbi/stockwise_dashboard.pbix) | 4-page Power BI Desktop Star-Schema report & DAX measures |
| **Automated MIS** | [`outputs/mis_reports/stockwise_mis_report_2025-12-31.xlsx`](outputs/mis_reports/stockwise_mis_report_2025-12-31.xlsx) | 6-sheet Excel MIS workbook with live formulas, charts, AutoFilters & risk highlighting |
| **Streamlit Demo & PDF** | [Live Streamlit Cloud Demo](https://stockwise-inventory-intelligence-qgithwqvnlxtv8v7pskxe8.streamlit.app/) · [`docs/StockWise_Executive_Report.pdf`](docs/StockWise_Executive_Report.pdf) | Secondary Streamlit dashboard & 3-page shareable executive report PDF |

---

## 2. Business Problem & Value Delivered

Multi-warehouse retail teams often face fragmented spreadsheets, disguised stockout demand, flat reorder buffers, and inaccurate stock-ageing proxies. StockWise directly solves these analytical challenges:

1. **Ledger-First Stock Accounting**: Daily `inventory_snapshots` materialize directly from an immutable `stock_movements` ledger enforcing `0 <= reserved <= on_hand` (`9/9` validation checks passed, `0` violations).
2. **Statistical Safety Stock (`Z = 1.65`) vs. Fixed `7`-Day Buffer**: Incorporates daily demand standard deviation and actual completed-PO supplier lead-time variability, shifting suggested orders from **653 units (`2,131,387.78`)** to **487 units (`1,341,796.22`)** as of `2025-12-31` *(explicitly noting that lower proposed spend reflects tighter statistical buffers on low-variability SKUs, not automatically realized cash savings)*.
3. **Exact FIFO Batch Ageing vs. Last-Receipt Approximation**: Replays cumulative inflows (`OPENING_BALANCE`, `PO_RECEIPT`, `TRANSFER_IN`, `RETURN_RESTOCKABLE`, `ADJUSTMENT`) and reconciles `270/270` warehouse-SKU pairs (`11,834` units, `100%` match), exposing distortions from last-receipt age resets while explicitly flagging proxy inflows lacking PO lot dates (`447` returns, `11` adjustments).
4. **Stockout-Constrained Demand Separation**: Separates genuine slow movers (`7` pairs) from `STOCKOUT_CONSTRAINED_LOW_SALES` (`11` pairs) using `unfulfilled_qty` and zero-available stockout days.
5. **History-Gated Supplier Composite Scorecard**: Scores suppliers with `>= 3` completed POs (**50% OTD + 35% Fill Rate + 15% Delay Penalty**) while flagging low-history suppliers (`SUP-010`) as `INSUFFICIENT_HISTORY` (`BLANK`/`NULL`) instead of fabricating misleading ratings.
6. **Self-Service CSV / Excel Dataset Onboarding**: Lets analysts upload external `.csv` or `.xlsx` datasets via a guarded 7-step mapping & validation wizard stored in isolated SQLite storage (`data/imported/stockwise_imported.db`), switching seamlessly between Demo and Imported datasets.

---

## 3. System Architecture

```text
sql/schema.sql (12 normalized SQLite tables · PRAGMA foreign_keys = ON)
        │
        ├──► data/stockwise.db (Deterministic Demo · seed=42 · 365 days)
        │         └── src/validation/data_validator.py  [9 integrity & ledger checks]
        │
        ├──► data/imported/stockwise_imported.db (Isolated User CSV/XLSX Uploads)
        │         └── backend/importer.py  [7-step staging, mapping, validation & commit]
        │
        ▼
src/analytics/                              [Single Validated Business Logic Core]
  ├── Phase 4 MVP : inventory_overview, stock_ageing, inventory_turnover,
  │                 reorder_engine, supplier_performance, warehouse_performance
  └── Phase 5 Adv : advanced_reorder (Z=1.65), reorder_comparison, fifo_ageing,
                    abc_classification, demand_trends, supplier_scorecard
        │
        ├──► backend/ (FastAPI REST API, Data Importer, Rule Insights & CSV/Excel/PDF Exports)
        │         └──► frontend/ (React 19 + TypeScript + Vite + Tailwind v4 + Recharts)
        │
        ├──► powerbi/stockwise_dashboard.pbix  ◄── outputs/powerbi_data/*.csv (Star Schema)
        ├──► outputs/mis_reports/*.xlsx        ◄── src/reporting/mis_exporter.py
        └──► dashboard/app.py                  ◄── Hosted Streamlit Cloud Demo (seed=42)
```

---

## 4. Analytical Modules, Data Import & Verified Screenshots

### Interactive React BI Application (Dark & Light Themes)

| Module 1: Executive Overview (Dark Theme) | Module 2: Inventory Intelligence & Drill-Down |
| :---: | :---: |
| ![React Executive Overview](docs/screenshots/react_executive_overview.png) | ![React Inventory Intelligence](docs/screenshots/react_inventory_intelligence.png) |
| **Module 3: Replenishment Intelligence** | **Module 4: Supplier & Procurement Analytics** |
| ![React Replenishment Intelligence](docs/screenshots/react_replenishment.png) | ![React Supplier Analytics](docs/screenshots/react_suppliers.png) |
| **Module 5: Rule-Based Business Insights (Light Theme)** | **Module 6: CSV / Excel Data Import Wizard** |
| ![React Business Insights Light Mode](docs/screenshots/react_insights_light.png) | ![React Data Import Wizard](docs/screenshots/react_import_data.png) |
| **Workspace Authentication (Sign-In Gate)** | **Mobile Responsive Layout (`390×844`)** |
| ![React Login Page](docs/screenshots/react_login.png) | ![React Mobile Overview](docs/screenshots/react_mobile_overview.png) |

- **Workspace Authentication**: Interactive sign-in page (`analyst@stockwise.demo` / `StockWise2025!`, or 1-click Demo Analyst / Supply Chain Lead buttons) backed by `POST /api/auth/login`, session persistence, and sidebar Sign Out.
- **Mobile-First Responsive Shell**: Dedicated two-row mobile header with full title readability, collapsible filter drawer, darkened navigation scrim, 2-column KPI grid, full-width horizontal Stock Health Y-axis formatting, and scrollable table swipe hints.

- **Module 1 — Executive Overview**: Answers *"How healthy is the company's inventory position?"* via valuation, available/reserved/open PO balances, turnover, DIO, stockout rates, valuation trend, monthly demand fulfillment, warehouse comparison, ABC donut, stock health, critical alerts, and executive insights.
- **Module 2 — Inventory Intelligence**: Answers *"Where is capital trapped, and which products need attention?"* with interactive **Company -> Warehouse -> Category -> Product/SKU** drill-down, ABC Pareto chart, FIFO vs. approximate ageing comparison, dead stock / slow-moving / stockout-constrained slices, sorting, search, pagination, and SKU network inspector.
- **Module 3 — Replenishment Intelligence**: Answers *"What should the business reorder, and why?"* with MVP vs. Statistical `Z=1.65` order/cost/safety-stock comparisons, demand vs. available stock chart, action distribution, overdue open PO table, and per-SKU plain-English decision rationales.
- **Module 4 — Supplier & Procurement Analytics**: Answers *"Which suppliers are reliable and where are procurement problems occurring?"* with weighted score ranking, OTD vs. Fill Rate scatter analysis, delay days, procurement spend distribution, and `< 3 PO` history protection.
- **Module 5 — Business Insights**: Answers *"What should management investigate or improve?"* using **deterministic, formula-traceable rules** (not AI guesses), each detailing Observation, Supporting KPI/Evidence, Business Impact, Recommended Action, and direct module navigation.
- **Import Data Workflow**: 7-step guided pipeline supporting `.csv` & `.xlsx` (10 MB cap) across `inventory`, `sales`, `purchase_orders`, `suppliers`, and `stock_movements`. Includes downloadable templates & Data Dictionary, Excel sheet selection, alias-assisted column mapping, row preview, row-level validation with downloadable rejection CSV, transactional SQLite commit, Import History Ledger, Demo vs. Imported dataset switcher, Reset-to-Demo cleanup, and graceful unavailability notices when optional datasets (e.g., `stock_movements` for FIFO ageing) have not been uploaded yet.
- **Global Filters**: All analytics views synchronize across `Trend From`, `As-Of Date`, `Lookback Window` (`30d`–`180d`), `SKU`, `Supplier`, `Warehouses`, and `Categories`, plus one-click **Scoped CSV**, **Excel MIS (`.xlsx`)**, and **Executive PDF** downloads.

### Primary BI Deliverable — Power BI Desktop (`.pbix`, 4 Pages)

| Page 1: Executive Overview | Page 2: Inventory Intelligence |
| :---: | :---: |
| ![Power BI Page 1](powerbi/screenshots/page1_executive_overview.png) | ![Power BI Page 2](powerbi/screenshots/page2_inventory_intelligence.png) |
| **Page 3: Replenishment & Demand** | **Page 4: Supplier Performance** |
| ![Power BI Page 3](powerbi/screenshots/page3_replenishment_demand.png) | ![Power BI Page 4](powerbi/screenshots/page4_supplier_performance.png) |

---

## 5. Reconciled Production KPI Baseline (`2025-12-31`)

All metrics reconcile across SQLite Python analytics, FastAPI + React, Excel MIS, Power BI `.pbix`, and Streamlit:

| KPI | Verified Baseline (`2025-12-31`) |
| :--- | ---: |
| **Active Warehouse-SKU Pairs** | `270` (`3` warehouses × `90` SKUs) |
| **Total On-Hand / Reserved / Available** | `11,834` / `50` / `11,784` units |
| **Open Purchase Orders / Inventory Position** | `6,390` / `18,174` units |
| **Closing Inventory Valuation** | `19,948,314.73` |
| **Availability / Physical Stockout Rate** | `0.37%` / `0.37%` |
| **90-Day Shipped COGS** | `100,899,670.94` |
| **90-Day Annualized Turnover / DIO** | `20.73x` (`20.7324`) / `17.61` days |
| **MVP vs. Statistical (`Z=1.65`) Order Units** | `653` (`2,131,387.78`) vs. `487` (`1,341,796.22`) |
| **FIFO Ageing Reconciliation** | `270 / 270` pairs (`11,834` units, `100%` matched) |

---

## 6. Technology Stack & Project Structure

- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS v4, Recharts, Lucide React
- **Backend**: FastAPI, Uvicorn, Pydantic, `python-multipart`
- **Analytics & Data**: Python (`3.10+`, verified on `3.14.2`), SQLite 3, `pandas`, `numpy`, `openpyxl`
- **BI & Reporting**: Microsoft Power BI Desktop (`.pbix` / `.pbip` + DAX), Excel MIS (`.xlsx`), Streamlit (hosted demo)
- **Testing**: `pytest`, `unittest`, live HTTP FastAPI & import tests, `AppTest`

```text
StockWise — Inventory Intelligence & Replenishment/
├── backend/                     # FastAPI REST API, CSV/XLSX importer, insights & exports
│   ├── app.py
│   ├── importer.py              # Staged validation, templates, data dictionary & isolated DB
│   ├── insights.py
│   └── services.py
├── frontend/                    # React + TypeScript + Vite + Tailwind + Recharts BI App
│   ├── src/modules/             # Executive, Inventory, Replenishment, Suppliers, Insights & ImportData
│   ├── src/components/          # Reusable UI primitives, AmbientGlow & theme system
│   └── dist/                    # Pre-built code-split SPA served directly by FastAPI
├── config/settings.py           # Central paths, KPI thresholds, Z-score & ageing buckets
├── dashboard/app.py             # Hosted Streamlit Cloud demo app
├── docs/                        # Architecture, KPI specs, screenshots & StockWise_Executive_Report.pdf
├── outputs/mis_reports/         # Automated 6-sheet Excel MIS workbook (.xlsx)
├── powerbi/                     # Primary Power BI Desktop (.pbix / .pbip), DAX guide & screenshots
├── sql/                         # Normalized operational DDL + Star-Schema SQL views
├── src/                         # Core generator, 9-check validator, MVP & Advanced analytics, exporters
├── tests/                       # 49 automated unit, import, HTTP API & reconciliation tests
├── Dockerfile                   # Single-container FastAPI + React + seeded SQLite production image
├── render.yaml                  # Render Web Service Blueprint (/api/health check)
├── main.py                      # End-to-end CLI data validation, Power BI CSV & Excel MIS pipeline
├── requirements.txt             # Verified Python dependencies
└── run_stockwise.bat            # Windows 1-click FastAPI + React launcher (port 8000)
```

---

## 7. Quickstart & Local Setup

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Initialize Database & Generate BI Deliverables
*(Required once on a fresh clone; never overwrites an existing database unless `--regenerate` is passed.)*
```bash
python main.py
```

### 3. Launch StockWise (FastAPI + React Full-Stack App)
**Windows 1-Click:** Double-click [`run_stockwise.bat`](run_stockwise.bat)  
**CLI:**
```bash
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```
Then open **http://127.0.0.1:8000/** (serves the pre-built React production bundle alongside `/api/*`).

*(Optional Frontend Dev Hot-Reload Mode)*:
```bash
# Terminal 1: python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
# Terminal 2 (cd frontend): npm install && npm run dev   # http://localhost:5173
```

---

## 8. Cloud Deployment (`render.yaml` & `Dockerfile`)

StockWise includes both a Docker image ([`Dockerfile`](Dockerfile)) and a Render Blueprint ([`render.yaml`](render.yaml)) to host the full FastAPI + React web app with `/api/health` readiness probes:

- **Option A — Render Blueprint**: Connect this GitHub repository in [Render](https://dashboard.render.com/) -> **New +** -> **Blueprint** (auto-detects [`render.yaml`](render.yaml), builds `frontend/dist`, seeds the synthetic database via `python main.py` if needed, and starts `uvicorn backend.app:app --host 0.0.0.0 --port $PORT`).
- **Option B — Docker**:
  ```bash
  docker build -t stockwise-bi .
  docker run -p 8000:8000 -e PORT=8000 stockwise-bi
  ```
- *Note on Ephemeral Container Storage*: Standard free-tier container filesystems are ephemeral; the deterministic demo dataset (`seed=42`) initializes cleanly on startup, whereas uploaded user imports persist for the lifetime of the container instance unless backed by a persistent disk mounted at `data/imported/`.

---

## 9. Quality Assurance & Testing

Run all **49 automated tests** (using isolated temporary SQLite databases and output directories so production deliverables in `outputs/` and `data/stockwise.db` are never overwritten):

```bash
python -m pytest -v
```
Run the 9-point SQLite integrity & ledger reconciliation check:
```bash
python -m src.validation.data_validator
```

---

## 10. Links, Deployment Status & Known Limitations

- **Live Full-Stack Web App (React + FastAPI on Render)**: https://stockwise-intelligence.onrender.com *(Free tier may take ~30–50s to wake on cold start)*
- **GitHub Repository**: https://github.com/chikanesahil11-cpu/StockWise-Inventory-Intelligence
- **Hosted Streamlit Demo (No Login Required)**: https://stockwise-inventory-intelligence-qgithwqvnlxtv8v7pskxe8.streamlit.app/
- **Shareable Executive Report (PDF)**: [`docs/StockWise_Executive_Report.pdf`](docs/StockWise_Executive_Report.pdf)
- **Full-Stack Hosting Details**: Deployed via [`render.yaml`](render.yaml) Blueprint on Render Web Service (`uvicorn backend.app:app --host 0.0.0.0 --port $PORT`, `/api/health` readiness check) and verified end-to-end across all 6 views, CSV/XLSX Data Import, and Dark/Light themes.
- **Known Limitations**:
  - `purchase_receipt_items` carries exact supplier receipt lot dates for `PO_RECEIPT` and `OPENING_BALANCE`, while `RETURN_RESTOCKABLE` (`447` units) and positive `ADJUSTMENT` (`11` units) use `movement_date` as explicit FIFO proxy dates.
  - Suppliers with `< 3` completed POs (`SUP-010`) return `INSUFFICIENT_HISTORY` (`NULL`/`BLANK`) rather than an ungrounded score.
  - Default dataset records are 100% deterministic synthetic data (`seed=42`, `2025-01-01` to `2025-12-31`).
