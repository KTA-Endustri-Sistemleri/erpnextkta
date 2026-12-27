"""Idempotent patch to restore missing KTA Stock Label records for active 7+4 box batches."""

import frappe
from frappe.utils import flt

from erpnextkta.kta_stock.services.relabeling_service import (
    is_standard_kta_box_batch,
    upsert_box_label,
)
from erpnextkta.kta_stock.services.stock_reconciliation_service import (
    _load_multi_warehouse_batch_context,
)

_LABEL_TYPES = ("Depo Giriş Etiketi", "İş Emri Etiketi")
_QTY_EPSILON = 1e-6
_COMMIT_BATCH_SIZE = 200


def _load_existing_label_batches() -> set[str]:
    """Preload all existing batch and sut_barcode keys for active stock label types."""
    rows = frappe.db.sql(
        """
        SELECT batch, sut_barcode
        FROM `tabKTA Stock Label`
        WHERE label_type IN %(label_types)s
        """,
        {"label_types": _LABEL_TYPES},
        as_dict=True,
    )
    existing: set[str] = set()
    for row in rows or []:
        batch_val = str(row.get("batch") or "").strip()
        sut_val = str(row.get("sut_barcode") or "").strip()
        if batch_val:
            existing.add(batch_val)
        if sut_val:
            existing.add(sut_val)
    return existing


def _register_missing_draft_rows(
    rows: list[dict],
    existing_batches: set[str],
    missing_draft_map: dict[str, dict],
) -> None:
    """Filter standard 7+4 batches not yet labeled and deduplicate by batch_no."""
    for row in rows or []:
        batch_no = str(row.get("batch_no") or "").strip()
        item_code = str(row.get("item_code") or "").strip()
        qty = flt(row.get("qty"))
        if not item_code or not batch_no or qty <= _QTY_EPSILON:
            continue
        if not is_standard_kta_box_batch(batch_no):
            continue
        if batch_no in existing_batches or batch_no in missing_draft_map:
            continue
        missing_draft_map[batch_no] = {
            "item_code": item_code,
            "warehouse": row.get("warehouse") or None,
            "qty": qty,
            "sr_name": row.get("sr_name") or None,
            "posting_date": row.get("posting_date") or None,
        }


def _fetch_missing_draft_sr_batches(existing_batches: set[str]) -> dict[str, dict]:
    """Fetch missing 7+4 batches referenced in draft Stock Reconciliation documents."""
    has_sr = frappe.db.table_exists("Stock Reconciliation") and frappe.db.table_exists(
        "Stock Reconciliation Item"
    )
    if not has_sr:
        return {}

    missing_draft_map: dict[str, dict] = {}

    sri_rows = frappe.db.sql(
        """
        SELECT
            sri.item_code AS item_code,
            sri.batch_no AS batch_no,
            sri.warehouse AS warehouse,
            sri.qty AS qty,
            sr.name AS sr_name,
            sr.posting_date AS posting_date
        FROM `tabStock Reconciliation Item` sri
        INNER JOIN `tabStock Reconciliation` sr ON sr.name = sri.parent
        WHERE sr.docstatus = 0
          AND IFNULL(sri.qty, 0) > 0
          AND (sri.serial_and_batch_bundle IS NULL OR sri.serial_and_batch_bundle = '')
          AND IFNULL(sri.batch_no, '') != ''
        ORDER BY sr.creation ASC, sr.name ASC, sri.idx ASC
        """,
        as_dict=True,
    )
    _register_missing_draft_rows(sri_rows, existing_batches, missing_draft_map)

    has_sabb = frappe.db.table_exists(
        "Serial and Batch Bundle"
    ) and frappe.db.table_exists("Serial and Batch Entry")
    if has_sabb:
        sabb_rows = frappe.db.sql(
            """
            SELECT
                sabb.item_code AS item_code,
                sabe.batch_no AS batch_no,
                COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse) AS warehouse,
                sabe.qty AS qty,
                sr.name AS sr_name,
                sr.posting_date AS posting_date
            FROM `tabSerial and Batch Entry` sabe
            INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
            INNER JOIN `tabStock Reconciliation` sr ON sr.name = sabb.voucher_no
            WHERE sabb.voucher_type = 'Stock Reconciliation'
              AND sabb.docstatus = 0
              AND sabb.is_cancelled = 0
              AND sr.docstatus = 0
              AND sabe.is_outward = 0
              AND IFNULL(sabe.qty, 0) > 0
              AND IFNULL(sabe.batch_no, '') != ''
            ORDER BY sr.creation ASC, sr.name ASC, sabb.creation ASC, sabe.idx ASC
            """,
            as_dict=True,
        )
        _register_missing_draft_rows(sabb_rows, existing_batches, missing_draft_map)

    return missing_draft_map


def _restore_draft_sr_labels(existing_batches: set[str]) -> tuple[int, int]:
    """Restore missing box labels for draft Stock Reconciliation batches."""
    missing_draft_map = _fetch_missing_draft_sr_batches(existing_batches)
    if not missing_draft_map:
        return 0, 0

    multi_wh_map = (
        _load_multi_warehouse_batch_context(list(missing_draft_map.keys())) or {}
    )
    restored = 0
    errors = 0

    for batch_no, row_info in missing_draft_map.items():
        if batch_no in existing_batches:
            continue
        multi_info = multi_wh_map.get(batch_no) or {}
        if multi_info.get("is_multi_warehouse"):
            qty_to_save = flt(multi_info.get("total_batch_qty"))
        else:
            qty_to_save = flt(row_info.get("qty"))

        try:
            upsert_box_label(
                item_code=row_info["item_code"],
                batch_no=batch_no,
                qty=qty_to_save,
                target_warehouse=row_info.get("warehouse"),
                reference_doctype="Stock Reconciliation",
                reference_name=row_info.get("sr_name"),
                posting_date=row_info.get("posting_date"),
                fallback_ref="SAYIM",
            )
            existing_batches.add(batch_no)
            restored += 1
            if not frappe.flags.in_test and restored % _COMMIT_BATCH_SIZE == 0:
                frappe.db.commit()
        except Exception:  # noqa: BLE001
            frappe.log_error(
                title=f"Restore Stock Label Error (Draft SR): {batch_no}",
                message=frappe.get_traceback(),
            )
            errors += 1

    return restored, errors


