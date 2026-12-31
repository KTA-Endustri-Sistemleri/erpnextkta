"""Idempotent patch to reconcile split batch E49FD430001 and sync stale Batch.batch_qty.

Context:
    An already-transferred Purchase Receipt Serial and Batch Bundle had its split
    batch entries replaced in place, leaving a negative warehouse balance on the
    source batch and overstated balances on the two child split batches in
    GKK DEPOSU - KTA. This patch posts balanced, tagged Material Receipt and
    Material Issue Stock Entries against the company's stock adjustment account
    and default cost center (net GL impact 0.00), then refreshes any stale
    ``tabBatch.batch_qty`` values strictly from non-cancelled Stock Ledger Entries.
"""

from __future__ import annotations

from contextlib import contextmanager

import frappe
from frappe.utils import add_days, cint, flt, getdate

RECON_TAG = "[KTA-BATCH-SPLIT-RECON-E49FD430001]"
TARGET_COMPANY = "KTA ENDÜSTRİ SİSTEMLERİ SANAYİ VE TİCARET LİMİTED ŞİRKETİ"
TARGET_ITEM = "10040117"
TARGET_WAREHOUSE = "GKK DEPOSU - KTA"
NEG_BATCH = "E49FD430001"
POS_BATCH_1 = "E49FD4300010001"
POS_BATCH_2 = "E49FD4300010002"
EXPECTED_NEG_QTY = -168.0
EXPECTED_POS_QTY_1 = 56.0
EXPECTED_POS_QTY_2 = 112.0
TARGET_POSTING_DATE = "2026-12-29"
FALLBACK_VALUATION_RATE = 35.612955
EPSILON = 0.0001


def _get_sle_batch_wh_qty(batch_no: str, warehouse: str) -> float:
    """Return net SLE-backed qty for a (batch_no, warehouse) pair.

    Excludes cancelled Stock Ledger Entries and ignores non-SLE Serial and Batch
    Bundle rows (such as Pick Lists).
    """
    res = frappe.db.sql(
        """
        SELECT COALESCE(SUM(qty), 0)
        FROM (
            SELECT COALESCE(sbe.qty, 0) AS qty
            FROM `tabSerial and Batch Entry` sbe
            INNER JOIN `tabStock Ledger Entry` sle
                ON sle.serial_and_batch_bundle = sbe.parent
            WHERE sle.is_cancelled = 0
              AND sbe.batch_no = %s
              AND sle.warehouse = %s

            UNION ALL

            SELECT COALESCE(sle.actual_qty, 0) AS qty
            FROM `tabStock Ledger Entry` sle
            WHERE sle.is_cancelled = 0
              AND sle.batch_no = %s
              AND sle.warehouse = %s
              AND COALESCE(sle.serial_and_batch_bundle, '') = ''
        ) t
        """,
        (batch_no, warehouse, batch_no, warehouse),
    )
    if not res or not res[0]:
        return 0.0
    return flt(res[0][0])


def _has_existing_reconcile_se() -> bool:
    """Return True if a submitted reconciliation Stock Entry with RECON_TAG exists."""
    res = frappe.db.sql(
        """
        SELECT 1
        FROM `tabStock Entry`
        WHERE docstatus = 1
          AND COALESCE(remarks, '') LIKE %s
        LIMIT 1
        """,
        (f"%{RECON_TAG}%",),
    )
    return bool(res)


def _resolve_valuation_rate(item_code: str, warehouse: str) -> float:
    """Return the latest positive SLE valuation_rate for item/warehouse, or fallback."""
    wh_res = frappe.db.sql(
        """
        SELECT valuation_rate
        FROM `tabStock Ledger Entry`
        WHERE is_cancelled = 0
          AND item_code = %s
          AND warehouse = %s
          AND COALESCE(valuation_rate, 0) > 0
        ORDER BY posting_date DESC, posting_time DESC, creation DESC
        LIMIT 1
        """,
        (item_code, warehouse),
    )
    if wh_res and wh_res[0] and flt(wh_res[0][0]) > 0:
        return flt(wh_res[0][0])

    item_res = frappe.db.sql(
        """
        SELECT valuation_rate
        FROM `tabStock Ledger Entry`
        WHERE is_cancelled = 0
          AND item_code = %s
          AND COALESCE(valuation_rate, 0) > 0
        ORDER BY posting_date DESC, posting_time DESC, creation DESC
        LIMIT 1
        """,
        (item_code,),
    )
    if item_res and item_res[0] and flt(item_res[0][0]) > 0:
        return flt(item_res[0][0])

    return FALLBACK_VALUATION_RATE


