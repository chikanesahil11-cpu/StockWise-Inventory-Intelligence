-- StockWise Star-Schema Reporting Views for Power BI / BI Ingestion
-- Non-destructive reporting views over the normalized SQLite operational tables.

DROP VIEW IF EXISTS vw_dim_date;
CREATE VIEW vw_dim_date AS
WITH RECURSIVE bounds AS (
    SELECT
        MIN(dt) AS min_dt,
        MAX(dt) AS max_dt
    FROM (
        SELECT MIN(snapshot_date) AS dt FROM inventory_snapshots
        UNION ALL
        SELECT MAX(snapshot_date) AS dt FROM inventory_snapshots
        UNION ALL
        SELECT MIN(sale_date) AS dt FROM sales_transactions
        UNION ALL
        SELECT MAX(sale_date) AS dt FROM sales_transactions
        UNION ALL
        SELECT MIN(order_date) AS dt FROM purchase_orders
        UNION ALL
        SELECT MAX(expected_delivery_date) AS dt FROM purchase_orders
    )
    WHERE dt IS NOT NULL
),
calendar(cal_date) AS (
    SELECT min_dt FROM bounds
    UNION ALL
    SELECT date(cal_date, '+1 day')
    FROM calendar, bounds
    WHERE cal_date < bounds.max_dt
)
SELECT
    CAST(strftime('%Y%m%d', cal_date) AS INTEGER) AS date_key,
    cal_date AS date,
    CAST(strftime('%Y', cal_date) AS INTEGER) AS year,
    ((CAST(strftime('%m', cal_date) AS INTEGER) - 1) / 3) + 1 AS quarter,
    'Q' || (((CAST(strftime('%m', cal_date) AS INTEGER) - 1) / 3) + 1) AS quarter_label,
    CAST(strftime('%m', cal_date) AS INTEGER) AS month_num,
    strftime('%Y-%m', cal_date) AS year_month,
    CAST(strftime('%W', cal_date) AS INTEGER) AS week_num,
    CAST(strftime('%w', cal_date) AS INTEGER) AS day_of_week_num,
    CASE CAST(strftime('%w', cal_date) AS INTEGER)
        WHEN 0 THEN 'Sunday'
        WHEN 1 THEN 'Monday'
        WHEN 2 THEN 'Tuesday'
        WHEN 3 THEN 'Wednesday'
        WHEN 4 THEN 'Thursday'
        WHEN 5 THEN 'Friday'
        WHEN 6 THEN 'Saturday'
    END AS day_of_week_name,
    CASE WHEN CAST(strftime('%w', cal_date) AS INTEGER) IN (0, 6) THEN 1 ELSE 0 END AS is_weekend
FROM calendar;

DROP VIEW IF EXISTS vw_dim_warehouse;
CREATE VIEW vw_dim_warehouse AS
SELECT
    warehouse_id,
    warehouse_code,
    warehouse_name,
    city,
    region,
    is_active
FROM warehouses
WHERE is_active = 1;

DROP VIEW IF EXISTS vw_dim_product;
CREATE VIEW vw_dim_product AS
SELECT
    product_id,
    sku,
    product_name,
    category,
    sub_category,
    primary_supplier_id,
    unit_cost,
    unit_price,
    ROUND(unit_price - unit_cost, 2) AS unit_margin,
    min_order_qty,
    reorder_multiple,
    is_active
FROM products
WHERE is_active = 1;

DROP VIEW IF EXISTS vw_dim_supplier;
CREATE VIEW vw_dim_supplier AS
SELECT
    supplier_id,
    supplier_code,
    supplier_name,
    country,
    promised_lead_time_days,
    payment_terms_days,
    is_active
FROM suppliers
WHERE is_active = 1;

DROP VIEW IF EXISTS vw_fact_inventory_snapshots;
CREATE VIEW vw_fact_inventory_snapshots AS
SELECT
    s.snapshot_id,
    CAST(strftime('%Y%m%d', s.snapshot_date) AS INTEGER) AS date_key,
    s.snapshot_date,
    s.warehouse_id,
    s.product_id,
    s.quantity_on_hand,
    s.quantity_reserved,
    (s.quantity_on_hand - s.quantity_reserved) AS available_stock,
    s.quantity_on_order,
    (s.quantity_on_hand + s.quantity_on_order - s.quantity_reserved) AS inventory_position,
    s.unit_cost,
    ROUND(s.stock_value, 2) AS stock_value,
    s.last_receipt_date,
    s.last_sale_date,
    CASE
        WHEN s.last_receipt_date IS NOT NULL AND s.last_receipt_date <= s.snapshot_date
        THEN CAST(julianday(s.snapshot_date) - julianday(s.last_receipt_date) AS INTEGER)
        ELSE NULL
    END AS days_since_last_receipt_approx,
    CASE
        WHEN s.quantity_on_hand = 0 THEN 'Zero Stock'
        WHEN s.last_receipt_date IS NULL OR s.last_receipt_date > s.snapshot_date THEN 'Unknown (No Receipt Date)'
        WHEN (julianday(s.snapshot_date) - julianday(s.last_receipt_date)) <= 30 THEN '0-30 Days (Fresh)'
        WHEN (julianday(s.snapshot_date) - julianday(s.last_receipt_date)) <= 60 THEN '31-60 Days (Moderate)'
        WHEN (julianday(s.snapshot_date) - julianday(s.last_receipt_date)) <= 90 THEN '61-90 Days (Ageing)'
        WHEN (julianday(s.snapshot_date) - julianday(s.last_receipt_date)) <= 180 THEN '91-180 Days (High Risk)'
        ELSE '180+ Days (Critical)'
    END AS ageing_bucket_approx
