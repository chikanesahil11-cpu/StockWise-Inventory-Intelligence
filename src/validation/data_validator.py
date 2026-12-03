"""Data quality validation and ledger-to-snapshot reconciliation gate for StockWise."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sqlite3

from config.settings import DATABASE_PATH
from src.database.connection import get_connection
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class CheckResult:
    """Outcome of a single validation check."""

    name: str
    passed: bool
    details: str
    violation_count: int = 0


@dataclass
class ValidationReport:
    """Aggregated validation report across all integrity and reconciliation checks."""

    db_path: Path
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return len(self.checks) > 0 and all(c.passed for c in self.checks)

    @property
    def passed_count(self) -> int:
        return sum(1 for c in self.checks if c.passed)

    @property
    def failed_count(self) -> int:
        return sum(1 for c in self.checks if not c.passed)

    def format_report(self) -> str:
        lines = [
            f"StockWise Validation Report ({self.db_path})",
            "=" * 72,
        ]
        for idx, chk in enumerate(self.checks, start=1):
            status = "PASS" if chk.passed else "FAIL"
            lines.append(
                f"{idx:02d}. [{status}] {chk.name} (violations={chk.violation_count}) - {chk.details}"
            )
        lines.append("-" * 72)
        overall = "PASSED" if self.passed else "FAILED"
        lines.append(
            f"OVERALL: {overall} ({self.passed_count}/{len(self.checks)} checks passed)"
        )
        return "\n".join(lines)


def _check_foreign_keys(conn: sqlite3.Connection) -> CheckResult:
    fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
    violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
    v_count = len(violations) + (0 if fk_enabled == 1 else 1)
    return CheckResult(
        name="foreign_key_integrity",
        passed=v_count == 0,
        violation_count=v_count,
        details=f"PRAGMA foreign_keys={fk_enabled}; foreign_key_check rows={len(violations)}.",
    )


def _check_duplicate_transactions(conn: sqlite3.Connection) -> CheckResult:
    dup_queries = {
        "duplicate_transaction_ref": """
            SELECT COUNT(*) FROM (
                SELECT transaction_ref FROM sales_transactions
                GROUP BY transaction_ref HAVING COUNT(*) > 1
            );
        """,
        "duplicate_po_receipt_movements": """
            SELECT COUNT(*) FROM (
                SELECT reference_id FROM stock_movements
                WHERE movement_type = 'PO_RECEIPT'
                GROUP BY reference_id HAVING COUNT(*) > 1
            );
        """,
        "duplicate_sale_movements": """
            SELECT COUNT(*) FROM (
                SELECT reference_id FROM stock_movements
                WHERE movement_type = 'SALE'
                GROUP BY reference_id HAVING COUNT(*) > 1
            );
        """,
        "duplicate_return_movements": """
            SELECT COUNT(*) FROM (
                SELECT reference_id FROM stock_movements
                WHERE movement_type = 'RETURN_RESTOCKABLE'
                GROUP BY reference_id HAVING COUNT(*) > 1
            );
        """,
        "duplicate_reversals": """
            SELECT COUNT(*) FROM (
                SELECT reverses_movement_id FROM stock_movements
                WHERE reverses_movement_id IS NOT NULL
                GROUP BY reverses_movement_id HAVING COUNT(*) > 1
            );
        """,
    }
    failures: list[str] = []
    total_v = 0
    for label, sql in dup_queries.items():
        cnt = int(conn.execute(sql).fetchone()[0])
        if cnt > 0:
            total_v += cnt
            failures.append(f"{label}={cnt}")
    detail = "No duplicate transaction references or ledger postings." if total_v == 0 else ", ".join(failures)
    return CheckResult(
        name="duplicate_transaction_prevention",
        passed=total_v == 0,
        violation_count=total_v,
        details=detail,
    )


def _check_purchase_order_reconciliation(conn: sqlite3.Connection) -> CheckResult:
    # 1. Item received <= ordered
    over_received = conn.execute(
        """
        SELECT COUNT(*)
        FROM purchase_order_items poi
        LEFT JOIN (
            SELECT po_item_id, SUM(received_qty) AS total_rec
            FROM purchase_receipt_items
            GROUP BY po_item_id
        ) r ON poi.po_item_id = r.po_item_id
        WHERE COALESCE(r.total_rec, 0) > poi.ordered_qty;
        """
    ).fetchone()[0]

    # 2. MVP rule: at most 1 receipt per PO
    multi_receipt_pos = conn.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT po_id FROM purchase_receipts
            GROUP BY po_id HAVING COUNT(*) > 1
        );
        """
    ).fetchone()[0]

    # 3. Receipt date >= PO order date
    early_receipts = conn.execute(
        """
        SELECT COUNT(*)
        FROM purchase_receipts pr
        JOIN purchase_orders po ON pr.po_id = po.po_id
        WHERE pr.receipt_date < po.order_date;
        """
    ).fetchone()[0]

    # 4. PO status consistency with received quantities
    status_mismatch = conn.execute(
        """
        WITH po_totals AS (
            SELECT
                po.po_id,
                po.status,
                COALESCE(SUM(poi.ordered_qty), 0) AS ord_qty,
                COALESCE(SUM(rec.rec_qty), 0) AS rec_qty,
                (SELECT COUNT(*) FROM purchase_receipts pr WHERE pr.po_id = po.po_id) AS rcp_cnt
            FROM purchase_orders po
            LEFT JOIN purchase_order_items poi ON po.po_id = poi.po_id
            LEFT JOIN (
                SELECT po_item_id, SUM(received_qty) AS rec_qty
                FROM purchase_receipt_items
                GROUP BY po_item_id
            ) rec ON poi.po_item_id = rec.po_item_id
            GROUP BY po.po_id, po.status
        )
        SELECT COUNT(*) FROM po_totals
        WHERE NOT (
            (status = 'RECEIVED' AND rec_qty = ord_qty AND ord_qty > 0 AND rcp_cnt >= 1)
            OR (status IN ('SHORT_CLOSED', 'PARTIAL') AND rec_qty > 0 AND rec_qty < ord_qty AND rcp_cnt >= 1)
            OR (status IN ('OPEN', 'CANCELLED') AND rec_qty = 0 AND rcp_cnt = 0)
        );
        """
    ).fetchone()[0]

    # 5. Every purchase_receipt_items row maps to 1 matching PO_RECEIPT movement
    receipt_ledger_mismatch = conn.execute(
        """
        SELECT COUNT(*)
        FROM purchase_receipt_items pri
        JOIN purchase_receipts pr ON pri.receipt_id = pr.receipt_id
        JOIN purchase_orders po ON pr.po_id = po.po_id
        JOIN purchase_order_items poi ON pri.po_item_id = poi.po_item_id
        LEFT JOIN stock_movements sm
            ON sm.movement_type = 'PO_RECEIPT' AND sm.reference_id = pri.receipt_item_id
        WHERE sm.movement_id IS NULL
           OR sm.quantity_delta != pri.received_qty
           OR sm.warehouse_id != po.warehouse_id
           OR sm.product_id != poi.product_id
           OR sm.movement_date != pr.receipt_date;
        """
    ).fetchone()[0]

    total_v = int(over_received + multi_receipt_pos + early_receipts + status_mismatch + receipt_ledger_mismatch)
    total_pos = conn.execute("SELECT COUNT(*) FROM purchase_orders;").fetchone()[0]
    total_rcps = conn.execute("SELECT COUNT(*) FROM purchase_receipts;").fetchone()[0]
    return CheckResult(
        name="purchase_order_reconciliation",
        passed=total_v == 0,
        violation_count=total_v,
        details=(
            f"POs={total_pos}, Receipts={total_rcps}; over_received={over_received}, "
            f"multi_receipt_pos={multi_receipt_pos}, early_receipts={early_receipts}, "
            f"status_mismatch={status_mismatch}, ledger_mismatch={receipt_ledger_mismatch}."
        ),
    )


