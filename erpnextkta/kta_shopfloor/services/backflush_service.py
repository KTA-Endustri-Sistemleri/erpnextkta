# Copyright (c) 2026, KTA and Contributors
# See license.txt

import frappe
from erpnext.stock.get_item_details import get_default_cost_center
from frappe import _
from frappe.utils import cint, flt, nowdate, nowtime

from erpnextkta.overrides.company_wip_validation import (
    get_validated_rework_expense_account,
    get_validated_wip_consumption_account,
)
from erpnextkta.overrides.work_order import (
    REWORK_REASON_ECO,
    REWORK_REASON_QUALITY,
    REWORK_REASON_SHORTAGE,
    REWORK_SCOPE_WIP,
)


def _row_get(row, fieldname: str):
    """Safely read a field from a Document or dict-like Stock Entry row."""
    if isinstance(row, dict):
        return row.get(fieldname)
    return getattr(row, fieldname, None)


def _row_set(row, fieldname: str, value) -> None:
    """Safely set a field on a Document or dict-like Stock Entry row."""
    if isinstance(row, dict):
        row[fieldname] = value
    else:
        setattr(row, fieldname, value)


def _apply_wip_account_to_fg_only_items(se, wip_account: str | None) -> None:
    """Set expense_account on incoming FG/scrap rows when Stock Entry is FG-only."""
    items = getattr(se, "items", None)
    if not wip_account or not items:
        return

    has_source = any(bool(_row_get(d, "s_warehouse")) for d in items)
    has_target = any(bool(_row_get(d, "t_warehouse")) for d in items)
    if has_source or not has_target:
        return

    for d in items:
        if _row_get(d, "t_warehouse"):
            _row_set(d, "expense_account", wip_account)


def _compute_item_consumption_qty(
    item_op: str | None,
    operation: str,
    is_milestone: bool,
    preceding_op_names: set[str],
    wo_qty: float,
    yield_qty: float,
    required_qty: float,
    consumed_qty: float,
    is_final: bool,
    precision: int,
    target_op_qty: float | None,
    target_cumulative_qty: float,
    op_completed: float,
) -> float | None:
    """Compute raw material consumption quantity for a Work Order item.

    On short-close (is_final=True with cumulative qty < wo_qty), consumption is
    scaled proportionally to the cumulative target rather than draining the entire
    remaining Work Order balance. Full balance reconciliation (closing rounding drift)
    only occurs on full completion (cumulative qty >= wo_qty).
    """
    calc_precision = max(precision, 4) if is_final else precision

    if item_op == operation or (not item_op and is_milestone):
        if not is_final:
            return flt((flt(yield_qty) / wo_qty) * required_qty, precision)

        if target_op_qty is not None or op_completed > 0:
            eff_cumulative = target_cumulative_qty
        elif consumed_qty > 0 and required_qty > 0:
            inferred_completed = (consumed_qty / required_qty) * wo_qty
            eff_cumulative = min(wo_qty, inferred_completed + flt(yield_qty))
        else:
            eff_cumulative = min(wo_qty, flt(yield_qty))

        if wo_qty > 0 and flt(eff_cumulative, 3) >= flt(wo_qty, 3):
            item_qty = max(0.0, required_qty - consumed_qty)
        else:
            target_consumed = flt(
                (eff_cumulative / wo_qty) * required_qty, calc_precision
            )
            item_qty = max(0.0, target_consumed - consumed_qty)

        return flt(item_qty, calc_precision)

    if is_milestone and item_op in preceding_op_names:
        is_full_completion = bool(
            is_final and wo_qty > 0 and flt(target_cumulative_qty, 3) >= flt(wo_qty, 3)
        )
        if is_full_completion:
            item_qty = max(0.0, required_qty - consumed_qty)
        else:
            target_consumed = flt(
                (target_cumulative_qty / wo_qty) * required_qty, calc_precision
            )
            item_qty = max(0.0, target_consumed - consumed_qty)

        return flt(item_qty, calc_precision)

    return None


