# StockWise — Power BI Star Schema & DAX Measures

> **Synthetic Data Notice**: All tables in `outputs/powerbi_data/` come from a 100% synthetic retail simulation (`seed=42`). Label all Power BI visuals accordingly.

---

## 1. Star-Schema Relationships (1-to-Many, Single-Direction Filtering)

All relationships flow strictly from `dim_*` (1) → `fact_*` (*):

- `dim_date[date_key]` → `fact_inventory_snapshots[date_key]`
- `dim_date[date_key]` → `fact_sales[date_key]`
- `dim_date[date_key]` → `fact_purchase_orders[order_date_key]`
- `dim_date[date_key]` → `fact_reorder_recommendations[date_key]`
- `dim_warehouse[warehouse_id]` → `fact_inventory_snapshots[warehouse_id]`
- `dim_warehouse[warehouse_id]` → `fact_sales[warehouse_id]`
- `dim_warehouse[warehouse_id]` → `fact_purchase_orders[warehouse_id]`
- `dim_warehouse[warehouse_id]` → `fact_reorder_recommendations[warehouse_id]`
- `dim_product[product_id]` → `fact_inventory_snapshots[product_id]`
- `dim_product[product_id]` → `fact_sales[product_id]`
- `dim_product[product_id]` → `fact_purchase_orders[product_id]`
- `dim_product[product_id]` → `fact_reorder_recommendations[product_id]`
- `dim_supplier[supplier_id]` → `fact_purchase_orders[supplier_id]`
- `dim_supplier[supplier_id]` → `fact_reorder_recommendations[primary_supplier_id]`

*(Keep `dim_supplier` inactive or omitted from `dim_product[primary_supplier_id]` to avoid ambiguous filter paths with `fact_purchase_orders`.)*

---

## 2. Core DAX Measures

### Inventory Overview (Semi-Additive Point-in-Time Snapshot)
```dax
Latest Snapshot Date =
MAX ( fact_inventory_snapshots[snapshot_date] )

On Hand Units =
VAR LatestDate = [Latest Snapshot Date]
RETURN
CALCULATE (
    SUM ( fact_inventory_snapshots[quantity_on_hand] ),
    fact_inventory_snapshots[snapshot_date] = LatestDate
)

Reserved Units =
VAR LatestDate = [Latest Snapshot Date]
RETURN
CALCULATE (
    SUM ( fact_inventory_snapshots[quantity_reserved] ),
    fact_inventory_snapshots[snapshot_date] = LatestDate
)

Available Units =
[On Hand Units] - [Reserved Units]

Open PO Units =
VAR LatestDate = [Latest Snapshot Date]
RETURN
CALCULATE (
    SUM ( fact_inventory_snapshots[quantity_on_order] ),
    fact_inventory_snapshots[snapshot_date] = LatestDate
)

Inventory Position Units =
[On Hand Units] + [Open PO Units] - [Reserved Units]

Closing Inventory Value =
VAR LatestDate = [Latest Snapshot Date]
RETURN
CALCULATE (
    SUM ( fact_inventory_snapshots[stock_value] ),
    fact_inventory_snapshots[snapshot_date] = LatestDate
)
```

### Stockout Rates (Availability vs. Physical)
```dax
Availability Stockout Rate % =
VAR LatestDate = [Latest Snapshot Date]
VAR TotalPairs =
    CALCULATE (
        COUNTROWS ( fact_inventory_snapshots ),
        fact_inventory_snapshots[snapshot_date] = LatestDate
    )
VAR ZeroAvailPairs =
    CALCULATE (
        COUNTROWS ( fact_inventory_snapshots ),
        fact_inventory_snapshots[snapshot_date] = LatestDate,
        fact_inventory_snapshots[available_stock] = 0
    )
RETURN
DIVIDE ( ZeroAvailPairs, TotalPairs )

Physical Stockout Rate % =
VAR LatestDate = [Latest Snapshot Date]
VAR TotalPairs =
    CALCULATE (
        COUNTROWS ( fact_inventory_snapshots ),
        fact_inventory_snapshots[snapshot_date] = LatestDate
    )
VAR ZeroOnHandPairs =
    CALCULATE (
        COUNTROWS ( fact_inventory_snapshots ),
        fact_inventory_snapshots[snapshot_date] = LatestDate,
        fact_inventory_snapshots[quantity_on_hand] = 0
    )
RETURN
DIVIDE ( ZeroOnHandPairs, TotalPairs )

Period Availability Stockout Rate % =
DIVIDE (
    CALCULATE (
        COUNTROWS ( fact_inventory_snapshots ),
        fact_inventory_snapshots[available_stock] = 0
    ),
    COUNTROWS ( fact_inventory_snapshots )
)

Period Physical Stockout Rate % =
DIVIDE (
    CALCULATE (
        COUNTROWS ( fact_inventory_snapshots ),
        fact_inventory_snapshots[quantity_on_hand] = 0
    ),
    COUNTROWS ( fact_inventory_snapshots )
)
```