def _check_sales_fulfillment_consistency(conn: sqlite3.Connection) -> CheckResult:
    # Check status & quantities
    qty_mismatch = conn.execute(
        """
        SELECT COUNT(*) FROM sales_transactions
        WHERE NOT (
            (fulfillment_status = 'SHIPPED' AND shipped_qty = requested_qty AND unfulfilled_qty = 0)
            OR (fulfillment_status = 'PARTIAL_SHIPPED' AND shipped_qty > 0 AND shipped_qty < requested_qty AND shipped_qty + unfulfilled_qty = requested_qty)
            OR (fulfillment_status = 'UNFULFILLED_STOCKOUT' AND shipped_qty = 0 AND unfulfilled_qty = requested_qty)
            OR (fulfillment_status = 'ALLOCATED' AND shipped_qty = 0 AND unfulfilled_qty = 0)
            OR (fulfillment_status = 'CANCELLED' AND shipped_qty = 0 AND unfulfilled_qty = 0)
        );
        """
    ).fetchone()[0]

    # Shipped/partial sales must have matching SALE stock_movement
    missing_sale_mov = conn.execute(
        """
        SELECT COUNT(*)
        FROM sales_transactions st
        LEFT JOIN stock_movements sm
            ON sm.movement_type = 'SALE' AND sm.reference_id = st.sale_id
        WHERE st.fulfillment_status IN ('SHIPPED', 'PARTIAL_SHIPPED')
          AND (
              sm.movement_id IS NULL
              OR sm.quantity_delta != -st.shipped_qty
              OR sm.warehouse_id != st.warehouse_id
              OR sm.product_id != st.product_id
              OR sm.movement_date != st.sale_date
          );
        """
    ).fetchone()[0]

    # Unshipped statuses must NOT have SALE stock_movement
    unexpected_sale_mov = conn.execute(
        """
        SELECT COUNT(*)
        FROM sales_transactions st
        JOIN stock_movements sm
            ON sm.movement_type = 'SALE' AND sm.reference_id = st.sale_id
        WHERE st.fulfillment_status IN ('UNFULFILLED_STOCKOUT', 'ALLOCATED', 'CANCELLED');
        """
    ).fetchone()[0]

    total_v = int(qty_mismatch + missing_sale_mov + unexpected_sale_mov)
    total_sales = conn.execute("SELECT COUNT(*) FROM sales_transactions;").fetchone()[0]
    return CheckResult(
        name="sales_fulfillment_consistency",
        passed=total_v == 0,
        violation_count=total_v,
        details=(
            f"Sales rows={total_sales}; qty_mismatch={qty_mismatch}, "
            f"missing_sale_mov={missing_sale_mov}, unexpected_sale_mov={unexpected_sale_mov}."
        ),
    )