def _partition_rework_materials(
    wo, raw_materials: list[dict]
) -> tuple[list[dict], list[dict]]:
    """Split operation raw materials into (consumption_items, issue_items).

    For standard Work Orders, all raw materials stay in consumption_items.
    For Rework Work Orders on any operation (idx = 1, 2, ...):
    - Customer / ECO Revision: base FG + extra items -> consumption_items (WIP 151.01.002)
    - Quality Defect / Repair: base FG -> consumption_items (WIP), extra items -> issue_items (710/730)
    - Operational Shortage / Missing Component: extra items -> issue_items (710/730)
    """
    if cint(wo.get("custom_is_rework")) != 1:
        return list(raw_materials), []

    reason = (wo.get("custom_rework_reason") or "").strip()
    if reason == REWORK_REASON_ECO:
        return list(raw_materials), []

    consumption_items: list[dict] = []
    issue_items: list[dict] = []

    for rm in raw_materials:
        is_base = cint(rm.get("custom_is_rework_base_item") or 0) == 1
        if reason == REWORK_REASON_QUALITY and is_base:
            consumption_items.append(rm)
        elif reason in (REWORK_REASON_QUALITY, REWORK_REASON_SHORTAGE):
            issue_items.append(rm)
        else:
            consumption_items.append(rm)

    return consumption_items, issue_items


def _resolve_rm_source_batch(wo, rm: dict) -> str | None:
    """Resolve explicit batch override from Work Order Item or Rework Work Order header."""
    row_batch = (rm.get("custom_source_batch") or "").strip()
    if row_batch:
        return row_batch
    if cint(rm.get("custom_is_rework_base_item") or 0) == 1:
        header_batch = (wo.get("custom_rework_source_batch") or "").strip()
        if header_batch:
            return header_batch
    return None


def _build_outward_item_rows(
    wo, rm: dict, extra_fields: dict | None = None
) -> list[dict]:
    """Build Stock Entry Detail dicts for an outward row with hybrid batch allocation."""
    item_code = rm["item_code"]
    s_warehouse = rm.get("s_warehouse") or rm.get("source_warehouse")
    qty = flt(rm["qty"])
    source_batch = _resolve_rm_source_batch(wo, rm)

    base_row = {
        "item_code": item_code,
        "item_name": rm.get("item_name"),
        "description": rm.get("description"),
        "qty": qty,
        "uom": rm.get("uom") or rm.get("stock_uom"),
        "stock_uom": rm.get("stock_uom"),
        "conversion_factor": rm.get("conversion_factor", 1.0),
        "s_warehouse": s_warehouse,
        "t_warehouse": "",
        "original_item": rm.get("original_item"),
        "custom_original_item": rm.get("custom_original_item")
        or rm.get("original_item"),
    }
    if extra_fields:
        base_row.update(extra_fields)

    if source_batch:
        return [{**base_row, "batch_no": source_batch, "use_serial_batch_fields": 1}]

    if cint(wo.get("custom_is_rework")) != 1 or not s_warehouse or not item_code:
        return [base_row]

    has_batch_no = cint(frappe.db.get_value("Item", item_code, "has_batch_no") or 0)
    if not has_batch_no:
        return [base_row]

    auto_bundle = cint(
        frappe.db.get_single_value(
            "Stock Settings", "auto_create_serial_and_batch_bundle_for_outward"
        )
        or 0
    )
    based_on = (
        frappe.db.get_single_value("Stock Settings", "pick_serial_and_batch_based_on")
        or "FIFO"
    )
    if auto_bundle == 1 and based_on == "FIFO":
        return [{**base_row, "use_serial_batch_fields": 0}]

    from erpnext.stock.doctype.batch.batch import get_available_batches

    fifo_batches = (
        get_available_batches(
            frappe._dict(
                {
                    "item_code": item_code,
                    "warehouse": s_warehouse,
                    "posting_date": nowdate(),
                    "posting_time": nowtime(),
                    "based_on": "FIFO",
                }
            )
        )
        or {}
    )
    precision = frappe.get_precision("Stock Entry Detail", "qty") or 4
    remaining = flt(qty, precision)
    allocated_rows: list[dict] = []
    for batch_no, avail in fifo_batches.items():
        if remaining <= 0:
            break
        take = flt(min(flt(avail), remaining), precision)
        if take <= 0:
            continue
        allocated_rows.append(
            {
                **base_row,
                "qty": take,
                "batch_no": batch_no,
                "use_serial_batch_fields": 1,
            }
        )
        remaining = flt(remaining - take, precision)

    if remaining > 0:
        frappe.throw(
            _(
                "{0} kalemi için {1} deposunda yeterli parti stoğu bulunamadı (Gereken: {2}, Mevcut: {3})."
            ).format(
                item_code,
                s_warehouse,
                flt(qty, precision),
                flt(qty - remaining, precision),
            ),
            frappe.ValidationError,
        )

    return allocated_rows