def _accumulate_ledger_rows(
    rows: list[dict],
    existing_batches: set[str],
    ledger_map: dict[tuple[str, str], dict[str, float]],
) -> None:
    """Aggregate warehouse quantities per (item_code, batch_no) for missing 7+4 batches."""
    for row in rows or []:
        item_code = str(row.get("item_code") or "").strip()
        batch_no = str(row.get("batch_no") or "").strip()
        warehouse = str(row.get("warehouse") or "").strip()
        if not item_code or not batch_no or not warehouse:
            continue
        if not is_standard_kta_box_batch(batch_no):
            continue
        if batch_no in existing_batches:
            continue
        key = (item_code, batch_no)
        wh_qtys = ledger_map.setdefault(key, {})
        wh_qtys[warehouse] = flt(wh_qtys.get(warehouse, 0.0)) + flt(row.get("qty"))


def _fetch_positive_ledger_batches(
    existing_batches: set[str],
) -> dict[tuple[str, str], dict[str, float]]:
    """Collect per-warehouse net balances from SLE and submitted SABB/SBE entries."""
    ledger_map: dict[tuple[str, str], dict[str, float]] = {}

    if frappe.db.table_exists("Stock Ledger Entry"):
        sle_rows = frappe.db.sql(
            """
            SELECT
                item_code,
                batch_no,
                warehouse,
                SUM(actual_qty) AS qty
            FROM `tabStock Ledger Entry`
            WHERE is_cancelled = 0
              AND (serial_and_batch_bundle IS NULL OR serial_and_batch_bundle = '')
              AND IFNULL(batch_no, '') != ''
              AND IFNULL(warehouse, '') != ''
            GROUP BY item_code, batch_no, warehouse
            """,
            as_dict=True,
        )
        _accumulate_ledger_rows(sle_rows, existing_batches, ledger_map)

    has_sabb = frappe.db.table_exists(
        "Serial and Batch Bundle"
    ) and frappe.db.table_exists("Serial and Batch Entry")
    if has_sabb:
        sbe_rows = frappe.db.sql(
            """
            SELECT
                sabb.item_code AS item_code,
                sabe.batch_no AS batch_no,
                COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse) AS warehouse,
                SUM(sabe.qty) AS qty
            FROM `tabSerial and Batch Entry` sabe
            INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
            WHERE sabb.docstatus = 1
              AND sabb.is_cancelled = 0
              AND IFNULL(sabe.batch_no, '') != ''
              AND COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse) IS NOT NULL
              AND COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse) != ''
            GROUP BY
                sabb.item_code,
                sabe.batch_no,
                COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse)
            """,
            as_dict=True,
        )
        _accumulate_ledger_rows(sbe_rows, existing_batches, ledger_map)

    return ledger_map


def _restore_ledger_labels(existing_batches: set[str]) -> tuple[int, int]:
    """Restore missing box labels for active positive stock ledger balances."""
    ledger_map = _fetch_positive_ledger_batches(existing_batches)
    restored = 0
    errors = 0

    for (item_code, batch_no), wh_qtys in ledger_map.items():
        if batch_no in existing_batches:
            continue
        positive_wh_qtys = {
            wh: flt(qty) for wh, qty in wh_qtys.items() if flt(qty) > _QTY_EPSILON
        }
        total_qty = flt(sum(positive_wh_qtys.values()))
        if total_qty <= _QTY_EPSILON or not positive_wh_qtys:
            continue

        best_wh = max(positive_wh_qtys.items(), key=lambda kv: kv[1])[0]
        try:
            upsert_box_label(
                item_code=item_code,
                batch_no=batch_no,
                qty=flt(total_qty),
                target_warehouse=best_wh,
                fallback_ref="SAYIM",
            )
            existing_batches.add(batch_no)
            restored += 1
            if not frappe.flags.in_test and restored % _COMMIT_BATCH_SIZE == 0:
                frappe.db.commit()
        except Exception:  # noqa: BLE001
            frappe.log_error(
                title=f"Restore Stock Label Error (Ledger): {batch_no}",
                message=frappe.get_traceback(),
            )
            errors += 1

    return restored, errors


def execute() -> dict:
    """Restore missing Depo Giriş / İş Emri Etiketi records without printing or enqueueing."""
    if not frappe.db.table_exists("KTA Stock Label"):
        return {"draft_sr_restored": 0, "ledger_restored": 0, "errors": 0}

    existing_batches = _load_existing_label_batches()
    draft_sr_restored, draft_errors = _restore_draft_sr_labels(existing_batches)
    ledger_restored, ledger_errors = _restore_ledger_labels(existing_batches)

    if not frappe.flags.in_test and (draft_sr_restored or ledger_restored):
        frappe.db.commit()

    return {
        "draft_sr_restored": draft_sr_restored,
        "ledger_restored": ledger_restored,
        "errors": draft_errors + ledger_errors,
    }
