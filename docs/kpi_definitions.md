# StockWise — Core MVP KPI Definitions & Assumptions

> **Synthetic Data Notice**: All KPI values produced in StockWise are derived from a **100% synthetic** SQLite dataset (`seed=42`). Never present synthetic outputs as real-world company performance.

---

## 1. Inventory Overview (`src/analytics/inventory_overview.py`)

- **Grain**: `(warehouse_id, product_id)` on `as_of_date` (aggregated to warehouse, category, product, and company levels).
- **Reporting Window**: Point-in-time snapshot on `as_of_date` (default: latest `snapshot_date`).

| Metric | Type / Unit | Formula |
| :--- | :--- | :--- |
| `on_hand_units` | Quantity (units) | `inventory_snapshots.quantity_on_hand` |
| `reserved_units` | Quantity (units) | `inventory_snapshots.quantity_reserved` |
| `available_units` | Quantity (units) | `on_hand_units - reserved_units` |
| `open_po_units` | Quantity (units) | `inventory_snapshots.quantity_on_order` |
| `inventory_position_units` | Quantity (units) | `on_hand_units + open_po_units - reserved_units` |
| `inventory_value` | Currency | `ROUND(quantity_on_hand * unit_cost, 2)` |
| `availability_stockout_rate_pct` | Percentage (%) | `(COUNT(available_units = 0) / COUNT(active warehouse-SKU pairs)) * 100` (`NULL` if 0 active pairs) |
| `physical_stockout_rate_pct` | Percentage (%) | `(COUNT(on_hand_units = 0) / COUNT(active warehouse-SKU pairs)) * 100` (`NULL` if 0 active pairs) |

---

## 2. Approximate Stock Ageing (`src/analytics/stock_ageing.py`)

- **Grain**: Active `(warehouse_id, product_id)` pairs with `quantity_on_hand > 0` on `as_of_date`.
- **Methodology**: `APPROXIMATE_LAST_RECEIPT` (configurable buckets: `0–30`, `31–60`, `61–90`, `91–180`, `180+` days, plus `Unknown (No Receipt Date)`).
- **Limitation**: **Not FIFO batch ageing.** A new PO receipt updates `last_receipt_date`, resetting the age clock for any older residual units still on hand.

| Metric | Type / Unit | Formula |
| :--- | :--- | :--- |
| `days_since_last_receipt` | Duration (days) | `(as_of_date - last_receipt_date)` (`NULL` if `last_receipt_date` is missing) |
| `shipped_units_lookback` | Quantity (units) | `SUM(shipped_qty)` in `[as_of_date - (lookback_days - 1), as_of_date]` for `'SHIPPED'`, `'PARTIAL_SHIPPED'` |
| `is_zero_demand_in_window` | Boolean | `shipped_units_lookback == 0` |
| `potential_dead_stock` | Boolean | `on_hand_units > 0 AND shipped_units_lookback == 0 AND (days_since_last_receipt IS NULL OR days_since_last_receipt >= dead_stock_age_days)` |
| `share_of_stock_value_pct` | Percentage (%) | `(bucket_stock_value / total_positive_stock_value) * 100` (`NULL` if total value = `0`) |

---

## 3. Inventory Turnover (`src/analytics/inventory_turnover.py`)

- **Grain**: Company, Warehouse, Category, or Product.
- **Reporting Window**: Inclusive `[start_date, end_date]` (`period_days = (end_date - start_date).days + 1`). Both COGS and Average Inventory Value use the **exact same window**.
- **Cost Basis (`unit_cost`)**: Product unit costs are **fixed per SKU** throughout the synthetic dataset (`sales_transactions.unit_cost = products.unit_cost = inventory_snapshots.unit_cost` across all rows). COGS uses `sales_transactions.unit_cost` on shipped units, providing a consistent cost basis with snapshot inventory valuation without FIFO or moving-average costing layers.

| Metric | Type / Unit | Formula & Edge Cases |
| :--- | :--- | :--- |
| `cogs` | Currency | `SUM(shipped_qty * unit_cost)` for `'SHIPPED'` and `'PARTIAL_SHIPPED'` sales in `[start_date, end_date]` (never uses `requested_qty` or `CANCELLED` orders) |
| `avg_inventory_value` | Currency | Mean of daily `SUM(stock_value)` across all snapshot dates in `[start_date, end_date]` at the target grain |
| `period_turnover` | Ratio (turns/period) | `cogs / avg_inventory_value` (`NULL` if `avg_inventory_value <= 0`; `0.0` if `cogs == 0`) |
| `annualized_turnover` | Rate (turns/year) | `period_turnover * (365.0 / period_days)` (`NULL` if `period_turnover` is `NULL`) |
| `dio_days` | Duration (days) | `period_days / period_turnover` (`NULL` if `period_turnover` is `NULL` or `0.0`) |

---

## 4. Basic Reorder Engine (`src/analytics/reorder_engine.py`)

- **Grain**: Active `(warehouse_id, product_id)` as of `as_of_date`.
- **Policy Defaults**: `lookback_days = 90`, `safety_stock_days = 7`, `target_cover_days = 30`, `min_po_history = 3`.
- **Planning Date & Anti-Double-Counting Guarantees**:
  - Open PO calculations sum remaining unreceived quantities (`ordered_qty - received_qty`) across `OPEN` and `PARTIAL` POs (`order_date <= as_of_date`), so normal reorder decisions include open POs and never duplicate existing orders.
  - When overdue open POs exist (`expected_delivery_date < as_of_date`), `inventory_position_units` still includes them to prevent double ordering, while `inventory_position_excl_overdue_units` detects exposure and emits `EXPEDITE_OVERDUE_PO` if `inventory_position_units > rop` but `inventory_position_excl_overdue_units <= rop`.
  - Assumes `as_of_date` is the current planning date (since `purchase_orders.status` stores current status rather than historical status transitions).

