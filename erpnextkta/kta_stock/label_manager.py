import frappe
from frappe import _
from frappe.utils import flt
from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinterManager

from erpnextkta.kta_stock.batch_manager import BatchSplitManager
from erpnextkta.kta_stock.services.relabeling_service import (
    delete_labels_with_print_logs,
    extract_base_lot,
    upsert_box_label,
)

ENQUEUE_PRINT_QUEUE = "short"
ENQUEUE_PRINT_CHUNK_SIZE = 50
ENQUEUE_PRINT_JOB_TIMEOUT = 240
ENQUEUE_ORDERED_BULK_LONG_QUEUE = "long"
ENQUEUE_ORDERED_BULK_MAX_TIMEOUT = 1800
PURCHASE_RECEIPT_TEMPLATE = "Purchase Receipt"
STOCK_RECONCILIATION_TEMPLATE = "Stock Reconciliation"
STOCK_TRANSFER_TEMPLATE = "Stock Transfer"


def _resolve_transfer_source_display(
    data,
    *,
    source_name: str | None = None,
    force_source_ref: bool = False,
) -> str:
    src_wh = (data.get("source_warehouse") or "").strip()
    dst_wh = (data.get("target_warehouse") or "").strip()
    doc_ref = (source_name or data.get("reference_name") or "").strip()
    if not force_source_ref and src_wh and src_wh != dst_wh:
        return src_wh
    return doc_ref or src_wh


def _resolve_label_template(
    data,
    template_override: str | None = None,
    *,
    source_doctype: str | None = None,
    has_pr_template: bool | None = None,
    has_sr_template: bool | None = None,
    has_st_template: bool | None = None,
) -> str:
    label_type = data.get("label_type") or "Depo Giriş Etiketi"
    if label_type == "İş Emri Etiketi":
        return "İş Emri Etiketi"

    if template_override:
        if template_override == STOCK_TRANSFER_TEMPLATE:
            if has_st_template is None:
                has_st_template = bool(
                    frappe.db.exists("KTA Zebra Templates", STOCK_TRANSFER_TEMPLATE)
                )
            return STOCK_TRANSFER_TEMPLATE if has_st_template else label_type
        return template_override

    if label_type != "Depo Giriş Etiketi":
        return label_type

    effective_ref_dt = source_doctype or data.get("reference_doctype")
    if effective_ref_dt == "Stock Reconciliation":
        if has_sr_template is None:
            has_sr_template = bool(
                frappe.db.exists("KTA Zebra Templates", STOCK_RECONCILIATION_TEMPLATE)
            )
        if has_sr_template:
            return STOCK_RECONCILIATION_TEMPLATE

    if effective_ref_dt == "Purchase Receipt":
        if has_pr_template is None:
            has_pr_template = bool(
                frappe.db.exists("KTA Zebra Templates", PURCHASE_RECEIPT_TEMPLATE)
            )
        if has_pr_template:
            return PURCHASE_RECEIPT_TEMPLATE

    if effective_ref_dt == "Stock Entry":
        if has_st_template is None:
            has_st_template = bool(
                frappe.db.exists("KTA Zebra Templates", STOCK_TRANSFER_TEMPLATE)
            )
        if has_st_template:
            return STOCK_TRANSFER_TEMPLATE

    return label_type


def _get_draft_protected_batches(distinct_batches: list[str]) -> set[str]:
    """Return batch numbers referenced in positive Draft SR/SE/PR items or Draft SABB entries."""
    unique_batches = [b for b in dict.fromkeys(distinct_batches or []) if b]
    if not unique_batches:
        return set()

    has_sabb = frappe.db.table_exists(
        "Serial and Batch Bundle"
    ) and frappe.db.table_exists("Serial and Batch Entry")
    has_sr = frappe.db.table_exists("Stock Reconciliation") and frappe.db.table_exists(
        "Stock Reconciliation Item"
    )
    has_se = frappe.db.table_exists("Stock Entry") and frappe.db.table_exists(
        "Stock Entry Detail"
    )
    has_pr = frappe.db.table_exists("Purchase Receipt") and frappe.db.table_exists(
        "Purchase Receipt Item"
    )

    protected: set[str] = set()
    chunk_size = 2000

    for idx in range(0, len(unique_batches), chunk_size):
        batch_chunk = tuple(unique_batches[idx : idx + chunk_size])
        params = {"batches": batch_chunk}

        if has_sr:
            sr_rows = frappe.db.sql(
                """
                SELECT DISTINCT sri.batch_no AS batch_no
                FROM `tabStock Reconciliation Item` sri
                INNER JOIN `tabStock Reconciliation` sr ON sr.name = sri.parent
                WHERE sr.docstatus = 0
                  AND sri.batch_no IN %(batches)s
                  AND IFNULL(sri.qty, 0) > 0
                """,
                params,
                as_dict=True,
            )
            protected.update(r.batch_no for r in (sr_rows or []) if r.get("batch_no"))

        if has_sabb:
            sr_bundle_rows = frappe.db.sql(
                """
                SELECT DISTINCT sabe.batch_no AS batch_no
                FROM `tabSerial and Batch Entry` sabe
                INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
                WHERE sabb.voucher_type = 'Stock Reconciliation'
                  AND sabb.docstatus = 0
                  AND sabb.is_cancelled = 0
                  AND sabe.is_outward = 0
                  AND IFNULL(sabe.qty, 0) > 0
                  AND sabe.batch_no IN %(batches)s
                """,
                params,
                as_dict=True,
            )
            protected.update(
                r.batch_no for r in (sr_bundle_rows or []) if r.get("batch_no")
            )

        if has_se:
            se_rows = frappe.db.sql(
                """
                SELECT DISTINCT sed.batch_no AS batch_no
                FROM `tabStock Entry Detail` sed
                INNER JOIN `tabStock Entry` se ON se.name = sed.parent
                WHERE se.docstatus = 0
                  AND sed.batch_no IN %(batches)s
                  AND IFNULL(sed.qty, 0) > 0
                """,
                params,
                as_dict=True,
            )
            protected.update(r.batch_no for r in (se_rows or []) if r.get("batch_no"))

        if has_sabb:
            se_bundle_rows = frappe.db.sql(
                """
                SELECT DISTINCT sabe.batch_no AS batch_no
                FROM `tabSerial and Batch Entry` sabe
                INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
                WHERE sabb.voucher_type = 'Stock Entry'
                  AND sabb.docstatus = 0
                  AND sabb.is_cancelled = 0
                  AND sabe.batch_no IN %(batches)s
                """,
                params,
                as_dict=True,
            )
            protected.update(
                r.batch_no for r in (se_bundle_rows or []) if r.get("batch_no")
            )

        if has_pr:
            pr_rows = frappe.db.sql(
                """
                SELECT DISTINCT pri.batch_no AS batch_no
                FROM `tabPurchase Receipt Item` pri
                INNER JOIN `tabPurchase Receipt` pr ON pr.name = pri.parent
                WHERE pr.docstatus = 0
                  AND pri.batch_no IN %(batches)s
                  AND IFNULL(pri.qty, 0) > 0
                """,
                params,
                as_dict=True,
            )
            protected.update(r.batch_no for r in (pr_rows or []) if r.get("batch_no"))

        if has_sabb:
            pr_bundle_rows = frappe.db.sql(
                """
                SELECT DISTINCT sabe.batch_no AS batch_no
                FROM `tabSerial and Batch Entry` sabe
                INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
                WHERE sabb.voucher_type = 'Purchase Receipt'
                  AND sabb.docstatus = 0
                  AND sabb.is_cancelled = 0
                  AND sabe.batch_no IN %(batches)s
                """,
                params,
                as_dict=True,
            )
            protected.update(
                r.batch_no for r in (pr_bundle_rows or []) if r.get("batch_no")
            )

    return protected