def _resolve_issue_cost_center(item_code: str, company: str | None) -> str | None:
    """Resolve default Cost Center for expense-account Stock Entry Detail rows."""
    if not company:
        return None
    if item_code and frappe.db.exists("Item", item_code):
        cc = get_default_cost_center(
            {"item_code": item_code, "company": company}, company=company
        )
        if cc:
            return cc
    return frappe.get_cached_value("Company", company, "cost_center")


def _canonical_detail_item_expr() -> str:
    """Return SQL expression mapping Stock Entry Detail rows to original item codes."""
    if frappe.db.has_column("Stock Entry Detail", "custom_original_item"):
        return "COALESCE(NULLIF(detail.custom_original_item, ''), NULLIF(detail.original_item, ''), detail.item_code)"
    return "COALESCE(NULLIF(detail.original_item, ''), detail.item_code)"


def _query_submitted_consumption_qtys(wo_name: str) -> dict[str, float]:
    """Return {canonical_item_code: total_qty} from submitted consumption/manufacture SEs."""
    canon_expr = _canonical_detail_item_expr()
    rows = frappe.db.sql(
        f"""
        SELECT
            {canon_expr} AS item_code,
            SUM(COALESCE(detail.qty, 0)) AS qty
        FROM `tabStock Entry` entry
        INNER JOIN `tabStock Entry Detail` detail ON detail.parent = entry.name
        WHERE entry.work_order = %s
          AND entry.purpose IN ('Material Consumption for Manufacture', 'Manufacture')
          AND entry.docstatus = 1
          AND IFNULL(detail.s_warehouse, '') != ''
        GROUP BY {canon_expr}
        """,
        (wo_name,),
        as_dict=True,
    )
    return {r.item_code: flt(r.qty) for r in rows if r.item_code}


def _query_submitted_rework_issue_qtys(wo_name: str) -> dict[str, float]:
    """Return {canonical_item_code: total_qty} from submitted Rework Material Issue SEs."""
    if not frappe.db.has_column("Stock Entry", "custom_rework_work_order"):
        return {}
    canon_expr = _canonical_detail_item_expr()
    rows = frappe.db.sql(
        f"""
        SELECT
            {canon_expr} AS item_code,
            SUM(COALESCE(detail.qty, 0)) AS qty
        FROM `tabStock Entry` entry
        INNER JOIN `tabStock Entry Detail` detail ON detail.parent = entry.name
        WHERE entry.custom_rework_work_order = %s
          AND entry.stock_entry_type = 'Rework Material Issue'
          AND entry.docstatus = 1
          AND IFNULL(detail.s_warehouse, '') != ''
        GROUP BY {canon_expr}
        """,
        (wo_name,),
        as_dict=True,
    )
    return {r.item_code: flt(r.qty) for r in rows if r.item_code}