| Metric | Type / Unit | Formula & Edge Cases |
| :--- | :--- | :--- |
| `avg_daily_demand` | Rate (units/day) | `SUM(shipped_qty in 90d window) / 90.0` (zero-sale days included in denominator) |
| `effective_lead_time_days` | Duration (days) | Mean `(final_delivery_date - order_date)` across supplier's completed POs if `completed_po_count >= 3`; else `promised_lead_time_days` (`PROMISED_FALLBACK`) |
| `safety_stock_units` | Quantity (units) | `avg_daily_demand * safety_stock_days` (`0.0` when `avg_daily_demand == 0`) |
| `reorder_point_units` | Quantity (units) | `(avg_daily_demand * effective_lead_time_days) + safety_stock_units` |
| `target_stock_units` | Quantity (units) | `(avg_daily_demand * (effective_lead_time_days + target_cover_days)) + safety_stock_units` |
| `inventory_position_units` | Quantity (units) | `on_hand_units + open_po_units - reserved_units` (`open_po_units` = remaining `ordered_qty - received_qty` on `'OPEN'`/`'PARTIAL'` POs) |
| `inventory_position_excl_overdue_units` | Quantity (units) | `on_hand_units + on_time_open_po_units - reserved_units` |
| `suggested_order_qty` | Quantity (units) | `0` if `avg_daily_demand == 0` or `inventory_position_units > reorder_point_units`; otherwise `MAX(min_order_qty, target_stock_units - inventory_position_units)` rounded up to `reorder_multiple` |
| `recommended_action` | Classification | `NO_REORDER_ZERO_DEMAND`, `REORDER_URGENT_STOCKOUT`, `REORDER_URGENT_BELOW_SAFETY`, `REORDER_STANDARD`, `EXPEDITE_OVERDUE_PO`, or `OK` |

---

## 5. Supplier Performance (`src/analytics/supplier_performance.py`)

- **Grain**: Active `supplier_id` for POs with `order_date <= as_of_date`.
- **Final Delivery Date**: `MAX(purchase_receipts.receipt_date)` per PO.

| Metric | Type / Unit | Formula & Edge Cases |
| :--- | :--- | :--- |
| `otd_rate_pct` | Percentage (%) | `(completed POs with final_delivery_date <= expected_delivery_date / completed_po_count) * 100` for `'RECEIVED'` & `'SHORT_CLOSED'` POs only. Incomplete (`'OPEN'`, `'PARTIAL'`) & `'CANCELLED'` POs excluded. Returns `NULL` when `completed_po_count < min_completed_pos` (`3`). |
| `fill_rate_pct` | Percentage (%) | `(SUM(received_qty) / SUM(ordered_qty)) * 100` across `'RECEIVED'`, `'SHORT_CLOSED'`, and overdue `'PARTIAL'` POs. Returns `NULL` if `< min_completed_pos` or `ordered_qty == 0`. |
| `avg_delay_days` | Duration (days) | Mean `MAX(0, final_delivery_date - expected_delivery_date)` across completed POs (`NULL` if `0` completed POs) |
| `avg_actual_lead_time_days` | Duration (days) | Mean `(final_delivery_date - order_date)` across completed POs (`NULL` if `0` completed POs) |

---

## 6. Warehouse Performance (`src/analytics/warehouse_performance.py`)

- **Grain**: Active `warehouse_id` over `[start_date, end_date]` (default: `90` days ending at `as_of_date`).

| Metric | Type / Unit | Formula & Denominator |
| :--- | :--- | :--- |
| `closing_inventory_value` | Currency | `SUM(stock_value)` on `end_date` |
| `availability_stockout_rate_pct` | Percentage (%) | `(active SKUs in warehouse with available_units = 0 on end_date / active_sku_count) * 100` |
| `physical_stockout_rate_pct` | Percentage (%) | `(active SKUs in warehouse with on_hand_units = 0 on end_date / active_sku_count) * 100` |
| `period_availability_stockout_rate_pct` | Percentage (%) | `(daily active (warehouse, SKU, date) rows with available_units = 0 / total daily active pair rows in period) * 100` |
| `period_physical_stockout_rate_pct` | Percentage (%) | `(daily active (warehouse, SKU, date) rows with on_hand_units = 0 / total daily active pair rows in period) * 100` |
| `unit_fill_rate_pct` | Percentage (%) | `(shipped_units / (shipped_units + unfulfilled_units)) * 100` on evaluated orders (`'SHIPPED'`, `'PARTIAL_SHIPPED'`, `'UNFULFILLED_STOCKOUT'`; excludes `'CANCELLED'` & pending `'ALLOCATED'`) |
| `full_order_availability_pct` | Percentage (%) | `(shipped_orders / evaluated_orders) * 100` |
| `shipped_revenue` / `shipped_cogs` | Currency | `SUM(shipped_qty * unit_price)` / `SUM(shipped_qty * unit_cost)` on `'SHIPPED'` and `'PARTIAL_SHIPPED'` orders |