def _check_return_reconciliation(conn: sqlite3.Connection) -> CheckResult:
    # 1. restockable + damaged == returned, return_date >= sale_date
    row_err = conn.execute(
        """
        SELECT COUNT(*)
        FROM sales_returns sr
        JOIN sales_transactions st ON sr.sale_id = st.sale_id
        WHERE sr.restockable_qty + sr.damaged_qty != sr.returned_qty
           OR sr.return_date < st.sale_date;
        """
    ).fetchone()[0]

    # 2. Sum returned <= shipped_qty per sale
    over_returned = conn.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT st.sale_id
            FROM sales_transactions st
            JOIN sales_returns sr ON st.sale_id = sr.sale_id
            GROUP BY st.sale_id, st.shipped_qty
            HAVING SUM(sr.returned_qty) > st.shipped_qty
        );
        """
    ).fetchone()[0]

    # 3. Restockable > 0 has matching RETURN_RESTOCKABLE movement; restockable == 0 has none
    restock_ledger_err = conn.execute(
        """
        SELECT COUNT(*)
        FROM sales_returns sr
        JOIN sales_transactions st ON sr.sale_id = st.sale_id
        LEFT JOIN stock_movements sm
            ON sm.movement_type = 'RETURN_RESTOCKABLE' AND sm.reference_id = sr.return_id
        WHERE (sr.restockable_qty > 0 AND (
                sm.movement_id IS NULL
                OR sm.quantity_delta != sr.restockable_qty
                OR sm.warehouse_id != st.warehouse_id
                OR sm.product_id != st.product_id
                OR sm.movement_date != sr.return_date
            ))
           OR (sr.restockable_qty = 0 AND sm.movement_id IS NOT NULL);
        """
    ).fetchone()[0]

    total_v = int(row_err + over_returned + restock_ledger_err)
    total_ret = conn.execute("SELECT COUNT(*) FROM sales_returns;").fetchone()[0]
    return CheckResult(
        name="return_quantity_reconciliation",
        passed=total_v == 0,
        violation_count=total_v,
        details=(
            f"Returns={total_ret}; row_err={row_err}, "
            f"over_returned={over_returned}, restock_ledger_err={restock_ledger_err}."
        ),
    )


def _check_reservation_integrity(conn: sqlite3.Connection) -> CheckResult:
    # Every ALLOCATED sale must have an ACTIVE reservation matching requested_qty
    alloc_mismatch = conn.execute(
        """
        SELECT COUNT(*)
        FROM sales_transactions st
        LEFT JOIN inventory_reservations ir
            ON ir.reference_type = 'SALE_ORDER'
           AND ir.reference_id = st.sale_id
           AND ir.status = 'ACTIVE'
        WHERE st.fulfillment_status = 'ALLOCATED'
          AND (
              ir.reservation_id IS NULL
              OR ir.reserved_qty != st.requested_qty
              OR ir.warehouse_id != st.warehouse_id
              OR ir.product_id != st.product_id
          );
        """
    ).fetchone()[0]

    # Active reservations must not exist for non-ALLOCATED sale orders
    stale_active = conn.execute(
        """
        SELECT COUNT(*)
        FROM inventory_reservations ir
        JOIN sales_transactions st
            ON ir.reference_type = 'SALE_ORDER' AND ir.reference_id = st.sale_id
        WHERE ir.status = 'ACTIVE' AND st.fulfillment_status != 'ALLOCATED';
        """
    ).fetchone()[0]

    # Latest snapshot quantity_reserved must equal sum of ACTIVE reservations and <= on_hand
    latest_date_row = conn.execute("SELECT MAX(snapshot_date) FROM inventory_snapshots;").fetchone()
    latest_date = latest_date_row[0] if latest_date_row else None
    snap_res_mismatch = 0
    if latest_date is not None:
        snap_res_mismatch = conn.execute(
            """
            SELECT COUNT(*)
            FROM inventory_snapshots s
            LEFT JOIN (
                SELECT warehouse_id, product_id, SUM(reserved_qty) AS active_res
                FROM inventory_reservations
                WHERE status = 'ACTIVE'
                GROUP BY warehouse_id, product_id
            ) r ON s.warehouse_id = r.warehouse_id AND s.product_id = r.product_id
            WHERE s.snapshot_date = ?
              AND (s.quantity_reserved != COALESCE(r.active_res, 0) OR s.quantity_reserved > s.quantity_on_hand);
            """,
            (latest_date,),
        ).fetchone()[0]

    total_v = int(alloc_mismatch + stale_active + snap_res_mismatch)
    active_cnt = conn.execute("SELECT COUNT(*) FROM inventory_reservations WHERE status = 'ACTIVE';").fetchone()[0]
    return CheckResult(
        name="reservation_integrity",
        passed=total_v == 0,
        violation_count=total_v,
        details=(
            f"Active reservations={active_cnt}; alloc_mismatch={alloc_mismatch}, "
            f"stale_active={stale_active}, latest_snapshot_mismatch={snap_res_mismatch}."
        ),
    )


def _check_stock_movement_reconciliation(conn: sqlite3.Connection) -> CheckResult:
    # 1. Reversals must reference non-reversal movements with negated delta and same wh/product
    bad_reversals = conn.execute(
        """
        SELECT COUNT(*)
        FROM stock_movements rev
        LEFT JOIN stock_movements orig ON rev.reverses_movement_id = orig.movement_id
        WHERE rev.movement_type = 'REVERSAL'
          AND (
              orig.movement_id IS NULL
              OR orig.movement_type = 'REVERSAL'
              OR rev.quantity_delta != -orig.quantity_delta
              OR rev.warehouse_id != orig.warehouse_id
              OR rev.product_id != orig.product_id
          );
        """
    ).fetchone()[0]

    # 2. Inter-warehouse transfers must net to 0 per reference_id & product_id & movement_date
    unbalanced_transfers = conn.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT reference_id, product_id, movement_date
            FROM stock_movements
            WHERE movement_type IN ('TRANSFER_IN', 'TRANSFER_OUT')
            GROUP BY reference_id, product_id, movement_date
            HAVING SUM(quantity_delta) != 0 OR COUNT(*) != 2
        );
        """
    ).fetchone()[0]

    total_v = int(bad_reversals + unbalanced_transfers)
    total_mov = conn.execute("SELECT COUNT(*) FROM stock_movements;").fetchone()[0]
    rev_cnt = conn.execute("SELECT COUNT(*) FROM stock_movements WHERE movement_type = 'REVERSAL';").fetchone()[0]
    return CheckResult(
        name="stock_movement_reconciliation",
        passed=total_v == 0,
        violation_count=total_v,
        details=(
            f"Movements={total_mov}, Reversals={rev_cnt}; "
            f"bad_reversals={bad_reversals}, unbalanced_transfers={unbalanced_transfers}."
        ),
    )


