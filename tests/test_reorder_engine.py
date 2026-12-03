"""Manually verified unit tests for Module 4: Basic Reorder Engine (MVP)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.analytics.reorder_engine import generate_reorder_recommendations
from src.database.connection import get_connection
from src.database.init_db import init_database


class TestReorderEngine(unittest.TestCase):
    """Tests all 7 required reorder engine scenarios against exact hand-calculated values."""

    tmpdir: tempfile.TemporaryDirectory[str]
    db_path: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "reorder_fixture.db"
        init_database(cls.db_path, reset=True)

        conn = get_connection(cls.db_path)
        try:
            conn.execute(
                "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) "
                "VALUES ('WH-1', 'Test Hub', 'CityA', 'North');"
            )
            # Supplier 1: promised 10d, 3 completed POs with lead times 4, 6, 8 -> avg = 6.0d
            conn.execute(
                "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) "
                "VALUES ('SUP-1', 'Primary Vendor', 'India', 10);"
            )
            # Supplier 2: promised 10d, only 1 completed PO (2d) -> < 3 POs -> fallback to 10.0d
            conn.execute(
                "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) "
                "VALUES ('SUP-2', 'Sparse Vendor', 'India', 10);"
            )

            products = [
                ("SKU-NORMAL", "Normal Stock", "Cat", "Sub", 1, 100.0, 150.0, 10, 5),
                ("SKU-LOW", "Low Stock", "Cat", "Sub", 1, 100.0, 150.0, 10, 5),
                ("SKU-ZERO", "Zero Demand", "Cat", "Sub", 1, 100.0, 150.0, 10, 5),
                ("SKU-RES", "Reserved Impact", "Cat", "Sub", 1, 100.0, 150.0, 10, 5),
                ("SKU-OPENPO", "Open PO Cover", "Cat", "Sub", 1, 100.0, 150.0, 10, 5),
                ("SKU-OVERDUE", "Overdue PO Alert", "Cat", "Sub", 1, 100.0, 150.0, 10, 5),
                ("SKU-FALLBACK", "Sparse Sup Stockout", "Cat", "Sub", 2, 100.0, 150.0, 30, 5),
                ("SKU-OVERDUE-LOW", "Overdue + Partial Low", "Cat", "Sub", 1, 100.0, 150.0, 10, 5),
            ]
            for row in products:
                conn.execute(
                    """
                    INSERT INTO products (
                        sku, product_name, category, sub_category, primary_supplier_id,
                        unit_cost, unit_price, min_order_qty, reorder_multiple
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    row,
                )

            # Supplier 1: 3 completed POs with actual lead times 4, 6, 8 days
            sup1_pos = [
                ("PO-S1-1", "2025-11-01", "2025-11-11", "2025-11-05", "RECEIVED", 10),
                ("PO-S1-2", "2025-11-05", "2025-11-15", "2025-11-11", "RECEIVED", 10),
                ("PO-S1-3", "2025-11-10", "2025-11-20", "2025-11-18", "RECEIVED", 10),
            ]
            for idx, (po_num, ord_dt, exp_dt, rec_dt, st, qty) in enumerate(sup1_pos, start=1):
                po_id = conn.execute(
                    """
                    INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status)
                    VALUES (?, 1, 1, ?, ?, ?);
                    """,
                    (po_num, ord_dt, exp_dt, st),
                ).lastrowid
                poi_id = conn.execute(
                    "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 1, ?, 100.0);",
                    (po_id, qty),
                ).lastrowid
                rcp_id = conn.execute(
                    "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES (?, ?, ?);",
                    (f"RCP-S1-{idx}", po_id, rec_dt),
                ).lastrowid
                conn.execute(
                    "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, ?, 100.0);",
                    (rcp_id, poi_id, qty),
                )

            # Supplier 2: only 1 completed PO (lead time = 2 days -> must fall back to promised 10 days)
            po_s2 = conn.execute(
                "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                "VALUES ('PO-S2-1', 2, 1, '2025-12-01', '2025-12-11', 'RECEIVED');"
            ).lastrowid
            poi_s2 = conn.execute(
                "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 7, 5, 100.0);",
                (po_s2,),
            ).lastrowid
            rcp_s2 = conn.execute(
                "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES ('RCP-S2-1', ?, '2025-12-03');",
                (po_s2,),
            ).lastrowid
            conn.execute(
                "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, 5, 100.0);",
                (rcp_s2, poi_s2),
            )

            # SKU-OPENPO (product_id=5): PARTIAL PO ordered=20, received=8 -> open_po=12 (expected >= 2025-12-31)
            po_open = conn.execute(
                "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                "VALUES ('PO-OPEN-5', 1, 1, '2025-12-26', '2026-01-05', 'PARTIAL');"
            ).lastrowid
            poi_open = conn.execute(
                "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 5, 20, 100.0);",
                (po_open,),
            ).lastrowid
            rcp_open = conn.execute(
                "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES ('RCP-OPEN-5', ?, '2025-12-29');",
                (po_open,),
            ).lastrowid
            conn.execute(
                "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, 8, 100.0);",
                (rcp_open, poi_open),
            )

            # SKU-OVERDUE (product_id=6): OPEN PO ordered=15, expected=2025-12-25 (< 2025-12-31)
            po_late = conn.execute(
                "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                "VALUES ('PO-LATE-6', 1, 1, '2025-12-15', '2025-12-25', 'OPEN');"
            ).lastrowid
            conn.execute(
                "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 6, 15, 100.0);",
                (po_late,),
            )

            # SKU-OVERDUE-LOW (product_id=8):
            # 1 overdue OPEN PO (ordered=10, expected=2025-12-20) + 1 on-time PARTIAL PO (ordered=15, received=5 -> rem=10)
            po_late_8 = conn.execute(
                "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                "VALUES ('PO-LATE-8', 1, 1, '2025-12-10', '2025-12-20', 'OPEN');"
            ).lastrowid
            conn.execute(
                "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 8, 10, 100.0);",
                (po_late_8,),
            )
            po_part_8 = conn.execute(
                "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                "VALUES ('PO-PART-8', 1, 1, '2025-12-26', '2026-01-05', 'PARTIAL');"
            ).lastrowid
            poi_part_8 = conn.execute(
                "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 8, 15, 100.0);",
                (po_part_8,),
            ).lastrowid
            rcp_part_8 = conn.execute(
                "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES ('RCP-PART-8', ?, '2025-12-29');",
                (po_part_8,),
            ).lastrowid
            conn.execute(
                "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, 5, 100.0);",
                (rcp_part_8, poi_part_8),
            )

            # Sales within 90-day window [2025-10-03 .. 2025-12-31]
            sales_rows = [
                ("T-1", "2025-12-10", 1, 90, 90, 0, "SHIPPED"),
                ("T-2", "2025-12-10", 2, 180, 180, 0, "SHIPPED"),
                # SKU-ZERO (pid=3): cancelled request must NOT count as shipped demand
                ("T-3", "2025-12-10", 3, 50, 0, 0, "CANCELLED"),
                ("T-4", "2025-12-10", 4, 90, 90, 0, "SHIPPED"),
                ("T-5", "2025-12-10", 5, 90, 90, 0, "SHIPPED"),
                ("T-6", "2025-12-10", 6, 90, 90, 0, "SHIPPED"),
                ("T-7", "2025-12-10", 7, 45, 45, 0, "SHIPPED"),
                ("T-8", "2025-12-10", 8, 180, 180, 0, "SHIPPED"),
                # Out-of-window sale before 2025-10-03 must NOT count in 90-day demand
                ("T-OLD", "2025-09-15", 1, 500, 500, 0, "SHIPPED"),
            ]
            for ref, dt, pid, req, shp, unf, st in sales_rows:
                conn.execute(
                    """
                    INSERT INTO sales_transactions (
                        transaction_ref, sale_date, warehouse_id, product_id,
                        requested_qty, shipped_qty, unfulfilled_qty,
                        unit_price, unit_cost, sales_channel, fulfillment_status
                    ) VALUES (?, ?, 1, ?, ?, ?, ?, 150.0, 100.0, 'ONLINE', ?);
                    """,
                    (ref, dt, pid, req, shp, unf, st),
                )

            # Snapshots as of 2025-12-31
            snaps = [
                (1, 20, 0, 0),   # SKU-NORMAL
                (2, 10, 0, 0),   # SKU-LOW
                (3, 0, 0, 0),    # SKU-ZERO
                (4, 18, 8, 0),   # SKU-RES (available=10, inv_pos=10)
                (5, 5, 0, 12),   # SKU-OPENPO (inv_pos=17)
                (6, 5, 0, 15),   # SKU-OVERDUE (inv_pos=20, excl_overdue=5)
                (7, 0, 0, 0),    # SKU-FALLBACK (stockout)
                (8, 2, 0, 20),   # SKU-OVERDUE-LOW (on_hand=2 + open=20 -> inv_pos=22 <= ROP 26)
            ]
            for pid, oh, res, oo in snaps:
                conn.execute(
                    """
                    INSERT INTO inventory_snapshots (
                        snapshot_date, warehouse_id, product_id,
                        quantity_on_hand, quantity_reserved, quantity_on_order,
                        unit_cost, stock_value
                    ) VALUES ('2025-12-31', 1, ?, ?, ?, ?, 100.0, ?);
                    """,
                    (pid, oh, res, oo, float(oh * 100)),
                )
            conn.commit()
        finally:
            conn.close()

        conn = get_connection(cls.db_path)
        try:
            recs = generate_reorder_recommendations(conn, as_of_date="2025-12-31")
            cls.by_sku = {r["sku"]: r for r in recs}
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_01_normal_demand_sufficient_stock(self) -> None:
        r = self.by_sku["SKU-NORMAL"]
        self.assertEqual(r["avg_daily_demand"], 1.0)
        self.assertEqual(r["effective_lead_time_days"], 6.0)
        self.assertEqual(r["lead_time_source"], "ACTUAL_PO_HISTORY")
        self.assertEqual(r["safety_stock_units"], 7.0)
        self.assertEqual(r["reorder_point_units"], 13.0)
        self.assertEqual(r["inventory_position_units"], 20)
        self.assertFalse(r["needs_reorder"])
        self.assertEqual(r["suggested_order_qty"], 0)
        self.assertEqual(r["recommended_action"], "OK")

    def test_02_low_stock_requires_replenishment(self) -> None:
        r = self.by_sku["SKU-LOW"]
        self.assertEqual(r["avg_daily_demand"], 2.0)
        self.assertEqual(r["safety_stock_units"], 14.0)
        self.assertEqual(r["reorder_point_units"], 26.0)
        self.assertEqual(r["target_stock_units"], 86.0)
        self.assertEqual(r["inventory_position_units"], 10)
        self.assertTrue(r["needs_reorder"])
        # Raw shortfall = 86 - 10 = 76; rounded up to multiple of 5 = 80
        self.assertEqual(r["suggested_order_qty"], 80)
        self.assertEqual(r["estimated_order_cost"], 8000.0)
        self.assertEqual(r["recommended_action"], "REORDER_URGENT_BELOW_SAFETY")

    def test_03_zero_demand_no_reorder(self) -> None:
        r = self.by_sku["SKU-ZERO"]
        self.assertEqual(r["shipped_units_lookback"], 0)
        self.assertEqual(r["avg_daily_demand"], 0.0)
        self.assertEqual(r["safety_stock_units"], 0.0)
        self.assertEqual(r["reorder_point_units"], 0.0)
        self.assertFalse(r["needs_reorder"])
        self.assertEqual(r["suggested_order_qty"], 0)
        self.assertEqual(r["recommended_action"], "NO_REORDER_ZERO_DEMAND")

    def test_04_active_reservations_trigger_reorder(self) -> None:
        r = self.by_sku["SKU-RES"]
        self.assertEqual(r["on_hand_units"], 18)
        self.assertEqual(r["reserved_units"], 8)
        self.assertEqual(r["available_units"], 10)
        self.assertEqual(r["inventory_position_units"], 10)
        self.assertEqual(r["reorder_point_units"], 13.0)
        self.assertTrue(r["needs_reorder"])
        # Target = 1*(6+30)+7 = 43; shortfall = 43 - 10 = 33 -> multiple of 5 = 35
        self.assertEqual(r["suggested_order_qty"], 35)
        self.assertEqual(r["recommended_action"], "REORDER_STANDARD")

    def test_05_open_partial_po_prevents_double_ordering(self) -> None:
        r = self.by_sku["SKU-OPENPO"]
        self.assertEqual(r["on_hand_units"], 5)
        self.assertEqual(r["open_po_units"], 12)
        self.assertEqual(r["on_time_open_po_units"], 12)
        self.assertEqual(r["overdue_open_po_units"], 0)
        self.assertEqual(r["inventory_position_units"], 17)
        self.assertFalse(r["needs_reorder"])
        self.assertEqual(r["suggested_order_qty"], 0)
        self.assertEqual(r["recommended_action"], "OK")

    def test_06_overdue_po_triggers_expedite_alert(self) -> None:
        r = self.by_sku["SKU-OVERDUE"]
        self.assertEqual(r["open_po_units"], 15)
        self.assertEqual(r["overdue_open_po_units"], 15)
        self.assertEqual(r["overdue_po_count"], 1)
        self.assertTrue(r["has_overdue_po"])
        self.assertEqual(r["inventory_position_units"], 20)
        self.assertEqual(r["inventory_position_excl_overdue_units"], 5)
        self.assertFalse(r["needs_reorder"])
        self.assertEqual(r["recommended_action"], "EXPEDITE_OVERDUE_PO")

    def test_07_missing_supplier_history_fallback_and_moq_floor(self) -> None:
        r = self.by_sku["SKU-FALLBACK"]
        self.assertEqual(r["supplier_completed_po_count"], 1)
        self.assertEqual(r["lead_time_source"], "PROMISED_FALLBACK")
        self.assertEqual(r["effective_lead_time_days"], 10.0)
        self.assertEqual(r["avg_daily_demand"], 0.5)
        self.assertEqual(r["safety_stock_units"], 3.5)
        self.assertEqual(r["reorder_point_units"], 8.5)
        self.assertEqual(r["target_stock_units"], 23.5)
        self.assertTrue(r["needs_reorder"])
        # Target = 23.5, MOQ = 30 -> floored at 30
        self.assertEqual(r["suggested_order_qty"], 30)
        self.assertEqual(r["recommended_action"], "REORDER_URGENT_STOCKOUT")

    def test_08_overdue_and_partial_po_no_double_counting_when_below_rop(self) -> None:
        r = self.by_sku["SKU-OVERDUE-LOW"]
        self.assertEqual(r["avg_daily_demand"], 2.0)
        self.assertEqual(r["safety_stock_units"], 14.0)
        self.assertEqual(r["reorder_point_units"], 26.0)
        self.assertEqual(r["target_stock_units"], 86.0)
        self.assertEqual(r["on_hand_units"], 2)
        self.assertEqual(r["on_time_open_po_units"], 10)
        self.assertEqual(r["overdue_open_po_units"], 10)
        self.assertEqual(r["open_po_units"], 20)
        self.assertEqual(r["overdue_po_count"], 1)
        self.assertTrue(r["has_overdue_po"])
        self.assertEqual(r["inventory_position_units"], 22)
        self.assertEqual(r["inventory_position_excl_overdue_units"], 12)
        self.assertTrue(r["needs_reorder"])
        # Incremental shortfall = 86 - 22 = 64 -> multiple of 5 = 65 (never duplicates the 20 open units)
        self.assertEqual(r["suggested_order_qty"], 65)
        self.assertEqual(r["recommended_action"], "REORDER_URGENT_BELOW_SAFETY")


if __name__ == "__main__":
    unittest.main(verbosity=2)