def _resolve_posting_date(company: str) -> str:
    """Return TARGET_POSTING_DATE if unlocked, else day after latest locked date."""
    locked_dates = []

    stock_frozen_upto = frappe.db.get_single_value(
        "Stock Settings", "stock_frozen_upto"
    )
    if stock_frozen_upto:
        locked_dates.append(getdate(stock_frozen_upto))

    pcv_res = frappe.db.sql(
        """
        SELECT MAX(period_end_date)
        FROM `tabPeriod Closing Voucher`
        WHERE docstatus = 1
          AND company = %s
        """,
        (company,),
    )
    if pcv_res and pcv_res[0] and pcv_res[0][0]:
        locked_dates.append(getdate(pcv_res[0][0]))

    if locked_dates:
        max_locked_date = max(locked_dates)
        if getdate(TARGET_POSTING_DATE) <= max_locked_date:
            return str(add_days(max_locked_date, 1))

    return TARGET_POSTING_DATE


def _resolve_accounts(company: str) -> tuple[str | None, str | None]:
    """Return (stock_adjustment_account, cost_center) for the target company."""
    stock_adjustment_account = frappe.db.get_value(
        "Company", company, "stock_adjustment_account"
    )
    cost_center = frappe.db.get_value(
        "Company", company, "cost_center"
    ) or frappe.db.get_value(
        "Cost Center",
        {"company": company, "is_group": 0, "disabled": 0},
        "name",
    )
    return stock_adjustment_account, cost_center


def _has_master_records() -> bool:
    """Return True if target company, item, warehouse, and split batches exist."""
    return all(
        frappe.db.exists(doctype, name)
        for doctype, name in (
            ("Company", TARGET_COMPANY),
            ("Item", TARGET_ITEM),
            ("Warehouse", TARGET_WAREHOUSE),
            ("Batch", NEG_BATCH),
            ("Batch", POS_BATCH_1),
            ("Batch", POS_BATCH_2),
        )
    )


def _build_stock_entry_doc(
    stock_entry_type: str,
    posting_date: str,
    posting_time: str,
    remarks: str,
    items: list[dict],
):
    """Build an unsaved Stock Entry document for batch reconciliation."""
    return frappe.get_doc(
        {
            "doctype": "Stock Entry",
            "posting_date": posting_date,
            "posting_time": posting_time,
            "set_posting_time": 1,
            "company": TARGET_COMPANY,
            "stock_entry_type": stock_entry_type,
            "purpose": stock_entry_type,
            "remarks": remarks,
            "items": items,
        }
    )


@contextmanager
def _temporarily_enable_batches(batch_nos: tuple[str, ...]):
    """Temporarily enable disabled batches and always restore their disabled state."""
    originally_disabled: list[str] = []
    try:
        for batch_no in batch_nos:
            if cint(frappe.db.get_value("Batch", batch_no, "disabled")) == 1:
                frappe.db.set_value(
                    "Batch", batch_no, "disabled", 0, update_modified=False
                )
                frappe.clear_document_cache("Batch", batch_no)
                originally_disabled.append(batch_no)
        yield originally_disabled
    finally:
        for batch_no in originally_disabled:
            frappe.db.set_value("Batch", batch_no, "disabled", 1, update_modified=False)
            frappe.clear_document_cache("Batch", batch_no)


