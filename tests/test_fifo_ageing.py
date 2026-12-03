"""Manually verified unit tests for Phase 5 FIFO Batch-Level Stock Ageing."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.analytics.fifo_ageing import compute_fifo_ageing
from src.database.connection import get_connection
from src.database.init_db import init_database


class TestFifoBatchAgeing(unittest.TestCase):
    """Tests FIFO layer depletion, all movement types, reconciliation, and overflow safety."""

    def test_fifo_receipts_sales_and_difference_vs_approximate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "fifo_basic.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) "
                    "VALUES ('WH-1', 'Hub 1', 'City', 'North');"
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) "
                    "VALUES ('SUP-1', 'Vendor', 'IN', 5);"
                )
                conn.execute(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                    "VALUES ('SKU-FIFO', 'FIFO Test', 'Cat', 'Sub', 1, 100.0, 150.0);"
                )
                movements = [
                    ("2025-01-01", "OPENING_BALANCE", 10, "INIT", None, None),     # 364d old on 2025-12-31
                    ("2025-06-01", "PO_RECEIPT", 10, "PO_RECEIPT", 1, None),       # 213d old
                    ("2025-12-20", "PO_RECEIPT", 10, "PO_RECEIPT", 2, None),       # 11d old
                    ("2025-12-25", "SALE", -15, "SALE", 1, None),                  # consumes 10 from Jan + 5 from Jun
                ]
                for dt, mtype, delta, rtype, rid, rev in movements:
                    conn.execute(
                        """
                        INSERT INTO stock_movements (
                            movement_date, warehouse_id, product_id, movement_type,
                            quantity_delta, unit_cost, reference_type, reference_id, reverses_movement_id
                        ) VALUES (?, 1, 1, ?, ?, 100.0, ?, ?, ?);
                        """,
                        (dt, mtype, delta, rtype, rid, rev),
                    )
                # Closing snapshot on 2025-12-31: 15 units, last_receipt_date = 2025-12-20
                conn.execute(
                    """
                    INSERT INTO inventory_snapshots (
                        snapshot_date, warehouse_id, product_id,
                        quantity_on_hand, quantity_reserved, quantity_on_order,
                        unit_cost, stock_value, last_receipt_date, last_sale_date
                    ) VALUES ('2025-12-31', 1, 1, 15, 0, 0, 100.0, 1500.0, '2025-12-20', '2025-12-25');
                    """
                )
                conn.commit()

                res = compute_fifo_ageing(conn, as_of_date="2025-12-31")
                rec = res["reconciliation"]
                self.assertTrue(rec["reconciliation_passed"])
                self.assertEqual(rec["total_fifo_units"], 15)
                self.assertEqual(rec["total_snapshot_units"], 15)

                buckets = {b["ageing_bucket_fifo"]: b for b in res["bucket_summary"]}
                self.assertEqual(buckets["0-30 Days (Fresh)"]["on_hand_units"], 10)
                self.assertEqual(buckets["0-30 Days (Fresh)"]["stock_value"], 1000.0)
                self.assertEqual(buckets["180+ Days (Critical)"]["on_hand_units"], 5)
                self.assertEqual(buckets["180+ Days (Critical)"]["stock_value"], 500.0)

                # Contrast against approximate last-receipt ageing (all 15 units appear 0-30d fresh)
                comp = {c["ageing_bucket"]: c for c in res["comparison_vs_approximate"]}
                self.assertEqual(comp["0-30 Days (Fresh)"]["approx_last_receipt_units"], 15)
                self.assertEqual(comp["0-30 Days (Fresh)"]["unit_diff_fifo_minus_approx"], -5)
                self.assertEqual(comp["180+ Days (Critical)"]["approx_last_receipt_units"], 0)
                self.assertEqual(comp["180+ Days (Critical)"]["unit_diff_fifo_minus_approx"], 5)
            finally:
                conn.close()

    def test_fifo_transfers_returns_adjustments_and_reversals_reconcile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "fifo_all_moves.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.executemany(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES (?, ?, 'C', 'R');",
                    [("WH-1", "Hub 1"), ("WH-2", "Hub 2")],
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) "
                    "VALUES ('SUP-1', 'Vendor', 'IN', 5);"
                )
                conn.execute(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                    "VALUES ('SKU-X', 'Item X', 'Cat', 'Sub', 1, 50.0, 80.0);"
                )
                # WH-1:
                #   2025-02-01 OPENING_BALANCE +10
                #   2025-12-20 TRANSFER_OUT -4 (ref=101) -> moves 2025-02-01 layer to WH-2
                #   2025-12-22 RETURN_RESTOCKABLE +3 (proxy layer dated 2025-12-22)
                #   2025-12-23 ADJUSTMENT +6 (erroneous, mov_id=4)
                #   2025-12-23 REVERSAL -6 (cancels mov_id=4 directly)
                #   2025-12-24 ADJUSTMENT -1 (consumes 1 from 2025-02-01 layer -> WH-1 has 5 from 2025-02-01 + 3 proxy from 2025-12-22 = 8)
                # WH-2:
                #   2025-12-20 TRANSFER_IN +4 (ref=101 -> inherits 2025-02-01 layer date -> 333d old = 180+ Critical!)
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type, reference_id) "
                    "VALUES ('2025-02-01', 1, 1, 'OPENING_BALANCE', 10, 50.0, 'INIT', NULL);"
                )
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type, reference_id) "
                    "VALUES ('2025-12-20', 1, 1, 'TRANSFER_OUT', -4, 50.0, 'TRANSFER', 101);"
                )
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type, reference_id) "
                    "VALUES ('2025-12-20', 2, 1, 'TRANSFER_IN', 4, 50.0, 'TRANSFER', 101);"
                )
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type, reference_id) "
                    "VALUES ('2025-12-22', 1, 1, 'RETURN_RESTOCKABLE', 3, 50.0, 'RETURN', 1);"
                )
                err_id = conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type, reference_id) "
                    "VALUES ('2025-12-23', 1, 1, 'ADJUSTMENT', 6, 50.0, 'CYCLE', 1);"
                ).lastrowid
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type, reference_id, reverses_movement_id) "
                    "VALUES ('2025-12-23', 1, 1, 'REVERSAL', -6, 50.0, 'REVERSAL', ?, ?);",
                    (err_id, err_id),
                )
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type, reference_id) "
                    "VALUES ('2025-12-24', 1, 1, 'ADJUSTMENT', -1, 50.0, 'CYCLE', 2);"
                )
                conn.executemany(
                    """
                    INSERT INTO inventory_snapshots (
                        snapshot_date, warehouse_id, product_id,
                        quantity_on_hand, quantity_reserved, quantity_on_order,
                        unit_cost, stock_value, last_receipt_date
                    ) VALUES ('2025-12-31', ?, 1, ?, 0, 0, 50.0, ?, ?);
                    """,
                    [
                        (1, 8, 400.0, "2025-02-01"),
                        (2, 4, 200.0, "2025-12-20"),
                    ],
                )
                conn.commit()

                res = compute_fifo_ageing(conn, as_of_date="2025-12-31")
                rec = res["reconciliation"]
                self.assertTrue(rec["reconciliation_passed"])
                self.assertEqual(rec["reconciled_pairs"], 2)
                self.assertEqual(rec["total_fifo_units"], 12)
                self.assertEqual(rec["reversal_fifo_fallback_units"], 0)
                self.assertEqual(rec["proxy_source_units"]["RETURN_RESTOCKABLE_PROXY"], 3)
                self.assertEqual(rec["proxy_source_units"]["ADJUSTMENT_IN_PROXY"], 0)

                details = {d["warehouse_code"]: d for d in res["pair_details"]}
                # WH-2 received transferred 2025-02-01 layer -> preserves 2025-02-01 oldest date!
                self.assertEqual(details["WH-2"]["oldest_layer_date"], "2025-02-01")
                self.assertEqual(details["WH-2"]["proxy_attributed_units"], 0)
                self.assertEqual(details["WH-1"]["proxy_attributed_units"], 3)

                buckets = {b["ageing_bucket_fifo"]: b for b in res["bucket_summary"]}
                self.assertEqual(buckets["180+ Days (Critical)"]["on_hand_units"], 9)  # 5 in WH-1 + 4 in WH-2
                self.assertEqual(buckets["0-30 Days (Fresh)"]["on_hand_units"], 3)    # 3 restockable return proxy
                self.assertEqual(buckets["0-30 Days (Fresh)"]["proxy_units"], 3)
            finally:
                conn.close()

    def test_fifo_consumption_overflow_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "fifo_overflow.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'H', 'C', 'R');"
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES ('SUP-1', 'V', 'IN', 5);"
                )
                conn.execute(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                    "VALUES ('SKU-1', 'P', 'Cat', 'Sub', 1, 10.0, 20.0);"
                )
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type) "
                    "VALUES ('2025-12-01', 1, 1, 'OPENING_BALANCE', 4, 10.0, 'INIT');"
                )
                conn.execute(
                    "INSERT INTO stock_movements (movement_date, warehouse_id, product_id, movement_type, quantity_delta, unit_cost, reference_type) "
                    "VALUES ('2025-12-02', 1, 1, 'SALE', -10, 10.0, 'SALE');"
                )
                conn.execute(
                    "INSERT INTO inventory_snapshots (snapshot_date, warehouse_id, product_id, quantity_on_hand, quantity_reserved, quantity_on_order, unit_cost, stock_value) "
                    "VALUES ('2025-12-31', 1, 1, 0, 0, 0, 10.0, 0.0);"
                )
                conn.commit()
                with self.assertRaises(ValueError):
                    compute_fifo_ageing(conn, as_of_date="2025-12-31")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
