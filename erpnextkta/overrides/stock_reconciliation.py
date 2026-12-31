from __future__ import annotations

import frappe
from erpnext.stock.doctype.stock_reconciliation.stock_reconciliation import (
    StockReconciliation as CoreStockReconciliation,
)
from frappe.utils import cint, flt


def build_posting_datetime(posting_date, posting_time):
    """Combine posting_date and posting_time using ERPNext's SBB helper."""
    from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import (
        combine_datetime,
    )

    return combine_datetime(posting_date, posting_time or "23:59:59")


def get_sle_batch_warehouse_qty_map(
    pairs: set[tuple[str, str]],
    posting_datetime=None,
    exclude_voucher_no: str | None = None,
) -> dict[tuple[str, str], float]:
    """Return exact non-cancelled SLE-backed qty per (batch_no, warehouse) pair.

    Excludes non-SLE Serial and Batch Bundle rows (such as Pick Lists).
    """
    if not pairs:
        return {}

    batches = tuple(sorted({b for b, _ in pairs if b}))
    warehouses = tuple(sorted({w for _, w in pairs if w}))
    if not batches or not warehouses:
        return {}

    params: dict = {"batches": batches, "warehouses": warehouses}
    extra_filters = ""
    if posting_datetime is not None:
        extra_filters += "\n              AND sle.posting_datetime <= %(pdt)s"
        params["pdt"] = posting_datetime
    if exclude_voucher_no:
        extra_filters += "\n              AND sle.voucher_no != %(exclude_voucher)s"
        params["exclude_voucher"] = exclude_voucher_no

    rows = frappe.db.sql(
        f"""
        SELECT batch_no, warehouse, COALESCE(SUM(qty), 0) AS true_qty
        FROM (
            SELECT
                sbe.batch_no AS batch_no,
                sle.warehouse AS warehouse,
                COALESCE(sbe.qty, 0) AS qty
            FROM `tabSerial and Batch Entry` sbe
            INNER JOIN `tabStock Ledger Entry` sle
                ON sle.serial_and_batch_bundle = sbe.parent
            WHERE sle.is_cancelled = 0
              AND sle.serial_and_batch_bundle IS NOT NULL
              AND sle.serial_and_batch_bundle != ''
              AND sbe.batch_no IN %(batches)s
              AND sle.warehouse IN %(warehouses)s
              {extra_filters}

            UNION ALL

            SELECT
                sle.batch_no AS batch_no,
                sle.warehouse AS warehouse,
                COALESCE(sle.actual_qty, 0) AS qty
            FROM `tabStock Ledger Entry` sle
            WHERE sle.is_cancelled = 0
              AND sle.batch_no IN %(batches)s
              AND sle.warehouse IN %(warehouses)s
              AND (
                  sle.serial_and_batch_bundle IS NULL
                  OR sle.serial_and_batch_bundle = ''
              )
              {extra_filters}
        ) t
        GROUP BY batch_no, warehouse
        """,
        params,
    )
    return {
        (row[0], row[1]): flt(row[2])
        for row in (rows or [])
        if (row[0], row[1]) in pairs
    }


class StockReconciliation(CoreStockReconciliation):
    """
    Keep reconciliation rows intact even on submit and handle cleanup on cancel/trash.
    """

    def validate(self):
        self._refresh_stale_batch_current_qty()
        super().validate()

    def _refresh_stale_batch_current_qty(self):
        """Refresh stale current_qty on legacy batch rows from exact SLE totals."""
        if (
            cint(self.docstatus) == 2
            or self.purpose == "Opening Stock"
            or not self.posting_date
        ):
            return

        eligible_rows = [
            d
            for d in (getattr(self, "items", []) or [])
            if cint(d.get("use_serial_batch_fields")) == 1
            and d.get("batch_no")
            and d.get("warehouse")
            and not d.get("current_serial_and_batch_bundle")
        ]
        if not eligible_rows:
            return

        pairs = {(d.batch_no, d.warehouse) for d in eligible_rows}
        posting_datetime = build_posting_datetime(self.posting_date, self.posting_time)
        qty_map = get_sle_batch_warehouse_qty_map(
            pairs,
            posting_datetime=posting_datetime,
            exclude_voucher_no=self.name,
        )
        for d in eligible_rows:
            actual_qty = flt(qty_map.get((d.batch_no, d.warehouse), 0.0))
            if abs(flt(d.get("current_qty")) - actual_qty) > 1e-6:
                d.current_qty = actual_qty

    def remove_items_with_no_change(self):
        # NO-OP: never drop unchanged rows
        return

    def on_cancel(self):
        super().on_cancel()
        self._cleanup_associated_labels_and_batches(delete_batches=False)

    def on_trash(self):
        self._cleanup_associated_labels_and_batches(delete_batches=True)
        super().on_trash()

    def _cleanup_associated_labels_and_batches(self, delete_batches: bool = False):
        # 1. Reference ile bağlı KTA Stock Label ve KTA Print Log kayıtlarını temizle
        label_names = frappe.get_all(
            "KTA Stock Label",
            filters={
                "reference_doctype": "Stock Reconciliation",
                "reference_name": self.name,
            },
            pluck="name",
        )
        if label_names:
            from erpnextkta.kta_stock.services.relabeling_service import (
                delete_labels_with_print_logs,
            )

            delete_labels_with_print_logs(label_names)

        # 2. Partileri topla ve kontrol et
        touched_pairs = set()
        batches_to_check = set()
        for item in getattr(self, "items", []) or []:
            item_code = getattr(item, "item_code", None)
            batch_no = getattr(item, "batch_no", None)
            if item_code and batch_no:
                touched_pairs.add((item_code, batch_no))
                batches_to_check.add(batch_no)

        for batch_name in batches_to_check:
            if not frappe.db.exists("Batch", batch_name):
                continue

            batch_meta = frappe.db.get_value(
                "Batch",
                batch_name,
                ["reference_doctype", "reference_name"],
                as_dict=True,
            )
            if not batch_meta:
                continue

            created_in_sr = (
                batch_meta.get("reference_doctype") == "Stock Reconciliation"
                and batch_meta.get("reference_name") == self.name
            )

            sle_qty = flt(
                frappe.db.sql(
                    """
                    SELECT SUM(actual_qty)
                    FROM `tabStock Ledger Entry`
                    WHERE docstatus = 1 AND is_cancelled = 0 AND batch_no = %s
                    """,
                    (batch_name,),
                )[0][0]
                or 0
            )
            is_zero_balance = abs(sle_qty) < 1e-6

            if created_in_sr and is_zero_balance:
                if delete_batches:
                    sle_count = frappe.db.count(
                        "Stock Ledger Entry", {"batch_no": batch_name}
                    )
                    deleted = False
                    if sle_count == 0:
                        try:
                            frappe.delete_doc(
                                "Batch",
                                batch_name,
                                ignore_permissions=True,
                                force=True,
                            )
                            deleted = True
                        except Exception:  # noqa: BLE001
                            deleted = False
                    if not deleted:
                        frappe.db.set_value(
                            "Batch",
                            batch_name,
                            {"batch_qty": 0, "disabled": 1},
                            update_modified=False,
                        )
                else:
                    frappe.db.set_value(
                        "Batch",
                        batch_name,
                        {"batch_qty": 0, "disabled": 1},
                        update_modified=False,
                    )

        # 3. Sıfır bakiyeli etiketleri temizle
        if touched_pairs:
            from erpnextkta.kta_stock.label_manager import LabelPrinter

            LabelPrinter.clear_empty_labels(pairs=list(touched_pairs))