def _parse_optional_override_dict(
    raw_value: dict | str | None, *, cast_float: bool = False
) -> dict:
    if not raw_value:
        return {}
    if isinstance(raw_value, str):
        import json

        parsed = json.loads(raw_value) if raw_value.strip() else {}
    else:
        parsed = raw_value
    if not isinstance(parsed, dict):
        return {}

    result: dict = {}
    for key, val in parsed.items():
        if key is None or val is None:
            continue
        str_key = str(key).strip()
        if not str_key:
            continue
        if cast_float:
            result[str_key] = flt(val)
        else:
            str_val = str(val).strip()
            if str_val:
                result[str_key] = str_val
    return result


class LabelPrinter:
    @staticmethod
    def print_pr_labels(gr_number=None, label=None, q_ref=None, label_type=None):
        if not gr_number and not label and not q_ref:
            frappe.msgprint(_("gr_number, label veya q_ref sağlanmalıdır."))
            return

        query_filter = {"do_not_split": 0}
        if label_type:
            query_filter["label_type"] = label_type
        else:
            query_filter["label_type"] = "Depo Giriş Etiketi"
        if gr_number:
            query_filter["reference_name"] = gr_number
        elif label:
            query_filter["name"] = label
        elif q_ref:
            query_filter["quality_ref"] = q_ref

        label_names = frappe.get_all(
            "KTA Stock Label",
            filters=query_filter,
            pluck="name",
            order_by="creation asc",
        )
        if not label_names:
            return

        _print_pr_labels_by_names(label_names, user=frappe.session.user)

    @staticmethod
    def print_split_pr_labels(label=None):
        if not label:
            frappe.msgprint(_("Etiket (label) sağlanmalıdır."))
            return

        split_query_filter = {"parent": label}
        splits = frappe.get_all(
            doctype="KTA Stock Label Split",
            filters=split_query_filter,
            fields=["idx", "qty"],
        )

        query_filter = {"do_not_split": 1, "name": label}
        label_data = frappe.db.get_value(
            doctype="KTA Stock Label",
            filters=query_filter,
            fieldname=[
                "name",
                "item_code",
                "item_name",
                "item_group",
                "qty",
                "uom",
                "supplier_delivery_note",
                "batch",
                "sut_barcode",
                "gr_posting_date",
                "quality_ref",
                "reference_doctype",
                "reference_name",
                "label_type",
                "source_warehouse",
                "target_warehouse",
                "work_order",
            ],
            as_dict=True,
        )
        if not label_data:
            return

        zebra_printer = ZebraPrinterManager.get_printer_for_user()
        if not zebra_printer:
            ZebraPrinterManager.create_print_log(
                label_doctype="KTA Stock Label",
                label_name=label,
                printer=None,
                status="Failed",
                zpl=None,
                error=_("Kullanıcı için varsayılan yazıcı bulunamadı"),
            )
            return

        label_data.gr_number = label_data.reference_name
        label_data.gr_source_warehouse = label_data.source_warehouse
        label_data.to_warehouse = label_data.target_warehouse
        label_data.material_number = label_data.item_code
        label_data.material_description = label_data.item_name
        label_data.stock_uom = label_data.uom
        label_data.batch_no = label_data.batch
        label_data.sut_no = label_data.sut_barcode
        if not (
            label_data.get("supplier_delivery_note") or ""
        ).strip() and label_data.get("reference_name"):
            label_data.supplier_delivery_note = label_data.reference_name
        label_data.print_date = frappe.utils.nowdate()
        base_batch = (
            label_data.batch[:7]
            if label_data.batch and len(label_data.batch) > 7
            else label_data.batch
        )
        resolved_template = _resolve_label_template(label_data)
        zpl_batch = []
        for split in splits:
            label_data.qty = ZebraPrinterManager.format_qty(split.qty)
            label_data.batch = base_batch
            label_data.sut_barcode = f"{base_batch}{split.idx:04d}"
            formatted_data = ZebraPrinterManager.format_data(
                resolved_template, label_data
            )
            zpl_batch.append(formatted_data)

        if not zpl_batch:
            return

        lbl_names = [label_data.name] * len(splits)
        _send_zpl_batch_and_record_metrics(
            zebra_printer,
            zpl_batch,
            lbl_names,
            metric_label_names=[label],
            user=frappe.session.user,
        )

    @staticmethod
    def get_details_of_wo_for_label(work_order):
        work_order_doc = frappe.get_doc("Work Order", work_order)
        bom_doc = frappe.get_doc("BOM", work_order_doc.bom_no)

        material_index = "-"
        meta = frappe.get_meta("BOM")
        if meta.has_field("custom_musteri_indeksi_no"):
            material_index = bom_doc.get("custom_musteri_indeksi_no")

        musteri_paketleme_miktari = frappe.db.get_value(
            doctype="Item Customer Detail",
            filters={
                "parent": work_order_doc.production_item,
                "parenttype": "Item",
                "parentfield": "customer_items",
            },
            fieldname=[
                "max(custom_musteri_paketleme_miktari) as musteri_paketleme_miktari"
            ],
        )

        paket_miktari = flt(musteri_paketleme_miktari or 0)

        return {
            "work_order": work_order_doc.name,
            "description": work_order_doc.description,
            "stock_uom": work_order_doc.stock_uom,
            "production_item": work_order_doc.production_item,
            "material_index": material_index,
            "musteri_paketleme_miktari": paket_miktari,
        }

    @staticmethod
    def _create_and_send_wo_label(
        work_order_details,
        stock_entry_name,
        stock_entry_doc,
        destination_warehouse,
        base_batch_no,
        pack_qty,
        sut_code,
        zebra_printer,
        label_template,
        *,
        zpl_collector: list[tuple[str, str]] | None = None,
    ):
        data_name = frappe.db.get_value(
            "KTA Stock Label",
            {
                "reference_doctype": "Stock Entry",
                "reference_name": stock_entry_name,
                "sut_barcode": sut_code,
                "label_type": label_template,
            },
            "name",
        )
        if data_name:
            data = frappe.get_doc("KTA Stock Label", data_name)
        else:
            data = frappe.get_doc(
                {
                    "doctype": "KTA Stock Label",
                    "label_type": label_template,
                    "reference_doctype": "Stock Entry",
                    "reference_name": stock_entry_name,
                    "item_code": work_order_details.get("production_item"),
                    "item_name": work_order_details.get("description"),
                    "material_index": work_order_details.get("material_index"),
                    "gr_posting_date": stock_entry_doc.get("posting_date"),
                    "source_warehouse": None,
                    "target_warehouse": destination_warehouse,
                    "uom": work_order_details.get("stock_uom"),
                    "batch": base_batch_no,
                    "qty": pack_qty,
                    "sut_barcode": sut_code,
                    "work_order": work_order_details.get("work_order"),
                    "print_count": 0,
                }
            )
            data.insert(ignore_permissions=True)

        data.material_number = data.item_code
        data.material_description = data.item_name
        data.work_order = work_order_details.get("work_order")
        data.gr_number = stock_entry_name
        data.gr_source_warehouse = stock_entry_name
        data.to_warehouse = data.target_warehouse
        data.stock_uom = data.uom
        data.batch_no = data.batch
        data.sut_no = data.sut_barcode
        data.print_date = frappe.utils.nowdate()
        data.qty = ZebraPrinterManager.format_qty(data.qty)

        formatted_data = ZebraPrinterManager.format_data(
            data.label_type or label_template, data
        )
        if zpl_collector is not None:
            zpl_collector.append((data.name, formatted_data))
        else:
            _send_zpl_batch_and_record_metrics(
                zebra_printer, [formatted_data], [data.name]
            )

    @staticmethod
    def _print_batch_entries(
        batch_entries,
        work_order_details,
        stock_entry_name,
        stock_entry_doc,
        destination_warehouse,
        base_batch_no,
        zebra_printer,
        label_template,
        *,
        zpl_collector: list[tuple[str, str]] | None = None,
    ):
        extra_kwargs = (
            {"zpl_collector": zpl_collector} if zpl_collector is not None else {}
        )
        for entry in batch_entries:
            LabelPrinter._create_and_send_wo_label(
                work_order_details,
                stock_entry_name,
                stock_entry_doc,
                destination_warehouse,
                base_batch_no,
                entry.get("qty"),
                entry.get("batch_no"),
                zebra_printer,
                label_template,
                **extra_kwargs,
            )

    @staticmethod
    def _print_calculated_packs(
        stock_entry_detail_doc,
        work_order_details,
        stock_entry_name,
        stock_entry_doc,
        destination_warehouse,
        base_batch_no,
        zebra_printer,
        label_template,
        *,
        zpl_collector: list[tuple[str, str]] | None = None,
    ):
        entry_qty = flt(stock_entry_detail_doc.qty)
        musteri_paketleme_miktari = flt(
            work_order_details.get("musteri_paketleme_miktari") or 0
        )

        if musteri_paketleme_miktari <= 0:
            musteri_paketleme_miktari = entry_qty

        num_packs = frappe.cint(entry_qty // musteri_paketleme_miktari)
        remainder_qty = entry_qty % musteri_paketleme_miktari
        extra_kwargs = (
            {"zpl_collector": zpl_collector} if zpl_collector is not None else {}
        )

        if num_packs >= 1:
            for pack in range(1, num_packs + 1):
                LabelPrinter._create_and_send_wo_label(
                    work_order_details,
                    stock_entry_name,
                    stock_entry_doc,
                    destination_warehouse,
                    base_batch_no,
                    musteri_paketleme_miktari,
                    f"{base_batch_no}{pack:04d}",
                    zebra_printer,
                    label_template,
                    **extra_kwargs,
                )

        if remainder_qty > 0:
            LabelPrinter._create_and_send_wo_label(
                work_order_details,
                stock_entry_name,
                stock_entry_doc,
                destination_warehouse,
                base_batch_no,
                remainder_qty,
                f"{base_batch_no}{num_packs + 1:04d}",
                zebra_printer,
                label_template,
                **extra_kwargs,
            )

    @staticmethod
    def print_wo_label(work_order_details, stock_entry, template=None):
        stock_entry_name = stock_entry
        label_template = template or "İş Emri Etiketi"
        stock_entry_detail = frappe.get_all(
            doctype="Stock Entry Detail",
            filters={
                "parent": stock_entry_name,
                "parenttype": "Stock Entry",
                "parentfield": "items",
                "item_code": work_order_details.get("production_item"),
                "is_finished_item": 1,
                "docstatus": 1,
                "t_warehouse": ["is", "set"],
            },
            fields=["name"],
            as_list=True,
        )

        if len(stock_entry_detail) > 1:
            frappe.throw(
                _("Stok Girişi için birden fazla Giriş Türü İşlem bulundu: {0}").format(
                    stock_entry_name
                )
            )
            return
        if not stock_entry_detail:
            return

        stock_entry_detail_doc = frappe.get_doc(
            "Stock Entry Detail", stock_entry_detail[0]
        )
        stock_entry_doc = frappe.get_doc("Stock Entry", stock_entry_name)

        destination_warehouse = stock_entry_doc.get(
            "to_warehouse"
        ) or stock_entry_detail_doc.get("t_warehouse")

        batch_no = None
        if stock_entry_detail_doc.get("serial_and_batch_bundle"):
            batch_no = frappe.db.get_value(
                "Serial and Batch Entry",
                filters={
                    "parent": stock_entry_detail_doc.serial_and_batch_bundle,
                    "parenttype": "Serial and Batch Bundle",
                    "parentfield": "entries",
                    "is_outward": 0,
                    "warehouse": stock_entry_detail_doc.t_warehouse,
                    "batch_no": ["is", "set"],
                    "docstatus": 1,
                },
                fieldname="batch_no",
            )

        base_batch_no = (
            BatchSplitManager.get_base_batch_from_work_order(
                work_order_details.get("work_order")
            )
            or batch_no
        )
        zebra_printer = ZebraPrinterManager.get_printer_for_user()
        if not zebra_printer:
            ZebraPrinterManager.create_print_log(
                label_doctype="KTA Stock Label",
                label_name=stock_entry_name,
                printer=None,
                status="Failed",
                zpl=None,
                error=_("Kullanıcı için varsayılan yazıcı bulunamadı"),
            )
            return

        batch_entries = []
        if stock_entry_detail_doc.get("serial_and_batch_bundle"):
            batch_entries = frappe.get_all(
                "Serial and Batch Entry",
                filters={
                    "parent": stock_entry_detail_doc.serial_and_batch_bundle,
                    "parenttype": "Serial and Batch Bundle",
                    "parentfield": "entries",
                    "is_outward": 0,
                    "docstatus": 1,
                    "warehouse": stock_entry_detail_doc.t_warehouse,
                    "qty": [">", 0],
                },
                fields=["batch_no", "qty"],
                order_by="idx asc",
            )

        zpl_collector: list[tuple[str, str]] = []
        if batch_entries:
            LabelPrinter._print_batch_entries(
                batch_entries,
                work_order_details,
                stock_entry_name,
                stock_entry_doc,
                destination_warehouse,
                base_batch_no,
                zebra_printer,
                label_template,
                zpl_collector=zpl_collector,
            )
        else:
            LabelPrinter._print_calculated_packs(
                stock_entry_detail_doc,
                work_order_details,
                stock_entry_name,
                stock_entry_doc,
                destination_warehouse,
                base_batch_no,
                zebra_printer,
                label_template,
                zpl_collector=zpl_collector,
            )

        if zpl_collector:
            _send_zpl_batch_and_record_metrics(
                zebra_printer,
                [zpl for _, zpl in zpl_collector],
                [name for name, _ in zpl_collector],
            )

    @staticmethod
    def create_depo_label(row, batch_no, qty, sut_code, q_ref):
        existing = frappe.db.get_value(
            "KTA Stock Label",
            {
                "reference_name": row.parent,
                "sut_barcode": sut_code,
                "label_type": "Depo Giriş Etiketi",
            },
            "name",
        )
        if existing:
            return existing

        purchase_receipt = frappe.get_cached_doc("Purchase Receipt", row.parent)
        etiket_item_group = frappe.db.get_value("Item", row.item_code, "item_group")
        supplier_delivery_note = (
            purchase_receipt.get("supplier_delivery_note") or ""
        ).strip() or row.parent
        target_warehouse = (
            row.get("warehouse")
            if hasattr(row, "get")
            else getattr(row, "warehouse", None)
        ) or purchase_receipt.get("set_warehouse")

        etiket = frappe.get_doc(
            {
                "doctype": "KTA Stock Label",
                "label_type": "Depo Giriş Etiketi",
                "reference_doctype": "Purchase Receipt",
                "reference_name": row.parent,
                "supplier_delivery_note": supplier_delivery_note,
                "target_warehouse": target_warehouse,
                "qty": qty,
                "uom": row.stock_uom,
                "batch": batch_no,
                "gr_posting_date": purchase_receipt.get("posting_date"),
                "item_code": row.item_code,
                "sut_barcode": sut_code,
                "item_name": row.item_name,
                "item_group": etiket_item_group,
                "quality_ref": q_ref,
                "do_not_split": row.custom_do_not_split,
            }
        )
        etiket.insert(ignore_permissions=True)
        return etiket.name

    @staticmethod
    def clear_empty_labels(pairs: list[tuple[str, str]] | None = None):
        params: dict = {}
        pair_filter = ""
        valid_pair_set: set[tuple[str, str]] | None = None

        if pairs is not None:
            valid_pairs = [(ic, bn) for ic, bn in pairs if ic and bn]
            if not valid_pairs:
                return frappe.utils.nowdate()
            valid_pair_set = set(valid_pairs)
            params["items"] = tuple({ic for ic, _ in valid_pairs})
            params["batches"] = tuple({bn for _, bn in valid_pairs})
            pair_filter = (
                "AND item_code IN %(items)s "
                "AND (batch IN %(batches)s OR sut_barcode IN %(batches)s)"
            )

        candidates = frappe.db.sql(
            f"""
            SELECT name, item_code, batch, sut_barcode, label_type
            FROM `tabKTA Stock Label`
            WHERE label_type IN ('Depo Giriş Etiketi', 'İş Emri Etiketi')
              AND IFNULL(item_code, '') != ''
              AND (IFNULL(batch, '') != '' OR IFNULL(sut_barcode, '') != '')
              {pair_filter}
            """,
            params,
            as_dict=True,
        )
        if valid_pair_set is not None:
            candidates = [
                c
                for c in candidates
                if (c.batch and (c.item_code, c.batch) in valid_pair_set)
                or (c.sut_barcode and (c.item_code, c.sut_barcode) in valid_pair_set)
            ]

        if not candidates:
            return frappe.utils.nowdate()

        distinct_batches = list(
            {
                bn
                for c in candidates
                for bn in (c.get("batch"), c.get("sut_barcode"))
                if bn
            }
        )
        balances: dict[tuple[str, str], float] = {}
        chunk_size = 2000

        for idx in range(0, len(distinct_batches), chunk_size):
            batch_chunk = tuple(distinct_batches[idx : idx + chunk_size])

            sle_rows = frappe.db.sql(
                """
                SELECT item_code, batch_no, SUM(actual_qty) AS qty
                FROM `tabStock Ledger Entry`
                WHERE is_cancelled = 0
                  AND (serial_and_batch_bundle IS NULL OR serial_and_batch_bundle = '')
                  AND batch_no IN %(batches)s
                GROUP BY item_code, batch_no
                """,
                {"batches": batch_chunk},
                as_dict=True,
            )
            for row in sle_rows:
                key = (row.item_code, row.batch_no)
                balances[key] = flt(balances.get(key, 0.0)) + flt(row.qty)

            sbe_rows = frappe.db.sql(
                """
                SELECT sabb.item_code AS item_code, sabe.batch_no AS batch_no, SUM(sabe.qty) AS qty
                FROM `tabSerial and Batch Entry` sabe
                INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
                WHERE sabe.batch_no IN %(batches)s
                  AND sabb.docstatus = 1
                  AND sabb.is_cancelled = 0
                GROUP BY sabb.item_code, sabe.batch_no
                """,
                {"batches": batch_chunk},
                as_dict=True,
            )
            for row in sbe_rows:
                key = (row.item_code, row.batch_no)
                balances[key] = flt(balances.get(key, 0.0)) + flt(row.qty)

        protected_batches = _get_draft_protected_batches(distinct_batches)

        empty_label_names = []
        for c in candidates:
            batch_val = c.get("batch")
            sut_val = c.get("sut_barcode")
            if (batch_val and batch_val in protected_batches) or (
                sut_val and sut_val in protected_batches
            ):
                continue
            batch_qty = (
                flt(balances.get((c.item_code, batch_val), 0.0)) if batch_val else 0.0
            )
            sut_qty = (
                flt(balances.get((c.item_code, sut_val), 0.0)) if sut_val else 0.0
            )
            if batch_qty > 1e-6 or sut_qty > 1e-6:
                continue
            empty_label_names.append(c.name)

        if empty_label_names:
            delete_labels_with_print_logs(empty_label_names)

        return frappe.utils.nowdate()

    @staticmethod
    def get_label_item_batch(sut):
        items = frappe.get_all(
            "KTA Stock Label",
            filters={
                "sut_barcode": sut,
                "do_not_split": 0,
                "label_type": "Depo Giriş Etiketi",
            },
            fields=["item_code", "batch"],
        )

        if len(items) != 1:
            return None

        return items[0]


@frappe.whitelist()
def check_queue_health():
    try:
        import frappe.utils.background_jobs as bj
        from rq import Queue, Worker

        conn = bj.get_redis_conn()
        q = Queue("short", connection=conn)

        workers = Worker.all(connection=conn)
        short_workers = [
            w for w in workers if any("short" in q for q in w.queue_names())
        ]

        if not short_workers:
            frappe.msgprint(
                _(
                    "<strong>UYARI:</strong> Arka plan kuyruk yöneticisi (worker) aktif değil! "
                    "Etiket basım işleri sıraya alınacak ancak yazıcıya gönderilmeyecektir. "
                    "Lütfen sistem yöneticinizle iletişime geçin."
                ),
                indicator="red",
                alert=True,
            )
            return False

        if q.count >= 10:
            frappe.msgprint(
                _(
                    "<strong>UYARI:</strong> Yazıcı kuyruğu yoğun! Sıradaki iş sayısı: {0}. Etiketlerin basılması gecikebilir."
                ).format(q.count),
                indicator="orange",
                alert=True,
            )

    except Exception as e:  # noqa: BLE001
        frappe.log_error(f"Queue Health Check Error: {e}", "Queue Monitor")

    return True


@frappe.whitelist()
def print_kta_pr_labels(gr_number=None, label=None, q_ref=None):
    check_queue_health()
    LabelPrinter.print_pr_labels(gr_number, label, q_ref)


@frappe.whitelist()
def print_split_kta_pr_labels(label=None):
    check_queue_health()
    LabelPrinter.print_split_pr_labels(label)


@frappe.whitelist()
def print_kta_wo_labels(work_order):
    details = LabelPrinter.get_details_of_wo_for_label(work_order)
    for stock_entry in frappe.get_all(
        doctype="Stock Entry",
        filters={"stock_entry_type": "Manufacture", "work_order": work_order},
        fields=["name"],
    ):
        LabelPrinter.print_wo_label(details, stock_entry.name)


@frappe.whitelist()
def print_kta_wo_labels_of_stock_entry(stock_entry, template=None):
    stock_entry_doc = frappe.get_doc("Stock Entry", stock_entry)
    LabelPrinter.print_wo_label(
        LabelPrinter.get_details_of_wo_for_label(stock_entry_doc.work_order),
        stock_entry,
        template,
    )


@frappe.whitelist()
def resplit_and_print_kta_wo_labels(stock_entry):
    BatchSplitManager.resplit_submitted_manufacturing_batches(stock_entry)
    print_stock_entry_labels(stock_entry)


@frappe.whitelist()
def reprint_depo_label(label_name):
    return enqueue_print_label_chunks([label_name], user=frappe.session.user)


@frappe.whitelist()
def clear_warehouse_labels():
    return LabelPrinter.clear_empty_labels()


def _extract_failed_label_names(send_result, fallback_names: list[str]) -> set[str]:
    if not isinstance(send_result, (list, tuple)) or not send_result:
        return set()

    if any(isinstance(err, dict) and not err.get("label") for err in send_result):
        return {str(name) for name in fallback_names}

    return {
        str(err["label"])
        for err in send_result
        if isinstance(err, dict) and err.get("label")
    }


def _increment_printed_label_metrics(
    label_names: list[str], user: str | None = None
) -> None:
    if not label_names:
        return

    frappe.db.sql(
        """
        UPDATE `tabKTA Stock Label`
        SET print_count = COALESCE(print_count, 0) + 1,
            last_printed_at = %(printed_at)s,
            last_printed_by = %(printed_by)s
        WHERE name IN %(names)s
        """,
        {
            "printed_at": frappe.utils.now(),
            "printed_by": user or frappe.session.user or "Administrator",
            "names": tuple(label_names),
        },
    )


def _send_zpl_batch_and_record_metrics(
    zebra_printer,
    zpl_batch: list[str],
    label_names: list[str],
    metric_label_names: list[str] | None = None,
    user: str | None = None,
) -> list[str]:
    """Send a ZPL batch to ZebraPrinter and increment print metrics for succeeded labels."""
    if not zpl_batch:
        return []

    send_errors = zebra_printer.send_batch(
        data_list=zpl_batch, label_doctype="KTA Stock Label", label_names=label_names
    )
    failed_names = _extract_failed_label_names(send_errors, label_names)

    raw_targets = metric_label_names if metric_label_names is not None else label_names
    deduplicated = list(dict.fromkeys(name for name in raw_targets if name))
    if metric_label_names is not None and len(deduplicated) == 1 and failed_names:
        succeeded_names = []
    else:
        succeeded_names = [
            name for name in deduplicated if str(name) not in failed_names
        ]

    _increment_printed_label_metrics(succeeded_names, user=user)
    if not frappe.flags.in_test:
        frappe.db.commit()
    return succeeded_names


def _build_zpl_batch_for_labels(
    label_names: list[str],
    *,
    template_name: str | None = None,
    source_doctype: str | None = None,
    source_name: str | None = None,
    force_source_ref: bool = False,
    qty_overrides: dict[str, float] | str | None = None,
    warehouse_overrides: dict[str, str] | str | None = None,
) -> tuple[list[str], list[str]]:
    if not label_names:
        return [], []

    parsed_qty_overrides = _parse_optional_override_dict(qty_overrides, cast_float=True)
    parsed_wh_overrides = _parse_optional_override_dict(
        warehouse_overrides, cast_float=False
    )

    zpl_batch: list[str] = []
    lbl_names: list[str] = []
    has_pr_template: bool | None = None
    has_sr_template: bool | None = None
    has_st_template: bool | None = None

    fetched_rows = frappe.get_all(
        doctype="KTA Stock Label",
        filters={"name": ["in", label_names]},
        fields=[
            "name",
            "item_code",
            "item_name",
            "item_group",
            "qty",
            "uom",
            "supplier_delivery_note",
            "sut_barcode",
            "gr_posting_date",
            "quality_ref",
            "do_not_split",
            "reference_doctype",
            "reference_name",
            "batch",
            "label_type",
            "source_warehouse",
            "target_warehouse",
            "work_order",
        ],
    )
    rows_by_name = {str(row.name): row for row in fetched_rows}
    ordered_names = list(dict.fromkeys(str(n) for n in label_names if n))
    ordered_rows = [rows_by_name[n] for n in ordered_names if n in rows_by_name]

    for data in ordered_rows:
        label_key = str(data.name)
        override_wh = parsed_wh_overrides.get(label_key)
        if override_wh:
            data.target_warehouse = override_wh

        data.gr_number = data.reference_name
        data.gr_source_warehouse = data.source_warehouse
        data.to_warehouse = data.target_warehouse
        data.material_number = data.item_code
        data.material_description = data.item_name
        data.stock_uom = data.uom
        data.batch_no = data.batch
        data.sut_no = data.sut_barcode
        if not (data.get("supplier_delivery_note") or "").strip() and data.get(
            "reference_name"
        ):
            data.supplier_delivery_note = data.reference_name
        data.print_date = frappe.utils.nowdate()

        qty_for_print = data.qty
        if label_key in parsed_qty_overrides and flt(parsed_qty_overrides[label_key]) > 0:
            qty_for_print = parsed_qty_overrides[label_key]
        data.qty = ZebraPrinterManager.format_qty(qty_for_print)

        effective_ref_dt = source_doctype or data.get("reference_doctype")
        if (data.get("label_type") or "Depo Giriş Etiketi") == "Depo Giriş Etiketi":
            if template_name == STOCK_TRANSFER_TEMPLATE and has_st_template is None:
                has_st_template = bool(
                    frappe.db.exists("KTA Zebra Templates", STOCK_TRANSFER_TEMPLATE)
                )
            elif not template_name:
                if (
                    effective_ref_dt == "Stock Reconciliation"
                    and has_sr_template is None
                ):
                    has_sr_template = bool(
                        frappe.db.exists(
                            "KTA Zebra Templates", STOCK_RECONCILIATION_TEMPLATE
                        )
                    )
                elif effective_ref_dt == "Purchase Receipt" and has_pr_template is None:
                    has_pr_template = bool(
                        frappe.db.exists(
                            "KTA Zebra Templates", PURCHASE_RECEIPT_TEMPLATE
                        )
                    )
                elif effective_ref_dt == "Stock Entry" and has_st_template is None:
                    has_st_template = bool(
                        frappe.db.exists("KTA Zebra Templates", STOCK_TRANSFER_TEMPLATE)
                    )

        resolved_template = _resolve_label_template(
            data,
            template_override=template_name,
            source_doctype=source_doctype,
            has_pr_template=has_pr_template,
            has_sr_template=has_sr_template,
            has_st_template=has_st_template,
        )
        if resolved_template == STOCK_RECONCILIATION_TEMPLATE and source_name:
            data.gr_number = source_name
        elif (
            resolved_template == "İş Emri Etiketi"
            and effective_ref_dt == "Stock Reconciliation"
        ):
            sr_ref = source_name or data.get("reference_name")
            if sr_ref:
                data.gr_source_warehouse = sr_ref
        elif resolved_template != "İş Emri Etiketi" and (
            resolved_template == STOCK_TRANSFER_TEMPLATE
            or source_doctype == "Stock Entry"
        ):
            data.gr_source_warehouse = _resolve_transfer_source_display(
                data,
                source_name=source_name,
                force_source_ref=bool(force_source_ref),
            )
        formatted_data = ZebraPrinterManager.format_data(resolved_template, data)

        zpl_batch.append(formatted_data)
        lbl_names.append(data.name)

    return zpl_batch, lbl_names


def _normalize_print_batches(batches) -> list[dict]:
    if not batches:
        return []
    if isinstance(batches, str):
        import json

        batches = json.loads(batches) if batches.strip() else []

    cleaned_batches: list[dict] = []
    for batch in batches or []:
        if not isinstance(batch, dict):
            continue
        raw_names = batch.get("label_names") or []
        if isinstance(raw_names, str):
            import json

            raw_names = json.loads(raw_names) if raw_names.strip() else []
        cleaned_names = [str(n).strip() for n in raw_names if str(n or "").strip()]
        if not cleaned_names:
            continue

        entry: dict = {"label_names": cleaned_names}
        if batch.get("template_name"):
            entry["template_name"] = batch["template_name"]
        if batch.get("source_doctype"):
            entry["source_doctype"] = batch["source_doctype"]
        if batch.get("source_name"):
            entry["source_name"] = batch["source_name"]
        if batch.get("force_source_ref"):
            entry["force_source_ref"] = True
        parsed_qty_ov = _parse_optional_override_dict(
            batch.get("qty_overrides"), cast_float=True
        )
        if parsed_qty_ov:
            entry["qty_overrides"] = parsed_qty_ov
        parsed_wh_ov = _parse_optional_override_dict(
            batch.get("warehouse_overrides"), cast_float=False
        )
        if parsed_wh_ov:
            entry["warehouse_overrides"] = parsed_wh_ov
        cleaned_batches.append(entry)

    return cleaned_batches


def _print_pr_labels_by_names(
    label_names,
    user=None,
    template_name=None,
    source_doctype=None,
    source_name=None,
    force_source_ref=False,
    qty_overrides=None,
    warehouse_overrides=None,
    **kwargs,
):
    if not label_names:
        return

    if isinstance(label_names, str):
        import json

        label_names = json.loads(label_names)

    zebra_printer = ZebraPrinterManager.get_printer_for_user(
        user=user or frappe.session.user
    )
    if not zebra_printer:
        for name in label_names:
            ZebraPrinterManager.create_print_log(
                label_doctype="KTA Stock Label",
                label_name=name,
                printer=None,
                status="Failed",
                zpl=None,
                error=_("Kullanıcı için varsayılan yazıcı bulunamadı: {0}").format(
                    user or frappe.session.user
                ),
                user=user or frappe.session.user,
            )
        return

    zpl_batch, lbl_names = _build_zpl_batch_for_labels(
        label_names,
        template_name=template_name,
        source_doctype=source_doctype,
        source_name=source_name,
        force_source_ref=bool(force_source_ref),
        qty_overrides=qty_overrides,
        warehouse_overrides=warehouse_overrides,
    )

    if zpl_batch:
        _send_zpl_batch_and_record_metrics(
            zebra_printer, zpl_batch, lbl_names, user=user
        )


def _print_ordered_label_batches(batches, user=None, **kwargs):
    cleaned_batches = _normalize_print_batches(batches)
    if not cleaned_batches:
        return

    target_user = user or frappe.session.user
    zebra_printer = ZebraPrinterManager.get_printer_for_user(user=target_user)
    if not zebra_printer:
        for batch in cleaned_batches:
            for name in batch["label_names"]:
                ZebraPrinterManager.create_print_log(
                    label_doctype="KTA Stock Label",
                    label_name=name,
                    printer=None,
                    status="Failed",
                    zpl=None,
                    error=_("Kullanıcı için varsayılan yazıcı bulunamadı: {0}").format(
                        target_user
                    ),
                    user=target_user,
                )
        return

    combined_zpl: list[str] = []
    combined_label_names: list[str] = []
    for batch in cleaned_batches:
        zpl_batch, lbl_names = _build_zpl_batch_for_labels(
            label_names=batch["label_names"],
            template_name=batch.get("template_name"),
            source_doctype=batch.get("source_doctype"),
            source_name=batch.get("source_name"),
            force_source_ref=bool(batch.get("force_source_ref")),
            qty_overrides=batch.get("qty_overrides"),
            warehouse_overrides=batch.get("warehouse_overrides"),
        )
        combined_zpl.extend(zpl_batch)
        combined_label_names.extend(lbl_names)

    if combined_zpl:
        _send_zpl_batch_and_record_metrics(
            zebra_printer, combined_zpl, combined_label_names, user=target_user
        )


def enqueue_ordered_print_batches(
    batches: list[dict] | str,
    user: str | None = None,
    *,
    now: bool | None = None,
    enqueue_after_commit: bool | None = None,
) -> dict:
    """Enqueue multiple label batches as a single ordered background print job."""
    cleaned_batches = _normalize_print_batches(batches)
    total_labels = sum(len(b["label_names"]) for b in cleaned_batches)
    if total_labels == 0:
        return {"queued": 0, "batch_count": 0}

    target_user = user or frappe.session.user
    is_test = bool(frappe.flags.in_test)
    run_now = is_test if now is None else bool(now)
    after_commit = (
        not run_now if enqueue_after_commit is None else bool(enqueue_after_commit)
    )

    if total_labels > ENQUEUE_PRINT_CHUNK_SIZE:
        queue = ENQUEUE_ORDERED_BULK_LONG_QUEUE
        timeout = max(
            ENQUEUE_PRINT_JOB_TIMEOUT,
            min(ENQUEUE_ORDERED_BULK_MAX_TIMEOUT, total_labels * 6),
        )
    else:
        queue = ENQUEUE_PRINT_QUEUE
        timeout = ENQUEUE_PRINT_JOB_TIMEOUT

    frappe.enqueue(
        "erpnextkta.kta_stock.label_manager._print_ordered_label_batches",
        batches=cleaned_batches,
        user=target_user,
        queue=queue,
        timeout=timeout,
        now=run_now,
        enqueue_after_commit=after_commit,
    )

    return {"queued": total_labels, "batch_count": len(cleaned_batches)}


def custom_split_kta_batches(
    row=None, q_ref="ATLA 5/1", submitting_user=None, enqueue_print=True
):
    check_queue_health()
    if not row:
        return []

    if isinstance(row, str):
        row = frappe.get_doc("Purchase Receipt Item", row)

    # Eğer satırda gerçek bir Kalite Kontrol belgesi tanımlıysa onu kullan, yoksa "ATLA 5/1" varsayılanına düş
    if row.get("quality_inspection"):
        q_ref = row.quality_inspection
    else:
        # Fallback: Check if a Quality Inspection document already exists in the database
        qi_filters = {
            "reference_type": "Purchase Receipt",
            "reference_name": row.parent,
            "docstatus": ["<", 2],
        }
        if row.name:
            qi_filters["child_row_reference"] = row.name
        else:
            qi_filters["item_code"] = row.item_code

        qi_name = frappe.db.get_value("Quality Inspection", qi_filters, "name")
        if not qi_name and "child_row_reference" in qi_filters:
            qi_filters.pop("child_row_reference")
            qi_filters["item_code"] = row.item_code
            qi_name = frappe.db.get_value("Quality Inspection", qi_filters, "name")

        if qi_name:
            q_ref = qi_name

    allocations = BatchSplitManager.split_purchase_receipt_batches(row)
    if not allocations:
        return []

    created_label_names = []
    for allocation in allocations:
        label_name = LabelPrinter.create_depo_label(
            row=row,
            batch_no=allocation["batch_no"],
            qty=allocation["qty"],
            sut_code=allocation.get("sut_code"),
            q_ref=q_ref,
        )
        if label_name:
            created_label_names.append(label_name)

    if not created_label_names:
        return []

    if enqueue_print:
        enqueue_print_labels_by_names(
            created_label_names,
            user=submitting_user or frappe.session.user,
        )

    return created_label_names


def enqueue_print_label_chunks(
    label_names: list[str | int] | str,
    user: str | None = None,
    *,
    now: bool | None = None,
    enqueue_after_commit: bool | None = None,
    template_name: str | None = None,
    source_doctype: str | None = None,
    source_name: str | None = None,
    force_source_ref: bool = False,
    qty_overrides: dict[str, float] | str | None = None,
    warehouse_overrides: dict[str, str] | str | None = None,
) -> dict:
    if isinstance(label_names, str):
        import json

        label_names = json.loads(label_names) if label_names.strip() else []

    cleaned_names = [str(name) for name in (label_names or []) if name]
    if not cleaned_names:
        return {"queued": 0, "label_names": []}

    parsed_qty_ov = _parse_optional_override_dict(qty_overrides, cast_float=True)
    parsed_wh_ov = _parse_optional_override_dict(warehouse_overrides, cast_float=False)

    target_user = user or frappe.session.user
    is_test = bool(frappe.flags.in_test)
    run_now = is_test if now is None else bool(now)
    after_commit = (
        not run_now if enqueue_after_commit is None else bool(enqueue_after_commit)
    )
    for idx in range(0, len(cleaned_names), ENQUEUE_PRINT_CHUNK_SIZE):
        chunk = cleaned_names[idx : idx + ENQUEUE_PRINT_CHUNK_SIZE]
        enqueue_kwargs = {
            "label_names": chunk,
            "user": target_user,
            "queue": ENQUEUE_PRINT_QUEUE,
            "timeout": ENQUEUE_PRINT_JOB_TIMEOUT,
            "now": run_now,
            "enqueue_after_commit": after_commit,
        }
        if template_name:
            enqueue_kwargs["template_name"] = template_name
        if source_doctype:
            enqueue_kwargs["source_doctype"] = source_doctype
        if source_name:
            enqueue_kwargs["source_name"] = source_name
        if force_source_ref:
            enqueue_kwargs["force_source_ref"] = True
        if parsed_qty_ov:
            chunk_qty_ov = {n: parsed_qty_ov[n] for n in chunk if n in parsed_qty_ov}
            if chunk_qty_ov:
                enqueue_kwargs["qty_overrides"] = chunk_qty_ov
        if parsed_wh_ov:
            chunk_wh_ov = {n: parsed_wh_ov[n] for n in chunk if n in parsed_wh_ov}
            if chunk_wh_ov:
                enqueue_kwargs["warehouse_overrides"] = chunk_wh_ov
        frappe.enqueue(
            "erpnextkta.kta_stock.label_manager._print_pr_labels_by_names",
            **enqueue_kwargs,
        )

    return {"queued": len(cleaned_names), "label_names": cleaned_names}


def enqueue_stock_entry_label_print(
    stock_entry: str,
    user: str | None = None,
    *,
    now: bool | None = None,
    enqueue_after_commit: bool | None = None,
) -> None:
    """Enqueue background Stock Entry label printing on the short queue."""
    is_test = bool(frappe.flags.in_test)
    run_now = is_test if now is None else bool(now)
    after_commit = (
        not run_now if enqueue_after_commit is None else bool(enqueue_after_commit)
    )
    frappe.enqueue(
        "erpnextkta.overrides.KTAStockEntry.print_labels_on_submit",
        stock_entry=stock_entry,
        user=user or frappe.session.user,
        queue=ENQUEUE_PRINT_QUEUE,
        timeout=ENQUEUE_PRINT_JOB_TIMEOUT,
        now=run_now,
        enqueue_after_commit=after_commit,
    )


@frappe.whitelist()
def enqueue_print_labels_by_names(
    label_names: list[str | int] | str,
    user: str | None = None,
    template_name: str | None = None,
    source_doctype: str | None = None,
    source_name: str | None = None,
    force_source_ref: bool = False,
    qty_overrides: dict[str, float] | str | None = None,
    warehouse_overrides: dict[str, str] | str | None = None,
) -> dict:
    return enqueue_print_label_chunks(
        label_names,
        user=user,
        template_name=template_name,
        source_doctype=source_doctype,
        source_name=source_name,
        force_source_ref=force_source_ref,
        qty_overrides=qty_overrides,
        warehouse_overrides=warehouse_overrides,
    )


def _get_bundle_entries(
    bundle_name: str, is_outward: int | None = 0
) -> list[tuple[str | None, float]]:
    filters: dict = {
        "parent": bundle_name,
        "parenttype": "Serial and Batch Bundle",
    }
    if is_outward is not None:
        filters["is_outward"] = is_outward

    entries = frappe.get_all(
        "Serial and Batch Entry",
        filters=filters,
        fields=["batch_no", "qty"],
        order_by="idx asc",
    )
    return [
        (entry.get("batch_no"), abs(flt(entry.get("qty"))))
        for entry in entries
        if abs(flt(entry.get("qty"))) > 0
    ]


def _extract_inward_batch_rows(doc, row) -> list[tuple[str | None, float]]:
    bundle_name = row.get("serial_and_batch_bundle")
    if bundle_name:
        inward_entries = _get_bundle_entries(bundle_name, is_outward=0)
        if inward_entries:
            return inward_entries

        # ERPNext v15 Material Transfer stores the Outward bundle on row.serial_and_batch_bundle
        # and creates a separate Inward bundle linked via voucher_detail_no.
        if doc and row.get("name") and row.get("t_warehouse"):
            inward_bundle = frappe.db.get_value(
                "Serial and Batch Bundle",
                {
                    "voucher_type": doc.doctype,
                    "voucher_no": doc.name,
                    "voucher_detail_no": row.name,
                    "type_of_transaction": "Inward",
                    "is_cancelled": 0,
                },
                "name",
                order_by="docstatus desc, creation desc",
            )
            if inward_bundle:
                transfer_entries = _get_bundle_entries(inward_bundle, is_outward=0)
                if transfer_entries:
                    return transfer_entries

        outward_entries = _get_bundle_entries(bundle_name, is_outward=None)
        if outward_entries:
            return outward_entries

    if row.get("batch_no") and flt(row.get("qty")) > 0:
        return [(row.get("batch_no"), flt(row.get("qty")))]

    return []


def _get_row_batches(row) -> list[str]:
    batches: list[str] = []
    if row.get("batch_no"):
        batches.append(row.get("batch_no"))
    bundle_name = row.get("serial_and_batch_bundle")
    if bundle_name:
        bundle_batches = frappe.get_all(
            "Serial and Batch Entry",
            filters={
                "parent": bundle_name,
                "parenttype": "Serial and Batch Bundle",
            },
            pluck="batch_no",
        )
        for batch_no in bundle_batches:
            if batch_no and batch_no not in batches:
                batches.append(batch_no)
    return batches


def _resolve_source_warehouse(doc, row, batch_no: str | None) -> str | None:
    if row.get("s_warehouse"):
        return row.get("s_warehouse")

    outgoing_same_item = [
        r
        for r in (doc.get("items") or [])
        if r.get("s_warehouse")
        and not r.get("t_warehouse")
        and r.get("item_code") == row.get("item_code")
    ]
    if not outgoing_same_item:
        return None

    target_lot = extract_base_lot(batch_no)
    if target_lot:
        for out_row in outgoing_same_item:
            for out_batch in _get_row_batches(out_row):
                out_lot = extract_base_lot(out_batch) or (
                    str(out_batch).strip()[:7] if out_batch else None
                )
                if out_lot == target_lot:
                    return out_row.get("s_warehouse")

    return outgoing_same_item[0].get("s_warehouse")


@frappe.whitelist()
def print_stock_entry_labels(stock_entry):
    doc = frappe.get_doc("Stock Entry", stock_entry)

    if not doc.stock_entry_type:
        frappe.throw(_("Bu belge için bir Stok Girişi Tipi seçilmemiş."))

    se_type_doc = frappe.get_doc("Stock Entry Type", doc.stock_entry_type)

    if not se_type_doc.get("custom_etiket_basilabilir"):
        frappe.throw(
            _("{0} işlemleri için etiket basımı aktif değildir.").format(
                doc.stock_entry_type
            )
        )

    template = se_type_doc.get("custom_etiket_sablonu")

    if not template:
        frappe.throw(
            _("{0} için varsayılan etiket şablonu seçilmemiş.").format(
                doc.stock_entry_type
            )
        )

    if doc.purpose == "Manufacture":
        print_kta_wo_labels_of_stock_entry(stock_entry, template)
        return

    created_or_updated_names: list[str] = []
    for d in doc.items:
        # Sadece hedef deposu olan (giren) kalemler için basılır.
        if not d.t_warehouse:
            continue

        for batch_no, alloc_qty in _extract_inward_batch_rows(doc, d):
            if not batch_no or flt(alloc_qty) <= 0:
                continue

            s_wh = _resolve_source_warehouse(doc, d, batch_no)
            label_name = upsert_box_label(
                item_code=d.item_code,
                batch_no=batch_no,
                qty=flt(alloc_qty),
                target_warehouse=d.t_warehouse,
                source_warehouse=s_wh,
                reference_doctype="Stock Entry",
                reference_name=doc.name,
                posting_date=doc.posting_date,
                fallback_ref="TRANSFER",
            )
            if label_name and label_name not in created_or_updated_names:
                created_or_updated_names.append(label_name)

    if created_or_updated_names:
        if not frappe.flags.in_test:
            frappe.db.commit()
        distinct_source_whs = {
            r.get("s_warehouse") for r in (doc.items or []) if r.get("s_warehouse")
        }
        force_source_ref = (
            doc.stock_entry_type == "Package Merge" and len(distinct_source_whs) > 1
        )
        _print_pr_labels_by_names(
            created_or_updated_names,
            user=frappe.session.user,
            template_name=template,
            source_doctype="Stock Entry",
            source_name=doc.name,
            force_source_ref=force_source_ref,
        )
