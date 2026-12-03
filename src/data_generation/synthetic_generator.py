"""Deterministic synthetic retail data generator for StockWise.

Generates 12 months (365 days) of realistic operational data across:
- 3 regional warehouses
- 10 suppliers (including 1 backup supplier with zero PO history for fallback testing)
- 90 SKUs across 5 retail categories
- Purchase orders, single-receipt deliveries (MVP rule), sales transactions
  (requested/shipped/unfulfilled), returns (restockable vs damaged), active
  reservations, transfers, adjustments, reversals, and ledger-derived daily snapshots.

All data is 100% synthetic and deterministic under a fixed random seed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import random
import sqlite3

from config.settings import DATABASE_PATH, SIMULATION_DAYS, SYNTHETIC_RANDOM_SEED
from src.database.connection import get_connection
from src.database.init_db import init_database
from src.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_START_DATE = date(2025, 1, 1)


@dataclass(frozen=True)
class GenerationSummary:
    """Counts of generated records across all operational tables."""

    db_path: Path
    seed: int
    start_date: str
    end_date: str
    warehouses: int
    suppliers: int
    products: int
    purchase_orders: int
    purchase_receipts: int
    sales_transactions: int
    sales_returns: int
    inventory_reservations: int
    stock_movements: int
    inventory_snapshots: int


def _round_up_multiple(value: int, multiple: int) -> int:
    if value <= 0:
        return 0
    return ((value + multiple - 1) // multiple) * multiple


def _database_has_data(conn: sqlite3.Connection) -> bool:
    """Return True if any core table already contains records."""
    tables = (
        "warehouses",
        "suppliers",
        "products",
        "purchase_orders",
        "sales_transactions",
        "stock_movements",
        "inventory_snapshots",
    )
    for table in tables:
        count = conn.execute(f"SELECT COUNT(*) FROM {table};").fetchone()[0]
        if count > 0:
            return True
    return False


def generate_synthetic_data(
    db_path: Path | str = DATABASE_PATH,
    seed: int = SYNTHETIC_RANDOM_SEED,
    start_date: date = DEFAULT_START_DATE,
    num_days: int = SIMULATION_DAYS,
    overwrite: bool = False,
) -> GenerationSummary:
    """Populate the StockWise SQLite database with deterministic synthetic data.

    Args:
        db_path: Target SQLite database path.
        seed: Random seed for reproducible generation.
        start_date: First simulation date.
        num_days: Number of days to simulate (default 365).
        overwrite: If True, resets the database before generating. If False and
            data already exists, raises RuntimeError to prevent duplicate rows.
    """
    target_db = Path(db_path)
    if overwrite or not target_db.exists():
        init_database(db_path=target_db, reset=overwrite)

    conn = get_connection(target_db)
    try:
        if _database_has_data(conn):
            raise RuntimeError(
                f"Database {target_db} already contains data. "
                "Pass overwrite=True to reset and regenerate safely without duplicating records."
            )

        rng = random.Random(seed)
        end_date = start_date + timedelta(days=num_days - 1)
        init_ts = f"{start_date.isoformat()} 08:00:00"

        # ------------------------------------------------------------------
        # 1. Warehouses (3 regional hubs)
        # ------------------------------------------------------------------
        warehouses_spec = [
            ("WH-NORTH", "North Fulfillment Hub", "Delhi", "North", 1.15),
            ("WH-WEST", "West Distribution Center", "Mumbai", "West", 1.00),
            ("WH-SOUTH", "South Regional Depot", "Bengaluru", "South", 0.90),
        ]
        warehouse_ids: list[int] = []
        wh_demand_factor: dict[int, float] = {}
        for code, name, city, region, factor in warehouses_spec:
            cur = conn.execute(
                """
                INSERT INTO warehouses (warehouse_code, warehouse_name, city, region, is_active, created_at)
                VALUES (?, ?, ?, ?, 1, ?);
                """,
                (code, name, city, region, init_ts),
            )
            wid = int(cur.lastrowid)
            warehouse_ids.append(wid)
            wh_demand_factor[wid] = factor

        # ------------------------------------------------------------------
        # 2. Suppliers (10 vendors; SUP-010 is newly onboarded with 0 PO history)
        # ------------------------------------------------------------------
        suppliers_spec = [
            ("SUP-001", "Apex Electronics Supply", "India", "orders@apexelec.example", 5, 30, 0.94, 0.0, 2.0),
            ("SUP-002", "Vanguard Homeware Ltd", "India", "dispatch@vanguardhome.example", 7, 45, 0.88, 0.5, 3.0),
            ("SUP-003", "Metro Apparel Mills", "India", "supply@metroapparel.example", 10, 30, 0.72, 2.5, 5.0),
            ("SUP-004", "PureCare Formulations", "India", "fulfillment@purecare.example", 6, 30, 0.91, 0.2, 2.5),
            ("SUP-005", "Crescent Kitchen Co", "India", "logistics@crescentkitchen.example", 8, 45, 0.80, 1.5, 4.0),
            ("SUP-006", "Zenith Tech Imports", "Singapore", "ops@zenithtech.example", 14, 60, 0.65, 4.0, 6.0),
            ("SUP-007", "PrimeStyle Textiles", "India", "orders@primestyle.example", 9, 30, 0.85, 1.0, 3.0),
            ("SUP-008", "BrightLiving Appliances", "India", "b2b@brightliving.example", 12, 45, 0.75, 2.0, 5.0),
            ("SUP-009", "Evergreen Consumer Goods", "India", "desk@evergreengoods.example", 5, 15, 0.96, -0.5, 1.5),
            ("SUP-010", "Horizon Backup Vendors", "India", "new@horizonbackup.example", 10, 30, 0.90, 0.0, 2.0),
        ]
        supplier_ids: list[int] = []
        supplier_profile: dict[int, dict[str, float | int]] = {}
        for code, name, country, email, lead, terms, otd_prob, mean_delay, std_delay in suppliers_spec:
            cur = conn.execute(
                """
                INSERT INTO suppliers (
                    supplier_code, supplier_name, country, contact_email,
                    promised_lead_time_days, payment_terms_days, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?);
                """,
                (code, name, country, email, lead, terms, init_ts),
            )
            sid = int(cur.lastrowid)
            supplier_ids.append(sid)
            supplier_profile[sid] = {
                "promised_lead": lead,
                "otd_prob": otd_prob,
                "mean_delay": mean_delay,
                "std_delay": std_delay,
            }

        # ------------------------------------------------------------------
        # 3. Products (90 SKUs across 5 categories; 18 per category)
        # ------------------------------------------------------------------
        categories_spec = [
            ("Electronics", ["Audio", "Accessories", "Smart Devices"], [0, 5], (450.0, 4500.0)),
            ("Home Appliances", ["Kitchen Tech", "Air Care", "Cleaning"], [1, 7], (900.0, 6500.0)),
            ("Apparel", ["Basics", "Activewear", "Outerwear"], [2, 6], (180.0, 1400.0)),
            ("Personal Care", ["Skincare", "Haircare", "Grooming"], [3, 8], (80.0, 650.0)),
            ("Home & Kitchen", ["Cookware", "Storage", "Dining"], [4, 8], (120.0, 1200.0)),
        ]
        product_ids: list[int] = []
        product_meta: dict[int, dict[str, float | int | str]] = {}

        sku_num = 1
        for cat_name, subcats, sup_indices, cost_range in categories_spec:
            for item_idx in range(18):
                sku = f"SKU-{sku_num:03d}"
                subcat = subcats[item_idx % len(subcats)]
                # Assign the last 2 SKUs of Home & Kitchen to SUP-010 (backup supplier with 0 PO history)
                if sku_num >= 89:
                    sup_id = supplier_ids[9]
                    velocity_type = "NON_MOVER"
                else:
                    sup_id = supplier_ids[sup_indices[item_idx % len(sup_indices)]]
                    # Mix of fast (~30%), medium (~45%), slow (~17%), and non-moving (~8%)
                    mod = item_idx % 12
                    if mod in (0, 1, 2, 3):
                        velocity_type = "FAST"
                    elif mod in (4, 5, 6, 7, 8):
                        velocity_type = "MEDIUM"
                    elif mod in (9, 10):
                        velocity_type = "SLOW"
                    else:
                        velocity_type = "NON_MOVER"

                unit_cost = round(rng.uniform(cost_range[0], cost_range[1]), 2)
                margin_mult = rng.uniform(1.22, 1.55)
                unit_price = round(unit_cost * margin_mult, 2)
                moq = rng.choice([5, 10, 15, 20]) if unit_cost < 1000 else rng.choice([2, 5, 10])
                multiple = rng.choice([1, 5]) if moq < 10 else 5

                if velocity_type == "FAST":
                    base_daily_demand = rng.uniform(2.5, 6.0)
                elif velocity_type == "MEDIUM":
                    base_daily_demand = rng.uniform(0.7, 2.0)
                elif velocity_type == "SLOW":
                    base_daily_demand = rng.uniform(0.10, 0.35)
                else:
                    base_daily_demand = 0.0

                cur = conn.execute(
                    """
                    INSERT INTO products (
                        sku, product_name, category, sub_category, primary_supplier_id,
                        unit_cost, unit_price, min_order_qty, reorder_multiple, is_active, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?);
                    """,
                    (
                        sku,
                        f"{cat_name} {subcat} Item {sku_num:03d}",
                        cat_name,
                        subcat,
                        sup_id,
                        unit_cost,
                        unit_price,
                        moq,
                        multiple,
                        init_ts,
                    ),
                )
                pid = int(cur.lastrowid)
                product_ids.append(pid)
                product_meta[pid] = {
                    "sku": sku,
                    "supplier_id": sup_id,
                    "unit_cost": unit_cost,
                    "unit_price": unit_price,
                    "moq": moq,
                    "multiple": multiple,
                    "velocity_type": velocity_type,
                    "base_demand": base_daily_demand,
                }
                sku_num += 1

        # ------------------------------------------------------------------
        # In-memory state mirrors ledger strictly
        # ------------------------------------------------------------------
        on_hand: dict[tuple[int, int], int] = {}
        last_receipt_date: dict[tuple[int, int], str | None] = {}
        last_sale_date: dict[tuple[int, int], str | None] = {}

        # Active reservations tracked both in DB and in memory
        # list of dicts: {res_id, sale_id, wh_id, prod_id, qty, ship_after_date, cancel}
        active_allocations: list[dict] = []

        # Planned PO arrivals (MVP: at most 1 receipt per PO)
        # {po_id, po_item_id, po_number, wh_id, prod_id, ordered_qty, unit_cost,
        #  order_date, expected_date, planned_receipt_date, planned_status, planned_qty, received_done}
        open_pos: list[dict] = []

        # Recent shipped sales eligible for returns
        # {sale_id, sale_date, wh_id, prod_id, shipped_qty, returned_so_far}
        returnable_sales: list[dict] = []

        # Counters for clean reference numbers
        po_seq = 1
        receipt_seq = 1
        sale_seq = 1
        transfer_seq = 1
        movement_count = 0
        snapshot_rows: list[tuple] = []

        def record_movement(
            mov_date: date,
            wh_id: int,
            prod_id: int,
            mov_type: str,
            qty_delta: int,
            unit_cost: float,
            ref_type: str,
            ref_id: int | None,
            reverses_id: int | None = None,
            notes: str | None = None,
        ) -> int:
            nonlocal movement_count
            ts = f"{mov_date.isoformat()} 12:00:00"
            cur = conn.execute(
                """
                INSERT INTO stock_movements (
                    movement_date, warehouse_id, product_id, movement_type,
                    quantity_delta, unit_cost, reference_type, reference_id,
                    reverses_movement_id, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    mov_date.isoformat(),
                    wh_id,
                    prod_id,
                    mov_type,
                    qty_delta,
                    unit_cost,
                    ref_type,
                    ref_id,
                    reverses_id,
                    notes,
                    ts,
                ),
            )
            movement_count += 1
            key = (wh_id, prod_id)
            on_hand[key] = on_hand.get(key, 0) + qty_delta
            if on_hand[key] < 0:
                raise RuntimeError(f"Negative on-hand prevented failure on {key} on {mov_date}")
            return int(cur.lastrowid)

        def get_reserved_qty(wh_id: int, prod_id: int) -> int:
            return sum(
                a["qty"]
                for a in active_allocations
                if a["wh_id"] == wh_id and a["prod_id"] == prod_id
            )

        def get_open_po_qty(wh_id: int, prod_id: int) -> int:
            total = 0
            for po in open_pos:
                if po["wh_id"] == wh_id and po["prod_id"] == prod_id and po["is_open"]:
                    total += po["ordered_qty"] - po["received_so_far"]
            return total

        # ------------------------------------------------------------------
        # 4. Day 1 Opening Balances across all 270 (warehouse, product) pairs
        # ------------------------------------------------------------------
        for wid in warehouse_ids:
            factor = wh_demand_factor[wid]
            for pid in product_ids:
                meta = product_meta[pid]
                vtype = meta["velocity_type"]
                if vtype == "NON_MOVER":
                    init_qty = rng.randint(15, 45)
                elif vtype == "SLOW":
                    init_qty = rng.randint(10, 28)
                elif vtype == "MEDIUM":
                    init_qty = max(12, int(round(float(meta["base_demand"]) * factor * rng.randint(18, 30))))
                else:
                    # Leave a few fast movers intentionally lean at start to exercise early replenishment
                    init_qty = max(15, int(round(float(meta["base_demand"]) * factor * rng.randint(12, 26))))

                on_hand[(wid, pid)] = 0
                record_movement(
                    mov_date=start_date,
                    wh_id=wid,
                    prod_id=pid,
                    mov_type="OPENING_BALANCE",
                    qty_delta=init_qty,
                    unit_cost=float(meta["unit_cost"]),
                    ref_type="INIT",
                    ref_id=None,
                    notes="Initial synthetic opening balance",
                )
                last_receipt_date[(wid, pid)] = start_date.isoformat()
                last_sale_date[(wid, pid)] = None

        # ------------------------------------------------------------------
        # 5. Daily Simulation Loop (365 days)
        # ------------------------------------------------------------------
        channels = ["ONLINE", "RETAIL_STORE", "B2B"]
        channel_weights = [0.45, 0.40, 0.15]

        for day_offset in range(num_days):
            curr_date = start_date + timedelta(days=day_offset)
            curr_str = curr_date.isoformat()
            curr_ts = f"{curr_str} 12:00:00"

            # 5a. Process PO Receipts scheduled for today (MVP: max 1 receipt per PO)
            for po in open_pos:
                if not po["is_open"]:
                    continue
                if po["planned_status"] == "CANCELLED" and po["cancel_date"] == curr_date:
                    conn.execute(
                        "UPDATE purchase_orders SET status = 'CANCELLED' WHERE po_id = ?;",
                        (po["po_id"],),
                    )
                    po["is_open"] = False
                    continue

                if po["planned_receipt_date"] == curr_date and not po["receipt_created"]:
                    r_num = f"RCP-{receipt_seq:05d}"
                    receipt_seq += 1
                    r_cur = conn.execute(
                        """
                        INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date, notes, created_at)
                        VALUES (?, ?, ?, ?, ?);
                        """,
                        (r_num, po["po_id"], curr_str, f"Receipt for {po['po_number']}", curr_ts),
                    )
                    receipt_id = int(r_cur.lastrowid)

                    rec_qty = po["planned_qty"]
                    ri_cur = conn.execute(
                        """
                        INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost)
                        VALUES (?, ?, ?, ?);
                        """,
                        (receipt_id, po["po_item_id"], rec_qty, po["unit_cost"]),
                    )
                    receipt_item_id = int(ri_cur.lastrowid)

                    record_movement(
                        mov_date=curr_date,
                        wh_id=po["wh_id"],
                        prod_id=po["prod_id"],
                        mov_type="PO_RECEIPT",
                        qty_delta=rec_qty,
                        unit_cost=po["unit_cost"],
                        ref_type="PO_RECEIPT",
                        ref_id=receipt_item_id,
                        notes=f"Receipt {r_num} for {po['po_number']}",
                    )
                    last_receipt_date[(po["wh_id"], po["prod_id"])] = curr_str
                    po["received_so_far"] = rec_qty
                    po["receipt_created"] = True

                    new_status = po["planned_status"]
                    conn.execute(
                        "UPDATE purchase_orders SET status = ? WHERE po_id = ?;",
                        (new_status, po["po_id"]),
                    )
                    if new_status in ("RECEIVED", "SHORT_CLOSED"):
                        po["is_open"] = False

            # 5b. Fulfill or Cancel prior ALLOCATED reservations due today
            remaining_allocs: list[dict] = []
            for alloc in active_allocations:
                if alloc["resolve_date"] > curr_date:
                    remaining_allocs.append(alloc)
                    continue

                if alloc["cancel"]:
                    conn.execute(
                        "UPDATE inventory_reservations SET status = 'RELEASED' WHERE reservation_id = ?;",
                        (alloc["res_id"],),
                    )
                    conn.execute(
                        "UPDATE sales_transactions SET fulfillment_status = 'CANCELLED' WHERE sale_id = ?;",
                        (alloc["sale_id"],),
                    )
                else:
                    conn.execute(
                        "UPDATE inventory_reservations SET status = 'FULFILLED' WHERE reservation_id = ?;",
                        (alloc["res_id"],),
                    )
                    conn.execute(
                        """
                        UPDATE sales_transactions
                        SET sale_date = ?, shipped_qty = requested_qty,
                            unfulfilled_qty = 0, fulfillment_status = 'SHIPPED'
                        WHERE sale_id = ?;
                        """,
                        (curr_str, alloc["sale_id"]),
                    )
                    record_movement(
                        mov_date=curr_date,
                        wh_id=alloc["wh_id"],
                        prod_id=alloc["prod_id"],
                        mov_type="SALE",
                        qty_delta=-alloc["qty"],
                        unit_cost=alloc["unit_cost"],
                        ref_type="SALE",
                        ref_id=alloc["sale_id"],
                    )
                    last_sale_date[(alloc["wh_id"], alloc["prod_id"])] = curr_str
                    returnable_sales.append(
                        {
                            "sale_id": alloc["sale_id"],
                            "sale_date": curr_date,
                            "wh_id": alloc["wh_id"],
                            "prod_id": alloc["prod_id"],
                            "shipped_qty": alloc["qty"],
                            "returned_so_far": 0,
                        }
                    )
            active_allocations = remaining_allocs

            # 5c. Weekly Inter-Warehouse Transfers (rebalancing surplus -> low stock)
            if day_offset > 7 and day_offset % 7 == 0:
                for pid in product_ids:
                    meta = product_meta[pid]
                    if meta["velocity_type"] == "NON_MOVER":
                        continue
                    avail_by_wh = {
                        wid: on_hand[(wid, pid)] - get_reserved_qty(wid, pid)
                        for wid in warehouse_ids
                    }
                    src_wh = max(warehouse_ids, key=lambda w: avail_by_wh[w])
                    dst_wh = min(warehouse_ids, key=lambda w: avail_by_wh[w])
                    if src_wh != dst_wh and avail_by_wh[src_wh] >= 35 and avail_by_wh[dst_wh] <= 6:
                        xfer_qty = min(10, avail_by_wh[src_wh] // 3)
                        if xfer_qty > 0:
                            t_id = transfer_seq
                            transfer_seq += 1
                            record_movement(
                                mov_date=curr_date,
                                wh_id=src_wh,
                                prod_id=pid,
                                mov_type="TRANSFER_OUT",
                                qty_delta=-xfer_qty,
                                unit_cost=float(meta["unit_cost"]),
                                ref_type="TRANSFER",
                                ref_id=t_id,
                                notes=f"Transfer #{t_id} to WH {dst_wh}",
                            )
                            record_movement(
                                mov_date=curr_date,
                                wh_id=dst_wh,
                                prod_id=pid,
                                mov_type="TRANSFER_IN",
                                qty_delta=xfer_qty,
                                unit_cost=float(meta["unit_cost"]),
                                ref_type="TRANSFER",
                                ref_id=t_id,
                                notes=f"Transfer #{t_id} from WH {src_wh}",
                            )
                            last_receipt_date[(dst_wh, pid)] = curr_str

            # 5d. Daily Sales Demand & Order Placement Availability Check
            # Mild seasonal wave + weekend lift
            seasonal = 1.0 + 0.15 * ((day_offset % 90) / 90.0 - 0.5)
            weekend_boost = 1.2 if curr_date.weekday() >= 5 else 1.0

            for wid in warehouse_ids:
                wh_factor = wh_demand_factor[wid]
                for pid in product_ids:
                    meta = product_meta[pid]
                    base = float(meta["base_demand"])
                    if base <= 0.0:
                        continue

                    expected_lam = base * wh_factor * seasonal * weekend_boost
                    # Sample count via lightweight Poisson-like draw
                    if expected_lam < 1.0:
                        req_qty = 1 if rng.random() < expected_lam else 0
                        if req_qty and rng.random() < 0.25:
                            req_qty += 1
                    else:
                        req_qty = max(0, int(round(rng.gauss(expected_lam, max(0.8, expected_lam * 0.45)))))

                    if req_qty <= 0:
                        continue

                    available = on_hand[(wid, pid)] - get_reserved_qty(wid, pid)
                    channel = rng.choices(channels, weights=channel_weights, k=1)[0]
                    t_ref = f"TXN-{sale_seq:07d}"
                    sale_seq += 1

                    # Determine order outcome based on availability at order placement
                    if available <= 0:
                        status = "UNFULFILLED_STOCKOUT"
                        shipped_qty = 0
                        unfulfilled_qty = req_qty
                    elif available < req_qty:
                        status = "PARTIAL_SHIPPED"
                        shipped_qty = available
                        unfulfilled_qty = req_qty - available
                    else:
                        roll = rng.random()
                        if roll < 0.03:
                            status = "CANCELLED"
                            shipped_qty = 0
                            unfulfilled_qty = 0
                        elif roll < 0.08:
                            status = "ALLOCATED"
                            shipped_qty = 0
                            unfulfilled_qty = 0
                        else:
                            status = "SHIPPED"
                            shipped_qty = req_qty
                            unfulfilled_qty = 0

                    s_cur = conn.execute(
                        """
                        INSERT INTO sales_transactions (
                            transaction_ref, sale_date, warehouse_id, product_id,
                            requested_qty, shipped_qty, unfulfilled_qty,
                            unit_price, unit_cost, sales_channel, fulfillment_status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            t_ref,
                            curr_str,
                            wid,
                            pid,
                            req_qty,
                            shipped_qty,
                            unfulfilled_qty,
                            float(meta["unit_price"]),
                            float(meta["unit_cost"]),
                            channel,
                            status,
                            curr_ts,
                        ),
                    )
                    sale_id = int(s_cur.lastrowid)

                    if status in ("SHIPPED", "PARTIAL_SHIPPED"):
                        record_movement(
                            mov_date=curr_date,
                            wh_id=wid,
                            prod_id=pid,
                            mov_type="SALE",
                            qty_delta=-shipped_qty,
                            unit_cost=float(meta["unit_cost"]),
                            ref_type="SALE",
                            ref_id=sale_id,
                        )
                        last_sale_date[(wid, pid)] = curr_str
                        returnable_sales.append(
                            {
                                "sale_id": sale_id,
                                "sale_date": curr_date,
                                "wh_id": wid,
                                "prod_id": pid,
                                "shipped_qty": shipped_qty,
                                "returned_so_far": 0,
                            }
                        )
                    elif status == "ALLOCATED":
                        res_cur = conn.execute(
                            """
                            INSERT INTO inventory_reservations (
                                warehouse_id, product_id, reserved_qty,
                                reference_type, reference_id, status, created_at
                            ) VALUES (?, ?, ?, 'SALE_ORDER', ?, 'ACTIVE', ?);
                            """,
                            (wid, pid, req_qty, sale_id, curr_ts),
                        )
                        res_id = int(res_cur.lastrowid)
                        resolve_days = rng.randint(1, 2)
                        active_allocations.append(
                            {
                                "res_id": res_id,
                                "sale_id": sale_id,
                                "wh_id": wid,
                                "prod_id": pid,
                                "qty": req_qty,
                                "unit_cost": float(meta["unit_cost"]),
                                "resolve_date": curr_date + timedelta(days=resolve_days),
                                "cancel": rng.random() < 0.10,
                            }
                        )

            # 5e. Customer Returns (restockable vs damaged)
            eligible_window = curr_date - timedelta(days=14)
            # Prune expired return candidates for speed
            returnable_sales = [s for s in returnable_sales if s["sale_date"] >= eligible_window]
            for s in returnable_sales:
                age = (curr_date - s["sale_date"]).days
                if 3 <= age <= 14 and s["returned_so_far"] < s["shipped_qty"]:
                    if rng.random() < 0.015:
                        max_ret = s["shipped_qty"] - s["returned_so_far"]
                        ret_qty = rng.randint(1, min(2, max_ret))
                        restock_qty = rng.randint(0, ret_qty)
                        damaged_qty = ret_qty - restock_qty
                        reason = rng.choice(["Size/Spec mismatch", "Customer remorse", "Transit damage", "Defective"])
                        r_cur = conn.execute(
                            """
                            INSERT INTO sales_returns (
                                sale_id, return_date, returned_qty, restockable_qty,
                                damaged_qty, reason, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?);
                            """,
                            (s["sale_id"], curr_str, ret_qty, restock_qty, damaged_qty, reason, curr_ts),
                        )
                        ret_id = int(r_cur.lastrowid)
                        s["returned_so_far"] += ret_qty

                        if restock_qty > 0:
                            meta = product_meta[s["prod_id"]]
                            record_movement(
                                mov_date=curr_date,
                                wh_id=s["wh_id"],
                                prod_id=s["prod_id"],
                                mov_type="RETURN_RESTOCKABLE",
                                qty_delta=restock_qty,
                                unit_cost=float(meta["unit_cost"]),
                                ref_type="RETURN",
                                ref_id=ret_id,
                                notes=f"Restockable return #{ret_id}",
                            )

            # 5f. Monthly Stock Adjustments & Occasional Ledger Reversals
            if day_offset > 0 and day_offset % 30 == 0:
                sample_pids = rng.sample(product_ids, 6)
                wid = warehouse_ids[(day_offset // 30) % len(warehouse_ids)]
                for idx_s, pid in enumerate(sample_pids):
                    meta = product_meta[pid]
                    avail = on_hand[(wid, pid)] - get_reserved_qty(wid, pid)
                    if idx_s == 0:
                        # Demonstrate an erroneous positive adjustment corrected immediately by REVERSAL
                        err_mov_id = record_movement(
                            mov_date=curr_date,
                            wh_id=wid,
                            prod_id=pid,
                            mov_type="ADJUSTMENT",
                            qty_delta=4,
                            unit_cost=float(meta["unit_cost"]),
                            ref_type="CYCLE_COUNT",
                            ref_id=day_offset,
                            notes="Erroneous duplicate cycle count entry",
                        )
                        record_movement(
                            mov_date=curr_date,
                            wh_id=wid,
                            prod_id=pid,
                            mov_type="REVERSAL",
                            qty_delta=-4,
                            unit_cost=float(meta["unit_cost"]),
                            ref_type="REVERSAL",
                            ref_id=err_mov_id,
                            reverses_id=err_mov_id,
                            notes=f"Reversal of erroneous movement #{err_mov_id}",
                        )
                    else:
                        adj = rng.choice([-2, -1, 1, 2, 3])
                        if adj < 0 and avail + adj < 0:
                            continue
                        record_movement(
                            mov_date=curr_date,
                            wh_id=wid,
                            prod_id=pid,
                            mov_type="ADJUSTMENT",
                            qty_delta=adj,
                            unit_cost=float(meta["unit_cost"]),
                            ref_type="CYCLE_COUNT",
                            ref_id=day_offset,
                            notes="Monthly cycle count adjustment",
                        )

            # 5g. Periodic Replenishment PO Placement (every 4 days)
            if day_offset % 4 == 0:
                for wid in warehouse_ids:
                    wh_factor = wh_demand_factor[wid]
                    for pid in product_ids:
                        meta = product_meta[pid]
                        if meta["velocity_type"] == "NON_MOVER":
                            continue
                        sup_id = int(meta["supplier_id"])
                        prof = supplier_profile[sup_id]
                        promised = int(prof["promised_lead"])

                        est_daily = float(meta["base_demand"]) * wh_factor
                        inv_pos = on_hand[(wid, pid)] + get_open_po_qty(wid, pid) - get_reserved_qty(wid, pid)
                        trigger_rop = est_daily * (promised + 7)

                        if inv_pos <= trigger_rop:
                            target_stock = est_daily * (promised + 28)
                            raw_qty = max(int(meta["moq"]), int(round(target_stock - inv_pos)))
                            ord_qty = max(
                                int(meta["moq"]),
                                _round_up_multiple(raw_qty, int(meta["multiple"])),
                            )
                            expected_dt = curr_date + timedelta(days=promised)

                            # Decide PO outcome at creation
                            if rng.random() < 0.03:
                                planned_status = "CANCELLED"
                                cancel_dt = curr_date + timedelta(days=rng.randint(1, max(1, promised // 2)))
                                actual_dt = None
                                planned_qty = 0
                            else:
                                cancel_dt = None
                                is_on_time = rng.random() < float(prof["otd_prob"])
                                if is_on_time:
                                    delay = rng.randint(-1, 0)
                                else:
                                    delay = max(1, int(round(rng.gauss(float(prof["mean_delay"]) + 2.0, float(prof["std_delay"])))))
                                actual_dt = max(curr_date + timedelta(days=1), expected_dt + timedelta(days=delay))

                                # Occasional short-closed or partial receipt (still max 1 receipt per PO in MVP)
                                fill_roll = rng.random()
                                if fill_roll < 0.08 and ord_qty >= 4:
                                    planned_status = "SHORT_CLOSED"
                                    planned_qty = max(1, int(round(ord_qty * rng.uniform(0.75, 0.92))))
                                elif actual_dt > end_date and rng.random() < 0.35 and ord_qty >= 4:
                                    # Near end_date: create an active PARTIAL PO with 1 receipt before end_date
                                    if curr_date + timedelta(days=max(2, promised // 2)) <= end_date:
                                        actual_dt = curr_date + timedelta(days=max(2, promised // 2))
                                        planned_status = "PARTIAL"
                                        planned_qty = max(1, ord_qty // 2)
                                    else:
                                        planned_status = "RECEIVED"
                                        planned_qty = ord_qty
                                else:
                                    planned_status = "RECEIVED"
                                    planned_qty = ord_qty

                            po_num = f"PO-{po_seq:05d}"
                            po_seq += 1
                            po_cur = conn.execute(
                                """
                                INSERT INTO purchase_orders (
                                    po_number, supplier_id, warehouse_id,
                                    order_date, expected_delivery_date, status, created_at
                                ) VALUES (?, ?, ?, ?, ?, 'OPEN', ?);
                                """,
                                (po_num, sup_id, wid, curr_str, expected_dt.isoformat(), curr_ts),
                            )
                            po_id = int(po_cur.lastrowid)
                            poi_cur = conn.execute(
                                """
                                INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost)
                                VALUES (?, ?, ?, ?);
                                """,
                                (po_id, pid, ord_qty, float(meta["unit_cost"])),
                            )
                            po_item_id = int(poi_cur.lastrowid)

                            open_pos.append(
                                {
                                    "po_id": po_id,
                                    "po_item_id": po_item_id,
                                    "po_number": po_num,
                                    "wh_id": wid,
                                    "prod_id": pid,
                                    "ordered_qty": ord_qty,
                                    "received_so_far": 0,
                                    "unit_cost": float(meta["unit_cost"]),
                                    "order_date": curr_date,
                                    "expected_date": expected_dt,
                                    "planned_receipt_date": actual_dt,
                                    "cancel_date": cancel_dt,
                                    "planned_status": planned_status,
                                    "planned_qty": planned_qty,
                                    "receipt_created": False,
                                    "is_open": True,
                                }
                            )

            # 5h. Materialize Daily Inventory Snapshots from Ledger + Reservations + Open POs
            reserved_map: dict[tuple[int, int], int] = {}
            for a in active_allocations:
                k = (a["wh_id"], a["prod_id"])
                reserved_map[k] = reserved_map.get(k, 0) + a["qty"]

            on_order_map: dict[tuple[int, int], int] = {}
            for po in open_pos:
                if po["is_open"]:
                    k = (po["wh_id"], po["prod_id"])
                    on_order_map[k] = on_order_map.get(k, 0) + (po["ordered_qty"] - po["received_so_far"])

            for wid in warehouse_ids:
                for pid in product_ids:
                    k = (wid, pid)
                    qty_oh = on_hand[k]
                    qty_res = reserved_map.get(k, 0)
                    qty_oo = on_order_map.get(k, 0)
                    u_cost = float(product_meta[pid]["unit_cost"])
                    val = round(qty_oh * u_cost, 2)
                    snapshot_rows.append(
                        (
                            curr_str,
                            wid,
                            pid,
                            qty_oh,
                            qty_res,
                            qty_oo,
                            u_cost,
                            val,
                            last_receipt_date[k],
                            last_sale_date[k],
                        )
                    )

        # Batch insert daily inventory snapshots
        conn.executemany(
            """
            INSERT INTO inventory_snapshots (
                snapshot_date, warehouse_id, product_id,
                quantity_on_hand, quantity_reserved, quantity_on_order,
                unit_cost, stock_value, last_receipt_date, last_sale_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            snapshot_rows,
        )

        conn.commit()

        # Gather summary counts
        counts = {}
        for tbl in (
            "warehouses",
            "suppliers",
            "products",
            "purchase_orders",
            "purchase_receipts",
            "sales_transactions",
            "sales_returns",
            "inventory_reservations",
            "stock_movements",
            "inventory_snapshots",
        ):
            counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0]

        summary = GenerationSummary(
            db_path=target_db,
            seed=seed,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            warehouses=counts["warehouses"],
            suppliers=counts["suppliers"],
            products=counts["products"],
            purchase_orders=counts["purchase_orders"],
            purchase_receipts=counts["purchase_receipts"],
            sales_transactions=counts["sales_transactions"],
            sales_returns=counts["sales_returns"],
            inventory_reservations=counts["inventory_reservations"],
            stock_movements=counts["stock_movements"],
            inventory_snapshots=counts["inventory_snapshots"],
        )
        logger.info("Synthetic data generation complete: %s", summary)
        return summary
    finally:
        conn.close()


if __name__ == "__main__":
    result = generate_synthetic_data(overwrite=True)
    print(result)
