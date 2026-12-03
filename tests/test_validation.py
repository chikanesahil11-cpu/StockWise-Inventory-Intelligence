"""Automated validation and reconciliation test suite for StockWise Phase 3."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.data_generation.synthetic_generator import generate_synthetic_data
from src.database.connection import get_connection
from src.validation.data_validator import validate_database


class TestPhase3ValidationAndReconciliation(unittest.TestCase):
    """Covers all 10 Phase 3 data integrity, reconciliation, and determinism checks."""

    tmpdir: tempfile.TemporaryDirectory[str]
    db_path: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "test_stockwise.db"
        cls.summary = generate_synthetic_data(
            db_path=cls.db_path,
            seed=42,
            start_date=date(2025, 1, 1),
            num_days=365,
            overwrite=True,
        )
        cls.report = validate_database(cls.db_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def _check_by_name(self, name: str):
        for chk in self.report.checks:
            if chk.name == name:
                return chk
        self.fail(f"Validation check {name!r} not found in report")

    def test_00_dataset_scale_and_overall_validation_passes(self) -> None:
        self.assertEqual(self.summary.warehouses, 3)
        self.assertEqual(self.summary.suppliers, 10)
        self.assertEqual(self.summary.products, 90)
        self.assertEqual(self.summary.inventory_snapshots, 3 * 90 * 365)
        self.assertGreater(self.summary.purchase_orders, 0)
        self.assertGreater(self.summary.sales_transactions, 0)
        self.assertGreater(self.summary.sales_returns, 0)
        self.assertTrue(self.report.passed, msg=self.report.format_report())

    def test_01_foreign_key_integrity(self) -> None:
        chk = self._check_by_name("foreign_key_integrity")
        self.assertTrue(chk.passed, chk.details)

        conn = get_connection(self.db_path)
        try:
            conn.execute("BEGIN;")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO products (
                        sku, product_name, category, sub_category,
                        primary_supplier_id, unit_cost, unit_price
                    ) VALUES ('BAD-SKU', 'Bad', 'Cat', 'Sub', 999999, 10.0, 20.0);
                    """
                )
            conn.rollback()
        finally:
            conn.close()

    def test_02_duplicate_transaction_prevention(self) -> None:
        chk = self._check_by_name("duplicate_transaction_prevention")
        self.assertTrue(chk.passed, chk.details)

        # Running generator without overwrite=True must refuse to duplicate data
        with self.assertRaises(RuntimeError):
            generate_synthetic_data(db_path=self.db_path, overwrite=False)

    def test_03_purchase_order_quantity_reconciliation(self) -> None:
        chk = self._check_by_name("purchase_order_reconciliation")
        self.assertTrue(chk.passed, chk.details)

        conn = get_connection(self.db_path)
        try:
            # Verify MVP rule directly: max receipts per PO <= 1
            max_rcpts = conn.execute(
                "SELECT COALESCE(MAX(cnt), 0) FROM (SELECT COUNT(*) AS cnt FROM purchase_receipts GROUP BY po_id);"
            ).fetchone()[0]
            self.assertLessEqual(max_rcpts, 1)
        finally:
            conn.close()

    def test_04_sales_fulfillment_quantity_consistency(self) -> None:
        chk = self._check_by_name("sales_fulfillment_consistency")
        self.assertTrue(chk.passed, chk.details)

        conn = get_connection(self.db_path)
        try:
            statuses = {
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT fulfillment_status FROM sales_transactions;"
                ).fetchall()
            }
            # Expect shipped, partial, unfulfilled stockout, and cancelled/allocated coverage
            self.assertIn("SHIPPED", statuses)
            self.assertTrue(
                {"PARTIAL_SHIPPED", "UNFULFILLED_STOCKOUT"} & statuses,
                "Expected synthetic data to exercise stock shortage fulfillment states.",
            )
        finally:
            conn.close()

    def test_05_return_quantity_reconciliation(self) -> None:
        chk = self._check_by_name("return_quantity_reconciliation")
        self.assertTrue(chk.passed, chk.details)

        conn = get_connection(self.db_path)
        try:
            # Verify damaged-only returns exist and produced zero RETURN_RESTOCKABLE movements
            dmg_only = conn.execute(
                """
                SELECT COUNT(*)
                FROM sales_returns sr
                LEFT JOIN stock_movements sm
                    ON sm.movement_type = 'RETURN_RESTOCKABLE' AND sm.reference_id = sr.return_id
                WHERE sr.damaged_qty > 0 AND sr.restockable_qty = 0 AND sm.movement_id IS NULL;
                """
            ).fetchone()[0]
            self.assertGreater(dmg_only, 0)
        finally:
            conn.close()

    def test_06_reservation_integrity(self) -> None:
        chk = self._check_by_name("reservation_integrity")
        self.assertTrue(chk.passed, chk.details)

    def test_07_stock_movement_reconciliation_and_reversal_rules(self) -> None:
        chk = self._check_by_name("stock_movement_reconciliation")
        self.assertTrue(chk.passed, chk.details)

        conn = get_connection(self.db_path)
        try:
            rev_row = conn.execute(
                """
                SELECT reverses_movement_id, warehouse_id, product_id, quantity_delta, unit_cost
                FROM stock_movements
                WHERE movement_type = 'REVERSAL'
                LIMIT 1;
                """
            ).fetchone()
            self.assertIsNotNone(rev_row, "Expected at least one REVERSAL movement in synthetic dataset.")

            # Attempting to reverse the same movement twice must be blocked by unique partial index
            conn.execute("BEGIN;")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO stock_movements (
                        movement_date, warehouse_id, product_id, movement_type,
                        quantity_delta, unit_cost, reference_type, reference_id, reverses_movement_id
                    ) VALUES ('2025-12-31', ?, ?, 'REVERSAL', ?, ?, 'REVERSAL', ?, ?);
                    """,
                    (
                        rev_row["warehouse_id"],
                        rev_row["product_id"],
                        rev_row["quantity_delta"],
                        rev_row["unit_cost"],
                        rev_row["reverses_movement_id"],
                        rev_row["reverses_movement_id"],
                    ),
                )
            conn.rollback()
        finally:
            conn.close()

    def test_08_non_negative_inventory(self) -> None:
        chk = self._check_by_name("non_negative_inventory")
        self.assertTrue(chk.passed, chk.details)

    def test_09_daily_snapshot_reconciliation_and_tamper_detection(self) -> None:
        chk = self._check_by_name("daily_snapshot_reconciliation")
        self.assertTrue(chk.passed, chk.details)

        # Negative test: copy DB, tamper 1 snapshot row, and confirm validator catches the drift
        with tempfile.TemporaryDirectory() as tmp:
            tampered_db = Path(tmp) / "tampered.db"
            src_conn = get_connection(self.db_path)
            dst_conn = sqlite3.connect(tampered_db)
            src_conn.backup(dst_conn)
            src_conn.close()
            dst_conn.execute(
                "UPDATE inventory_snapshots SET quantity_on_hand = quantity_on_hand + 1 WHERE snapshot_id = 1;"
            )
            dst_conn.commit()
            dst_conn.close()

            tampered_report = validate_database(tampered_db)
            self.assertFalse(tampered_report.passed)
            snap_chk = next(c for c in tampered_report.checks if c.name == "daily_snapshot_reconciliation")
            self.assertFalse(snap_chk.passed)
            self.assertGreaterEqual(snap_chk.violation_count, 1)

    def test_10_deterministic_generation_same_seed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            db_a = Path(tmp_a) / "a.db"
            db_b = Path(tmp_b) / "b.db"
            generate_synthetic_data(db_path=db_a, seed=42, num_days=60, overwrite=True)
            generate_synthetic_data(db_path=db_b, seed=42, num_days=60, overwrite=True)

            conn_a = get_connection(db_a)
            conn_b = get_connection(db_b)
            try:
                tables = [
                    "warehouses",
                    "suppliers",
                    "products",
                    "purchase_orders",
                    "purchase_order_items",
                    "purchase_receipts",
                    "purchase_receipt_items",
                    "sales_transactions",
                    "sales_returns",
                    "inventory_reservations",
                    "stock_movements",
                    "inventory_snapshots",
                ]
                for tbl in tables:
                    rows_a = [tuple(r) for r in conn_a.execute(f"SELECT * FROM {tbl};").fetchall()]
                    rows_b = [tuple(r) for r in conn_b.execute(f"SELECT * FROM {tbl};").fetchall()]
                    self.assertEqual(rows_a, rows_b, f"Determinism mismatch in table {tbl}")
            finally:
                conn_a.close()
                conn_b.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
