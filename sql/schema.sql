-- StockWise Operational Database Schema (SQLite 3)
-- Note: SQLite is the initial implementation target.
-- Foreign keys must be enabled per connection via: PRAGMA foreign_keys = ON;

PRAGMA foreign_keys = ON;

-- 1. Warehouses (no unit-based capacity; unrelated SKUs cannot be compared by raw units)
CREATE TABLE IF NOT EXISTS warehouses (
    warehouse_id INTEGER PRIMARY KEY AUTOINCREMENT,
    warehouse_code TEXT NOT NULL UNIQUE,
    warehouse_name TEXT NOT NULL,
    city TEXT NOT NULL,
    region TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Suppliers
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id INTEGER PRIMARY KEY AUTOINCREMENT,
    supplier_code TEXT NOT NULL UNIQUE,
    supplier_name TEXT NOT NULL,
    country TEXT NOT NULL,
    contact_email TEXT,
    promised_lead_time_days INTEGER NOT NULL CHECK (promised_lead_time_days > 0),
    payment_terms_days INTEGER NOT NULL DEFAULT 30 CHECK (payment_terms_days >= 0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 3. Products
CREATE TABLE IF NOT EXISTS products (
    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    sub_category TEXT NOT NULL,
    primary_supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    unit_price REAL NOT NULL CHECK (unit_price >= unit_cost),
    min_order_qty INTEGER NOT NULL DEFAULT 1 CHECK (min_order_qty >= 1),
    reorder_multiple INTEGER NOT NULL DEFAULT 1 CHECK (reorder_multiple >= 1),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 4. Purchase Orders (Header)
CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_number TEXT NOT NULL UNIQUE,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id),
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(warehouse_id),
    order_date TEXT NOT NULL,
    expected_delivery_date TEXT NOT NULL CHECK (expected_delivery_date >= order_date),
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'PARTIAL', 'RECEIVED', 'SHORT_CLOSED', 'CANCELLED')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 5. Purchase Order Items (Line Level)
CREATE TABLE IF NOT EXISTS purchase_order_items (
    po_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id INTEGER NOT NULL REFERENCES purchase_orders(po_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    ordered_qty INTEGER NOT NULL CHECK (ordered_qty > 0),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    UNIQUE (po_id, product_id)
);

-- 6. Purchase Receipts (Header - supports 1..N receipts per PO)
CREATE TABLE IF NOT EXISTS purchase_receipts (
    receipt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_number TEXT NOT NULL UNIQUE,
    po_id INTEGER NOT NULL REFERENCES purchase_orders(po_id),
    receipt_date TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 7. Purchase Receipt Items (Line Level - each row triggers a PO_RECEIPT stock movement)
CREATE TABLE IF NOT EXISTS purchase_receipt_items (
    receipt_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id INTEGER NOT NULL REFERENCES purchase_receipts(receipt_id),
    po_item_id INTEGER NOT NULL REFERENCES purchase_order_items(po_item_id),
    received_qty INTEGER NOT NULL CHECK (received_qty > 0),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    UNIQUE (receipt_id, po_item_id)
);

-- 8. Sales Transactions (Separates requested, shipped, and unfulfilled quantities)
CREATE TABLE IF NOT EXISTS sales_transactions (
    sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_ref TEXT NOT NULL,
    sale_date TEXT NOT NULL,
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(warehouse_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    requested_qty INTEGER NOT NULL CHECK (requested_qty > 0),
    shipped_qty INTEGER NOT NULL CHECK (shipped_qty >= 0),
    unfulfilled_qty INTEGER NOT NULL CHECK (unfulfilled_qty >= 0),
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    sales_channel TEXT NOT NULL CHECK (sales_channel IN ('ONLINE', 'RETAIL_STORE', 'B2B')),
    fulfillment_status TEXT NOT NULL CHECK (
        fulfillment_status IN ('ALLOCATED', 'SHIPPED', 'PARTIAL_SHIPPED', 'UNFULFILLED_STOCKOUT', 'CANCELLED')
    ),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (
        (fulfillment_status = 'SHIPPED' AND shipped_qty = requested_qty AND unfulfilled_qty = 0)
        OR (fulfillment_status = 'PARTIAL_SHIPPED' AND shipped_qty > 0 AND shipped_qty < requested_qty AND shipped_qty + unfulfilled_qty = requested_qty)
        OR (fulfillment_status = 'UNFULFILLED_STOCKOUT' AND shipped_qty = 0 AND unfulfilled_qty = requested_qty)
        OR (fulfillment_status = 'ALLOCATED' AND shipped_qty = 0 AND unfulfilled_qty = 0)
        OR (fulfillment_status = 'CANCELLED' AND shipped_qty = 0 AND unfulfilled_qty = 0)
    )
);

-- 9. Sales Returns (Separates restockable vs damaged returns)
CREATE TABLE IF NOT EXISTS sales_returns (
    return_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id INTEGER NOT NULL REFERENCES sales_transactions(sale_id),
    return_date TEXT NOT NULL,
    returned_qty INTEGER NOT NULL CHECK (returned_qty > 0),
    restockable_qty INTEGER NOT NULL CHECK (restockable_qty >= 0),
    damaged_qty INTEGER NOT NULL CHECK (damaged_qty >= 0),
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (restockable_qty + damaged_qty = returned_qty)
);

-- 10. Inventory Reservations (Tracks active stock allocations)
CREATE TABLE IF NOT EXISTS inventory_reservations (
    reservation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(warehouse_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    reserved_qty INTEGER NOT NULL CHECK (reserved_qty > 0),
    reference_type TEXT NOT NULL CHECK (reference_type IN ('SALE_ORDER', 'TRANSFER')),
    reference_id INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'FULFILLED', 'RELEASED')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 11. Stock Movements (Append-only immutable inventory ledger; corrections use REVERSAL)
CREATE TABLE IF NOT EXISTS stock_movements (
    movement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    movement_date TEXT NOT NULL,
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(warehouse_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    movement_type TEXT NOT NULL CHECK (
        movement_type IN (
            'OPENING_BALANCE',
            'PO_RECEIPT',
            'SALE',
            'TRANSFER_IN',
            'TRANSFER_OUT',
            'RETURN_RESTOCKABLE',
            'ADJUSTMENT',
            'REVERSAL'
        )
    ),
    quantity_delta INTEGER NOT NULL CHECK (quantity_delta != 0),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    reference_type TEXT NOT NULL,
    reference_id INTEGER,
    reverses_movement_id INTEGER REFERENCES stock_movements(movement_id),
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (
        (movement_type = 'REVERSAL' AND reverses_movement_id IS NOT NULL AND reverses_movement_id != movement_id)
        OR (movement_type != 'REVERSAL' AND reverses_movement_id IS NULL)
    )
);

-- 12. Inventory Snapshots (Daily materialized balance derived from stock_movements)
CREATE TABLE IF NOT EXISTS inventory_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_date TEXT NOT NULL,
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(warehouse_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity_on_hand INTEGER NOT NULL CHECK (quantity_on_hand >= 0),
    quantity_reserved INTEGER NOT NULL DEFAULT 0 CHECK (quantity_reserved >= 0),
    quantity_on_order INTEGER NOT NULL DEFAULT 0 CHECK (quantity_on_order >= 0),
    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
    stock_value REAL NOT NULL CHECK (stock_value >= 0),
    last_receipt_date TEXT,
    last_sale_date TEXT,
    CHECK (quantity_reserved <= quantity_on_hand),
    UNIQUE (snapshot_date, warehouse_id, product_id)
);

-- Analytical & Integrity Indexes
CREATE INDEX IF NOT EXISTS idx_products_supplier
    ON products(primary_supplier_id);

CREATE INDEX IF NOT EXISTS idx_po_supplier_order_date
    ON purchase_orders(supplier_id, order_date);

CREATE INDEX IF NOT EXISTS idx_po_warehouse_status
    ON purchase_orders(warehouse_id, status);

CREATE INDEX IF NOT EXISTS idx_po_items_po_product
    ON purchase_order_items(po_id, product_id);

CREATE INDEX IF NOT EXISTS idx_receipts_po_date
    ON purchase_receipts(po_id, receipt_date);

CREATE INDEX IF NOT EXISTS idx_receipt_items_po_item
    ON purchase_receipt_items(po_item_id);

CREATE INDEX IF NOT EXISTS idx_sales_date_wh_prod
    ON sales_transactions(sale_date, warehouse_id, product_id);

CREATE INDEX IF NOT EXISTS idx_sales_returns_sale
    ON sales_returns(sale_id, return_date);

CREATE INDEX IF NOT EXISTS idx_reservations_wh_prod_status
    ON inventory_reservations(warehouse_id, product_id, status);

CREATE INDEX IF NOT EXISTS idx_movements_wh_prod_date
    ON stock_movements(warehouse_id, product_id, movement_date);

CREATE UNIQUE INDEX IF NOT EXISTS idx_movements_unique_reversal
    ON stock_movements(reverses_movement_id)
    WHERE reverses_movement_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_snapshots_date_wh_prod
    ON inventory_snapshots(snapshot_date, warehouse_id, product_id);
