"""Manually verified unit tests for Core MVP Analytics modules (Modules 1, 2, 3, 5, 6)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.analytics.inventory_overview import (
    get_inventory_by_category,
    get_inventory_by_product,
    get_inventory_by_warehouse,
    get_inventory_overview_summary,
)
from src.analytics.inventory_turnover import (
    get_company_turnover,
    get_turnover_by_category,
    get_turnover_by_product,
    get_turnover_by_warehouse,
)
from src.analytics.stock_ageing import (
    AGEING_METHODOLOGY,
    UNKNOWN_AGE_BUCKET,
    get_potential_dead_stock,
    get_stock_ageing_detail,
    get_stock_ageing_summary_by_bucket,
)
from src.analytics.supplier_performance import get_supplier_performance
from src.analytics.warehouse_performance import get_warehouse_performance
from src.database.connection import get_connection
from src.database.init_db import init_database


class TestInventoryOverviewAndAgeing(unittest.TestCase):
    """Tests Module 1 (Overview) and Module 2 (Approximate Stock Ageing)."""

    tmpdir: tempfile.TemporaryDirectory[str]
    db_path: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "overview_ageing.db"
        init_database(cls.db_path, reset=True)

        conn = get_connection(cls.db_path)
        try:
            conn.executemany(
                "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES (?, ?, ?, ?);",
                [
                    ("WH-A", "Warehouse A", "CityA", "North"),
                    ("WH-B", "Warehouse B", "CityB", "South"),
                ],
            )
            conn.execute(
                "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) "
                "VALUES ('SUP-1', 'Vendor 1', 'India', 5);"
            )
            conn.executemany(
                """
                INSERT INTO products (
                    sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price
                ) VALUES (?, ?, ?, 'Sub', 1, ?, ?);
                """,
                [
                    ("SKU-1", "Fresh Item", "Electronics", 10.0, 20.0),
                    ("SKU-2", "Aged Dead Item", "Apparel", 50.0, 80.0),
                    ("SKU-3", "No Receipt Item", "Apparel", 20.0, 40.0),
                ],
            )
            # Shipped sale only for SKU-1 in WH-A inside 90d window
            conn.execute(
                """
                INSERT INTO sales_transactions (
                    transaction_ref, sale_date, warehouse_id, product_id,
                    requested_qty, shipped_qty, unfulfilled_qty,
                    unit_price, unit_cost, sales_channel, fulfillment_status
                ) VALUES ('S-1', '2025-12-15', 1, 1, 5, 5, 0, 20.0, 10.0, 'ONLINE', 'SHIPPED');
                """
            )
            # Snapshots on 2025-12-31
            snaps = [
                # (wh, prod, on_hand, reserved, on_order, unit_cost, value, last_rcp, last_sale)
                (1, 1, 10, 2, 5, 10.0, 100.0, "2025-12-21", "2025-12-15"),  # 10d old, has demand
                (1, 2, 4, 0, 0, 50.0, 200.0, "2025-09-01", None),           # 121d old, zero demand -> dead stock
                (1, 3, 3, 0, 0, 20.0, 60.0, None, None),                    # NULL receipt date, zero demand -> dead stock
                (2, 1, 0, 0, 10, 10.0, 0.0, "2025-10-01", None),            # zero stock (excluded from positive ageing)
                (2, 2, 2, 2, 0, 50.0, 100.0, "2025-12-31", None),           # available=0 (hard stockout)
                (2, 3, 6, 0, 0, 20.0, 120.0, "2025-11-15", None),           # 46d old, zero demand (age < 90 -> not flagged dead)
            ]
            for wh, prod, oh, res, oo, cost, val, rcp, sl in snaps:
                conn.execute(
                    """
                    INSERT INTO inventory_snapshots (
                        snapshot_date, warehouse_id, product_id,
                        quantity_on_hand, quantity_reserved, quantity_on_order,
                        unit_cost, stock_value, last_receipt_date, last_sale_date
                    ) VALUES ('2025-12-31', ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (wh, prod, oh, res, oo, cost, val, rcp, sl),
                )
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_inventory_overview_totals_and_breakdowns(self) -> None:
        conn = get_connection(self.db_path)
        try:
            s = get_inventory_overview_summary(conn, as_of_date="2025-12-31")
            self.assertEqual(s.active_warehouse_sku_pairs, 6)
            self.assertEqual(s.total_on_hand_units, 25)
            self.assertEqual(s.total_reserved_units, 4)
            self.assertEqual(s.total_available_units, 21)
            self.assertEqual(s.total_open_po_units, 15)
            self.assertEqual(s.total_inventory_position_units, 36)  # 25 + 15 - 4
            self.assertEqual(s.total_inventory_value, 580.0)
            self.assertEqual(s.zero_on_hand_pairs, 1)
            self.assertEqual(s.zero_available_pairs, 2)  # (2,1) on_hand=0 and (2,2) available=0
            self.assertEqual(s.availability_stockout_rate_pct, 33.33)
            self.assertEqual(s.physical_stockout_rate_pct, 16.67)

            by_wh = {r["warehouse_code"]: r for r in get_inventory_by_warehouse(conn, "2025-12-31")}
            self.assertEqual(by_wh["WH-A"]["inventory_value"], 360.0)
            self.assertEqual(by_wh["WH-B"]["zero_available_skus"], 2)
            self.assertEqual(by_wh["WH-B"]["zero_on_hand_skus"], 1)
            self.assertEqual(by_wh["WH-B"]["availability_stockout_rate_pct"], 66.67)
            self.assertEqual(by_wh["WH-B"]["physical_stockout_rate_pct"], 33.33)

            by_cat = {r["category"]: r for r in get_inventory_by_category(conn, "2025-12-31")}
            self.assertEqual(by_cat["Apparel"]["inventory_value"], 480.0)
            self.assertEqual(by_cat["Electronics"]["inventory_value"], 100.0)

            by_prod = {r["sku"]: r for r in get_inventory_by_product(conn, "2025-12-31")}
            self.assertEqual(by_prod["SKU-1"]["warehouses_out_of_stock"], 1)
            self.assertEqual(by_prod["SKU-2"]["available_units"], 4)
        finally:
            conn.close()

    def test_inventory_overview_empty_db_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_db = Path(tmp) / "empty.db"
            init_database(empty_db, reset=True)
            conn = get_connection(empty_db)
            try:
                with self.assertRaises(ValueError):
                    get_inventory_overview_summary(conn)
            finally:
                conn.close()

    def test_approximate_stock_ageing_and_dead_stock(self) -> None:
        conn = get_connection(self.db_path)
        try:
            detail = get_stock_ageing_detail(conn, as_of_date="2025-12-31", lookback_days=90, dead_stock_age_days=90)
            # 5 pairs have quantity_on_hand > 0; (WH-B, SKU-1) has 0 so excluded
            self.assertEqual(len(detail), 5)
            by_pair = {(r["warehouse_code"], r["sku"]): r for r in detail}

            self.assertEqual(by_pair[("WH-A", "SKU-1")]["days_since_last_receipt"], 10)
            self.assertEqual(by_pair[("WH-A", "SKU-1")]["ageing_bucket_approx"], "0-30 Days (Fresh)")
            self.assertFalse(by_pair[("WH-A", "SKU-1")]["potential_dead_stock"])
            self.assertEqual(by_pair[("WH-A", "SKU-1")]["methodology"], AGEING_METHODOLOGY)

            self.assertEqual(by_pair[("WH-A", "SKU-2")]["days_since_last_receipt"], 121)
            self.assertEqual(by_pair[("WH-A", "SKU-2")]["ageing_bucket_approx"], "91-180 Days (High Risk)")
            self.assertTrue(by_pair[("WH-A", "SKU-2")]["potential_dead_stock"])

            self.assertIsNone(by_pair[("WH-A", "SKU-3")]["days_since_last_receipt"])
            self.assertEqual(by_pair[("WH-A", "SKU-3")]["ageing_bucket_approx"], UNKNOWN_AGE_BUCKET)
            self.assertTrue(by_pair[("WH-A", "SKU-3")]["potential_dead_stock"])

            dead = get_potential_dead_stock(conn, as_of_date="2025-12-31")
            self.assertEqual(len(dead), 2)
            self.assertEqual([d["sku"] for d in dead], ["SKU-2", "SKU-3"])

            buckets = {b["ageing_bucket_approx"]: b for b in get_stock_ageing_summary_by_bucket(conn, "2025-12-31")}
            self.assertEqual(buckets["0-30 Days (Fresh)"]["stock_value"], 200.0)
            self.assertEqual(buckets["91-180 Days (High Risk)"]["potential_dead_stock_value"], 200.0)
            self.assertEqual(buckets[UNKNOWN_AGE_BUCKET]["stock_value"], 60.0)
        finally:
            conn.close()


