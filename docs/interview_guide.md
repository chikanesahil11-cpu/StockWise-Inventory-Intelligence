# StockWise — Beginner-Friendly Interview Walkthrough

Use this guide to explain StockWise clearly in Data Analyst, Business Analyst, or Data Engineering interviews.

---

## 1. The 30-Second Elevator Pitch
> "I built **StockWise**, an end-to-end Inventory Intelligence and Replenishment MIS in Python, SQLite, Excel, Power BI, and Streamlit for a synthetic 3-warehouse retail operation. Instead of storing mutable stock numbers that drift, it uses an immutable `stock_movements` ledger to reconcile daily snapshots, prevents double-ordering via an accurate Inventory Position formula (`On-Hand + Open PO - Reserved`), separates availability stockouts from physical zero-stock, and compares deterministic MVP replenishment against statistical safety stock ($Z = 1.65$) and FIFO batch ageing."

---

## 2. Key Technical Decisions & Why They Matter

1. **Why an append-only `stock_movements` ledger instead of updating an `inventory` column?**
   - Updating a single balance column destroys audit history and makes bugs silent. With an immutable ledger and `REVERSAL` entries, every closing balance reconciles mathematically ($\text{Opening} + \sum \text{Movements} = \text{Closing}$) and any point-in-time snapshot can be audited.

2. **Why separate `requested_qty`, `shipped_qty`, and `unfulfilled_qty` on sales?**
   - Calculating revenue or COGS from `requested_qty` overstates financial results during stockouts or cancellations. Financial metrics (`Revenue`, `COGS`) use `shipped_qty`, while `unfulfilled_qty` quantifies lost sales caused by insufficient stock at order placement.

3. **How does the Reorder Engine avoid double-ordering?**
   - It evaluates **Inventory Position** $= \text{On-Hand} + \text{Remaining Open PO Qty} - \text{Reserved}$, not just On-Hand stock.
   - If an open PO is **overdue**, it still counts toward Inventory Position to prevent accidental duplicate POs, while flagging `EXPEDITE_OVERDUE_PO` when `On-Hand + On-Time Open PO - Reserved <= ROP`.

4. **Approximate Last-Receipt Ageing vs. FIFO Batch Ageing — what's the difference?**
   - Approximate ageing checks `as_of_date - last_receipt_date`. If `10` old units remain and `5` new units arrive today, `last_receipt_date` resets to today—masking the older units.
   - FIFO batch ageing replays `stock_movements` chronologically, depleting the oldest receipt layers first. In our schema, `OPENING_BALANCE`, `PO_RECEIPT`, and paired `TRANSFER` movements preserve exact dates, while `RETURN_RESTOCKABLE` and positive `ADJUSTMENT` rows are explicitly flagged as movement-date proxies because customer returns lack supplier lot IDs.

5. **How do you distinguish a slow-moving SKU from a stocked-out SKU?**
   - Low shipped volume alone doesn't prove low demand. `demand_trends.py` checks `unfulfilled_qty` and `zero_available_days` in the window—classifying low-sales items with stockouts as `STOCKOUT_CONSTRAINED_LOW_SALES` rather than `SLOW_MOVING` or `ZERO_DEMAND`.

6. **How did you validate the system?**
   - A 9-check validation gate (`data_validator.py`) verifies foreign keys, non-negative running ledger balances, return/PO/reservation reconciliation, and 100% snapshot-to-ledger matching, backed by **30+ automated unit tests** on small hand-calculated fixtures.
