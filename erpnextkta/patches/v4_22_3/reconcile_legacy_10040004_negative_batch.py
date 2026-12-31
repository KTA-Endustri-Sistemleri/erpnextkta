"""Idempotent patch to clear the historical negative balance on LEGACY-10040004.

Context:
    A legacy batch record carries a historical negative SLE-backed balance in
    the target warehouse. This patch posts a single tagged Material Receipt
    Stock Entry against the company's stock adjustment account and default cost
    center (using the latest positive SLE valuation rate, with no hardcoded
    price) and re-syncs ``tabBatch.batch_qty`` to the exact SLE total.
"""

from __future__ import annotations

import frappe
from frappe.utils import add_days, flt, getdate

from erpnextkta.overrides.stock_reconciliation import get_sle_batch_warehouse_qty_map
from erpnextkta.patches.v4_22_3 import (
    fix_legacy_sr_sle_actual_qty_and_draft_current_qty as sr_patch,
)
from erpnextkta.patches.v4_22_3.reconcile_batch_qty_and_e49fd430001 import (
    _resolve_accounts,
    _temporarily_enable_batches,
)

RECON_TAG = "[KTA-BATCH-RECON-LEGACY-10040004]"
TARGET_COMPANY = "KTA ENDÜSTRİ SİSTEMLERİ SANAYİ VE TİCARET LİMİTED ŞİRKETİ"
TARGET_ITEM = "10040004"
TARGET_WAREHOUSE = "1509 BOSCH - KTA"
TARGET_BATCH = "LEGACY-10040004"
EXPECTED_DEFICIT = -29.0
TARGET_POSTING_DATE = "2026-12-30"
TARGET_POSTING_TIME = "18:20:00"
EPSILON = 0.0001


def _has_master_records() -> bool:
    """Return True if target company, item, warehouse, and batch records exist."""
    return all(
        frappe.db.exists(doctype, name)
        for doctype, name in (
            ("Company", TARGET_COMPANY),
            ("Item", TARGET_ITEM),
            ("Warehouse", TARGET_WAREHOUSE),
            ("Batch", TARGET_BATCH),
        )
    )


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


def _resolve_valuation_rate(item_code: str, warehouse: str) -> float:
    """Return latest positive SLE valuation_rate for item/warehouse, or 0.0."""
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

    return 0.0


def _submit_receipt_entry(
    posting_date: str,
    valuation_rate: float,
    expense_account: str,
    cost_center: str | None,
) -> str:
    """Insert and submit the Material Receipt clearing the deficit balance."""
    prev_flag = getattr(frappe.flags, "kta_ignore_reco_lock", False)
    try:
        frappe.flags.kta_ignore_reco_lock = True
        with _temporarily_enable_batches((TARGET_BATCH,)):
            se = frappe.get_doc(
                {
                    "doctype": "Stock Entry",
                    "company": TARGET_COMPANY,
                    "stock_entry_type": "Material Receipt",
                    "purpose": "Material Receipt",
                    "posting_date": posting_date,
                    "posting_time": TARGET_POSTING_TIME,
                    "set_posting_time": 1,
                    "remarks": (
                        f"{RECON_TAG} Clear historical negative batch balance for "
                        f"{TARGET_BATCH} in {TARGET_WAREHOUSE}"
                    ),
                    "items": [
                        {
                            "item_code": TARGET_ITEM,
                            "t_warehouse": TARGET_WAREHOUSE,
                            "qty": abs(EXPECTED_DEFICIT),
                            "basic_rate": valuation_rate,
                            "use_serial_batch_fields": 1,
                            "batch_no": TARGET_BATCH,
                            "expense_account": expense_account,
                            "cost_center": cost_center,
                        }
                    ],
                }
            )
            se.insert(ignore_permissions=True)
            se.submit()
    finally:
        if prev_flag:
            frappe.flags.kta_ignore_reco_lock = prev_flag
        else:
            frappe.flags.pop("kta_ignore_reco_lock", None)

    return se.name


def reconcile_legacy_10040004_negative_batch(dry_run: bool = False) -> dict:
    """Clear the historical negative balance for LEGACY-10040004 if still present."""
    if not _has_master_records():
        return {
            "status": "skipped",
            "reason": "missing_master_records",
            "stock_entry": None,
        }

    if _has_existing_reconcile_se():
        return {
            "status": "skipped",
            "reason": "already_reconciled",
            "stock_entry": None,
        }

    qty_map = get_sle_batch_warehouse_qty_map({(TARGET_BATCH, TARGET_WAREHOUSE)})
    balance = flt(qty_map.get((TARGET_BATCH, TARGET_WAREHOUSE), 0.0))
    if abs(balance - EXPECTED_DEFICIT) > EPSILON:
        return {
            "status": "skipped",
            "reason": "balance_mismatch",
            "balance": balance,
            "stock_entry": None,
        }

    expense_account, cost_center = _resolve_accounts(TARGET_COMPANY)
    if not expense_account:
        return {
            "status": "skipped",
            "reason": "missing_adjustment_account",
            "balance": balance,
            "stock_entry": None,
        }

    valuation_rate = _resolve_valuation_rate(TARGET_ITEM, TARGET_WAREHOUSE)
    if valuation_rate <= 0:
        return {
            "status": "skipped",
            "reason": "missing_valuation_rate",
            "balance": balance,
            "stock_entry": None,
        }

    posting_date = _resolve_posting_date(TARGET_COMPANY)
    if dry_run:
        return {
            "status": "dry_run",
            "posting_date": posting_date,
            "posting_time": TARGET_POSTING_TIME,
            "valuation_rate": valuation_rate,
            "balance": balance,
            "stock_entry": None,
        }

    se_name = _submit_receipt_entry(
        posting_date=posting_date,
        valuation_rate=valuation_rate,
        expense_account=expense_account,
        cost_center=cost_center,
    )
    sr_patch._sync_affected_batches({TARGET_BATCH}, dry_run=False)
    return {
        "status": "reconciled",
        "posting_date": posting_date,
        "posting_time": TARGET_POSTING_TIME,
        "valuation_rate": valuation_rate,
        "balance": balance,
        "stock_entry": se_name,
    }


def execute() -> None:
    """Patch entrypoint: reconcile negative balance for LEGACY-10040004."""
    reconcile_legacy_10040004_negative_batch(dry_run=False)