class TestInventoryTurnover(unittest.TestCase):
    """Tests Module 3: Inventory Turnover & DIO with exact windows and zero denominators."""

    def test_turnover_exact_window_zero_cogs_and_zero_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "turnover.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'Hub', 'C', 'N');"
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES ('SUP-1', 'V1', 'IN', 5);"
                )
                conn.executemany(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) VALUES (?, ?, ?, 'S', 1, ?, ?);",
                    [
                        ("SKU-ACTIVE", "Active", "CatA", 10.0, 20.0),
                        ("SKU-ZERO-COGS", "No Sales", "CatB", 10.0, 20.0),
                        ("SKU-ZERO-INV", "Zero Inv", "CatC", 10.0, 20.0),
                    ],
                )
                # Window: 2025-12-01 .. 2025-12-10 (10 days)
                # SKU-ACTIVE: partial shipped (req=5, shipped=3, unf=2 -> COGS=3*10=30) + shipped (7 -> COGS=70) = 100
                # Cancelled & out-of-window sales must be excluded
                sales = [
                    ("S1", "2025-12-05", 1, 5, 3, 2, "PARTIAL_SHIPPED"),
                    ("S2", "2025-12-08", 1, 7, 7, 0, "SHIPPED"),
                    ("S3", "2025-12-09", 1, 10, 0, 0, "CANCELLED"),
                    ("S4", "2025-11-25", 1, 50, 50, 0, "SHIPPED"),
                ]
                for ref, dt, pid, req, shp, unf, st in sales:
                    conn.execute(
                        """
                        INSERT INTO sales_transactions (
                            transaction_ref, sale_date, warehouse_id, product_id,
                            requested_qty, shipped_qty, unfulfilled_qty,
                            unit_price, unit_cost, sales_channel, fulfillment_status
                        ) VALUES (?, ?, 1, ?, ?, ?, ?, 20.0, 10.0, 'ONLINE', ?);
                        """,
                        (ref, dt, pid, req, shp, unf, st),
                    )

                # 2 snapshot dates in window: 2025-12-01 and 2025-12-10
                # SKU-ACTIVE: values 150, 250 -> avg = 200 -> period ITR = 100/200 = 0.5, DIO = 10/0.5 = 20.0
                # SKU-ZERO-COGS: values 100, 100 -> avg = 100, COGS = 0 -> period ITR = 0.0, DIO = None
                # SKU-ZERO-INV: values 0, 0 -> avg = 0 -> period ITR = None, DIO = None
                for dt, pid, oh, val in [
                    ("2025-12-01", 1, 15, 150.0),
                    ("2025-12-10", 1, 25, 250.0),
                    ("2025-12-01", 2, 10, 100.0),
                    ("2025-12-10", 2, 10, 100.0),
                    ("2025-12-01", 3, 0, 0.0),
                    ("2025-12-10", 3, 0, 0.0),
                ]:
                    conn.execute(
                        """
                        INSERT INTO inventory_snapshots (
                            snapshot_date, warehouse_id, product_id,
                            quantity_on_hand, quantity_reserved, quantity_on_order,
                            unit_cost, stock_value
                        ) VALUES (?, 1, ?, ?, 0, 0, 10.0, ?);
                        """,
                        (dt, pid, oh, val),
                    )
                conn.commit()

                prods = {
                    r["sku"]: r
                    for r in get_turnover_by_product(conn, start_date="2025-12-01", end_date="2025-12-10")
                }
                self.assertEqual(prods["SKU-ACTIVE"]["cogs"], 100.0)
                self.assertEqual(prods["SKU-ACTIVE"]["avg_inventory_value"], 200.0)
                self.assertEqual(prods["SKU-ACTIVE"]["period_turnover"], 0.5)
                self.assertEqual(prods["SKU-ACTIVE"]["annualized_turnover"], 18.25)  # 0.5 * 365 / 10
                self.assertEqual(prods["SKU-ACTIVE"]["dio_days"], 20.0)
                self.assertEqual(prods["SKU-ACTIVE"]["turnover_status"], "ACTIVE")

                self.assertEqual(prods["SKU-ZERO-COGS"]["period_turnover"], 0.0)
                self.assertIsNone(prods["SKU-ZERO-COGS"]["dio_days"])
                self.assertEqual(prods["SKU-ZERO-COGS"]["turnover_status"], "ZERO_COGS")

                self.assertIsNone(prods["SKU-ZERO-INV"]["period_turnover"])
                self.assertIsNone(prods["SKU-ZERO-INV"]["dio_days"])
                self.assertEqual(prods["SKU-ZERO-INV"]["turnover_status"], "ZERO_INVENTORY_DENOMINATOR")

                # Company total: COGS = 100, avg_inv = (250 + 350)/2 = 300 -> period ITR = 0.3333, DIO = 30.0
                comp = get_company_turnover(conn, start_date="2025-12-01", end_date="2025-12-10")
                self.assertEqual(comp["cogs"], 100.0)
                self.assertEqual(comp["avg_inventory_value"], 300.0)
                self.assertEqual(comp["period_turnover"], 0.3333)
                self.assertEqual(comp["dio_days"], 30.0)

                cats = {r["category"]: r for r in get_turnover_by_category(conn, "2025-12-01", "2025-12-10")}
                self.assertEqual(cats["CatA"]["period_turnover"], 0.5)
                whs = get_turnover_by_warehouse(conn, "2025-12-01", "2025-12-10")
                self.assertEqual(whs[0]["cogs"], 100.0)
            finally:
                conn.close()


