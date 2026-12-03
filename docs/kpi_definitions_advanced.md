# StockWise — Phase 5 Advanced Analytics KPI Definitions & Assumptions

> **Synthetic Data Notice**: All analytical outputs are computed from the **100% synthetic** SQLite dataset (`seed=42`). Never present synthetic outputs as real-world company performance.

For Phase 4 Core MVP definitions, see [kpi_definitions.md](kpi_definitions.md).

---

## 1. Statistical Safety Stock (`src/analytics/advanced_reorder.py`)

- **Grain**: Active `(warehouse_id, product_id)` as of `as_of_date`.
- **Data Window**: Inclusive `[as_of_date - (lookback_days - 1), as_of_date]` (default `90` calendar days, including zero-sale days in daily series).
- **Units**: `avg_daily_demand` (units/day), `demand_std_dev` (units/day), `effective_lead_time_days` (days), `lead_time_std_dev` (days), `statistical_safety_stock_units` (units), `reorder_point_units` (units).
- **Formula**:

$$SS_{\text{stat}} = Z \times \sqrt{\left(\bar{L} \times \sigma_d^2\right) + \left(\bar{d}^2 \times \sigma_L^2\right)}, \qquad ROP_{\text{adv}} = (\bar{d} \times \bar{L}) + SS_{\text{stat}}$$

  - `Z`: Default `1.65` (~95% cycle service level, assuming approximately normal lead-time demand).
  - $\sigma_d$: Sample standard deviation (`ddof=1`) across all `lookback_days` daily shipped quantities (`0` filled on zero-sale days).
  - $\bar{L}, \sigma_L$: Mean and sample standard deviation (`ddof=1`) of `(final_delivery_date - order_date)` across completed POs when `completed_po_count >= 3`; otherwise `promised_lead_time_days` and $\sigma_L = 0.0$ (`INSUFFICIENT_PO_HISTORY_ZERO_SIGMA`).
  - **Zero Demand**: When `shipped_units_lookback == 0`, $SS_{\text{stat}} = 0.0$, $ROP_{\text{adv}} = 0.0$, `NO_REORDER_ZERO_DEMAND`.

---

## 2. FIFO Batch-Level Stock Ageing (`src/analytics/fifo_ageing.py`)

- **Grain**: Remaining FIFO inventory layers per `(warehouse_id, product_id)` replayed chronologically from `stock_movements` up to `as_of_date`.
- **Layer Attribution & Proxy Rules**:
  - **Exact Dates**: `OPENING_BALANCE` and `PO_RECEIPT` establish true opening/receipt layer dates.
  - **Inter-Warehouse Transfers**: `TRANSFER_OUT` pops oldest layers and transfers their original layer dates to paired `TRANSFER_IN` (`TRANSFER_IN_PRESERVED`); unpaired `TRANSFER_IN` falls back to `movement_date` (`TRANSFER_IN_UNPAIRED_PROXY`).
  - **Non-Attributable Inflows (Explicitly Flagged as Proxies)**:
    - `RETURN_RESTOCKABLE` (`RETURN_RESTOCKABLE_PROXY`): Customer returns lack original supplier batch IDs in the schema; assigned return `movement_date`.
    - Positive `ADJUSTMENT` (`ADJUSTMENT_IN_PROXY`): Cycle-count gains lack supplier receipt dates; assigned `movement_date`.
    - Positive `REVERSAL` (`REVERSAL_IN_PROXY`): Assigned `movement_date`.
  - **Negative `REVERSAL`**: Cancels its exact `reverses_movement_id` layer if still unconsumed, falling back to FIFO consumption for any already-consumed remainder.
- **Safety & Reconciliation**: Any consumption exceeding available layers raises `ValueError`. Closing FIFO units reconcile 1:1 against `inventory_snapshots.quantity_on_hand`.

---

## 3. ABC Inventory Classification (`src/analytics/abc_classification.py`)

- **Grain**: Active `product_id` (SKU) over inclusive `[start_date, end_date]` (default `365` days).
- **Consumption Value**: `SUM(shipped_qty * unit_cost)` for `'SHIPPED'` and `'PARTIAL_SHIPPED'` sales.
- **Thresholds (Configurable)**:
  - `ZERO_CONSUMPTION`: `consumption_value == 0` (separated so dead stock is not mixed into Class C).
  - Positive consumption SKUs sorted descending by `consumption_value`:
    - `A`: `prior_cumulative_share_pct < 80.0%`
    - `B`: `80.0% <= prior_cumulative_share_pct < 95.0%`
    - `C`: `prior_cumulative_share_pct >= 95.0%`

---

## 4. Demand Trend & Slow-Moving Analysis (`src/analytics/demand_trends.py`)

- **Grain**: Active `(warehouse_id, product_id)` comparing two consecutive `90`-day windows (`Prior` vs. `Recent`) anchored at `as_of_date`.
- **Observed Demand**: `shipped_units + unfulfilled_units` (incorporates `UNFULFILLED_STOCKOUT` and `PARTIAL_SHIPPED` unmet demand).
- **Classifications**:
  - `ZERO_DEMAND`: `0` observed demand in recent window (and not stockout-constrained).
  - `STOCKOUT_CONSTRAINED_LOW_SALES`: Low shipped rate (`< 0.35/day`) paired with `unfulfilled_units > 0` or `zero_available_days / window_days >= 10%` (prevents stockouts from being mislabeled as slow-moving).
  - `SLOW_MOVING`: `0 < recent_avg_daily_observed < 0.35/day` without stockout constraint.
  - `NORMAL_OR_FAST`: `recent_avg_daily_observed >= 0.35/day`.
- **Trend Guard**: Requires `prior_observed_demand >= 10` and `>= 3` active days in prior window before assigning `DECLINING` (`<= -20%`), `GROWING` (`>= +20%`), or `STABLE`; otherwise `INSUFFICIENT_OBSERVATIONS`. Descriptive period-over-period change only—not a statistical significance test or ML forecast.

---

## 5. Supplier Composite Scorecard (`src/analytics/supplier_scorecard.py`)

- **Grain**: Active `supplier_id`, built directly on Phase 4 `get_supplier_performance`.
- **Approved Phase 1 Weights**:
  - `50%` On-Time Delivery Rate (`otd_rate_pct`)
  - `35%` Order Fill Rate (`fill_rate_pct`)
  - `15%` Delay Penalty Score: `MAX(0, 100 - 5 * avg_delay_days)`
- **Formula**:

$$\text{Composite Score} = 0.50 \times \text{OTD\%} + 0.35 \times \text{Fill Rate\%} + 0.15 \times \max(0, 100 - 5 \times \text{Avg Delay Days})$$

- **Insufficient History**: Returns `composite_score = None` and `performance_tier = 'INSUFFICIENT_HISTORY'` whenever `otd_rate_pct` or `fill_rate_pct` is `None` (`< 3` evaluated POs).

---

## 6. Reorder Scenario Comparison (`src/analytics/reorder_comparison.py`)

- Compares Phase 4 MVP (`7`-day fixed buffer) against Phase 5 Advanced (`Z = 1.65` statistical safety stock) at `(warehouse_id, product_id)` and company levels across safety stock, ROP, suggested order quantities, estimated replenishment cost, and stockout/overstock risk implications.