def _allocate_consumed_qty_across_rows(
    rows: list, pool_by_item: dict[str, float]
) -> None:
    """Distribute pooled consumed quantities across Work Order Item rows and persist."""
    grouped: dict[str, list] = {}
    for row in rows:
        canonical_key = (
            row.get("custom_original_item")
            or row.get("original_item")
            or row.get("item_code")
        )
        if canonical_key:
            grouped.setdefault(canonical_key, []).append(row)

    for canonical_key, matching_rows in grouped.items():
        remaining = flt(pool_by_item.get(canonical_key, 0.0))
        last_idx = len(matching_rows) - 1
        for idx, row in enumerate(matching_rows):
            if idx == last_idx:
                assigned = max(0.0, flt(remaining))
            else:
                cap = max(0.0, flt(row.get("required_qty")))
                assigned = min(cap, max(0.0, remaining))
                remaining = max(0.0, remaining - assigned)

            row.consumed_qty = assigned
            if row.get("name"):
                frappe.db.set_value(
                    "Work Order Item",
                    row.get("name"),
                    "consumed_qty",
                    assigned,
                    update_modified=False,
                )


class BackflushService:
    """Service handling proportional BOM raw material backflushing, FIFO allocation

    and finished goods stock entry creation for production confirmations (CO11N).
    """

    @staticmethod
    def calculate_operation_raw_materials(
        work_order,
        operation: str,
        yield_qty: float,
        is_final: bool = False,
        target_op_qty: float | None = None,
    ) -> list[dict]:
        """Calculates raw material quantities to be consumed for a specific operation confirmation.

        Rules:
        1. Proportional formula: (yield_qty / wo.qty) * required_qty for raw materials assigned to operation.
        2. If this is the final milestone operation (or Work Order has no operations), also include BOM
           items where operation is null/empty (unassigned general consumables).
        3. If is_milestone is True, also auto-catchup raw materials of preceding intermediate operations
           where consumed_qty < target_consumed.
        4. On short-close (is_final=True with cumulative qty < wo.qty), consume proportionally up to
           cumulative target so unproduced balance is not drained. Only when cumulative qty >= wo.qty
           with is_final=True is remaining unconsumed balance closed: required_qty - consumed_qty.
        """
        if isinstance(work_order, str):
            wo = frappe.get_doc("Work Order", work_order)
        else:
            wo = work_order

        ops = wo.get("operations") or []
        sorted_ops = sorted(
            ops,
            key=lambda d: (
                getattr(d, "sequence_id", None) or d.get("sequence_id") or 0,
                getattr(d, "idx", None) or d.get("idx") or 0,
            ),
        )
        is_last_op = bool(
            sorted_ops
            and (
                getattr(sorted_ops[-1], "operation", None)
                or sorted_ops[-1].get("operation")
            )
            == operation
        )
        is_milestone = is_last_op or not ops

        current_op = None
        for op in sorted_ops:
            if (getattr(op, "operation", None) or op.get("operation")) == operation:
                current_op = op
                break

        curr_idx = (
            (getattr(current_op, "idx", None) or current_op.get("idx") or 0)
            if current_op
            else 0
        )
        curr_pos = sorted_ops.index(current_op) if current_op in sorted_ops else -1

        preceding_op_names = set()
        if current_op and is_milestone:
            for idx_pos, op in enumerate(sorted_ops):
                op_idx = getattr(op, "idx", None) or op.get("idx") or 0
                if idx_pos < curr_pos or op_idx < curr_idx:
                    op_name = getattr(op, "operation", None) or op.get("operation")
                    if op_name:
                        preceding_op_names.add(op_name)

        wo_qty = flt(wo.get("qty")) or 1.0
        precision = frappe.get_precision("Stock Entry Detail", "qty") or 4
        fallback_wh = (
            wo.get("source_warehouse")
            if (wo.get("skip_transfer") and not wo.get("from_wip_warehouse"))
            else wo.get("wip_warehouse")
        )

        op_completed = (
            flt(
                (
                    current_op.get("completed_qty")
                    if isinstance(current_op, dict)
                    else getattr(current_op, "completed_qty", 0)
                )
                or 0
            )
            if current_op
            else 0.0
        )
        if target_op_qty is not None:
            target_cumulative_qty = flt(target_op_qty)
        else:
            target_cumulative_qty = op_completed + flt(yield_qty)

        target_cumulative_qty = (
            min(wo_qty, target_cumulative_qty) if wo_qty > 0 else target_cumulative_qty
        )

        result: list[dict] = []
        for d in wo.get("required_items") or []:
            item_op = d.get("operation")
            required_qty = flt(d.get("required_qty"))
            consumed_qty = flt(d.get("consumed_qty"))

            item_qty = _compute_item_consumption_qty(
                item_op=item_op,
                operation=operation,
                is_milestone=is_milestone,
                preceding_op_names=preceding_op_names,
                wo_qty=wo_qty,
                yield_qty=yield_qty,
                required_qty=required_qty,
                consumed_qty=consumed_qty,
                is_final=is_final,
                precision=precision,
                target_op_qty=target_op_qty,
                target_cumulative_qty=target_cumulative_qty,
                op_completed=op_completed,
            )
            if item_qty is None or item_qty <= 0:
                continue

            is_base_item = cint(d.get("custom_is_rework_base_item") or 0)
            src_wh = (
                d.get("source_warehouse")
                or (wo.get("custom_rework_source_warehouse") if is_base_item else None)
                or fallback_wh
            )
            source_batch = (d.get("custom_source_batch") or "").strip() or None
            if not source_batch and is_base_item:
                source_batch = (
                    wo.get("custom_rework_source_batch") or ""
                ).strip() or None

            result.append(
                {
                    "work_order_item": d.get("name"),
                    "item_code": d.get("item_code"),
                    "item_name": d.get("item_name") or d.get("item_code"),
                    "description": d.get("description") or "",
                    "qty": item_qty,
                    "required_qty": required_qty,
                    "consumed_qty": consumed_qty,
                    "stock_uom": d.get("stock_uom"),
                    "uom": d.get("uom") or d.get("stock_uom"),
                    "conversion_factor": 1.0,
                    "source_warehouse": src_wh,
                    "s_warehouse": src_wh,
                    "operation": item_op,
                    "original_item": d.get("custom_original_item"),
                    "custom_original_item": d.get("custom_original_item"),
                    "custom_is_rework_base_item": is_base_item,
                    "custom_source_batch": source_batch,
                }
            )

        return result

    @staticmethod
    def create_consumption_entry(
        work_order,
        operation: str,
        yield_qty: float,
        is_final: bool = False,
        confirmation_name: str | None = None,
        target_op_qty: float | None = None,
    ) -> str | None:
        """Creates and submits a Material Consumption Stock Entry for an operation confirmation.

        Returns None if no raw materials are assigned/needed (e.g. pure inspection/test).
        """
        if isinstance(work_order, str):
            wo = frappe.get_doc("Work Order", work_order)
        else:
            wo = work_order

        raw_materials = BackflushService.calculate_operation_raw_materials(
            wo, operation, yield_qty, is_final=is_final, target_op_qty=target_op_qty
        )
        consumption_items, _ = _partition_rework_materials(wo, raw_materials)
        if not consumption_items:
            return None

        is_rework = cint(wo.get("custom_is_rework")) == 1
        wo_name = wo.name if hasattr(wo, "name") else wo.get("name")
        company = wo.company if hasattr(wo, "company") else wo.get("company")
        bom_no = wo.bom_no if hasattr(wo, "bom_no") else wo.get("bom_no")
        use_multi_level_bom = (
            wo.use_multi_level_bom
            if hasattr(wo, "use_multi_level_bom")
            else wo.get("use_multi_level_bom")
        )
        fallback_wh = (
            wo.get("source_warehouse")
            if (wo.get("skip_transfer") and not wo.get("from_wip_warehouse"))
            else wo.get("wip_warehouse")
        )
        if not fallback_wh and is_rework:
            fallback_wh = wo.get("custom_rework_source_warehouse")

        se = frappe.new_doc("Stock Entry")
        se.purpose = "Material Consumption for Manufacture"
        se.stock_entry_type = (
            "Rework Material Consumption"
            if is_rework
            else "Material Consumption for Manufacture"
        )
        se.work_order = wo_name
        se.company = company
        se.from_bom = 1
        se.bom_no = bom_no
        se.use_multi_level_bom = use_multi_level_bom
        se.fg_completed_qty = flt(yield_qty)
        se.from_warehouse = fallback_wh

        if confirmation_name:
            if hasattr(se, "meta") and se.meta.has_field("custom_confirmation"):
                se.custom_confirmation = confirmation_name
            se.remarks = f"KTA Production Confirmation: {confirmation_name}"

        wip_account = get_validated_wip_consumption_account(company)
        extra_fields = {"expense_account": wip_account} if wip_account else None

        for rm in consumption_items:
            for item_row in _build_outward_item_rows(wo, rm, extra_fields=extra_fields):
                se.append("items", item_row)

        if not is_rework and hasattr(se, "set_stock_entry_type"):
            se.set_stock_entry_type()
        if hasattr(se, "calculate_rate_and_amount"):
            se.calculate_rate_and_amount(raise_error_if_no_rate=False)

        se.flags.ignore_permissions = True
        se.insert(ignore_permissions=True)
        se.submit()

        if is_rework:
            BackflushService.sync_rework_consumed_qty(wo)

        return se.name

    @staticmethod
    def create_rework_issue_entry(
        work_order,
        operation: str,
        yield_qty: float,
        is_final: bool = False,
        confirmation_name: str | None = None,
        target_op_qty: float | None = None,
    ) -> str | None:
        """Create and submit a Rework Material Issue Stock Entry posting extra items to 710/730."""
        if isinstance(work_order, str):
            wo = frappe.get_doc("Work Order", work_order)
        else:
            wo = work_order

        if cint(wo.get("custom_is_rework")) != 1:
            return None

        raw_materials = BackflushService.calculate_operation_raw_materials(
            wo, operation, yield_qty, is_final=is_final, target_op_qty=target_op_qty
        )
        _, issue_items = _partition_rework_materials(wo, raw_materials)
        if not issue_items:
            return None

        wo_name = wo.name if hasattr(wo, "name") else wo.get("name")
        company = wo.company if hasattr(wo, "company") else wo.get("company")
        project = wo.project if hasattr(wo, "project") else wo.get("project")
        rework_reason = (wo.get("custom_rework_reason") or "").strip() or None
        expense_account = get_validated_rework_expense_account(company, rework_reason)

        se = frappe.new_doc("Stock Entry")
        se.purpose = "Material Issue"
        se.stock_entry_type = "Rework Material Issue"
        se.work_order = None
        se.company = company
        se.project = project

        sources = {
            rm.get("s_warehouse") or rm.get("source_warehouse")
            for rm in issue_items
            if rm.get("s_warehouse") or rm.get("source_warehouse")
        }
        if len(sources) == 1:
            se.from_warehouse = next(iter(sources))

        if hasattr(se, "meta") and se.meta.has_field("custom_rework_work_order"):
            se.custom_rework_work_order = wo_name

        if confirmation_name:
            if hasattr(se, "meta") and se.meta.has_field("custom_confirmation"):
                se.custom_confirmation = confirmation_name
            se.remarks = f"KTA Production Confirmation: {confirmation_name}"

        for rm in issue_items:
            cost_center = _resolve_issue_cost_center(rm["item_code"], company)
            extra_fields = {"expense_account": expense_account}
            if cost_center:
                extra_fields["cost_center"] = cost_center
            for item_row in _build_outward_item_rows(wo, rm, extra_fields=extra_fields):
                se.append("items", item_row)

        if hasattr(se, "calculate_rate_and_amount"):
            se.calculate_rate_and_amount(raise_error_if_no_rate=False)

        se.flags.ignore_permissions = True
        se.insert(ignore_permissions=True)
        se.submit()

        BackflushService.sync_rework_consumed_qty(wo)

        return se.name

    @staticmethod
    def sync_rework_consumed_qty(work_order) -> None:
        """Recompute and persist Work Order Item.consumed_qty for a Rework Work Order."""
        if isinstance(work_order, str):
            if not work_order or not frappe.db.exists("Work Order", work_order):
                return
            wo = frappe.get_doc("Work Order", work_order)
        else:
            wo = work_order

        wo_name = wo.get("name")
        if not wo_name or not frappe.db.exists("Work Order", wo_name):
            return

        if cint(wo.get("custom_is_rework")) != 1:
            return

        required_items = list(wo.get("required_items") or [])
        if not required_items:
            return

        consumption_by_item = _query_submitted_consumption_qtys(wo_name)
        issue_by_item = _query_submitted_rework_issue_qtys(wo_name)
        reason = (wo.get("custom_rework_reason") or "").strip()

        if reason in (REWORK_REASON_QUALITY, REWORK_REASON_SHORTAGE):
            base_rows = [
                d
                for d in required_items
                if cint(d.get("custom_is_rework_base_item") or 0) == 1
            ]
            extra_rows = [
                d
                for d in required_items
                if cint(d.get("custom_is_rework_base_item") or 0) != 1
            ]
            _allocate_consumed_qty_across_rows(base_rows, consumption_by_item)
            _allocate_consumed_qty_across_rows(extra_rows, issue_by_item)
        else:
            _allocate_consumed_qty_across_rows(required_items, consumption_by_item)

        BackflushService.sync_rework_work_order_reservations(wo_name)

    @staticmethod
    def sync_rework_work_order_reservations(work_order) -> None:
        """Refresh Bin.reserved_qty_for_production for a submitted Rework Work Order."""
        wo_name = (
            work_order
            if isinstance(work_order, str)
            else (
                work_order.get("name")
                if hasattr(work_order, "get")
                else getattr(work_order, "name", None)
            )
        )
        if not wo_name or not frappe.db.exists("Work Order", wo_name):
            return

        wo = frappe.get_doc("Work Order", wo_name)
        is_rework_val = (
            wo.get("custom_is_rework")
            if hasattr(wo, "get")
            else getattr(wo, "custom_is_rework", 0)
        )
        if (
            getattr(wo, "docstatus", 0) != 1
            or not isinstance(is_rework_val, (int, float, str, type(None)))
            or cint(is_rework_val or 0) != 1
        ):
            return

        if hasattr(wo, "update_reserved_qty_for_production"):
            wo.update_reserved_qty_for_production()

    @staticmethod
    def create_finished_goods_entry(
        work_order,
        yield_qty: float,
        is_final: bool = False,
        confirmation_name: str | None = None,
    ) -> str:
        """Creates and submits a Manufacture Stock Entry to receive finished goods into fg_warehouse."""
        if isinstance(work_order, str):
            wo = frappe.get_doc("Work Order", work_order)
        else:
            wo = work_order

        is_rework = cint(wo.get("custom_is_rework")) == 1
        rework_scope = (wo.get("custom_rework_scope") or "").strip()
        if is_rework and rework_scope == REWORK_SCOPE_WIP:
            frappe.throw(
                _(
                    "Yarımamul (WIP) Rework iş emirleri için mamul girişi oluşturulamaz."
                ),
                frappe.ValidationError,
            )

        wo_name = wo.name if hasattr(wo, "name") else wo.get("name")
        company = wo.company if hasattr(wo, "company") else wo.get("company")
        bom_no = wo.bom_no if hasattr(wo, "bom_no") else wo.get("bom_no")
        use_multi_level_bom = (
            wo.use_multi_level_bom
            if hasattr(wo, "use_multi_level_bom")
            else wo.get("use_multi_level_bom")
        )
        fg_warehouse = (
            wo.fg_warehouse if hasattr(wo, "fg_warehouse") else wo.get("fg_warehouse")
        )
        project = wo.project if hasattr(wo, "project") else wo.get("project")
        fallback_wh = (
            wo.get("source_warehouse")
            if (wo.get("skip_transfer") and not wo.get("from_wip_warehouse"))
            else wo.get("wip_warehouse")
        )

        se = frappe.new_doc("Stock Entry")
        se.purpose = "Manufacture"
        se.stock_entry_type = "Rework Manufacture" if is_rework else "Manufacture"
        se.work_order = wo_name
        se.company = company
        se.from_bom = 1
        se.bom_no = bom_no
        se.use_multi_level_bom = use_multi_level_bom
        se.fg_completed_qty = flt(yield_qty)
        se.from_warehouse = fallback_wh
        se.to_warehouse = fg_warehouse
        se.project = project
        se.flags.kta_is_final_confirmation = bool(is_final)

        if confirmation_name:
            if hasattr(se, "meta") and se.meta.has_field("custom_confirmation"):
                se.custom_confirmation = confirmation_name
            se.remarks = f"KTA Production Confirmation: {confirmation_name}"

        if not is_rework and hasattr(se, "set_stock_entry_type"):
            se.set_stock_entry_type()
        if hasattr(se, "get_items"):
            se.get_items()

        # If raw materials were already consumed via consumption entries, retain only FG & scrap
        if getattr(se, "items", None):
            has_consumption = frappe.db.exists(
                "Stock Entry",
                {
                    "work_order": wo_name,
                    "purpose": "Material Consumption for Manufacture",
                    "docstatus": 1,
                },
            )
            if has_consumption:
                se.items = [
                    d
                    for d in se.items
                    if getattr(d, "is_finished_item", 0)
                    or (getattr(d, "is_scrap_item", 0) and not is_rework)
                ]

        # Ensure finished goods item exists if get_items didn't populate items (e.g. WO without BOM)
        if not getattr(se, "items", None):
            prod_item = (
                wo.production_item
                if hasattr(wo, "production_item")
                else wo.get("production_item")
            )
            item_doc = (
                frappe.get_cached_doc("Item", prod_item)
                if frappe.db.exists("Item", prod_item)
                else None
            )
            val_rate = (
                flt(getattr(item_doc, "valuation_rate", 0))
                or flt(frappe.db.get_value("Item", prod_item, "valuation_rate"))
                or 1.0
            )
            se.append(
                "items",
                {
                    "item_code": prod_item,
                    "item_name": getattr(item_doc, "item_name", None) or prod_item,
                    "description": getattr(item_doc, "description", None) or "",
                    "qty": flt(yield_qty),
                    "transfer_qty": flt(yield_qty),
                    "stock_uom": getattr(item_doc, "stock_uom", None) or "Nos",
                    "uom": getattr(item_doc, "stock_uom", None) or "Nos",
                    "conversion_factor": 1.0,
                    "t_warehouse": fg_warehouse,
                    "is_finished_item": 1,
                    "basic_rate": val_rate,
                    "allow_zero_valuation_rate": 1,
                },
            )

        wip_account = get_validated_wip_consumption_account(company)
        _apply_wip_account_to_fg_only_items(se, wip_account)

        if hasattr(se, "calculate_rate_and_amount"):
            se.calculate_rate_and_amount(raise_error_if_no_rate=False)

        se.flags.ignore_permissions = True
        se.insert(ignore_permissions=True)
        se.submit()

        if is_rework:
            BackflushService.sync_rework_consumed_qty(wo)

        return se.name

    @staticmethod
    def cancel_consumption_entries(
        work_order: str, confirmation_name: str | None = None
    ) -> list[str]:
        """Cancels Material Consumption Stock Entries linked to the given confirmation or work order."""
        filters = {
            "work_order": work_order,
            "purpose": "Material Consumption for Manufacture",
            "docstatus": 1,
        }
        if confirmation_name:
            has_conf_field = frappe.db.has_column("Stock Entry", "custom_confirmation")
            if has_conf_field:
                filters["custom_confirmation"] = confirmation_name
            else:
                filters["remarks"] = ["like", f"%{confirmation_name}%"]

        cancelled = []
        entries = frappe.get_all("Stock Entry", filters=filters, pluck="name")
        for se_name in entries:
            se = frappe.get_doc("Stock Entry", se_name)
            se.cancel()
            cancelled.append(se_name)

        if cancelled:
            BackflushService.sync_rework_consumed_qty(work_order)

        return cancelled


# Convenient module-level aliases
calculate_operation_raw_materials = BackflushService.calculate_operation_raw_materials
create_consumption_entry = BackflushService.create_consumption_entry
create_rework_issue_entry = BackflushService.create_rework_issue_entry
create_finished_goods_entry = BackflushService.create_finished_goods_entry
cancel_consumption_entries = BackflushService.cancel_consumption_entries