def _submit_reconciliation_entries(
    posting_date: str,
    valuation_rate: float,
    expense_account: str,
    cost_center: str | None,
) -> list[str]:
    """Insert and submit the paired Material Receipt and Material Issue entries."""
    receipt_items = [
        {
            "item_code": TARGET_ITEM,
            "t_warehouse": TARGET_WAREHOUSE,
            "qty": abs(EXPECTED_NEG_QTY),
            "basic_rate": valuation_rate,
            "use_serial_batch_fields": 1,
            "batch_no": NEG_BATCH,
            "expense_account": expense_account,
            "cost_center": cost_center,
        }
    ]
    issue_items = [
        {
            "item_code": TARGET_ITEM,
            "s_warehouse": TARGET_WAREHOUSE,
            "qty": EXPECTED_POS_QTY_1,
            "use_serial_batch_fields": 1,
            "batch_no": POS_BATCH_1,
            "expense_account": expense_account,
            "cost_center": cost_center,
        },
        {
            "item_code": TARGET_ITEM,
            "s_warehouse": TARGET_WAREHOUSE,
            "qty": EXPECTED_POS_QTY_2,
            "use_serial_batch_fields": 1,
            "batch_no": POS_BATCH_2,
            "expense_account": expense_account,
            "cost_center": cost_center,
        },
    ]

    prev_flag = getattr(frappe.flags, "kta_ignore_reco_lock", False)
    try:
        frappe.flags.kta_ignore_reco_lock = True
        with _temporarily_enable_batches((NEG_BATCH, POS_BATCH_1, POS_BATCH_2)):
            se_receipt = _build_stock_entry_doc(
                stock_entry_type="Material Receipt",
                posting_date=posting_date,
                posting_time="11:59:00",
                remarks=(
                    f"{RECON_TAG} Restore missing GKK inward qty for split batch "
                    f"{NEG_BATCH}"
                ),
                items=receipt_items,
            )
            se_receipt.insert(ignore_permissions=True)
            se_receipt.submit()

            se_issue = _build_stock_entry_doc(
                stock_entry_type="Material Issue",
                posting_date=posting_date,
                posting_time="11:59:05",
                remarks=(
                    f"{RECON_TAG} Offset overstated GKK qty for split batches "
                    f"{POS_BATCH_1} and {POS_BATCH_2}"
                ),
                items=issue_items,
            )
            se_issue.insert(ignore_permissions=True)
            se_issue.submit()
    finally:
        if prev_flag:
            frappe.flags.kta_ignore_reco_lock = prev_flag
        else:
            frappe.flags.pop("kta_ignore_reco_lock", None)

    return [se_receipt.name, se_issue.name]


def _reconcile_e49fd430001(dry_run: bool = False) -> dict:
    """Reconcile the inverted GKK warehouse balances for split batch E49FD430001."""
    if not _has_master_records():
        return {
            "status": "skipped",
            "reason": "missing_master_records",
            "stock_entries": [],
        }

    if _has_existing_reconcile_se():
        return {
            "status": "skipped",
            "reason": "already_reconciled",
            "stock_entries": [],
        }

    balances = {
        NEG_BATCH: _get_sle_batch_wh_qty(NEG_BATCH, TARGET_WAREHOUSE),
        POS_BATCH_1: _get_sle_batch_wh_qty(POS_BATCH_1, TARGET_WAREHOUSE),
        POS_BATCH_2: _get_sle_batch_wh_qty(POS_BATCH_2, TARGET_WAREHOUSE),
    }
    if (
        abs(balances[NEG_BATCH] - EXPECTED_NEG_QTY) > EPSILON
        or abs(balances[POS_BATCH_1] - EXPECTED_POS_QTY_1) > EPSILON
        or abs(balances[POS_BATCH_2] - EXPECTED_POS_QTY_2) > EPSILON
    ):
        return {
            "status": "skipped",
            "reason": "balance_mismatch",
            "balances": balances,
            "stock_entries": [],
        }

    expense_account, cost_center = _resolve_accounts(TARGET_COMPANY)
    if not expense_account:
        return {
            "status": "skipped",
            "reason": "missing_adjustment_account",
            "balances": balances,
            "stock_entries": [],
        }

    posting_date = _resolve_posting_date(TARGET_COMPANY)
    valuation_rate = _resolve_valuation_rate(TARGET_ITEM, TARGET_WAREHOUSE)

    if dry_run:
        return {
            "status": "dry_run",
            "posting_date": posting_date,
            "valuation_rate": valuation_rate,
            "balances": balances,
            "stock_entries": [],
        }

    stock_entries = _submit_reconciliation_entries(
        posting_date=posting_date,
        valuation_rate=valuation_rate,
        expense_account=expense_account,
        cost_center=cost_center,
    )
    return {
        "status": "reconciled",
        "posting_date": posting_date,
        "valuation_rate": valuation_rate,
        "balances": balances,
        "stock_entries": stock_entries,
    }