def _check_non_negative_inventory(conn: sqlite3.Connection) -> CheckResult:
    # Running ledger check across every single movement in chronological order
    neg_running = conn.execute(
        """
        WITH running AS (
            SELECT
                warehouse_id,
                product_id,
                movement_date,
                movement_id,
                SUM(quantity_delta) OVER (
                    PARTITION BY warehouse_id, product_id
                    ORDER BY movement_date ASC, movement_id ASC
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS running_balance
            FROM stock_movements
        )
        SELECT COUNT(*) FROM running WHERE running_balance < 0;
        """
    ).fetchone()[0]

    neg_snapshots = conn.execute(
        """
        SELECT COUNT(*) FROM inventory_snapshots
        WHERE quantity_on_hand < 0
           OR quantity_reserved < 0
           OR quantity_on_order < 0
           OR quantity_reserved > quantity_on_hand;
        """
    ).fetchone()[0]

    total_v = int(neg_running + neg_snapshots)
    return CheckResult(
        name="non_negative_inventory",
        passed=total_v == 0,
        violation_count=total_v,
        details=f"Negative running ledger balances={neg_running}; invalid snapshot balances={neg_snapshots}.",
    )


def _check_daily_snapshot_reconciliation(conn: sqlite3.Connection) -> CheckResult:
    # Ensure no movements exist outside the snapshot date range
    orphan_mov_dates = conn.execute(
        """
        SELECT COUNT(*)
        FROM stock_movements
        WHERE movement_date NOT IN (SELECT DISTINCT snapshot_date FROM inventory_snapshots);
        """
    ).fetchone()[0]

    # Verify 100% of snapshot rows reconcile against cumulative stock_movements in O(N)
    ledger_mismatch = conn.execute(
        """
        WITH daily_net AS (
            SELECT
                warehouse_id,
                product_id,
                movement_date,
                SUM(quantity_delta) AS day_delta
            FROM stock_movements
            GROUP BY warehouse_id, product_id, movement_date
        ),
        snap_with_ledger AS (
            SELECT
                s.snapshot_id,
                s.quantity_on_hand,
                s.unit_cost,
                s.stock_value,
                SUM(COALESCE(dn.day_delta, 0)) OVER (
                    PARTITION BY s.warehouse_id, s.product_id
                    ORDER BY s.snapshot_date ASC
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS ledger_on_hand
            FROM inventory_snapshots s
            LEFT JOIN daily_net dn
                ON dn.warehouse_id = s.warehouse_id
               AND dn.product_id = s.product_id
               AND dn.movement_date = s.snapshot_date
        )
        SELECT COUNT(*)
        FROM snap_with_ledger
        WHERE quantity_on_hand != ledger_on_hand
           OR ABS(stock_value - ROUND(quantity_on_hand * unit_cost, 2)) > 0.01;
        """
    ).fetchone()[0]

    # Verify completeness: total snapshot rows == distinct_dates * warehouses * products
    counts_row = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM inventory_snapshots) AS snap_cnt,
            (SELECT COUNT(DISTINCT snapshot_date) FROM inventory_snapshots) AS date_cnt,
            (SELECT COUNT(*) FROM warehouses) AS wh_cnt,
            (SELECT COUNT(*) FROM products) AS prod_cnt;
        """
    ).fetchone()
    expected_snaps = int(counts_row["date_cnt"] * counts_row["wh_cnt"] * counts_row["prod_cnt"])
    actual_snaps = int(counts_row["snap_cnt"])
    completeness_err = 0 if (actual_snaps > 0 and actual_snaps == expected_snaps) else 1

    total_v = int(orphan_mov_dates + ledger_mismatch + completeness_err)
    return CheckResult(
        name="daily_snapshot_reconciliation",
        passed=total_v == 0,
        violation_count=total_v,
        details=(
            f"Snapshots={actual_snaps} (expected={expected_snaps}); "
            f"orphan_mov_dates={orphan_mov_dates}, ledger_or_value_mismatches={ledger_mismatch}, "
            f"completeness_err={completeness_err}."
        ),
    )


def validate_database(db_path: Path | str = DATABASE_PATH) -> ValidationReport:
    """Execute all integrity, consistency, and ledger reconciliation checks."""
    resolved = Path(db_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Database not found: {resolved}")

    conn = get_connection(resolved)
    try:
        checks = [
            _check_foreign_keys(conn),
            _check_duplicate_transactions(conn),
            _check_purchase_order_reconciliation(conn),
            _check_sales_fulfillment_consistency(conn),
            _check_return_reconciliation(conn),
            _check_reservation_integrity(conn),
            _check_stock_movement_reconciliation(conn),
            _check_non_negative_inventory(conn),
            _check_daily_snapshot_reconciliation(conn),
        ]
    finally:
        conn.close()

    report = ValidationReport(db_path=resolved, checks=checks)
    logger.info("Validation finished: passed=%s (%d/%d)", report.passed, report.passed_count, len(checks))
    return report


if __name__ == "__main__":
    report = validate_database()
    print(report.format_report())
    if not report.passed:
        raise SystemExit(1)
