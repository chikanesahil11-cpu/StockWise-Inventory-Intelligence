# StockWise — Power BI Desktop (`.pbix`) Build Guide

Because `.pbix` is Power BI Desktop's proprietary binary format, generate the clean Star-Schema CSV tables in Python first, then assemble and save [`stockwise_dashboard.pbix`](stockwise_dashboard.pbix) in **Power BI Desktop** using the steps below.

---

## Step 1: Generate Star-Schema Tables
Run from the project root:
```bash
python main.py
```
This populates `outputs/powerbi_data/` with:
- Dimensions: `dim_date.csv`, `dim_warehouse.csv`, `dim_product.csv`, `dim_supplier.csv`
- Facts: `fact_inventory_snapshots.csv`, `fact_sales.csv`, `fact_purchase_orders.csv`, `fact_reorder_recommendations.csv`

*(Alternatively, connect Power BI Desktop directly to `data/stockwise.db` via a SQLite ODBC driver using the `vw_dim_*` and `vw_fact_*` views in `sql/star_schema_views.sql`.)*

---

## Step 2: Load Data & Configure Star Schema
1. Open **Power BI Desktop** → **Get Data** → **Text/CSV** (or **Folder**) and load all 8 CSV files from `outputs/powerbi_data/`.
2. Open **Model View** and verify/create the **1-to-Many (`1:*`) single-direction** relationships listed in [dax_measures.md](dax_measures.md).
3. Mark `dim_date` as the Date Table (**Table tools** → **Mark as date table** → select `dim_date[date]`).
4. Create a dedicated `_Measures` table (**Home** → **Enter Data**) and add all DAX measures from [dax_measures.md](dax_measures.md).

---

## Step 3: Recommended Report Pages (`stockwise_dashboard.pbix`)

1. **Page 1 — Executive Inventory Overview**
   - Header banner explicitly stating: *"100% Synthetic Retail Dataset (seed=42)"*.
   - KPI Cards: `Closing Inventory Value`, `On Hand Units`, `Available Units`, `Inventory Position Units`, `Availability Stockout Rate %`, `Physical Stockout Rate %`, `Annualized Inventory Turnover`, `DIO (Days)`.
   - Visuals: Stock Value by Warehouse (clustered bar), Stock Value by Category (treemap), Daily Inventory Value & COGS trend (`dim_date[date]`).

2. **Page 2 — Stock Ageing & ABC Intelligence**
   - Stacked bar of `Closing Inventory Value` by `fact_inventory_snapshots[ageing_bucket_approx]` (with explicit subtitle noting Approximate Last-Receipt method; cross-reference Python FIFO report).
   - Matrix of `dim_product[abc_class]` (`A`, `B`, `C`, `ZERO_CONSUMPTION`) showing `annual_consumption_value` vs. `Closing Inventory Value`.

3. **Page 3 — Replenishment & Reorder Engine**
   - KPI Cards: `MVP Suggested Order Cost`, `Advanced Suggested Order Cost`, `Reorder Cost Variance (Adv - MVP)`.
   - Action Table (`fact_reorder_recommendations`) filtered by `adv_action` (`REORDER_URGENT_*`, `REORDER_STANDARD`, `EXPEDITE_OVERDUE_PO`) showing `inventory_position_units`, `mvp_rop_units`, `adv_rop_units`, `adv_suggested_order_qty`, and `difference_reason`.

4. **Page 4 — Supplier Scorecard & PO Delays**
   - Scatter / Scorecard table by `dim_supplier` showing `otd_rate_pct`, `fill_rate_pct`, `avg_delay_days`, `composite_score`, and `performance_tier` (`INSUFFICIENT_HISTORY` clearly separated for `SUP-010`).

5. **Page 5 — Warehouse Performance & Fulfillment**
   - Warehouse comparison table: `Closing Inventory Value`, `Shipped Units`, `Unfulfilled Units`, `Unit Fill Rate %`, `Availability Stockout Rate %`, `Period Availability Stockout Rate %`.

6. Save the workbook as `powerbi/stockwise_dashboard.pbix`.
