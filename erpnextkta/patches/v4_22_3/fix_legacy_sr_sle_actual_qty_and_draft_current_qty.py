"""Idempotent patch to repair legacy SR SLE actual_qty and draft SR current_qty.

Context:
    1. Legacy batch-tracked Stock Reconciliation entries without a Serial and Batch
       Bundle could record ``actual_qty = 0`` even when ``qty_after_transaction``
       shifted. This patch restores ``actual_qty`` strictly from the preceding
       non-cancelled SLE delta without altering ``qty_after_transaction``,
       ``stock_value_difference``, ``Bin``, or ``GL Entry``.
    2. Affected batches have ``tabBatch.batch_qty`` re-synced from exact
       non-cancelled Stock Ledger Entries.
    3. Draft Stock Reconciliation rows using legacy batch fields have their stale
       ``current_qty``, ``current_amount``, ``quantity_difference``,
       ``amount_difference``, and parent ``difference_amount`` refreshed without
       touching counted ``qty``, ``valuation_rate``, or ``amount``.
"""

from __future__ import annotations

import frappe
from frappe.utils import flt

from erpnextkta.overrides.stock_reconciliation import (
    build_posting_datetime,
    get_sle_batch_warehouse_qty_map,
)

EPSILON = 0.0001


def _fix_legacy_sr_sle_actual_qty(dry_run: bool = False) -> dict:
    """Restore zeroed actual_qty on legacy batch Stock Reconciliation SLE rows."""
    rows = frappe.db.sql(
        """
        SELECT
            name,
            item_code,
            warehouse,
            batch_no,
            posting_datetime,
            creation,
            qty_after_transaction
        FROM `tabStock Ledger Entry`
        WHERE is_cancelled = 0
          AND voucher_type = 'Stock Reconciliation'
          AND actual_qty = 0
          AND batch_no IS NOT NULL
          AND batch_no != ''
          AND (serial_and_batch_bundle IS NULL OR serial_and_batch_bundle = '')
        ORDER BY item_code, warehouse, posting_datetime, creation
        """,
        as_dict=True,
    )

    fixed_rows: list[str] = []
    affected_batches: set[str] = set()

    for row in rows or []:
        prev_res = frappe.db.sql(
            """
            SELECT qty_after_transaction
            FROM `tabStock Ledger Entry`
            WHERE is_cancelled = 0
              AND item_code = %s
              AND warehouse = %s
              AND (
                  posting_datetime < %s
                  OR (posting_datetime = %s AND creation < %s)
              )
            ORDER BY posting_datetime DESC, creation DESC
            LIMIT 1
            """,
            (
                row.item_code,
                row.warehouse,
                row.posting_datetime,
                row.posting_datetime,
                row.creation,
            ),
        )
        prev_qty_after = flt(prev_res[0][0]) if prev_res and prev_res[0] else 0.0
        delta = flt(row.qty_after_transaction) - prev_qty_after
        if abs(delta) <= EPSILON:
            continue

        fixed_rows.append(row.name)
        affected_batches.add(row.batch_no)
        if not dry_run:
            frappe.db.set_value(
                "Stock Ledger Entry",
                row.name,
                "actual_qty",
                delta,
                update_modified=False,
            )

    return {
        "found": len(fixed_rows),
        "updated": 0 if dry_run else len(fixed_rows),
        "affected_batches": sorted(affected_batches),
    }


def _sync_affected_batches(batch_nos: set[str], dry_run: bool = False) -> dict:
    """Sync tabBatch.batch_qty for the given batches from exact SLE totals."""
    if not batch_nos:
        return {"checked": 0, "updated": 0}

    batches = tuple(sorted(batch_nos))
    rows = frappe.db.sql(
        """
        SELECT batch_no, COALESCE(SUM(qty), 0) AS true_qty
        FROM (
            SELECT sbe.batch_no AS batch_no, COALESCE(sbe.qty, 0) AS qty
            FROM `tabSerial and Batch Entry` sbe
            INNER JOIN `tabStock Ledger Entry` sle
                ON sle.serial_and_batch_bundle = sbe.parent
            WHERE sle.is_cancelled = 0
              AND sle.serial_and_batch_bundle IS NOT NULL
              AND sle.serial_and_batch_bundle != ''
              AND sbe.batch_no IN %(batches)s

            UNION ALL

            SELECT sle.batch_no AS batch_no, COALESCE(sle.actual_qty, 0) AS qty
            FROM `tabStock Ledger Entry` sle
            WHERE sle.is_cancelled = 0
              AND sle.batch_no IN %(batches)s
              AND (
                  sle.serial_and_batch_bundle IS NULL
                  OR sle.serial_and_batch_bundle = ''
              )
        ) t
        GROUP BY batch_no
        """,
        {"batches": batches},
    )
    totals = {r[0]: flt(r[1]) for r in (rows or [])}

    stale_cnt = 0
    for batch_no in batches:
        current_qty = flt(frappe.db.get_value("Batch", batch_no, "batch_qty"))
        true_qty = flt(totals.get(batch_no, 0.0))
        if abs(current_qty - true_qty) <= EPSILON:
            continue

        stale_cnt += 1
        if not dry_run:
            frappe.db.set_value(
                "Batch",
                batch_no,
                "batch_qty",
                true_qty,
                update_modified=False,
            )

    return {
        "checked": len(batch_nos),
        "stale": stale_cnt,
        "updated": 0 if dry_run else stale_cnt,
    }


