# erpnextkta/kta_stock/services/stock_reconciliation_service.py

import json

import frappe
from erpnext.stock.doctype.stock_reconciliation.stock_reconciliation import (
    get_item_and_warehouses,
    get_item_data,
    get_itemwise_batch,
)
from frappe import _
from frappe.utils import cint, flt, nowtime, today

from erpnextkta.kta_stock.label_manager import (
    LabelPrinter,
    enqueue_ordered_print_batches,
    enqueue_print_labels_by_names,
)
from erpnextkta.kta_stock.services.relabeling_service import (
    allocate_next_box_batches,
    create_package_split_repack,
    extract_base_lot,
    generate_new_base_lot,
    get_batch_ledger_balances,
    is_standard_kta_box_batch,
    upsert_box_label,
)


def get_items_for_stock_reco_static(warehouse: str, company: str):
    """
    Return all item/warehouse pairs that currently have non-zero stock.

    Behavior:
    - If `warehouse` is a group: scan its warehouse tree (including itself).
    - If `warehouse` is a leaf: scan only that warehouse.

    Rules:
    - We look at Bin.actual_qty (current stock).
    - Only stock items, no variants, not disabled.
    - If actual_qty becomes 0, the pair will no longer appear in future runs.
    """

    wh = frappe.get_cached_doc("Warehouse", warehouse)

    if cint(wh.is_group):
        # group -> tree query
        warehouse_condition = "w.lft >= %s and w.rgt <= %s"
        params = (wh.lft, wh.rgt)
    else:
        # leaf -> only itself
        warehouse_condition = "bin.warehouse = %s"
        params = (warehouse,)

    items = frappe.db.sql(
        f"""
        select
            i.name as item_code,
            i.item_name,
            bin.warehouse as warehouse,
            i.has_serial_no,
            i.has_batch_no
        from `tabBin` bin
        join `tabItem` i on i.name = bin.item_code
        join `tabWarehouse` w on w.name = bin.warehouse
        where
            {warehouse_condition}
            and w.is_group = 0
            and ifnull(bin.actual_qty, 0) != 0
            and ifnull(i.disabled, 0) = 0
            and i.is_stock_item = 1
            and i.has_variants = 0
        """,
        params,
        as_dict=True,
    )

    # ensure one row per (item_code, warehouse)
    seen = set()
    deduped = []
    for row in items:
        key = (row["item_code"], row["warehouse"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)

    return deduped


def _load_positive_fallback_valuation_rates(item_codes: list[str]) -> dict[str, float]:
    """Resolve positive fallback valuation rates for items with negative Bin rates."""
    unique_codes = list({str(c) for c in (item_codes or []) if c})
    if not unique_codes:
        return {}

    fallback_map: dict[str, float] = {}
    bin_rows = frappe.db.sql(
        """
        SELECT item_code, AVG(valuation_rate) AS avg_rate
        FROM `tabBin`
        WHERE item_code IN %(item_codes)s
          AND IFNULL(actual_qty, 0) > 0
          AND IFNULL(valuation_rate, 0) > 0
        GROUP BY item_code
        """,
        {"item_codes": tuple(unique_codes)},
        as_dict=True,
    )
    for row in bin_rows:
        avg_rate = flt(row.avg_rate)
        if avg_rate > 0:
            fallback_map[row.item_code] = avg_rate

    missing_codes = [c for c in unique_codes if c not in fallback_map]
    if missing_codes:
        item_rows = frappe.get_all(
            "Item",
            filters={"name": ["in", missing_codes]},
            fields=["name", "last_purchase_rate", "valuation_rate"],
        )
        for row in item_rows:
            last_purchase_rate = flt(row.get("last_purchase_rate"))
            item_val_rate = flt(row.get("valuation_rate"))
            if last_purchase_rate > 0:
                fallback_map[row.name] = last_purchase_rate
            elif item_val_rate > 0:
                fallback_map[row.name] = item_val_rate

    return fallback_map


def _resolve_safe_valuation_rate(
    raw_rate: float,
    *,
    item_code: str,
    fallback_map: dict[str, float],
) -> tuple[float, int]:
    """Return a non-negative valuation_rate and allow_zero_valuation_rate flag."""
    rate = flt(raw_rate)
    if rate >= 0:
        return rate, 0
    fallback = flt(fallback_map.get(item_code))
    if fallback > 0:
        return fallback, 0
    return 0.0, 1


@frappe.whitelist()
def get_items_static(
    warehouse: str,
    posting_date: str,
    posting_time: str,
    company: str,
    item_code: str | None = None,
    ignore_empty_stock: int | str = 0,
):
    """
    Drop-in replacement for core `get_items` used by Stock Reconciliation,
    but with a different source for the base item list.
    Optimized to fetch balances in bulk.
    """

    ignore_empty_stock = cint(ignore_empty_stock)

    if item_code and warehouse:
        items = get_item_and_warehouses(item_code, warehouse)
    else:
        items = get_items_for_stock_reco_static(warehouse, company)

    if not items:
        return []

    # Bulk fetch data to avoid N+1 queries
    itemwise_batch_data = get_itemwise_batch(
        warehouse, posting_date, company, item_code
    )
    balances = get_bulk_stock_balances(warehouse, posting_date, posting_time)

    # We only need serial nos if some items have them
    has_serial_items = any(d.get("has_serial_no") for d in items)
    serial_nos_map = get_bulk_serial_nos(warehouse) if has_serial_items else {}

    res = []
    for d in items:
        key = (d.item_code, d.warehouse)

        # Get balance from pre-fetched data
        qty, valuation_rate = balances.get(key, (0.0, 0.0))

        if key in itemwise_batch_data:
            # Prefer positive batch-level valuation rate over warehouse Bin rate
            for row in itemwise_batch_data.get(key):
                if ignore_empty_stock and not row.qty:
                    continue

                batch_rate = (
                    flt(row.get("valuation_rate"))
                    if flt(row.get("valuation_rate")) > 0
                    else flt(valuation_rate)
                )
                args = get_item_data(row, row.qty, batch_rate)
                res.append(args)
        else:
            # Serialized or Normal items
            serial_no = serial_nos_map.get(key, "") if d.get("has_serial_no") else ""

            if ignore_empty_stock and not qty:
                continue

            args = get_item_data(d, qty, valuation_rate, serial_no)
            res.append(args)

    neg_items = list({r["item_code"] for r in res if flt(r.get("valuation_rate")) < 0})
    if neg_items:
        fallback_map = _load_positive_fallback_valuation_rates(neg_items)
        for r in res:
            if flt(r.get("valuation_rate")) < 0:
                safe_rate, allow_zero = _resolve_safe_valuation_rate(
                    r["valuation_rate"],
                    item_code=r["item_code"],
                    fallback_map=fallback_map,
                )
                r["valuation_rate"] = safe_rate
                if allow_zero:
                    r["allow_zero_valuation_rate"] = 1

    # stable ordering by item_code / warehouse / batch_no
    res.sort(key=lambda r: (r["item_code"], r["warehouse"], (r.get("batch_no") or "")))

    return res


def get_bulk_stock_balances(warehouse: str, posting_date: str, posting_time: str):
    """
    Fetches latest qty and valuation rate for all items in a warehouse (or group).
    """
    wh = frappe.get_cached_doc("Warehouse", warehouse)

    # Fast path for today's date: use Bin table
    if posting_date >= today():
        data = frappe.db.sql(
            """
            select
                bin.item_code, bin.warehouse, bin.actual_qty, bin.valuation_rate
            from `tabBin` bin
            join `tabWarehouse` w on w.name = bin.warehouse
            where w.lft >= %s and w.rgt <= %s
        """,
            (wh.lft, wh.rgt),
            as_dict=True,
        )

        return {
            (d.item_code, d.warehouse): (flt(d.actual_qty), flt(d.valuation_rate))
            for d in data
        }

    # Robust path for past dates: use ROW_NUMBER over SLE
    # Note: Requires MariaDB 10.2+ or MySQL 8.0+
    try:
        data = frappe.db.sql(
            """
            select warehouse, item_code, qty_after_transaction, valuation_rate
            from (
                select
                    warehouse, item_code, qty_after_transaction, valuation_rate,
                    ROW_NUMBER() OVER (
                        PARTITION BY item_code, warehouse
                        ORDER BY posting_date DESC, posting_time DESC, creation DESC, name DESC
                    ) as rn
                from `tabStock Ledger Entry`
                where warehouse in (select name from tabWarehouse where lft >= %s and rgt <= %s)
                and posting_date <= %s
                and (posting_date < %s or posting_time <= %s)
                and is_cancelled = 0
            ) t
            where rn = 1
        """,
            (wh.lft, wh.rgt, posting_date, posting_date, posting_time),
            as_dict=True,
        )
    except Exception:  # noqa: BLE001
        # Fallback for very old DBs (though unlikely) or complex cases
        return {}

    return {
        (d.item_code, d.warehouse): (
            flt(d.qty_after_transaction),
            flt(d.valuation_rate),
        )
        for d in data
    }


def get_bulk_serial_nos(warehouse: str):
    """
    Fetches all active serial numbers grouped by item and warehouse.
    """
    wh = frappe.get_cached_doc("Warehouse", warehouse)
    data = frappe.db.sql(
        """
        select item_code, warehouse, GROUP_CONCAT(name SEPARATOR '\n') as serial_nos
        from `tabSerial No`
        where warehouse in (select name from tabWarehouse where lft >= %s and rgt <= %s)
        and status = 'Active'
        group by item_code, warehouse
    """,
        (wh.lft, wh.rgt),
        as_dict=True,
    )

    return {(d.item_code, d.warehouse): d.serial_nos for d in data}


# ----------------------------
# Bulk creation (Background Job)
# ----------------------------


@frappe.whitelist()
def create_stock_reco_docs_for_warehouse_group(
    warehouse_group: str,
    company: str,
    posting_date: str | None = None,
    posting_time: str | None = None,
    ignore_empty_stock: int | str = 0,
):
    """
    Enqueue bulk creation to avoid request timeouts.
    Returns immediately with a job id (if available).
    """

    if not warehouse_group:
        frappe.throw(_("Depo Grubu zorunludur"))
    if not company:
        frappe.throw(_("Şirket zorunludur"))

    posting_date = posting_date or today()
    posting_time = posting_time or nowtime()
    ignore_empty_stock = cint(ignore_empty_stock)

    requested_by = frappe.session.user

    job = frappe.enqueue(
        method="erpnextkta.kta_stock.services.stock_reconciliation_service._job_create_stock_reco_docs_for_warehouse_group",
        queue="long",
        timeout=60 * 60,  # 1 hour
        job_name=f"Bulk Stock Reco: {warehouse_group} ({posting_date} {posting_time})",
        warehouse_group=warehouse_group,
        company=company,
        posting_date=posting_date,
        posting_time=posting_time,
        ignore_empty_stock=ignore_empty_stock,
        requested_by=requested_by,
    )

    return {
        "queued": True,
        "job_id": getattr(job, "id", None),
        "message": _(
            "Arkaplan görevi sıraya alındı. Tamamlandığında bildirim alacaksınız."
        ),
    }


def _job_create_stock_reco_docs_for_warehouse_group(
    warehouse_group: str,
    company: str,
    posting_date: str,
    posting_time: str,
    ignore_empty_stock: int,
    requested_by: str | None = None,
):
    """
    Worker job: create one Stock Reconciliation (DRAFT) per leaf warehouse under the group.
    Optimized: fetches all items for the group once and partitions them.
    """

    group = frappe.get_doc("Warehouse", warehouse_group)
    if not group.is_group:
        frappe.throw(_("Seçilen depo bir grup olmalıdır"))

    # Fetch ALL items for the entire group in one go
    all_rows = get_items_static(
        warehouse=warehouse_group,
        posting_date=posting_date,
        posting_time=posting_time,
        company=company,
        item_code=None,
        ignore_empty_stock=ignore_empty_stock,
    )

    if not all_rows:
        frappe.throw(_("Bu depo grubunda stoğu olan ürün bulunamadı"))

    # Partition by warehouse
    warehouse_partition = {}
    for row in all_rows:
        wh = row["warehouse"]
        if wh not in warehouse_partition:
            warehouse_partition[wh] = []
        warehouse_partition[wh].append(row)

    created = []
    skipped = []
    failed: list[dict] = []

    # Get leaf warehouses under this group (to identify empty ones)
    leaf_warehouses = frappe.get_all(
        "Warehouse",
        filters={
            "lft": (">", group.lft),
            "rgt": ("<", group.rgt),
            "is_group": 0,
        },
        pluck="name",
        order_by="name asc",
    )

    for idx, wh in enumerate(leaf_warehouses):
        rows = warehouse_partition.get(wh)

        if not rows:
            skipped.append(wh)
            continue

        sp = f"bulk_sr_{idx}"
        frappe.db.savepoint(sp)
        try:
            doc = frappe.new_doc("Stock Reconciliation")
            doc.company = company
            doc.posting_date = posting_date
            doc.posting_time = posting_time
            doc.purpose = "Stock Reconciliation"

            if doc.meta.has_field("set_warehouse"):
                doc.set_warehouse = wh
            if doc.meta.has_field("warehouse"):
                doc.warehouse = wh

            doc.set("items", [])
            for row in rows:
                row["use_serial_batch_fields"] = 1
                doc.append("items", row)

            doc.insert()  # DRAFT
            created.append({"warehouse": wh, "name": doc.name, "item_count": len(rows)})
        except Exception as exc:  # noqa: BLE001
            frappe.db.rollback(save_point=sp)
            frappe.log_error(
                title=f"Bulk Stock Reco Error: {wh}",
                message=frappe.get_traceback(),
            )
            failed.append({"warehouse": wh, "error": str(exc)})

    if requested_by:
        _notify_bulk_stock_reco_result(
            user=requested_by,
            warehouse_group=warehouse_group,
            created=created,
            skipped=skipped,
            failed=failed,
        )

    return {
        "count": len(created),
        "documents": created,
        "skipped_count": len(skipped),
        "skipped_warehouses": skipped,
        "failed_count": len(failed),
        "failed_warehouses": failed,
    }


def _notify_bulk_stock_reco_result(
    user: str,
    warehouse_group: str,
    created: list,
    skipped: list,
    failed: list | None = None,
):
    """
    Notify user via Notification Log when the background job is done.
    """
    failed_list = failed or []
    created_count = len(created)
    skipped_count = len(skipped)
    failed_count = len(failed_list)

    preview = "\n".join([f"- {d['name']} ({d['warehouse']})" for d in created[:20]])
    more = "" if created_count <= 20 else f"\n... (+{created_count - 20} more)"

    msg = (
        f"Warehouse Group: {warehouse_group}\n"
        f"Created: {created_count}\n"
        f"Skipped (no stock): {skipped_count}\n"
    )
    if failed_count:
        failed_preview = "\n".join(
            [f"- {f['warehouse']}: {f['error']}" for f in failed_list[:20]]
        )
        failed_more = "" if failed_count <= 20 else f"\n... (+{failed_count - 20} more)"
        msg += (
            f"Failed: {failed_count}\n\n"
            f"Failed warehouses:\n{failed_preview}{failed_more}\n"
        )
    msg += f"\nCreated docs:\n{preview}{more}"

    frappe.get_doc(
        {
            "doctype": "Notification Log",
            "subject": _("Toplu Stok Uzlaştırması Tamamlandı"),
            "email_content": msg.replace("\n", "<br>"),
            "for_user": user,
            "type": "Alert",
        }
    ).insert(ignore_permissions=True)


# ----------------------------
# Relabeling Hub APIs (Faz 2)
# ----------------------------

_QTY_EPSILON = 1e-4


def _build_stock_reco_list_where(
    status_filter: str,
    warehouse: str | None,
    search: str | None,
) -> tuple[str, dict]:
    status_key = (status_filter or "all").strip().lower()
    if status_key == "draft":
        docstatus_clause = "sr.docstatus = 0"
    elif status_key == "submitted":
        docstatus_clause = "sr.docstatus = 1"
    else:
        docstatus_clause = "sr.docstatus IN (0, 1)"

    conditions = [docstatus_clause]
    params: dict = {}

    wh_filter = (warehouse or "").strip()
    if wh_filter:
        params["warehouse"] = wh_filter
        conditions.append(
            "(sr.set_warehouse = %(warehouse)s OR EXISTS ("
            "SELECT 1 FROM `tabStock Reconciliation Item` sri "
            "WHERE sri.parent = sr.name AND sri.warehouse = %(warehouse)s))"
        )

    search_text = (search or "").strip()
    if search_text:
        params["search_like"] = f"%{search_text}%"
        conditions.append(
            "(sr.name LIKE %(search_like)s OR IFNULL(sr.set_warehouse, '') LIKE %(search_like)s)"
        )

    return " AND ".join(conditions), params


def _fetch_stock_reco_headers(
    where_sql: str,
    params: dict,
    limit: int,
    offset: int = 0,
) -> list[dict]:
    query_params = {**params, "limit": cint(limit), "offset": cint(offset)}
    return frappe.db.sql(
        f"""
        SELECT
            sr.name,
            sr.posting_date,
            sr.posting_time,
            sr.purpose,
            sr.set_warehouse,
            sr.company,
            sr.docstatus,
            sr.owner,
            sr.modified
        FROM `tabStock Reconciliation` sr
        WHERE {where_sql}
        ORDER BY sr.modified DESC, sr.name DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        query_params,
        as_dict=True,
    )


def _fetch_stock_reco_item_counts(names: list[str]) -> dict[str, dict]:
    if not names:
        return {}
    counts = frappe.db.sql(
        """
        SELECT
            parent,
            COUNT(*) AS item_count,
            SUM(CASE WHEN IFNULL(qty, 0) > 0 THEN 1 ELSE 0 END) AS positive_item_count
        FROM `tabStock Reconciliation Item`
        WHERE parent IN %(names)s
        GROUP BY parent
        """,
        {"names": tuple(names)},
        as_dict=True,
    )
    return {c.parent: c for c in counts}


def _load_multi_warehouse_batch_context(batches: list[str]) -> dict[str, dict]:
    """Build per-batch warehouse balance summary combining Draft SR overrides with live ledger."""
    unique_batches = [b for b in dict.fromkeys(batches or []) if b]
    if not unique_batches:
        return {}

    has_sabb = frappe.db.table_exists(
        "Serial and Batch Bundle"
    ) and frappe.db.table_exists("Serial and Batch Entry")
    has_sr = frappe.db.table_exists("Stock Reconciliation") and frappe.db.table_exists(
        "Stock Reconciliation Item"
    )

    draft_map: dict[tuple[str, str], float] = {}
    ledger_map: dict[tuple[str, str], float] = {}
    chunk_size = 2000

    for idx in range(0, len(unique_batches), chunk_size):
        batch_chunk = tuple(unique_batches[idx : idx + chunk_size])
        params = {"batches": batch_chunk}

        if has_sr:
            draft_sri_rows = frappe.db.sql(
                """
                SELECT
                    sri.batch_no AS batch_no,
                    sri.warehouse AS warehouse,
                    SUM(IFNULL(sri.qty, 0)) AS qty
                FROM `tabStock Reconciliation Item` sri
                INNER JOIN `tabStock Reconciliation` sr ON sr.name = sri.parent
                WHERE sr.docstatus = 0
                  AND sri.batch_no IN %(batches)s
                  AND IFNULL(sri.qty, 0) > 0
                  AND IFNULL(sri.warehouse, '') != ''
                  AND (sri.serial_and_batch_bundle IS NULL OR sri.serial_and_batch_bundle = '')
                GROUP BY sri.batch_no, sri.warehouse
                """,
                params,
                as_dict=True,
            )
            for row in draft_sri_rows or []:
                bn = row.get("batch_no")
                wh = row.get("warehouse")
                if bn and wh:
                    key = (bn, wh)
                    draft_map[key] = flt(draft_map.get(key, 0.0)) + flt(row.qty)

        if has_sabb:
            draft_sabb_rows = frappe.db.sql(
                """
                SELECT
                    sabe.batch_no AS batch_no,
                    COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse) AS warehouse,
                    SUM(IFNULL(sabe.qty, 0)) AS qty
                FROM `tabSerial and Batch Entry` sabe
                INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
                WHERE sabb.voucher_type = 'Stock Reconciliation'
                  AND sabb.docstatus = 0
                  AND sabb.is_cancelled = 0
                  AND sabe.is_outward = 0
                  AND IFNULL(sabe.qty, 0) > 0
                  AND sabe.batch_no IN %(batches)s
                GROUP BY sabe.batch_no, COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse)
                """,
                params,
                as_dict=True,
            )
            for row in draft_sabb_rows or []:
                bn = row.get("batch_no")
                wh = row.get("warehouse")
                if bn and wh:
                    key = (bn, wh)
                    draft_map[key] = flt(draft_map.get(key, 0.0)) + flt(row.qty)

        sle_rows = frappe.db.sql(
            """
            SELECT batch_no, warehouse, SUM(actual_qty) AS qty
            FROM `tabStock Ledger Entry`
            WHERE is_cancelled = 0
              AND (serial_and_batch_bundle IS NULL OR serial_and_batch_bundle = '')
              AND batch_no IN %(batches)s
              AND IFNULL(warehouse, '') != ''
            GROUP BY batch_no, warehouse
            """,
            params,
            as_dict=True,
        )
        for row in sle_rows or []:
            bn = row.get("batch_no")
            wh = row.get("warehouse")
            if bn and wh:
                key = (bn, wh)
                ledger_map[key] = flt(ledger_map.get(key, 0.0)) + flt(row.qty)

        if has_sabb:
            sbe_rows = frappe.db.sql(
                """
                SELECT
                    sabe.batch_no AS batch_no,
                    COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse) AS warehouse,
                    SUM(sabe.qty) AS qty
                FROM `tabSerial and Batch Entry` sabe
                INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
                WHERE sabb.docstatus = 1
                  AND sabb.is_cancelled = 0
                  AND sabe.batch_no IN %(batches)s
                GROUP BY sabe.batch_no, COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse)
                """,
                params,
                as_dict=True,
            )
            for row in sbe_rows or []:
                bn = row.get("batch_no")
                wh = row.get("warehouse")
                if bn and wh:
                    key = (bn, wh)
                    ledger_map[key] = flt(ledger_map.get(key, 0.0)) + flt(row.qty)

    by_batch: dict[str, dict[str, float]] = {}
    for key in set(ledger_map.keys()) | set(draft_map.keys()):
        bn, wh = key
        eff_qty = flt(draft_map[key]) if key in draft_map else flt(ledger_map[key])
        if eff_qty > _QTY_EPSILON:
            by_batch.setdefault(bn, {})[wh] = eff_qty

    result: dict[str, dict] = {}
    for bn, wh_qtys in by_batch.items():
        warehouses = sorted(wh_qtys.keys())
        result[bn] = {
            "is_multi_warehouse": len(warehouses) > 1,
            "warehouse_count": len(warehouses),
            "total_batch_qty": flt(sum(wh_qtys.values())),
            "warehouses": warehouses,
            "warehouse_qtys": wh_qtys,
        }
    return result


def _resync_remaining_batch_labels(
    resync_batches: set[tuple[str, str]],
    upserted_batches: set[str],
    multi_wh_map: dict[str, dict],
) -> None:
    """Update existing label qty to remaining multi-warehouse total without reprinting."""
    for _item_code, batch_no in resync_batches:
        if not batch_no or batch_no in upserted_batches:
            continue
        multi_info = multi_wh_map.get(batch_no) or {}
        remaining_qty = flt(multi_info.get("total_batch_qty"))
        if remaining_qty <= _QTY_EPSILON:
            continue
        existing_labels = frappe.get_all(
            "KTA Stock Label",
            filters={"label_type": ["in", ["Depo Giriş Etiketi", "İş Emri Etiketi"]]},
            or_filters=[["sut_barcode", "=", batch_no], ["batch", "=", batch_no]],
            pluck="name",
        )
        for lbl_name in existing_labels or []:
            frappe.db.set_value("KTA Stock Label", lbl_name, "qty", remaining_qty)


def _classify_label_entry_status(
    batch_no: str | None,
    qty: float,
    label_map: dict[str, dict],
    multi_wh_map: dict[str, dict] | None = None,
) -> tuple[str, dict | None]:
    lbl = label_map.get(batch_no) if batch_no else None
    if not is_standard_kta_box_batch(batch_no):
        return "legacy_batch", lbl
    if not lbl or not lbl.get("name"):
        return "missing_label", None
    lbl_qty = flt(lbl.get("qty"))
    if abs(lbl_qty - flt(qty)) <= _QTY_EPSILON:
        return "valid", lbl
    multi_info = (multi_wh_map or {}).get(batch_no) if batch_no else None
    if (
        multi_info
        and multi_info.get("is_multi_warehouse")
        and abs(lbl_qty - flt(multi_info.get("total_batch_qty"))) <= _QTY_EPSILON
    ):
        return "valid", lbl
    return "qty_changed", lbl


def _compute_label_health_summary_map(sr_names: list[str]) -> dict[str, dict]:
    if not sr_names:
        return {}

    summary_map: dict[str, dict] = {
        name: {
            "total_positive": 0,
            "valid": 0,
            "qty_changed": 0,
            "missing_label": 0,
            "legacy_batch": 0,
            "non_valid_count": 0,
            "label_health": "empty",
        }
        for name in sr_names
    }

    item_rows = frappe.get_all(
        "Stock Reconciliation Item",
        filters={"parent": ["in", sr_names]},
        fields=["parent", "batch_no", "qty", "serial_and_batch_bundle"],
        order_by="parent asc, idx asc",
    )
    if not item_rows:
        return summary_map

    bundle_names = list(
        {
            row.serial_and_batch_bundle
            for row in item_rows
            if row.get("serial_and_batch_bundle")
        }
    )
    bundle_entries_map = _load_bundle_inward_entries_map(bundle_names)

    extracted_by_parent: list[tuple[str, dict]] = []
    standard_batches: set[str] = set()
    for row in item_rows:
        for entry in _extract_reco_row_batches(None, row, bundle_entries_map):
            extracted_by_parent.append((row.parent, entry))
            batch_no = entry.get("batch_no")
            if batch_no and is_standard_kta_box_batch(batch_no):
                standard_batches.add(batch_no)

    label_map = _load_label_map_for_batches(list(standard_batches))
    multi_wh_map = _load_multi_warehouse_batch_context(list(standard_batches))

    for parent, entry in extracted_by_parent:
        stats = summary_map.get(parent)
        if stats is None:
            continue
        status, _ = _classify_label_entry_status(
            entry.get("batch_no"),
            flt(entry.get("qty")),
            label_map,
            multi_wh_map=multi_wh_map,
        )
        stats["total_positive"] += 1
        stats[status] += 1

    for stats in summary_map.values():
        non_valid = (
            stats["qty_changed"] + stats["missing_label"] + stats["legacy_batch"]
        )
        stats["non_valid_count"] = non_valid
        if non_valid > 0:
            stats["label_health"] = "non_valid"
        elif stats["total_positive"] == 0:
            stats["label_health"] = "empty"
        else:
            stats["label_health"] = "valid"

    return summary_map


def _format_stock_reco_list_rows(
    headers: list[dict],
    count_map: dict[str, dict],
    health_map: dict[str, dict],
) -> list[dict]:
    result = []
    for row in headers:
        c = count_map.get(row.name)
        h = health_map.get(row.name) or {
            "valid": 0,
            "qty_changed": 0,
            "missing_label": 0,
            "legacy_batch": 0,
            "non_valid_count": 0,
            "label_health": "empty",
        }
        result.append(
            {
                "name": row.name,
                "posting_date": str(row.posting_date) if row.posting_date else None,
                "posting_time": str(row.posting_time) if row.posting_time else None,
                "purpose": row.purpose,
                "set_warehouse": row.set_warehouse,
                "company": row.company,
                "docstatus": cint(row.docstatus),
                "owner": row.owner,
                "modified": str(row.modified) if row.modified else None,
                "item_count": cint(c.item_count) if c else 0,
                "positive_item_count": cint(c.positive_item_count) if c else 0,
                "non_valid_count": cint(h["non_valid_count"]),
                "valid_count": cint(h["valid"]),
                "legacy_count": cint(h["legacy_batch"]),
                "missing_label_count": cint(h["missing_label"]),
                "qty_changed_count": cint(h["qty_changed"]),
                "label_health": h["label_health"],
            }
        )
    return result


@frappe.whitelist()
def list_stock_reconciliations(
    status_filter: str = "all",
    warehouse: str | None = None,
    search: str | None = None,
    limit: int = 50,
    label_health_filter: str = "all",
) -> list[dict]:
    """List Draft and Submitted Stock Reconciliations with optional warehouse/search/health filters."""
    frappe.has_permission("Stock Reconciliation", "read", throw=True)

    health_key = (label_health_filter or "all").strip().lower()
    if health_key not in ("all", "non_valid", "valid"):
        health_key = "all"

    row_limit = min(max(cint(limit) or 50, 1), 200)
    where_sql, params = _build_stock_reco_list_where(status_filter, warehouse, search)

    if health_key == "all":
        headers = _fetch_stock_reco_headers(where_sql, params, limit=row_limit)
        if not headers:
            return []
        names = [row.name for row in headers]
        health_map = _compute_label_health_summary_map(names)
        count_map = _fetch_stock_reco_item_counts(names)
        return _format_stock_reco_list_rows(headers, count_map, health_map)

    scan_page_size = 100
    offset = 0
    matched_headers: list[dict] = []
    matched_health_map: dict[str, dict] = {}

    while len(matched_headers) < row_limit:
        page = _fetch_stock_reco_headers(
            where_sql, params, limit=scan_page_size, offset=offset
        )
        if not page:
            break

        page_names = [row.name for row in page]
        page_health_map = _compute_label_health_summary_map(page_names)

        for row in page:
            h = page_health_map.get(row.name) or {}
            non_valid_count = cint(h.get("non_valid_count"))
            is_match = (
                non_valid_count > 0
                if health_key == "non_valid"
                else non_valid_count == 0
            )
            if is_match:
                matched_headers.append(row)
                matched_health_map[row.name] = h
                if len(matched_headers) >= row_limit:
                    break

        if len(page) < scan_page_size:
            break
        offset += scan_page_size

    if not matched_headers:
        return []

    matched_names = [row.name for row in matched_headers]
    count_map = _fetch_stock_reco_item_counts(matched_names)
    return _format_stock_reco_list_rows(matched_headers, count_map, matched_health_map)


def _load_bundle_inward_entries_map(bundle_names: list[str]) -> dict[str, list[dict]]:
    if not bundle_names:
        return {}
    entries = frappe.get_all(
        "Serial and Batch Entry",
        filters={
            "parent": ["in", bundle_names],
            "parenttype": "Serial and Batch Bundle",
            "is_outward": 0,
            "qty": [">", 0],
        },
        fields=["parent", "batch_no", "qty"],
        order_by="idx asc",
    )
    grouped: dict[str, list[dict]] = {}
    for entry in entries:
        grouped.setdefault(entry.parent, []).append(
            {"batch_no": entry.batch_no, "qty": flt(entry.qty)}
        )
    return grouped


def _extract_reco_row_batches(
    doc, row, bundle_entries_map: dict[str, list[dict]] | None = None
) -> list[dict]:
    """Resolve counted batch/qty pairs for a Stock Reconciliation Item row (v15 bundle-aware)."""
    bundle_name = row.get("serial_and_batch_bundle")
    if bundle_name:
        if bundle_entries_map is not None:
            entries = bundle_entries_map.get(bundle_name) or []
        else:
            entries = (
                _load_bundle_inward_entries_map([bundle_name]).get(bundle_name) or []
            )
        positive_entries = [e for e in entries if flt(e.get("qty")) > 0]
        if positive_entries:
            return positive_entries

    if flt(row.get("qty")) > 0:
        return [{"batch_no": row.get("batch_no"), "qty": flt(row.get("qty"))}]

    return []


def _load_label_map_for_batches(batches: list[str]) -> dict[str, dict]:
    if not batches:
        return {}
    labels = frappe.get_all(
        "KTA Stock Label",
        filters={"label_type": ["in", ["Depo Giriş Etiketi", "İş Emri Etiketi"]]},
        or_filters=[["sut_barcode", "in", batches], ["batch", "in", batches]],
        fields=["name", "sut_barcode", "batch", "qty", "label_type"],
        order_by="creation asc",
    )
    label_map: dict[str, dict] = {}
    for lbl in labels:
        if lbl.sut_barcode and lbl.sut_barcode not in label_map:
            label_map[lbl.sut_barcode] = lbl
        if lbl.batch and lbl.batch not in label_map:
            label_map[lbl.batch] = lbl
    return label_map


@frappe.whitelist()
def get_stock_reconciliation_label_preview(stock_reconciliation: str) -> dict:
    """Build v15-aware label health preview for a Draft or Submitted Stock Reconciliation."""
    frappe.has_permission("Stock Reconciliation", "read", throw=True)
    doc = frappe.get_doc("Stock Reconciliation", stock_reconciliation)

    bundle_names = list(
        {
            row.serial_and_batch_bundle
            for row in (doc.items or [])
            if row.get("serial_and_batch_bundle")
        }
    )
    bundle_entries_map = _load_bundle_inward_entries_map(bundle_names)

    item_codes = list(
        {row.item_code for row in (doc.items or []) if row.get("item_code")}
    )
    item_meta_map: dict[str, dict] = {}
    if item_codes:
        for it in frappe.get_all(
            "Item",
            filters={"name": ["in", item_codes]},
            fields=["name", "item_name", "stock_uom", "has_batch_no"],
        ):
            item_meta_map[it.name] = it

    extracted_entries: list[tuple[object, dict]] = []
    batch_set: set[str] = set()
    for row in doc.items or []:
        for entry in _extract_reco_row_batches(doc, row, bundle_entries_map):
            extracted_entries.append((row, entry))
            if entry.get("batch_no"):
                batch_set.add(entry["batch_no"])

    label_map = _load_label_map_for_batches(list(batch_set))
    standard_batches = [b for b in batch_set if is_standard_kta_box_batch(b)]
    multi_wh_map = _load_multi_warehouse_batch_context(standard_batches)

    preview_rows: list[dict] = []
    summary = {
        "total_positive": 0,
        "valid": 0,
        "qty_changed": 0,
        "missing_label": 0,
        "legacy_batch": 0,
    }

    for row, entry in extracted_entries:
        batch_no = entry.get("batch_no")
        qty = flt(entry.get("qty"))
        item_info = item_meta_map.get(row.item_code) or {}
        has_batch_no = cint(item_info.get("has_batch_no"))
        is_standard = is_standard_kta_box_batch(batch_no)
        is_legacy = not is_standard

        status, lbl = _classify_label_entry_status(
            batch_no, qty, label_map, multi_wh_map=multi_wh_map
        )
        label_name = str(lbl.get("name")) if lbl and lbl.get("name") else None
        label_qty = flt(lbl.get("qty")) if lbl else None
        label_type = lbl.get("label_type") if lbl else None

        multi_info = (multi_wh_map.get(batch_no) or {}) if batch_no else {}
        is_multi_wh = bool(multi_info.get("is_multi_warehouse"))
        wh_count = cint(multi_info.get("warehouse_count"))
        total_batch_qty = (
            flt(multi_info.get("total_batch_qty"))
            if multi_info.get("total_batch_qty") is not None
            else None
        )
        other_warehouses = (
            [w for w in (multi_info.get("warehouses") or []) if w != row.warehouse]
            if is_multi_wh
            else []
        )

        summary["total_positive"] += 1
        summary[status] += 1

        preview_rows.append(
            {
                "row_name": row.name,
                "row_idx": cint(row.idx),
                "item_code": row.item_code,
                "item_name": row.get("item_name")
                or item_info.get("item_name")
                or row.item_code,
                "uom": row.get("stock_uom") or item_info.get("stock_uom"),
                "warehouse": row.warehouse,
                "batch_no": batch_no,
                "is_standard_batch": is_standard,
                "is_legacy": is_legacy,
                "qty": qty,
                "current_qty": flt(row.get("current_qty")),
                "label_name": label_name,
                "label_qty": label_qty,
                "label_type": label_type,
                "status": status,
                "suggested_mode1_selected": status != "valid",
                "has_batch_no": has_batch_no,
                "is_multi_warehouse": is_multi_wh,
                "warehouse_count": wh_count,
                "total_batch_qty": total_batch_qty,
                "other_warehouses": other_warehouses,
            }
        )

    preview_rows.sort(
        key=lambda r: (
            str(r.get("item_code") or ""),
            str(r.get("warehouse") or ""),
            str(r.get("batch_no") or ""),
            cint(r.get("row_idx")),
        )
    )

    return {
        "doc": {
            "name": doc.name,
            "docstatus": cint(doc.docstatus),
            "posting_date": str(doc.posting_date) if doc.posting_date else None,
            "posting_time": str(doc.posting_time) if doc.posting_time else None,
            "set_warehouse": doc.set_warehouse,
            "company": doc.company,
            "purpose": doc.purpose,
        },
        "rows": preview_rows,
        "summary": summary,
    }


def _parse_selected_items(selected_items: list[dict] | str) -> list[dict]:
    if isinstance(selected_items, str):
        parsed = json.loads(selected_items) if selected_items.strip() else []
    else:
        parsed = list(selected_items or [])

    if not isinstance(parsed, list) or not parsed:
        frappe.throw(_("Lütfen en az bir satır seçin."))

    return parsed


def _resolve_reco_row(doc, sel: dict, bundle_entries_map: dict[str, list[dict]]):
    row_name = sel.get("row_name")
    if row_name:
        for row in doc.items:
            if row.name == row_name:
                return row
        frappe.throw(_("Seçilen satır bulunamadı: {0}").format(row_name))

    sel_item = sel.get("item_code")
    sel_wh = sel.get("warehouse")
    sel_batch = (
        sel.get("batch_no")
        if sel.get("batch_no") is not None
        else sel.get("source_batch")
    )
    for row in doc.items:
        if row.item_code != sel_item or row.warehouse != sel_wh:
            continue
        row_batches = [
            e.get("batch_no")
            for e in _extract_reco_row_batches(doc, row, bundle_entries_map)
        ]
        if sel_batch in row_batches or row.get("batch_no") == sel_batch:
            return row

    frappe.throw(
        _("Seçilen ürün/depo satırı bulunamadı: {0} ({1})").format(sel_item, sel_wh)
    )


def _resolve_selection_batch_and_qty(
    doc, row, sel: dict, bundle_entries_map: dict[str, list[dict]]
) -> tuple[str | None, float]:
    sel_batch = (
        sel.get("batch_no")
        if sel.get("batch_no") is not None
        else sel.get("source_batch")
    )
    extracted = _extract_reco_row_batches(doc, row, bundle_entries_map)

    if sel_batch is None and extracted:
        sel_batch = extracted[0].get("batch_no")

    if sel.get("qty") is not None:
        target_qty = flt(sel.get("qty"))
    else:
        matched_entry = next(
            (e for e in extracted if e.get("batch_no") == sel_batch), None
        )
        target_qty = (
            flt(matched_entry.get("qty")) if matched_entry else flt(row.get("qty"))
        )

    return sel_batch, target_qty


def _validate_box_splits(splits_raw, expected_qty: float) -> list[float] | None:
    if not splits_raw:
        return None
    splits = [flt(q) for q in splits_raw]
    if any(q <= 0 for q in splits):
        frappe.throw(_("Tüm kutu miktarları sıfırdan büyük olmalıdır."))
    if abs(sum(splits) - flt(expected_qty)) > _QTY_EPSILON:
        frappe.throw(
            _("Kutu kırılım toplamı ({0}) satır miktarı ({1}) ile eşleşmiyor.").format(
                sum(splits), flt(expected_qty)
            )
        )
    return splits


def _get_reco_row_rate(row) -> float:
    rate = flt(row.get("valuation_rate")) or flt(row.get("current_valuation_rate"))
    if rate > 0:
        return rate
    return flt(
        frappe.db.get_value(
            "Bin",
            {"item_code": row.item_code, "warehouse": row.warehouse},
            "valuation_rate",
        )
    )


def _get_batch_inherited_meta(batch_no: str | None) -> dict:
    if not batch_no or not frappe.db.exists("Batch", batch_no):
        return {}
    return (
        frappe.db.get_value(
            "Batch",
            batch_no,
            [
                "supplier",
                "reference_doctype",
                "reference_name",
                "manufacturing_date",
                "expiry_date",
                "stock_uom",
            ],
            as_dict=True,
        )
        or {}
    )


def _resolve_current_qty_for_zero_out(row, batch_no: str | None) -> float:
    curr_qty = flt(row.get("current_qty"))
    if curr_qty > 0:
        return curr_qty
    if batch_no:
        balances = get_batch_ledger_balances(row.item_code, batch_no)
        return flt(
            sum(flt(b["qty"]) for b in balances if b["warehouse"] == row.warehouse)
        )
    return 0.0


def _clear_draft_row_bundles(row, cleared_bundles: set[str]) -> None:
    for field in ("serial_and_batch_bundle", "current_serial_and_batch_bundle"):
        b_name = row.get(field)
        if b_name:
            cleared_bundles.add(b_name)
            row.set(field, None)
    row.use_serial_batch_fields = 1


def _cleanup_orphan_draft_bundles(doc, cleared_bundles: set[str]) -> None:
    if not cleared_bundles:
        return
    still_used = {
        val
        for row in doc.items
        for val in (
            row.get("serial_and_batch_bundle"),
            row.get("current_serial_and_batch_bundle"),
        )
        if val
    }
    for bundle_name in cleared_bundles - still_used:
        if (
            frappe.db.get_value("Serial and Batch Bundle", bundle_name, "docstatus")
            == 0
        ):
            frappe.delete_doc(
                "Serial and Batch Bundle", bundle_name, ignore_permissions=True
            )


def _append_reco_batch_row(
    doc,
    template_row,
    batch_no: str,
    qty: float,
    rate: float,
    allow_zero: int,
):
    return doc.append(
        "items",
        {
            "item_code": template_row.item_code,
            "item_name": template_row.get("item_name"),
            "warehouse": template_row.warehouse,
            "batch_no": batch_no,
            "qty": flt(qty),
            "current_qty": 0,
            "valuation_rate": rate,
            "allow_zero_valuation_rate": allow_zero,
            "use_serial_batch_fields": 1,
        },
    )


def _reorder_inserted_reco_rows(doc, inserted_after: dict[int, list[object]]) -> None:
    if not inserted_after:
        return
    inserted_ids = {id(r) for rows in inserted_after.values() for r in rows}
    reordered = []
    for row in doc.items:
        if id(row) in inserted_ids:
            continue
        reordered.append(row)
        reordered.extend(inserted_after.get(id(row), []))
    doc.items = reordered
    for i, row in enumerate(doc.items, start=1):
        row.idx = i


@frappe.whitelist(methods=["POST"])
def submit_and_print_stock_reconciliation(
    stock_reconciliation: str,
    selected_items: list[dict] | str,
    print_labels: int = 1,
    submit_doc: int | str = 1,
) -> dict:
    """Expand/standardize selected Draft rows in-place, optionally submit Stock Reconciliation, and print labels."""
    parsed_items = _parse_selected_items(selected_items)
    doc = frappe.get_doc("Stock Reconciliation", stock_reconciliation)
    frappe.has_permission("Stock Reconciliation", "write", doc=doc, throw=True)
    if cint(submit_doc) == 1:
        frappe.has_permission("Stock Reconciliation", "submit", doc=doc, throw=True)

    if doc.docstatus != 0:
        frappe.throw(
            _("Yalnızca Taslak (Draft) sayım belgeleri bu işlemle onaylanabilir.")
        )

    bundle_names = [
        r.serial_and_batch_bundle
        for r in (doc.items or [])
        if r.get("serial_and_batch_bundle")
    ]
    bundle_entries_map = _load_bundle_inward_entries_map(bundle_names)

    validated_selections: list[
        tuple[object, dict, str | None, float, list[float] | None]
    ] = []
    for sel in parsed_items:
        row = _resolve_reco_row(doc, sel, bundle_entries_map)
        source_batch, target_qty = _resolve_selection_batch_and_qty(
            doc, row, sel, bundle_entries_map
        )
        if target_qty <= 0:
            frappe.throw(_("Seçili satır miktarı sıfırdan büyük olmalıdır."))
        splits = _validate_box_splits(sel.get("box_splits"), target_qty)
        validated_selections.append((row, sel, source_batch, target_qty, splits))

    cleared_bundles: set[str] = set()
    labels_to_upsert: list[tuple[str, str, str, float]] = []
    touched_pairs: set[tuple[str, str]] = set()
    resync_multi_batches: set[tuple[str, str]] = set()
    inserted_after: dict[int, list[object]] = {}

    for orig_row, sel, source_batch, target_qty, splits in validated_selections:
        convert_legacy = cint(sel.get("convert_legacy"))
        split_sibling_box = cint(sel.get("split_sibling_box"))
        is_std = is_standard_kta_box_batch(source_batch)
        has_multi_split = bool(splits and len(splits) >= 2)
        rate = _get_reco_row_rate(orig_row)
        allow_zero = 1 if rate <= 0 else 0
        source_meta = _get_batch_inherited_meta(source_batch)

        if convert_legacy or (not is_std and has_multi_split):
            target_splits = splits if splits else [target_qty]
            base_lot = generate_new_base_lot(
                item_code=orig_row.item_code,
                reference_doctype=source_meta.get("reference_doctype"),
                reference_name=source_meta.get("reference_name"),
                manufacturing_date=source_meta.get("manufacturing_date"),
                supplier=source_meta.get("supplier"),
                expiry_date=source_meta.get("expiry_date"),
                stock_uom=source_meta.get("stock_uom"),
            )
            new_batches = allocate_next_box_batches(
                base_lot=base_lot,
                count=len(target_splits),
                item_code=orig_row.item_code,
                source_meta=source_meta,
            )

            _clear_draft_row_bundles(orig_row, cleared_bundles)
            orig_current_qty = _resolve_current_qty_for_zero_out(orig_row, source_batch)

            if source_batch and orig_current_qty > 0:
                orig_row.batch_no = source_batch
                orig_row.qty = 0
                orig_row.current_qty = orig_current_qty
                orig_row.valuation_rate = rate
                orig_row.current_valuation_rate = (
                    flt(orig_row.get("current_valuation_rate")) or rate
                )
                orig_row.allow_zero_valuation_rate = allow_zero
                touched_pairs.add((orig_row.item_code, source_batch))
                rows_to_add = list(zip(new_batches, target_splits))
            else:
                if source_batch:
                    touched_pairs.add((orig_row.item_code, source_batch))
                orig_row.batch_no = new_batches[0]
                orig_row.qty = target_splits[0]
                orig_row.current_qty = 0
                orig_row.valuation_rate = rate
                orig_row.allow_zero_valuation_rate = allow_zero
                rows_to_add = list(zip(new_batches[1:], target_splits[1:]))

            for new_batch, split_qty in rows_to_add:
                new_row = _append_reco_batch_row(
                    doc, orig_row, new_batch, split_qty, rate, allow_zero
                )
                inserted_after.setdefault(id(orig_row), []).append(new_row)

            for new_batch, split_qty in zip(new_batches, target_splits):
                labels_to_upsert.append(
                    (orig_row.item_code, orig_row.warehouse, new_batch, split_qty)
                )
                touched_pairs.add((orig_row.item_code, new_batch))

        elif is_std and split_sibling_box == 1:
            target_splits = splits if splits else [target_qty]
            new_batches = allocate_next_box_batches(
                base_lot=extract_base_lot(source_batch),
                count=len(target_splits),
                item_code=orig_row.item_code,
                source_meta=source_meta,
            )

            _clear_draft_row_bundles(orig_row, cleared_bundles)
            orig_current_qty = _resolve_current_qty_for_zero_out(orig_row, source_batch)

            if source_batch and orig_current_qty > 0:
                orig_row.batch_no = source_batch
                orig_row.qty = 0
                orig_row.current_qty = orig_current_qty
                orig_row.valuation_rate = rate
                orig_row.current_valuation_rate = (
                    flt(orig_row.get("current_valuation_rate")) or rate
                )
                orig_row.allow_zero_valuation_rate = allow_zero
                rows_to_add = list(zip(new_batches, target_splits))
            else:
                orig_row.batch_no = new_batches[0]
                orig_row.qty = target_splits[0]
                orig_row.current_qty = 0
                orig_row.valuation_rate = rate
                orig_row.allow_zero_valuation_rate = allow_zero
                rows_to_add = list(zip(new_batches[1:], target_splits[1:]))

            for new_batch, split_qty in rows_to_add:
                new_row = _append_reco_batch_row(
                    doc, orig_row, new_batch, split_qty, rate, allow_zero
                )
                inserted_after.setdefault(id(orig_row), []).append(new_row)

            for new_batch, split_qty in zip(new_batches, target_splits):
                labels_to_upsert.append(
                    (orig_row.item_code, orig_row.warehouse, new_batch, split_qty)
                )
                touched_pairs.add((orig_row.item_code, new_batch))

            if source_batch:
                resync_multi_batches.add((orig_row.item_code, source_batch))
                touched_pairs.add((orig_row.item_code, source_batch))

        elif is_std and splits and len(splits) >= 2:
            _clear_draft_row_bundles(orig_row, cleared_bundles)
            orig_row.batch_no = source_batch
            orig_row.qty = splits[0]
            orig_row.valuation_rate = rate
            orig_row.allow_zero_valuation_rate = allow_zero

            extra_batches = allocate_next_box_batches(
                base_lot=extract_base_lot(source_batch),
                count=len(splits) - 1,
                item_code=orig_row.item_code,
                source_meta=source_meta,
            )
            for extra_batch, split_qty in zip(extra_batches, splits[1:]):
                new_row = _append_reco_batch_row(
                    doc, orig_row, extra_batch, split_qty, rate, allow_zero
                )
                inserted_after.setdefault(id(orig_row), []).append(new_row)

            labels_to_upsert.append(
                (orig_row.item_code, orig_row.warehouse, source_batch, splits[0])
            )
            touched_pairs.add((orig_row.item_code, source_batch))
            for extra_batch, split_qty in zip(extra_batches, splits[1:]):
                labels_to_upsert.append(
                    (orig_row.item_code, orig_row.warehouse, extra_batch, split_qty)
                )
                touched_pairs.add((orig_row.item_code, extra_batch))

        else:
            if splits:
                orig_row.qty = splits[0]
            if not orig_row.get("batch_no") and source_batch:
                _clear_draft_row_bundles(orig_row, cleared_bundles)
                orig_row.batch_no = source_batch
            elif orig_row.get("serial_and_batch_bundle"):
                _clear_draft_row_bundles(orig_row, cleared_bundles)
            orig_row.use_serial_batch_fields = 1
            if source_batch:
                eff_qty = splits[0] if splits else target_qty
                labels_to_upsert.append(
                    (orig_row.item_code, orig_row.warehouse, source_batch, eff_qty)
                )
                touched_pairs.add((orig_row.item_code, source_batch))

    _reorder_inserted_reco_rows(doc, inserted_after)
    doc.save(ignore_permissions=True)
    _cleanup_orphan_draft_bundles(doc, cleared_bundles)
    if cint(submit_doc) == 1:
        doc.submit()

    upsert_std_batches = {
        bn for _, _, bn, _ in labels_to_upsert if bn and is_standard_kta_box_batch(bn)
    }
    resync_std_batches = {
        bn for _, bn in resync_multi_batches if bn and is_standard_kta_box_batch(bn)
    }
    post_multi_wh_map = _load_multi_warehouse_batch_context(
        list(upsert_std_batches | resync_std_batches)
    )

    label_names: list[str] = []
    qty_overrides: dict[str, float] = {}
    warehouse_overrides: dict[str, str] = {}
    upserted_batch_set: set[str] = set()

    for item_code, wh, batch_no, box_qty in labels_to_upsert:
        if not batch_no or flt(box_qty) <= 0:
            continue
        multi_info = post_multi_wh_map.get(batch_no) or {}
        is_multi = bool(multi_info.get("is_multi_warehouse"))
        db_qty = flt(multi_info.get("total_batch_qty")) if is_multi else flt(box_qty)
        lbl_name = upsert_box_label(
            item_code=item_code,
            batch_no=batch_no,
            qty=db_qty,
            target_warehouse=wh,
            reference_doctype="Stock Reconciliation",
            reference_name=doc.name,
            posting_date=doc.posting_date,
            fallback_ref="SAYIM",
        )
        upserted_batch_set.add(batch_no)
        if lbl_name is not None:
            lbl_str = str(lbl_name)
            if lbl_str not in label_names:
                label_names.append(lbl_str)
            if is_multi:
                qty_overrides[lbl_str] = flt(box_qty)
                if wh:
                    warehouse_overrides[lbl_str] = wh

    if resync_multi_batches:
        _resync_remaining_batch_labels(
            resync_multi_batches, upserted_batch_set, post_multi_wh_map
        )

    if touched_pairs and cint(submit_doc) == 1:
        LabelPrinter.clear_empty_labels(pairs=list(touched_pairs))

    queued_print_count = 0
    if cint(print_labels) == 1 and label_names:
        enqueue_kwargs = {
            "source_doctype": "Stock Reconciliation",
            "source_name": doc.name,
        }
        if qty_overrides:
            enqueue_kwargs["qty_overrides"] = qty_overrides
        if warehouse_overrides:
            enqueue_kwargs["warehouse_overrides"] = warehouse_overrides
        print_res = enqueue_print_labels_by_names(label_names, **enqueue_kwargs)
        queued_print_count = cint(print_res.get("queued"))

    return {
        "stock_reconciliation": doc.name,
        "docstatus": doc.docstatus,
        "labels": label_names,
        "queued_print_count": queued_print_count,
        "qty_overrides": qty_overrides,
        "warehouse_overrides": warehouse_overrides,
    }


@frappe.whitelist(methods=["POST"])
def relabel_submitted_stock_reconciliation(
    stock_reconciliation: str,
    selected_items: list[dict] | str,
    print_labels: int = 1,
) -> dict:
    """Relabel or split boxes on an already-submitted Stock Reconciliation."""
    parsed_items = _parse_selected_items(selected_items)
    doc = frappe.get_doc("Stock Reconciliation", stock_reconciliation)
    frappe.has_permission("Stock Reconciliation", "write", doc=doc, throw=True)

    if doc.docstatus != 1:
        frappe.throw(
            _(
                "Bu işlem yalnızca onaylanmış (Submitted) sayım belgeleri için kullanılabilir."
            )
        )

    bundle_names = [
        r.serial_and_batch_bundle
        for r in (doc.items or [])
        if r.get("serial_and_batch_bundle")
    ]
    bundle_entries_map = _load_bundle_inward_entries_map(bundle_names)

    validated_selections: list[
        tuple[object, dict, str | None, float, list[float] | None]
    ] = []
    for sel in parsed_items:
        row = _resolve_reco_row(doc, sel, bundle_entries_map)
        source_batch, target_qty = _resolve_selection_batch_and_qty(
            doc, row, sel, bundle_entries_map
        )
        if not source_batch:
            frappe.throw(
                _(
                    "Parti numarası olmayan satır için etiketleme/bölme yapılamaz: {0}"
                ).format(row.item_code)
            )
        if target_qty <= 0:
            frappe.throw(_("Seçili satır miktarı sıfırdan büyük olmalıdır."))
        splits = _validate_box_splits(sel.get("box_splits"), target_qty)
        validated_selections.append((row, sel, source_batch, target_qty, splits))

    is_reco_manager = any(
        role in frappe.get_roles()
        for role in ("Stock Reconciliation Manager", "System Manager")
    )

    created_se_names: list[str] = []
    label_names: list[str] = []
    touched_pairs: set[tuple[str, str]] = set()
    resync_multi_batches: set[tuple[str, str]] = set()
    pending_labels: list[tuple[str, str, str, float]] = []

    for orig_row, sel, source_batch, target_qty, splits in validated_selections:
        convert_legacy = cint(sel.get("convert_legacy"))
        split_sibling_box = cint(sel.get("split_sibling_box"))
        is_std = is_standard_kta_box_batch(source_batch)

        if is_std and split_sibling_box == 1:
            target_splits = splits if splits else [target_qty]
            split_res = create_package_split_repack(
                item_code=orig_row.item_code,
                source_warehouse=orig_row.warehouse,
                target_warehouse=orig_row.warehouse,
                source_batch=source_batch,
                split_qtys=target_splits,
                remarks=_("Sayım sonrası kardeş koli ayrıştırma ({0})").format(
                    doc.name
                ),
                posting_date=doc.posting_date,
                ignore_reco_lock=is_reco_manager,
            )
            created_se_names.append(split_res["stock_entry"])
            touched_pairs.add((orig_row.item_code, source_batch))
            resync_multi_batches.add((orig_row.item_code, source_batch))
            for created in split_res["created_batches"]:
                pending_labels.append(
                    (
                        orig_row.item_code,
                        orig_row.warehouse,
                        created["batch_no"],
                        flt(created["qty"]),
                    )
                )
                touched_pairs.add((orig_row.item_code, created["batch_no"]))
            continue

        if not convert_legacy and (not splits or len(splits) <= 1):
            eff_qty = splits[0] if splits else target_qty
            pending_labels.append(
                (orig_row.item_code, orig_row.warehouse, source_batch, flt(eff_qty))
            )
            touched_pairs.add((orig_row.item_code, source_batch))
            continue

        if is_std and splits and len(splits) > 1 and not convert_legacy:
            split_res = create_package_split_repack(
                item_code=orig_row.item_code,
                source_warehouse=orig_row.warehouse,
                target_warehouse=orig_row.warehouse,
                source_batch=source_batch,
                split_qtys=splits[1:],
                remarks=_("Sayım sonrası koli bölme ({0})").format(doc.name),
                posting_date=doc.posting_date,
                ignore_reco_lock=is_reco_manager,
            )
            created_se_names.append(split_res["stock_entry"])
            pending_labels.append(
                (orig_row.item_code, orig_row.warehouse, source_batch, flt(splits[0]))
            )
            touched_pairs.add((orig_row.item_code, source_batch))
            for created in split_res["created_batches"]:
                pending_labels.append(
                    (
                        orig_row.item_code,
                        orig_row.warehouse,
                        created["batch_no"],
                        flt(created["qty"]),
                    )
                )
                touched_pairs.add((orig_row.item_code, created["batch_no"]))
        else:
            target_splits = splits if splits else [target_qty]
            split_res = create_package_split_repack(
                item_code=orig_row.item_code,
                source_warehouse=orig_row.warehouse,
                target_warehouse=orig_row.warehouse,
                source_batch=source_batch,
                split_qtys=target_splits,
                remarks=_("Sayım sonrası standart koli dönüştürme ({0})").format(
                    doc.name
                ),
                posting_date=doc.posting_date,
                ignore_reco_lock=is_reco_manager,
            )
            created_se_names.append(split_res["stock_entry"])
            touched_pairs.add((orig_row.item_code, source_batch))
            for created in split_res["created_batches"]:
                pending_labels.append(
                    (
                        orig_row.item_code,
                        orig_row.warehouse,
                        created["batch_no"],
                        flt(created["qty"]),
                    )
                )
                touched_pairs.add((orig_row.item_code, created["batch_no"]))

    pending_std_batches = {
        bn for _, _, bn, _ in pending_labels if bn and is_standard_kta_box_batch(bn)
    }
    resync_std_batches = {
        bn for _, bn in resync_multi_batches if bn and is_standard_kta_box_batch(bn)
    }
    post_multi_wh_map = _load_multi_warehouse_batch_context(
        list(pending_std_batches | resync_std_batches)
    )

    qty_overrides: dict[str, float] = {}
    warehouse_overrides: dict[str, str] = {}
    upserted_batch_set: set[str] = set()

    for item_code, wh, batch_no, box_qty in pending_labels:
        multi_info = post_multi_wh_map.get(batch_no) or {}
        is_multi = bool(multi_info.get("is_multi_warehouse"))
        db_qty = flt(multi_info.get("total_batch_qty")) if is_multi else flt(box_qty)
        lbl_name = upsert_box_label(
            item_code=item_code,
            batch_no=batch_no,
            qty=db_qty,
            target_warehouse=wh,
            reference_doctype="Stock Reconciliation",
            reference_name=doc.name,
            posting_date=doc.posting_date,
            fallback_ref="SAYIM",
        )
        upserted_batch_set.add(batch_no)
        if lbl_name is not None:
            lbl_str = str(lbl_name)
            if lbl_str not in label_names:
                label_names.append(lbl_str)
            if is_multi:
                qty_overrides[lbl_str] = flt(box_qty)
                if wh:
                    warehouse_overrides[lbl_str] = wh

    if resync_multi_batches:
        _resync_remaining_batch_labels(
            resync_multi_batches, upserted_batch_set, post_multi_wh_map
        )

    if touched_pairs:
        LabelPrinter.clear_empty_labels(pairs=list(touched_pairs))

    queued_print_count = 0
    if cint(print_labels) == 1 and label_names:
        enqueue_kwargs = {
            "source_doctype": "Stock Reconciliation",
            "source_name": doc.name,
        }
        if qty_overrides:
            enqueue_kwargs["qty_overrides"] = qty_overrides
        if warehouse_overrides:
            enqueue_kwargs["warehouse_overrides"] = warehouse_overrides
        print_res = enqueue_print_labels_by_names(label_names, **enqueue_kwargs)
        queued_print_count = cint(print_res.get("queued"))

    return {
        "stock_reconciliation": doc.name,
        "stock_entries": created_se_names,
        "labels": label_names,
        "queued_print_count": queued_print_count,
        "qty_overrides": qty_overrides,
        "warehouse_overrides": warehouse_overrides,
    }


def _parse_stock_reconciliation_names(
    stock_reconciliations: list[str] | str,
) -> list[str]:
    if isinstance(stock_reconciliations, str):
        parsed = (
            json.loads(stock_reconciliations) if stock_reconciliations.strip() else []
        )
    else:
        parsed = list(stock_reconciliations or [])

    if not isinstance(parsed, list):
        frappe.throw(
            _("En az bir Taslak sayım belgesi seçilmelidir."),
            frappe.ValidationError,
        )

    ordered_names = list(
        dict.fromkeys(str(name).strip() for name in parsed if str(name or "").strip())
    )
    if not ordered_names:
        frappe.throw(
            _("En az bir Taslak sayım belgesi seçilmelidir."),
            frappe.ValidationError,
        )
    return ordered_names


def _build_bulk_draft_selected_items(rows: list[dict]) -> tuple[list[dict], int]:
    selected_items: list[dict] = []
    skipped_non_batch = 0

    for r in rows or []:
        if flt(r.get("qty")) <= 0:
            continue
        if not cint(r.get("has_batch_no")):
            skipped_non_batch += 1
            continue

        selected_items.append(
            {
                "row_name": r["row_name"],
                "item_code": r["item_code"],
                "warehouse": r["warehouse"],
                "source_batch": r.get("batch_no") or None,
                "qty": flt(r["qty"]),
                "convert_legacy": 1
                if (not r.get("is_standard_batch") or r.get("is_legacy"))
                else 0,
                "box_splits": [flt(r["qty"])],
            }
        )

    return selected_items, skipped_non_batch


@frappe.whitelist(methods=["POST"])
def bulk_print_draft_stock_reconciliations(
    stock_reconciliations: list[str] | str,
) -> dict:
    """Save/standardize Draft Stock Reconciliations in caller order and print labels without submitting."""
    frappe.has_permission("Stock Reconciliation", "write", throw=True)
    ordered_sr_names = _parse_stock_reconciliation_names(stock_reconciliations)

    from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinterManager

    if not ZebraPrinterManager.get_printer_for_user(user=frappe.session.user):
        frappe.throw(
            _(
                "Kullanıcı için aktif Zebra yazıcı bulunamadı. Lütfen yazıcı ayarlarınızı kontrol edin."
            ),
            frappe.ValidationError,
        )

    processed_docs: list[dict] = []
    skipped_docs: list[dict] = []
    failed_docs: list[dict] = []
    ordered_print_batches: list[dict] = []
    total_labels = 0
    total_queued = 0
    skipped_non_batch_count = 0

    for sr_name in ordered_sr_names:
        try:
            doc_meta = frappe.db.get_value(
                "Stock Reconciliation",
                sr_name,
                ["name", "docstatus"],
                as_dict=True,
            )
            if not doc_meta:
                failed_docs.append(
                    {"name": sr_name, "error": _("Sayım belgesi bulunamadı.")}
                )
                continue

            if cint(doc_meta.docstatus) != 0:
                failed_docs.append(
                    {
                        "name": sr_name,
                        "error": _(
                            "Yalnızca Taslak (Draft) sayım belgeleri toplu yazdırılabilir."
                        ),
                    }
                )
                continue

            preview = get_stock_reconciliation_label_preview(sr_name)
            selected_items, doc_skipped_non_batch = _build_bulk_draft_selected_items(
                preview.get("rows") or []
            )
            skipped_non_batch_count += doc_skipped_non_batch

            if not selected_items:
                skipped_docs.append(
                    {
                        "name": sr_name,
                        "reason": _("Basılacak partili pozitif kalem bulunamadı."),
                        "skipped_non_batch_count": doc_skipped_non_batch,
                    }
                )
                continue

            res = submit_and_print_stock_reconciliation(
                stock_reconciliation=sr_name,
                selected_items=selected_items,
                print_labels=0,
                submit_doc=0,
            )
            doc_labels = [str(n) for n in (res.get("labels") or []) if n]
            label_count = len(doc_labels)
            if doc_labels:
                batch_entry = {
                    "label_names": doc_labels,
                    "source_doctype": "Stock Reconciliation",
                    "source_name": sr_name,
                }
                if res.get("qty_overrides"):
                    batch_entry["qty_overrides"] = res["qty_overrides"]
                if res.get("warehouse_overrides"):
                    batch_entry["warehouse_overrides"] = res["warehouse_overrides"]
                ordered_print_batches.append(batch_entry)
            processed_docs.append(
                {
                    "name": sr_name,
                    "label_count": label_count,
                    "queued_print_count": 0,
                    "skipped_non_batch_count": doc_skipped_non_batch,
                }
            )
            total_labels += label_count
        except Exception as exc:  # noqa: BLE001
            frappe.log_error(
                title=f"Bulk Draft SR Print Error: {sr_name}",
                message=frappe.get_traceback(),
            )
            failed_docs.append({"name": sr_name, "error": str(exc)})

    if ordered_print_batches:
        print_res = enqueue_ordered_print_batches(
            ordered_print_batches,
            user=frappe.session.user,
        )
        total_queued = cint(print_res.get("queued"))
        if total_queued > 0:
            for item in processed_docs:
                item["queued_print_count"] = item["label_count"]

    return {
        "processed_docs": processed_docs,
        "skipped_docs": skipped_docs,
        "failed_docs": failed_docs,
        "total_docs": len(processed_docs),
        "total_labels": total_labels,
        "total_queued": total_queued,
        "skipped_non_batch_count": skipped_non_batch_count,
    }
