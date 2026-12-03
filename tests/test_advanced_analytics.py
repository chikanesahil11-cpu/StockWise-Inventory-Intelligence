"""Manually verified unit tests for Phase 5 Advanced Analytics modules."""

from __future__ import annotations

import math
from pathlib import Path
import tempfile
import unittest

from src.analytics.abc_classification import classify_abc_inventory
from src.analytics.advanced_reorder import generate_advanced_reorder_recommendations
from src.analytics.demand_trends import analyze_demand_trends
from src.analytics.reorder_comparison import compare_reorder_scenarios
from src.analytics.supplier_scorecard import get_supplier_scorecard
from src.database.connection import get_connection
from src.database.init_db import init_database


class TestPhase5AdvancedAnalytics(unittest.TestCase):
    """Exact manually verified tests for Statistical SS, ABC, Demand Trends, Scorecard, Comparison."""

    def test_statistical_safety_stock_and_reorder_comparison(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "adv_reorder.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'Hub', 'C', 'N');"
                )
                conn.executemany(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES (?, ?, 'IN', ?);",
                    [
                        ("SUP-1", "Vendor With History", 5),
                        ("SUP-2", "Vendor No History", 10),
                    ],
                )
                conn.executemany(
                    """
                    INSERT INTO products (
                        sku, product_name, category, sub_category, primary_supplier_id,
                        unit_cost, unit_price, min_order_qty, reorder_multiple
                    ) VALUES (?, ?, 'Cat', 'Sub', ?, 100.0, 150.0, 5, 5);
                    """,
                    [
                        ("SKU-VAR", "Variable Demand", 1),
                        ("SKU-ZERO", "Zero Demand", 1),
                        ("SKU-NOHIST", "No Sup History", 2),
                    ],
                )

                # SUP-1: 3 completed POs with lead times [4, 6, 8] -> L_bar = 6.0, sigma_L = 2.0
                for idx, (odt, edt, rdt) in enumerate(
                    [
                        ("2025-11-01", "2025-11-06", "2025-11-05"),
                        ("2025-11-10", "2025-11-15", "2025-11-16"),
                        ("2025-11-20", "2025-11-25", "2025-11-28"),
                    ],
                    start=1,
                ):
                    po_id = conn.execute(
                        "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                        "VALUES (?, 1, 1, ?, ?, 'RECEIVED');",
                        (f"PO-{idx}", odt, edt),
                    ).lastrowid
                    poi_id = conn.execute(
                        "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 1, 10, 100.0);",
                        (po_id,),
                    ).lastrowid
                    rcp_id = conn.execute(
                        "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES (?, ?, ?);",
                        (f"RCP-{idx}", po_id, rdt),
                    ).lastrowid
                    conn.execute(
                        "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, 10, 100.0);",
                        (rcp_id, poi_id),
                    )

                # 4-day lookback [2025-12-28 .. 2025-12-31]
                # SKU-VAR daily shipped: [2, 4, 2, 4] -> d_bar = 3.0, sample var = 4/3, sigma_d = sqrt(4/3)
                # SKU-NOHIST daily shipped: [2, 2, 2, 2] -> d_bar = 2.0, sigma_d = 0.0, L_bar = 10.0, sigma_L = 0.0 -> SS_stat = 0.0
                sales = [
                    ("S1", "2025-12-28", 1, 2),
                    ("S2", "2025-12-29", 1, 4),
                    ("S3", "2025-12-30", 1, 2),
                    ("S4", "2025-12-31", 1, 4),
                    ("S5", "2025-12-28", 3, 2),
                    ("S6", "2025-12-29", 3, 2),
                    ("S7", "2025-12-30", 3, 2),
                    ("S8", "2025-12-31", 3, 2),
                ]
                for ref, dt, pid, qty in sales:
                    conn.execute(
                        """
                        INSERT INTO sales_transactions (
                            transaction_ref, sale_date, warehouse_id, product_id,
                            requested_qty, shipped_qty, unfulfilled_qty,
                            unit_price, unit_cost, sales_channel, fulfillment_status
                        ) VALUES (?, ?, 1, ?, ?, ?, 0, 150.0, 100.0, 'ONLINE', 'SHIPPED');
                        """,
                        (ref, dt, pid, qty, qty),
                    )

                # Snapshots on 2025-12-31:
                # SKU-VAR: on_hand=25 -> below Adv ROP (28.94), above MVP ROP (3*6 + 3*2 = 24.0 when safety_days=2!)
                # SKU-ZERO: on_hand=0
                # SKU-NOHIST: on_hand=22 -> below MVP ROP (2*10 + 2*2 = 24), above Adv ROP (2*10 + 0 = 20)
                for pid, oh in [(1, 25), (2, 0), (3, 22)]:
                    conn.execute(
                        """
                        INSERT INTO inventory_snapshots (
                            snapshot_date, warehouse_id, product_id,
                            quantity_on_hand, quantity_reserved, quantity_on_order,
                            unit_cost, stock_value
                        ) VALUES ('2025-12-31', 1, ?, ?, 0, 0, 100.0, ?);
                        """,
                        (pid, oh, float(oh * 100)),
                    )
                conn.commit()

                adv = {
                    r["sku"]: r
                    for r in generate_advanced_reorder_recommendations(
                        conn,
                        as_of_date="2025-12-31",
                        lookback_days=4,
                        target_cover_days=10,
                        service_level_z=1.65,
                        mvp_safety_stock_days=2,
                        min_po_history=3,
                    )
                }

                # Hand calculation for SKU-VAR:
                # SS_stat = 1.65 * sqrt(6 * (4/3) + 9 * 4) = 1.65 * sqrt(44) = 10.9441...
                expected_ss = round(1.65 * math.sqrt(44.0), 2)
                expected_rop = round(18.0 + 1.65 * math.sqrt(44.0), 2)
                v = adv["SKU-VAR"]
                self.assertEqual(v["avg_daily_demand"], 3.0)
                self.assertEqual(v["demand_std_dev"], round(math.sqrt(4.0 / 3.0), 4))
                self.assertEqual(v["effective_lead_time_days"], 6.0)
                self.assertEqual(v["lead_time_std_dev"], 2.0)
                self.assertEqual(v["statistical_safety_stock_units"], expected_ss)
                self.assertEqual(v["mvp_safety_stock_units"], 6.0)
                self.assertEqual(v["reorder_point_units"], expected_rop)
                self.assertTrue(v["needs_reorder"])
                # Target = 3*(6+10) + 10.9441 = 58.9441; shortfall = 58.9441 - 25 = 33.9441 -> mult of 5 = 35
                self.assertEqual(v["suggested_order_qty"], 35)

                z = adv["SKU-ZERO"]
                self.assertEqual(z["statistical_safety_stock_units"], 0.0)
                self.assertEqual(z["reorder_point_units"], 0.0)
                self.assertFalse(z["needs_reorder"])
                self.assertEqual(z["recommended_action"], "NO_REORDER_ZERO_DEMAND")

                nh = adv["SKU-NOHIST"]
                self.assertEqual(nh["lead_time_source"], "PROMISED_FALLBACK")
                self.assertEqual(nh["lead_time_variability_status"], "INSUFFICIENT_PO_HISTORY_ZERO_SIGMA")
                self.assertEqual(nh["lead_time_std_dev"], 0.0)
                self.assertEqual(nh["statistical_safety_stock_units"], 0.0)
                self.assertFalse(nh["needs_reorder"])  # inv_pos=22 > adv_rop=20

                # Scenario comparison checks
                comp = compare_reorder_scenarios(
                    conn,
                    as_of_date="2025-12-31",
                    lookback_days=4,
                    target_cover_days=10,
                    mvp_safety_stock_days=2,
                    service_level_z=1.65,
                    min_po_history=3,
                )
                by_sku_comp = {d["sku"]: d for d in comp["detail"]}
                self.assertEqual(by_sku_comp["SKU-VAR"]["difference_reason"], "NEW_REORDER_TRIGGERED_BY_VARIABILITY")
                self.assertEqual(by_sku_comp["SKU-NOHIST"]["difference_reason"], "REORDER_AVOIDED_BY_LOWER_STAT_ROP")
                self.assertEqual(by_sku_comp["SKU-ZERO"]["difference_reason"], "ZERO_DEMAND_SKIPPED")
                self.assertEqual(comp["summary"]["new_reorders_triggered"], 1)
                self.assertEqual(comp["summary"]["reorders_avoided"], 1)
            finally:
                conn.close()

    def test_abc_classification_pareto_and_zero_consumption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "abc.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'H', 'C', 'R');"
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES ('SUP-1', 'V', 'IN', 5);"
                )
                for idx, (sku, cost) in enumerate(
                    [("SKU-A", 100.0), ("SKU-B", 50.0), ("SKU-C", 10.0), ("SKU-Z", 25.0)], start=1
                ):
                    conn.execute(
                        "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                        "VALUES (?, ?, 'Cat', 'Sub', 1, ?, ?);",
                        (sku, sku, cost, cost * 2),
                    )
                    conn.execute(
                        "INSERT INTO inventory_snapshots (snapshot_date, warehouse_id, product_id, quantity_on_hand, quantity_reserved, quantity_on_order, unit_cost, stock_value) "
                        "VALUES ('2025-12-31', 1, ?, 10, 0, 0, ?, ?);",
                        (idx, cost, cost * 10),
                    )

                # Consumption values: SKU-A = 8*100 = 800, SKU-B = 3*50 = 150, SKU-C = 5*10 = 50, SKU-Z = 0 (cancelled)
                sales = [
                    ("T1", 1, 8, 8, 100.0, 200.0, "SHIPPED"),
                    ("T2", 2, 3, 3, 50.0, 100.0, "SHIPPED"),
                    ("T3", 3, 5, 5, 10.0, 20.0, "SHIPPED"),
                    ("T4", 4, 4, 0, 25.0, 50.0, "CANCELLED"),
                ]
                for ref, pid, req, shp, cost, price, st in sales:
                    conn.execute(
                        """
                        INSERT INTO sales_transactions (
                            transaction_ref, sale_date, warehouse_id, product_id,
                            requested_qty, shipped_qty, unfulfilled_qty,
                            unit_price, unit_cost, sales_channel, fulfillment_status
                        ) VALUES (?, '2025-12-15', 1, ?, ?, ?, 0, ?, ?, 'ONLINE', ?);
                        """,
                        (ref, pid, req, shp, price, cost, st),
                    )
                conn.commit()

                abc = classify_abc_inventory(conn, start_date="2025-01-01", end_date="2025-12-31")
                self.assertEqual(abc["total_consumption_value"], 1000.0)
                by_sku = {r["sku"]: r for r in abc["items"]}
                self.assertEqual(by_sku["SKU-A"]["abc_class"], "A")
                self.assertEqual(by_sku["SKU-A"]["value_share_pct"], 80.0)
                self.assertEqual(by_sku["SKU-B"]["abc_class"], "B")
                self.assertEqual(by_sku["SKU-B"]["cumulative_value_pct"], 95.0)
                self.assertEqual(by_sku["SKU-C"]["abc_class"], "C")
                self.assertEqual(by_sku["SKU-C"]["cumulative_value_pct"], 100.0)
                self.assertEqual(by_sku["SKU-Z"]["abc_class"], "ZERO_CONSUMPTION")
            finally:
                conn.close()

    def test_demand_trends_and_stockout_distinction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "trends.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'H', 'C', 'R');"
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES ('SUP-1', 'V', 'IN', 5);"
                )
                for sku in ["SKU-DEC", "SKU-SLOW", "SKU-STKOUT", "SKU-ZERO"]:
                    conn.execute(
                        "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                        "VALUES (?, ?, 'Cat', 'Sub', 1, 10.0, 20.0);",
                        (sku, sku),
                    )

                # 10-day windows: prior = 2025-12-12..2025-12-21, recent = 2025-12-22..2025-12-31
                for day in range(12, 32):
                    dt = f"2025-12-{day:02d}"
                    for pid in (1, 2, 3, 4):
                        # SKU-STKOUT (pid=3) has 0 available stock on 7 days in recent window (days 25..31)
                        oh = 0 if (pid == 3 and day >= 25) else 10
                        conn.execute(
                            "INSERT INTO inventory_snapshots (snapshot_date, warehouse_id, product_id, quantity_on_hand, quantity_reserved, quantity_on_order, unit_cost, stock_value) "
                            "VALUES (?, 1, ?, ?, 0, 0, 10.0, ?);",
                            (dt, pid, oh, float(oh * 10)),
                        )

                # SKU-DEC (pid=1): prior 20 units across 4 days -> recent 10 units across 4 days (-50% -> DECLINING)
                # SKU-SLOW (pid=2): prior 2 units (2 days < min_baseline_units=10) -> recent 2 units (0.2/d < 0.35 -> SLOW_MOVING, INSUFFICIENT_OBSERVATIONS)
                # SKU-STKOUT (pid=3): recent 2 shipped + 8 unfulfilled -> STOCKOUT_CONSTRAINED_LOW_SALES
                sales = [
                    ("D1", "2025-12-12", 1, 5, 5, 0, "SHIPPED"),
                    ("D2", "2025-12-14", 1, 5, 5, 0, "SHIPPED"),
                    ("D3", "2025-12-16", 1, 5, 5, 0, "SHIPPED"),
                    ("D4", "2025-12-18", 1, 5, 5, 0, "SHIPPED"),
                    ("D5", "2025-12-22", 1, 5, 5, 0, "SHIPPED"),
                    ("D6", "2025-12-24", 1, 5, 5, 0, "SHIPPED"),
                    ("SL1", "2025-12-13", 2, 2, 2, 0, "SHIPPED"),
                    ("SL2", "2025-12-23", 2, 2, 2, 0, "SHIPPED"),
                    ("ST1", "2025-12-22", 3, 2, 2, 0, "SHIPPED"),
                    ("ST2", "2025-12-26", 3, 8, 0, 8, "UNFULFILLED_STOCKOUT"),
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
                conn.commit()

                res = analyze_demand_trends(
                    conn,
                    as_of_date="2025-12-31",
                    window_days=10,
                    slow_moving_daily_threshold=0.35,
                    decline_threshold_pct=-20.0,
                    min_baseline_units=10,
                )
                by_sku = {r["sku"]: r for r in res["items"]}

                self.assertEqual(by_sku["SKU-DEC"]["trend_classification"], "DECLINING")
                self.assertEqual(by_sku["SKU-DEC"]["observed_demand_change_pct"], -50.0)

                self.assertEqual(by_sku["SKU-SLOW"]["demand_classification"], "SLOW_MOVING")
                self.assertEqual(by_sku["SKU-SLOW"]["trend_classification"], "INSUFFICIENT_OBSERVATIONS")

                self.assertEqual(by_sku["SKU-STKOUT"]["demand_classification"], "STOCKOUT_CONSTRAINED_LOW_SALES")
                self.assertTrue(by_sku["SKU-STKOUT"]["stockout_constrained"])
                self.assertEqual(by_sku["SKU-STKOUT"]["in_stock_daily_shipped_rate"], round(2 / 3.0, 4))

                self.assertEqual(by_sku["SKU-ZERO"]["demand_classification"], "ZERO_DEMAND")
                self.assertEqual(by_sku["SKU-ZERO"]["trend_classification"], "INSUFFICIENT_OBSERVATIONS")
            finally:
                conn.close()

    def test_demand_trends_zero_sales_while_stocked_out_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "trends_zero_oos.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'H', 'C', 'R');"
                )
                conn.execute(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES ('SUP-1', 'V', 'IN', 5);"
                )
                conn.executemany(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                    "VALUES (?, ?, 'Cat', 'Sub', 1, 10.0, 20.0);",
                    [("SKU-OOS-ZERO", "Stocked Out Both Windows"), ("SKU-TRUE-ZERO", "In Stock Zero Demand")],
                )
                # 10-day windows: prior = 2025-12-12..2025-12-21, recent = 2025-12-22..2025-12-31
                # SKU-OOS-ZERO (pid=1): 0 stock on all days -> stockout_constrained=True, prior_obs=0, recent_obs=0
                # SKU-TRUE-ZERO (pid=2): 10 units on hand on all days -> stockout_constrained=False, prior_obs=0, recent_obs=0
                for day in range(12, 32):
                    dt = f"2025-12-{day:02d}"
                    conn.execute(
                        "INSERT INTO inventory_snapshots (snapshot_date, warehouse_id, product_id, quantity_on_hand, quantity_reserved, quantity_on_order, unit_cost, stock_value) "
                        "VALUES (?, 1, 1, 0, 0, 0, 10.0, 0.0);",
                        (dt,),
                    )
                    conn.execute(
                        "INSERT INTO inventory_snapshots (snapshot_date, warehouse_id, product_id, quantity_on_hand, quantity_reserved, quantity_on_order, unit_cost, stock_value) "
                        "VALUES (?, 1, 2, 10, 0, 0, 10.0, 100.0);",
                        (dt,),
                    )
                conn.commit()

                res = analyze_demand_trends(conn, as_of_date="2025-12-31", window_days=10)
                by_sku = {r["sku"]: r for r in res["items"]}

                oos = by_sku["SKU-OOS-ZERO"]
                self.assertEqual(oos["prior_observed_demand_units"], 0)
                self.assertEqual(oos["recent_observed_demand_units"], 0)
                self.assertTrue(oos["stockout_constrained"])
                self.assertEqual(oos["demand_classification"], "STOCKOUT_CONSTRAINED_LOW_SALES")

                ctrl = by_sku["SKU-TRUE-ZERO"]
                self.assertEqual(ctrl["prior_observed_demand_units"], 0)
                self.assertEqual(ctrl["recent_observed_demand_units"], 0)
                self.assertFalse(ctrl["stockout_constrained"])
                self.assertEqual(ctrl["demand_classification"], "ZERO_DEMAND")
            finally:
                conn.close()

    def test_supplier_composite_scorecard_exact_weights(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "scorecard.db"
            init_database(db_path, reset=True)
            conn = get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO warehouses (warehouse_code, warehouse_name, city, region) VALUES ('WH-1', 'H', 'C', 'R');"
                )
                conn.executemany(
                    "INSERT INTO suppliers (supplier_code, supplier_name, country, promised_lead_time_days) VALUES (?, ?, 'IN', 5);",
                    [("SUP-A", "Supplier A"), ("SUP-B", "Supplier B")],
                )
                conn.execute(
                    "INSERT INTO products (sku, product_name, category, sub_category, primary_supplier_id, unit_cost, unit_price) "
                    "VALUES ('SKU-1', 'Item', 'Cat', 'Sub', 1, 10.0, 20.0);"
                )
                # Supplier A: 3 completed POs:
                #   PO-1: RECEIVED on-time 10/10
                #   PO-2: RECEIVED late 3d 10/10
                #   PO-3: SHORT_CLOSED on-time 7/10
                # OTD = 66.67%, Fill = 27/30 = 90.0%, AvgDelay = 1.0d -> DelayScore = 95.0
                # Composite = 0.50*66.67 + 0.35*90.0 + 0.15*95.0 = 33.335 + 31.5 + 14.25 = 79.085 -> 79.09 (WATCHLIST)
                for idx, (odt, edt, st, oq, rdt, rq) in enumerate(
                    [
                        ("2025-12-01", "2025-12-06", "RECEIVED", 10, "2025-12-05", 10),
                        ("2025-12-02", "2025-12-07", "RECEIVED", 10, "2025-12-10", 10),
                        ("2025-12-03", "2025-12-08", "SHORT_CLOSED", 10, "2025-12-08", 7),
                    ],
                    start=1,
                ):
                    po_id = conn.execute(
                        "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                        "VALUES (?, 1, 1, ?, ?, ?);",
                        (f"PO-A-{idx}", odt, edt, st),
                    ).lastrowid
                    poi_id = conn.execute(
                        "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 1, ?, 10.0);",
                        (po_id, oq),
                    ).lastrowid
                    rcp_id = conn.execute(
                        "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES (?, ?, ?);",
                        (f"R-A-{idx}", po_id, rdt),
                    ).lastrowid
                    conn.execute(
                        "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, ?, 10.0);",
                        (rcp_id, poi_id, rq),
                    )

                # Supplier B: only 1 completed PO -> insufficient history
                po_b = conn.execute(
                    "INSERT INTO purchase_orders (po_number, supplier_id, warehouse_id, order_date, expected_delivery_date, status) "
                    "VALUES ('PO-B1', 2, 1, '2025-12-01', '2025-12-06', 'RECEIVED');"
                ).lastrowid
                poi_b = conn.execute(
                    "INSERT INTO purchase_order_items (po_id, product_id, ordered_qty, unit_cost) VALUES (?, 1, 10, 10.0);",
                    (po_b,),
                ).lastrowid
                rcp_b = conn.execute(
                    "INSERT INTO purchase_receipts (receipt_number, po_id, receipt_date) VALUES ('R-B1', ?, '2025-12-06');",
                    (po_b,),
                ).lastrowid
                conn.execute(
                    "INSERT INTO purchase_receipt_items (receipt_id, po_item_id, received_qty, unit_cost) VALUES (?, ?, 10, 10.0);",
                    (rcp_b, poi_b),
                )
                conn.commit()

                sc = {r["supplier_code"]: r for r in get_supplier_scorecard(conn, as_of_date="2025-12-31", min_completed_pos=3)}
                a = sc["SUP-A"]
                self.assertEqual(a["delay_penalty_score"], 95.0)
                self.assertEqual(a["composite_score"], 79.08)
                self.assertEqual(a["performance_tier"], "WATCHLIST")

                b = sc["SUP-B"]
                self.assertIsNone(b["composite_score"])
                self.assertEqual(b["performance_tier"], "INSUFFICIENT_HISTORY")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