_SLE_BATCH_TOTALS_SUBQUERY = """
    SELECT batch_no, COALESCE(SUM(qty), 0) AS true_qty
    FROM (
        SELECT sbe.batch_no AS batch_no, COALESCE(sbe.qty, 0) AS qty
        FROM `tabSerial and Batch Entry` sbe
        INNER JOIN `tabStock Ledger Entry` sle
            ON sle.serial_and_batch_bundle = sbe.parent
        WHERE sle.is_cancelled = 0
          AND sle.serial_and_batch_bundle IS NOT NULL
          AND sle.serial_and_batch_bundle != ''
          AND sbe.batch_no IS NOT NULL
          AND sbe.batch_no != ''

        UNION ALL

        SELECT sle.batch_no AS batch_no, COALESCE(sle.actual_qty, 0) AS qty
        FROM `tabStock Ledger Entry` sle
        WHERE sle.is_cancelled = 0
          AND sle.batch_no IS NOT NULL
          AND sle.batch_no != ''
          AND (sle.serial_and_batch_bundle IS NULL OR sle.serial_and_batch_bundle = '')
    ) t
    GROUP BY batch_no
"""


def _count_stale_batches() -> int:
    """Count tabBatch rows whose batch_qty diverges from SLE-backed net qty."""
    res = frappe.db.sql(
        f"""
        SELECT COUNT(*)
        FROM `tabBatch` b
        LEFT JOIN ({_SLE_BATCH_TOTALS_SUBQUERY}) agg ON agg.batch_no = b.name
        WHERE ABS(COALESCE(b.batch_qty, 0) - COALESCE(agg.true_qty, 0)) > %s
        """,
        (EPSILON,),
    )
    return cint(res[0][0]) if res and res[0] else 0


def _bulk_update_stale_batches() -> int:
    """Bulk-sync stale tabBatch.batch_qty values with a single DML UPDATE."""
    frappe.db.sql(
        f"""
        UPDATE `tabBatch` b
        LEFT JOIN ({_SLE_BATCH_TOTALS_SUBQUERY}) agg ON agg.batch_no = b.name
        SET b.batch_qty = COALESCE(agg.true_qty, 0)
        WHERE ABS(COALESCE(b.batch_qty, 0) - COALESCE(agg.true_qty, 0)) > %s
        """,
        (EPSILON,),
    )
    row_count_res = frappe.db.sql("SELECT ROW_COUNT()")
    return cint(row_count_res[0][0]) if row_count_res and row_count_res[0] else 0


def _sync_stale_batch_qtys(dry_run: bool = False) -> dict:
    """Sync tabBatch.batch_qty against exact non-cancelled SLE totals."""
    if dry_run:
        stale_count = _count_stale_batches()
        return {
            "stale_batches": stale_count,
            "updated_batches": 0,
            "dry_run": True,
        }

    updated_count = _bulk_update_stale_batches()
    return {
        "stale_batches": updated_count,
        "updated_batches": updated_count,
        "dry_run": False,
    }


def reconcile_batch_qty_and_e49fd430001(dry_run: bool = False) -> dict:
    """Reconcile batch E49FD430001 and synchronize stale Batch.batch_qty values."""
    e49_result = _reconcile_e49fd430001(dry_run=dry_run)
    batch_sync_result = _sync_stale_batch_qtys(dry_run=dry_run)
    return {
        "e49fd430001": e49_result,
        "batch_qty_sync": batch_sync_result,
    }


def execute() -> None:
    """Patch entrypoint: apply E49FD430001 reconciliation and batch_qty sync."""
    reconcile_batch_qty_and_e49fd430001(dry_run=False)
