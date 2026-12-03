# StockWise — System Architecture

> **Synthetic Data Notice**: All entities and transactions in `data/stockwise.db` are **100% synthetic** (`seed=42`, 365 days from `2025-01-01` to `2025-12-31`).

---

## 1. End-to-End Data Flow

```text
sql/schema.sql (12 normalized SQLite tables + PRAGMA foreign_keys = ON)
        │
        ▼
src/data_generation/synthetic_generator.py
  (3 warehouses, 10 suppliers, 90 SKUs, 365 days; ledger-first movements)
        │
        ▼
src/validation/data_validator.py  [QUALITY GATE: 9 integrity & reconciliation checks]
        │
        ├──► Core MVP Analytics (Phase 4)
        │      ├── inventory_overview.py
        │      ├── stock_ageing.py (Approximate Last-Receipt)
        │      ├── inventory_turnover.py
        │      ├── reorder_engine.py (7d buffer)
        │      ├── supplier_performance.py
        │      └── warehouse_performance.py
        │
        ├──► Advanced Analytics (Phase 5)
        │      ├── advanced_reorder.py (Statistical SS, Z=1.65)
        │      ├── fifo_ageing.py (Ledger layer replay + reconciliation)
        │      ├── abc_classification.py (Annual consumption Pareto)
        │      ├── demand_trends.py (Prior vs Recent + stockout separation)
        │      ├── supplier_scorecard.py (50/35/15 composite score)
        │      └── reorder_comparison.py (MVP vs Advanced delta)
        │
        └──► BI & Reporting Layer (Phase 6)
               ├── sql/star_schema_views.sql + powerbi_exporter.py ──► outputs/powerbi_data/*.csv ──► Power BI (.pbix)
               ├── mis_exporter.py ──► outputs/mis_reports/*.xlsx + csv/*.csv
               └── dashboard/app.py ──► Optional Streamlit + Plotly interactive web UI
```

---

## 2. Operational Database Design (SQLite 3)

- **Immutable Inventory Ledger (`stock_movements`)**: Every stock change is appended as `OPENING_BALANCE`, `PO_RECEIPT`, `SALE`, `TRANSFER_OUT`, `TRANSFER_IN`, `RETURN_RESTOCKABLE`, `ADJUSTMENT`, or `REVERSAL` (`reverses_movement_id` cancels erroneous rows without mutating history).
- **Materialized Daily Snapshots (`inventory_snapshots`)**: Derived directly from cumulative `stock_movements`, active `inventory_reservations`, and open `purchase_orders`, enforcing `0 <= quantity_reserved <= quantity_on_hand`.
- **Procurement & Fulfillment Separation**:
  - `purchase_orders` + `purchase_order_items` separated from `purchase_receipts` + `purchase_receipt_items` (supports 1..N partial deliveries; MVP simulation uses <= 1 receipt per PO).
  - `sales_transactions` separates `requested_qty`, `shipped_qty`, and `unfulfilled_qty` (revenue and COGS use `shipped_qty` strictly).
  - `sales_returns` separates `restockable_qty` (increases sellable stock) from `damaged_qty` (quarantined/excluded from sellable stock).

---

## 3. Star-Schema Reporting Model (Power BI)

- **Dimensions (`1`)**: `dim_date`, `dim_warehouse`, `dim_product` (with ABC class), `dim_supplier` (with composite scorecard)
- **Facts (`*`)**: `fact_inventory_snapshots`, `fact_sales`, `fact_purchase_orders`, `fact_reorder_recommendations`
- Every relationship uses **1-to-Many single-direction filtering** (`dim_*` → `fact_*`), documented in [`powerbi/dax_measures.md`](../powerbi/dax_measures.md).
