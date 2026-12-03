# StockWise — Power BI Dashboard (`StockWise.pbip` & `.pbix` Export)

> **Synthetic Data Notice**: *This dashboard uses synthetic data generated for portfolio demonstration and analytics practice. Results do not represent actual company operations.* (`seed=42`, `2025-01-01` to `2025-12-31`).

---

## 1. Deliverables in `powerbi/`

- **`stockwise_dashboard.pbix`**: Saved Power BI Desktop workbook with embedded VertiPaq `DataModel` (all 8 Star-Schema CSV tables refreshed), 14 one-to-many single-direction relationships (`dim_date` marked as Date Table), `StockWiseCharcoalGold.json` dark theme, 47 DAX measures (`_Measures`), and 4 report pages.
- **`StockWise.pbip`** + **`StockWise.SemanticModel/`** (TMDL) + **`StockWise.Report/`** (PBIR): Source-controlled Power BI Desktop Project backing `stockwise_dashboard.pbix`.
- **`screenshots/`**: Rendered screenshots of all 4 pages captured directly from Power BI Desktop (`page1_executive_overview.png` through `page4_supplier_performance.png`).
- **`dax_measures.md`** & **`pbix_build_guide.md`**: Complete DAX reference and manual build guide.

---

## 2. How to Open & Refresh in Power BI Desktop

1. **Open the Dashboard Directly**: Double-click **`powerbi/stockwise_dashboard.pbix`** (or launch Power BI Desktop and open it — all data is embedded and opens offline). *(Tip: If any filter slicers were saved active on Page 1, click the eraser "Clear selections" icon on the Date / Warehouse / Category dropdowns to view the full-company `2025-12-31` totals.)*
2. **Refresh from CSV Exports** *(optional after regenerating data)*:
   ```bash
   python -m src.reporting.powerbi_exporter
   ```
   Then click **Home → Refresh** in Power BI Desktop. *(If you move the repository to another folder/machine, update the CSV folder paths under **Home → Transform data → Data source settings**.)*
3. **Edit Source Project** *(optional)*: Open **`powerbi/StockWise.pbip`** to inspect or edit TMDL/PBIR definitions, then export via **File → Save as → Power BI files (`*.pbix`)**.

---

## 3. Data Model & Relationship Scope

- **14 Active One-to-Many (`1:*`) Single-Direction Relationships**:
  - `dim_date[date_key]` → `fact_inventory_snapshots[date_key]`, `fact_sales[date_key]`, `fact_purchase_orders[order_date_key]`, `fact_reorder_recommendations[date_key]`
  - `dim_warehouse[warehouse_id]` → all 4 fact tables (`fact_inventory_snapshots`, `fact_sales`, `fact_purchase_orders`, `fact_reorder_recommendations`)
  - `dim_product[product_id]` → all 4 fact tables (`fact_inventory_snapshots`, `fact_sales`, `fact_purchase_orders`, `fact_reorder_recommendations`)
  - `dim_supplier[supplier_id]` → `fact_purchase_orders[supplier_id]`, `fact_reorder_recommendations[primary_supplier_id]`
- **Intentionally Omitted / Unsupported Relationships**:
  - `dim_supplier[supplier_id] → dim_product[primary_supplier_id]` is intentionally omitted to avoid an ambiguous filter path alongside `fact_purchase_orders[supplier_id]` and `fact_reorder_recommendations[primary_supplier_id]`.
  - `fact_inventory_snapshots` and `fact_sales` track warehouse-SKU ledger balances and customer sales transactions without a `supplier_id` foreign key, so `dim_supplier` does not directly filter snapshot valuation or sales COGS.

---

## 4. Report Pages (4 Pages)

1. **Executive Overview** (`page1_executive_overview.png`): Inventory valuation (`19,948,314.73`), On-Hand (`11,834`), Available (`11,784`), Reserved (`50`), Open PO (`6,390`), Inventory Position (`18,174`), 90-Day Annualized Turnover (`20.7324`), 90-Day DIO (`17.61`), Active Reorder Alerts (`16`), Overdue Open PO Count (`5`), Valuation by Warehouse & ABC Class, and Replenishment Alert Table.
2. **Inventory Intelligence** (`page2_inventory_intelligence.png`): Valuation by Warehouse & Category, ABC Consumption vs. Stock Value, Approximate Last-Receipt Ageing (cross-referencing Python FIFO), Physical vs. Availability Stockout Rates (`0.37%` each) & Unit Fill Rate (`99.30%`), Daily Valuation Trend, and Zero-Demand/Slow-Moving SKUs.
3. **Replenishment & Demand** (`page3_replenishment_demand.png`): MVP (`653`) vs. Statistical $Z=1.65$ (`487`) reorder quantities and costs, Stockout Orders (`603`), Monthly Shipped vs. Unfulfilled demand trend, Warehouse-level reorder comparison, and detailed replenishment action table.
4. **Supplier Performance** (`page4_supplier_performance.png`): Supplier OTD % (`84.23%`), Fill Rate % (`98.65%`), Composite Score (`91.11`), Avg Delay Days (`0.71`), Delay Penalty Score (`96.47`), Overdue PO Count (`5`), Supplier Ranking & OTD/Fill comparisons, and explicit `INSUFFICIENT_HISTORY` disclosure (`SUP-010` returns `BLANK()`).