def _refresh_draft_sr_current_qty(dry_run: bool = False) -> dict:
    """Refresh stale current_qty and diff fields on draft Stock Reconciliations."""
    draft_srs = frappe.db.sql(
        """
        SELECT name, posting_date, posting_time
        FROM `tabStock Reconciliation`
        WHERE docstatus = 0
          AND COALESCE(purpose, '') != 'Opening Stock'
        ORDER BY posting_date, posting_time, name
        """,
        as_dict=True,
    )

    stale_rows = 0
    updated_rows = 0
    updated_srs: set[str] = set()

    for sr in draft_srs or []:
        if not sr.posting_date:
            continue

        items = frappe.db.sql(
            """
            SELECT
                name,
                item_code,
                warehouse,
                batch_no,
                current_qty,
                current_valuation_rate,
                qty,
                amount
            FROM `tabStock Reconciliation Item`
            WHERE parent = %s
              AND use_serial_batch_fields = 1
              AND batch_no IS NOT NULL
              AND batch_no != ''
              AND (
                  current_serial_and_batch_bundle IS NULL
                  OR current_serial_and_batch_bundle = ''
              )
            """,
            (sr.name,),
            as_dict=True,
        )
        if not items:
            continue

        pairs = {(r.batch_no, r.warehouse) for r in items if r.batch_no and r.warehouse}
        if not pairs:
            continue

        posting_datetime = build_posting_datetime(sr.posting_date, sr.posting_time)
        qty_map = get_sle_batch_warehouse_qty_map(
            pairs,
            posting_datetime=posting_datetime,
            exclude_voucher_no=sr.name,
        )

        sr_updated = False
        for row in items:
            actual_qty = flt(qty_map.get((row.batch_no, row.warehouse), 0.0))
            if abs(flt(row.current_qty) - actual_qty) <= EPSILON:
                continue

            stale_rows += 1
            current_amount = flt(actual_qty) * flt(row.current_valuation_rate)
            quantity_difference = flt(row.qty) - flt(actual_qty)
            amount_difference = flt(row.amount) - current_amount
            if not dry_run:
                frappe.db.set_value(
                    "Stock Reconciliation Item",
                    row.name,
                    {
                        "current_qty": actual_qty,
                        "current_amount": current_amount,
                        "quantity_difference": quantity_difference,
                        "amount_difference": amount_difference,
                    },
                    update_modified=False,
                )
                updated_rows += 1
                sr_updated = True

        if sr_updated and not dry_run:
            diff_res = frappe.db.sql(
                """
                SELECT COALESCE(SUM(COALESCE(amount_difference, 0)), 0)
                FROM `tabStock Reconciliation Item`
                WHERE parent = %s
                """,
                (sr.name,),
            )
            total_diff = flt(diff_res[0][0]) if diff_res and diff_res[0] else 0.0
            frappe.db.set_value(
                "Stock Reconciliation",
                sr.name,
                "difference_amount",
                total_diff,
                update_modified=False,
            )
            updated_srs.add(sr.name)

    return {
        "draft_srs_checked": len(draft_srs or []),
        "stale_rows": stale_rows,
        "updated_rows": updated_rows,
        "updated_srs": sorted(updated_srs),
    }


def fix_legacy_sr_sle_actual_qty_and_draft_current_qty(dry_run: bool = False) -> dict:
    """Repair legacy SR SLE actual_qty, sync affected batches, and refresh draft SRs."""
    sle_result = _fix_legacy_sr_sle_actual_qty(dry_run=dry_run)
    batch_result = _sync_affected_batches(
        set(sle_result["affected_batches"]),
        dry_run=dry_run,
    )
    draft_result = _refresh_draft_sr_current_qty(dry_run=dry_run)
    return {
        "sle_actual_qty": sle_result,
        "batch_sync": batch_result,
        "draft_sr_refresh": draft_result,
    }


def execute() -> None:
    """Patch entrypoint: apply legacy SR SLE repair and draft SR current_qty refresh."""
    fix_legacy_sr_sle_actual_qty_and_draft_current_qty(dry_run=False)