class TestSupplierAndWarehousePerformance(unittest.TestCase):
    """Tests Module 5 (Supplier Performance) and Module 6 (Warehouse Performance)."""

    def test_supplier_otd_fill_rate_and_insufficient_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "sup.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'Hub', 'C', 'N');"
                )
                conn.executemany(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES (?, ?, 'IN', ?);",
                    [
                        ("SUP-A", "Reliable A", 5),
                        ("SUP-B", "Too Few B", 5),
                        ("SUP-C", "No POs C", 7),
                    ],
                )
                conn.execute(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                    "VALUES ('SKU-1', 'Item 1', 'Cat', 'Sub', 1, 10.0, 20.0);"
                )

                # Supplier A:
                # PO-1: RECEIVED on-time (ord 2025-12-01, exp 2025-12-06, rcp 2025-12-05) 10/10
                # PO-2: RECEIVED late 3d (ord 2025-12-02, exp 2025-12-07, rcp 2025-12-10) 10/10
                # PO-3: SHORT_CLOSED on-time (ord 2025-12-03, exp 2025-12-08, rcp 2025-12-08) 8/10
                # PO-4: Overdue PARTIAL (ord 2025-12-10, exp 2025-12-15, rcp 2025-12-14) 5/10 -> excluded from completed OTD, included in Fill Rate
                # PO-5: OPEN in-transit (ord 2025-12-28, exp 2026-01-03) 0/10 -> excluded from both OTD & Fill Rate
                # PO-6: CANCELLED -> excluded from both
                sup_a_pos = [
                    ("PO-1", "2025-12-01", "2025-12-06", "RECEIVED", 10, "2025-12-05", 10),
                    ("PO-2", "2025-12-02", "2025-12-07", "RECEIVED", 10, "2025-12-10", 10),
                    ("PO-3", "2025-12-03", "2025-12-08", "SHORT_CLOSED", 10, "2025-12-08", 8),
                    ("PO-4", "2025-12-10", "2025-12-15", "PARTIAL", 10, "2025-12-14", 5),
                    ("PO-5", "2025-12-28", "2026-01-03", "OPEN", 10, None, 0),
                    ("PO-6", "2025-12-15", "2025-12-20", "CANCELLED", 10, None, 0),
                ]
                for idx, (num, odt, edt, st, oq, rdt, rq) in enumerate(sup_a_pos, start=1):
                    po_id = conn.execute(
                        "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                        "VALUES (?, 1, 1, ?, ?, ?);",
                        (num, odt, edt, st),
                    ).lastrowid
                    poi_id = conn.execute(
                        "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 1, ?, 10.0);",
                        (po_id, oq),
                    ).lastrowid
                    if rdt is not None:
                        rcp_id = conn.execute(
                            "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES (?, ?, ?);",
                            (f"R-A-{idx}", po_id, rdt),
                        ).lastrowid
                        conn.execute(
                            "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, ?, 10.0);",
                            (rcp_id, poi_id, rq),
                        )

                # Supplier B: only 1 completed PO (insufficient history when min_completed_pos=3)
                po_b = conn.execute(
                    "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                    "VALUES ('PO-B1', 2, 1, '2025-12-01', '2025-12-06', 'RECEIVED');"
                ).lastrowid
                poi_b = conn.execute(
                    "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 1, 10, 10.0);",
                    (po_b,),
                ).lastrowid
                rcp_b = conn.execute(
                    "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES ('R-B-1', ?, '2025-12-05');",
                    (po_b,),
                ).lastrowid
                conn.execute(
                    "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, 10, 10.0);",
                    (rcp_b, poi_b),
                )
                conn.commit()

                res = {r["supplier_code"]: r for r in get_supplier_performance(conn, as_of_date="2025-12-31", min_completed_pos=3)}
                a = res["SUP-A"]
                self.assertEqual(a["completed_po_count"], 3)
                self.assertEqual(a["on_time_po_count"], 2)
                self.assertEqual(a["otd_rate_pct"], 66.67)
                self.assertEqual(a["otd_history_status"], "SUFFICIENT_HISTORY")
                self.assertEqual(a["avg_delay_days"], 1.0)  # (0 + 3 + 0) / 3
                # Fill rate includes PO-1, PO-2, PO-3, and overdue PARTIAL PO-4: (10+10+8+5)/40 = 82.5%
                self.assertEqual(a["evaluated_ordered_units"], 40)
                self.assertEqual(a["evaluated_received_units"], 33)
                self.assertEqual(a["fill_rate_pct"], 82.5)
                self.assertEqual(a["overdue_open_po_count"], 1)
                self.assertEqual(a["cancelled_po_count"], 1)

                b = res["SUP-B"]
                self.assertEqual(b["completed_po_count"], 1)
                self.assertIsNone(b["otd_rate_pct"])
                self.assertEqual(b["otd_history_status"], "INSUFFICIENT_HISTORY")
                self.assertIsNone(b["fill_rate_pct"])

                c = res["SUP-C"]
                self.assertEqual(c["completed_po_count"], 0)
                self.assertIsNone(c["otd_rate_pct"])
                self.assertEqual(c["otd_history_status"], "NO_COMPLETED_POS")
            finally:
                conn.close()

    def test_warehouse_performance_stockouts_and_fill_rates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "wh.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.executemany(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES (?, ?, 'C', 'R');",
                    [("WH-1", "Hub 1"), ("WH-2", "Hub 2")],
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES ('SUP-1', 'V', 'IN', 5);"
                )
                conn.executemany(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                    "VALUES (?, ?, 'Cat', 'Sub', 1, 10.0, 25.0);",
                    [("SKU-1", "P1"), ("SKU-2", "P2")],
                )
                # Window: 2025-12-30 .. 2025-12-31 (2 days * 2 SKUs = 4 pair-days per warehouse)
                # WH-1:
                #   2025-12-30: SKU-1 oh=5 res=0 (avail=5), SKU-2 oh=0 res=0 (avail=0 -> stockout)
                #   2025-12-31: SKU-1 oh=2 res=2 (avail=0 -> stockout), SKU-2 oh=3 res=0 (avail=3)
                #   -> period stockout = 2 / 4 = 50.0%; PIT on 2025-12-31 = 1 / 2 = 50.0%
                # WH-2: all positive available -> 0 / 4 = 0.0%
                snaps = [
                    ("2025-12-30", 1, 1, 5, 0, 50.0),
                    ("2025-12-30", 1, 2, 0, 0, 0.0),
                    ("2025-12-31", 1, 1, 2, 2, 20.0),
                    ("2025-12-31", 1, 2, 3, 0, 30.0),
                    ("2025-12-30", 2, 1, 4, 0, 40.0),
                    ("2025-12-30", 2, 2, 4, 0, 40.0),
                    ("2025-12-31", 2, 1, 4, 0, 40.0),
                    ("2025-12-31", 2, 2, 4, 0, 40.0),
                ]
                for dt, wh, pid, oh, res, val in snaps:
                    conn.execute(
                        """
                        INSERT INTO inventory_snapshots (
                            snapshot_date, warehouse_id, product_id,
                            quantity_on_hand, quantity_reserved, quantity_on_order,
                            unit_cost, stock_value
                        ) VALUES (?, ?, ?, ?, ?, 0, 10.0, ?);
                        """,
                        (dt, wh, pid, oh, res, val),
                    )

                # Sales in WH-1 (WH-2 has zero sales)
                # O1: SHIPPED req=6, shp=6, unf=0
                # O2: PARTIAL_SHIPPED req=4, shp=1, unf=3
                # O3: UNFULFILLED_STOCKOUT req=5, shp=0, unf=5
                # O4: CANCELLED req=10 -> excluded from evaluated demand
                # -> evaluated_demand_units = 6+1+3+5 = 15, shipped_units = 7 -> unit_fill_rate = 46.67%
                # -> evaluated_orders = 3, full shipped = 1 -> order availability = 33.33%
                sales = [
                    ("O1", "2025-12-30", 1, 1, 6, 6, 0, "SHIPPED"),
                    ("O2", "2025-12-31", 1, 1, 4, 1, 3, "PARTIAL_SHIPPED"),
                    ("O3", "2025-12-30", 1, 2, 5, 0, 5, "UNFULFILLED_STOCKOUT"),
                    ("O4", "2025-12-31", 1, 2, 10, 0, 0, "CANCELLED"),
                ]
                for ref, dt, wh, pid, req, shp, unf, st in sales:
                    conn.execute(
                        """
                        INSERT INTO sales_transactions (
                            transaction_ref, sale_date, warehouse_id, product_id,
                            requested_qty, shipped_qty, unfulfilled_qty,
                            unit_price, unit_cost, sales_channel, fulfillment_status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 25.0, 10.0, 'ONLINE', ?);
                        """,
                        (ref, dt, wh, pid, req, shp, unf, st),
                    )
                conn.commit()

                res = {
                    r["warehouse_code"]: r
                    for r in get_warehouse_performance(conn, start_date="2025-12-30", end_date="2025-12-31")
                }
                w1 = res["WH-1"]
                self.assertEqual(w1["closing_inventory_value"], 50.0)
                self.assertEqual(w1["availability_stockout_rate_pct"], 50.0)
                self.assertEqual(w1["physical_stockout_rate_pct"], 0.0)
                self.assertEqual(w1["period_availability_stockout_rate_pct"], 50.0)
                self.assertEqual(w1["period_physical_stockout_rate_pct"], 25.0)
                self.assertEqual(w1["shipped_units"], 7)
                self.assertEqual(w1["unfulfilled_units"], 8)
                self.assertEqual(w1["unit_fill_rate_pct"], 46.67)
                self.assertEqual(w1["full_order_availability_pct"], 33.33)
                self.assertEqual(w1["shipped_revenue"], 175.0)
                self.assertEqual(w1["shipped_cogs"], 70.0)
                self.assertEqual(w1["cancelled_orders"], 1)

                w2 = res["WH-2"]
                self.assertEqual(w2["availability_stockout_rate_pct"], 0.0)
                self.assertEqual(w2["physical_stockout_rate_pct"], 0.0)
                self.assertEqual(w2["period_availability_stockout_rate_pct"], 0.0)
                self.assertEqual(w2["period_physical_stockout_rate_pct"], 0.0)
                self.assertIsNone(w2["unit_fill_rate_pct"])
                self.assertEqual(w2["shipped_revenue"], 0.0)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