FROM inventory_snapshots s
JOIN warehouses w ON s.warehouse_id = w.warehouse_id
JOIN products p ON s.product_id = p.product_id
WHERE w.is_active = 1
  AND p.is_active = 1;

DROP VIEW IF EXISTS vw_fact_sales;
CREATE VIEW vw_fact_sales AS
SELECT
    st.sale_id,
    st.transaction_ref,
    CAST(strftime('%Y%m%d', st.sale_date) AS INTEGER) AS date_key,
    st.sale_date,
    st.warehouse_id,
    st.product_id,
    st.requested_qty,
    st.shipped_qty,
    st.unfulfilled_qty,
    st.unit_price,
    st.unit_cost,
    ROUND(st.shipped_qty * st.unit_price, 2) AS shipped_revenue,
    ROUND(st.shipped_qty * st.unit_cost, 2) AS shipped_cogs,
    ROUND(st.shipped_qty * (st.unit_price - st.unit_cost), 2) AS shipped_gross_margin,
    st.sales_channel,
    st.fulfillment_status
FROM sales_transactions st
JOIN warehouses w ON st.warehouse_id = w.warehouse_id
JOIN products p ON st.product_id = p.product_id
WHERE w.is_active = 1
  AND p.is_active = 1;

DROP VIEW IF EXISTS vw_fact_purchase_orders;
CREATE VIEW vw_fact_purchase_orders AS
WITH as_of_ref AS (
    SELECT COALESCE(MAX(snapshot_date), date('now')) AS ref_date
    FROM inventory_snapshots
),
item_rec AS (
    SELECT
        pri.po_item_id,
        SUM(pri.received_qty) AS received_qty
    FROM purchase_receipt_items pri
    GROUP BY pri.po_item_id
),
po_final_rec AS (
    SELECT
        po_id,
        MAX(receipt_date) AS final_delivery_date
    FROM purchase_receipts
    GROUP BY po_id
)
SELECT
    poi.po_item_id,
    po.po_id,
    po.po_number,
    CAST(strftime('%Y%m%d', po.order_date) AS INTEGER) AS order_date_key,
    po.order_date,
    po.expected_delivery_date,
    pfr.final_delivery_date,
    po.supplier_id,
    po.warehouse_id,
    poi.product_id,
    po.status,
    poi.ordered_qty,
    COALESCE(ir.received_qty, 0) AS received_qty,
    CASE
        WHEN po.status IN ('OPEN', 'PARTIAL')
        THEN MAX(0, poi.ordered_qty - COALESCE(ir.received_qty, 0))
        ELSE 0
    END AS remaining_open_qty,
    poi.unit_cost,
    ROUND(poi.ordered_qty * poi.unit_cost, 2) AS ordered_value,
    ROUND(COALESCE(ir.received_qty, 0) * poi.unit_cost, 2) AS received_value,
    CASE
        WHEN po.status IN ('RECEIVED', 'SHORT_CLOSED') AND pfr.final_delivery_date IS NOT NULL
        THEN CAST(MAX(0, julianday(pfr.final_delivery_date) - julianday(po.expected_delivery_date)) AS INTEGER)
        ELSE NULL
    END AS delay_days,
    CASE
        WHEN po.status IN ('RECEIVED', 'SHORT_CLOSED') AND pfr.final_delivery_date IS NOT NULL
        THEN CAST(julianday(pfr.final_delivery_date) - julianday(po.order_date) AS INTEGER)
        ELSE NULL
    END AS actual_lead_time_days,
    CASE
        WHEN po.status IN ('RECEIVED', 'SHORT_CLOSED') AND pfr.final_delivery_date IS NOT NULL THEN 1
        ELSE 0
    END AS is_completed_for_otd,
    CASE
        WHEN po.status IN ('RECEIVED', 'SHORT_CLOSED')
         AND pfr.final_delivery_date IS NOT NULL
         AND pfr.final_delivery_date <= po.expected_delivery_date
        THEN 1
        WHEN po.status IN ('RECEIVED', 'SHORT_CLOSED') AND pfr.final_delivery_date IS NOT NULL
        THEN 0
        ELSE NULL
    END AS is_on_time,
    CASE
        WHEN po.status IN ('OPEN', 'PARTIAL')
         AND po.expected_delivery_date < ar.ref_date
        THEN 1
        ELSE 0
    END AS is_overdue_open,
    CASE
        WHEN po.status IN ('RECEIVED', 'SHORT_CLOSED')
          OR (po.status = 'PARTIAL' AND po.expected_delivery_date < ar.ref_date)
        THEN 1
        ELSE 0
    END AS is_fill_evaluated
FROM purchase_orders po
CROSS JOIN as_of_ref ar
JOIN purchase_order_items poi ON po.po_id = poi.po_id
JOIN suppliers sup ON po.supplier_id = sup.supplier_id
JOIN warehouses w ON po.warehouse_id = w.warehouse_id
JOIN products p ON poi.product_id = p.product_id
LEFT JOIN item_rec ir ON poi.po_item_id = ir.po_item_id
LEFT JOIN po_final_rec pfr ON po.po_id = pfr.po_id
WHERE sup.is_active = 1
  AND w.is_active = 1
  AND p.is_active = 1;