### Sales & Inventory Turnover (Period-Aligned)
```dax
Stockout Orders =
CALCULATE (
    COUNTROWS ( fact_sales ),
    fact_sales[fulfillment_status] = "UNFULFILLED_STOCKOUT"
)

Shipped Units =
CALCULATE (
    SUM ( fact_sales[shipped_qty] ),
    fact_sales[fulfillment_status] IN { "SHIPPED", "PARTIAL_SHIPPED" }
)

Unfulfilled Units =
CALCULATE (
    SUM ( fact_sales[unfulfilled_qty] ),
    fact_sales[fulfillment_status] IN { "PARTIAL_SHIPPED", "UNFULFILLED_STOCKOUT" }
)

Unit Fill Rate % =
DIVIDE ( [Shipped Units], [Shipped Units] + [Unfulfilled Units] )

Shipped Revenue =
SUM ( fact_sales[shipped_revenue] )

Shipped COGS =
SUM ( fact_sales[shipped_cogs] )

Average Daily Inventory Value =
AVERAGEX (
    VALUES ( fact_inventory_snapshots[snapshot_date] ),
    CALCULATE ( SUM ( fact_inventory_snapshots[stock_value] ) )
)

Period Inventory Turnover =
DIVIDE ( [Shipped COGS], [Average Daily Inventory Value] )

Annualized Inventory Turnover =
VAR PeriodDays = COUNTROWS ( VALUES ( fact_inventory_snapshots[snapshot_date] ) )
RETURN
DIVIDE ( [Period Inventory Turnover] * 365, PeriodDays )

DIO (Days) =
VAR PeriodDays = COUNTROWS ( VALUES ( fact_inventory_snapshots[snapshot_date] ) )
RETURN
DIVIDE ( PeriodDays, [Period Inventory Turnover] )
```

### Supplier Performance (Completed-PO Final Delivery OTD & Fill Rate)
```dax
Completed PO Count =
CALCULATE (
    DISTINCTCOUNT ( fact_purchase_orders[po_id] ),
    fact_purchase_orders[is_completed_for_otd] = 1
)

Supplier OTD % =
VAR CompletedPOs =
    SUMMARIZE (
        FILTER ( fact_purchase_orders, fact_purchase_orders[is_completed_for_otd] = 1 ),
        fact_purchase_orders[po_id],
        "OnTime", MAX ( fact_purchase_orders[is_on_time] )
    )
VAR TotalCompleted = COUNTROWS ( CompletedPOs )
VAR OnTimeCount = COUNTROWS ( FILTER ( CompletedPOs, [OnTime] = 1 ) )
RETURN
IF ( TotalCompleted >= 3, DIVIDE ( OnTimeCount, TotalCompleted ), BLANK () )

Supplier Fill Rate % =
VAR EvalPOCount =
    CALCULATE (
        DISTINCTCOUNT ( fact_purchase_orders[po_id] ),
        fact_purchase_orders[is_fill_evaluated] = 1
    )
VAR EvalOrdered =
    CALCULATE (
        SUM ( fact_purchase_orders[ordered_qty] ),
        fact_purchase_orders[is_fill_evaluated] = 1
    )
VAR EvalReceived =
    CALCULATE (
        SUM ( fact_purchase_orders[received_qty] ),
        fact_purchase_orders[is_fill_evaluated] = 1
    )
RETURN
IF ( EvalPOCount >= 3 && EvalOrdered > 0, DIVIDE ( EvalReceived, EvalOrdered ), BLANK () )

Supplier Avg Delay (Days) =
VAR CompletedPODelays =
    SUMMARIZE (
        FILTER ( fact_purchase_orders, fact_purchase_orders[is_completed_for_otd] = 1 ),
        fact_purchase_orders[po_id],
        "DelayDays", MAX ( fact_purchase_orders[delay_days] )
    )
RETURN
IF (
    COUNTROWS ( CompletedPODelays ) >= 3,
    AVERAGEX ( CompletedPODelays, [DelayDays] ),
    BLANK ()
)

Supplier Delay Penalty Score =
VAR AvgDelay = [Supplier Avg Delay (Days)]
RETURN
IF ( NOT ISBLANK ( AvgDelay ), MAX ( 0, 100 - 5 * AvgDelay ), BLANK () )

Supplier Composite Score =
VAR OtdPct = [Supplier OTD %]
VAR FillPct = [Supplier Fill Rate %]
VAR DelayScore = [Supplier Delay Penalty Score]
RETURN
IF (
    NOT ISBLANK ( OtdPct ) && NOT ISBLANK ( FillPct ) && NOT ISBLANK ( DelayScore ),
    0.50 * ( OtdPct * 100 ) + 0.35 * ( FillPct * 100 ) + 0.15 * DelayScore,
    BLANK ()
)

Overdue Open PO Count =
CALCULATE (
    DISTINCTCOUNT ( fact_purchase_orders[po_id] ),
    fact_purchase_orders[is_overdue_open] = 1
)
```

### ABC & Replenishment Comparison (MVP vs. Statistical Z=1.65)
```dax
Annual Consumption Value (ABC) =
SUM ( dim_product[annual_consumption_value] )

MVP Suggested Order Cost =
SUM ( fact_reorder_recommendations[mvp_estimated_order_cost] )

Advanced Suggested Order Cost =
SUM ( fact_reorder_recommendations[adv_estimated_order_cost] )

Reorder Cost Variance (Adv - MVP) =
[Advanced Suggested Order Cost] - [MVP Suggested Order Cost]
```
