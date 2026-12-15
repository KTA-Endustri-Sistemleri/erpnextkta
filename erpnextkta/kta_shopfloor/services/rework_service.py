# Copyright (c) 2026, KTA and Contributors
# See license.txt

import json

import frappe
from erpnext.stock.doctype.batch.batch import get_available_batches, get_batch_qty
from frappe import _
from frappe.utils import add_days, cint, flt, nowdate, nowtime, today

from erpnextkta.kta_shopfloor.services.work_order_service import (
    _resolve_company,
    _resolve_default_bom,
    _resolve_default_warehouse,
    auto_normalize_work_order_operations,
    resolve_manufacturing_lead_days,
)
from erpnextkta.overrides.work_order import (
    REWORK_SCOPE_FG,
    REWORK_SCOPE_WIP,
    VALID_PARENT_WO_STATUSES,
    VALID_REWORK_REASONS_BY_SCOPE,
)
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    DEFAULT_REWORK_OPERATION_TIME_MINS,
    REWORK_NAMING_SERIES,
    REWORK_OPERATION,
    REWORK_WORKSTATION,
)


def _resolve_rework_company(company: str | None = None) -> str:
    """Resolve target company with production _Test guard."""
    resolved = _resolve_company(company)
    if (
        not company
        and not frappe.flags.in_test
        and resolved
        and str(resolved).startswith("_Test")
    ):
        real_company = frappe.db.get_value(
            "Company",
            {"name": ["not like", "_Test%"], "is_group": 0},
            "name",
        )
        if real_company:
            return real_company
    return resolved


def _resolve_warehouse_by_prefix(company: str, prefix: str) -> str | None:
    """Find an active non-group company warehouse whose name or warehouse_name starts with prefix."""
    if not company or not prefix:
        return None

    wh = frappe.db.get_value(
        "Warehouse",
        {
            "company": company,
            "is_group": 0,
            "disabled": 0,
            "name": ["like", f"{prefix}%"],
        },
        "name",
        order_by="name asc",
    )
    if wh:
        return wh

    return frappe.db.get_value(
        "Warehouse",
        {
            "company": company,
            "is_group": 0,
            "disabled": 0,
            "warehouse_name": ["like", f"{prefix}%"],
        },
        "name",
        order_by="name asc",
    )


def _resolve_rework_source_warehouse(company: str) -> str | None:
    """Resolve default Finished Good rework source warehouse (190-01) for a company."""
    return _resolve_warehouse_by_prefix(company, "190-01")


def _resolve_rework_fg_warehouse(
    company: str, item_code: str | None = None
) -> str | None:
    """Resolve default target FG warehouse (Manufacturing Settings or 170-1) for a company."""
    settings_fg = frappe.db.get_single_value(
        "Manufacturing Settings", "default_fg_warehouse"
    )
    if settings_fg:
        wh_meta = frappe.db.get_value(
            "Warehouse",
            settings_fg,
            ["company", "is_group", "disabled"],
            as_dict=True,
        )
        if (
            wh_meta
            and wh_meta.company == company
            and not cint(wh_meta.is_group)
            and not cint(wh_meta.disabled)
        ):
            return settings_fg

    prefix_fg = _resolve_warehouse_by_prefix(company, "170-1")
    if prefix_fg:
        return prefix_fg

    return _resolve_default_warehouse(company, "default_fg_warehouse", item_code)


def _parse_list_payload(value: list[dict] | str | None, field_label: str) -> list[dict]:
    """Parse list[dict] or JSON-encoded list[dict] input safely."""
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            frappe.throw(
                _("{0} geçerli JSON formatında olmalıdır.").format(field_label),
                frappe.ValidationError,
            )
    else:
        parsed = value

    if not isinstance(parsed, list):
        frappe.throw(
            _("{0} liste formatında olmalıdır.").format(field_label),
            frappe.ValidationError,
        )

    for row in parsed:
        if not isinstance(row, dict):
            frappe.throw(
                _("{0} satırları nesne formatında olmalıdır.").format(field_label),
                frappe.ValidationError,
            )

    return parsed


def _get_item_details(item_code: str) -> dict:
    """Fetch basic Item metadata needed for Work Order Item rows."""
    return (
        frappe.db.get_value(
            "Item",
            item_code,
            ["item_name", "description", "stock_uom"],
            as_dict=True,
        )
        or {}
    )


def _build_rework_operations(
    raw_operations: list[dict], bom_no: str | None
) -> list[dict]:
    """Build normalized Work Order operations, defaulting to REWORK on 50-0000 when omitted."""
    if not raw_operations:
        default_ws = (
            frappe.db.get_value("Operation", REWORK_OPERATION, "workstation")
            or REWORK_WORKSTATION
        )
        return [
            {
                "operation": REWORK_OPERATION,
                "workstation": default_ws,
                "time_in_mins": float(DEFAULT_REWORK_OPERATION_TIME_MINS),
                "sequence_id": 1,
            }
        ]

    bom_ops_map: dict[str, dict] = {}
    if bom_no:
        for bom_op in frappe.get_all(
            "BOM Operation",
            filters={"parent": bom_no, "parenttype": "BOM"},
            fields=["operation", "workstation", "time_in_mins", "description"],
            order_by="idx asc",
        ):
            if bom_op.get("operation") and bom_op["operation"] not in bom_ops_map:
                bom_ops_map[bom_op["operation"]] = bom_op

    operations: list[dict] = []
    for idx, row in enumerate(raw_operations, start=1):
        op_name = (row.get("operation") or "").strip()
        if not op_name or not frappe.db.exists("Operation", op_name):
            frappe.throw(
                _("Geçerli bir operasyon seçilmelidir: {0}").format(op_name or "-"),
                frappe.ValidationError,
            )

        bom_op = bom_ops_map.get(op_name) or {}
        workstation = (
            row.get("workstation")
            or bom_op.get("workstation")
            or frappe.db.get_value("Operation", op_name, "workstation")
            or (REWORK_WORKSTATION if op_name == REWORK_OPERATION else "")
            or ""
        ).strip()
        if not workstation:
            frappe.throw(
                _("Operasyon için iş istasyonu zorunludur: {0}").format(op_name),
                frappe.ValidationError,
            )

        raw_time = row.get("time_in_mins")
        if raw_time in (None, ""):
            time_val = flt(
                bom_op.get("time_in_mins") or DEFAULT_REWORK_OPERATION_TIME_MINS
            )
        else:
            time_val = flt(raw_time)

        if time_val <= 0:
            frappe.throw(
                _("Operasyon süresi sıfırdan büyük olmalıdır: {0}").format(op_name),
                frappe.ValidationError,
            )

        op_entry = {
            "operation": op_name,
            "workstation": workstation,
            "time_in_mins": time_val,
            "sequence_id": cint(row.get("sequence_id") or idx),
        }
        description = row.get("description") or bom_op.get("description")
        if description:
            op_entry["description"] = description
        operations.append(op_entry)

    return operations


def _build_rework_required_items(
    *,
    rework_scope: str,
    item_code: str,
    qty_val: float,
    resolved_source_wh: str | None,
    source_batch: str | None,
    extra_rows: list[dict],
    default_op: str,
    default_extra_wh: str | None,
    allowed_operations: set[str] | None = None,
) -> list[dict]:
    """Build required_items for Finished Good (base item + extras) or In-Process (extras only)."""
    required_items: list[dict] = []

    if rework_scope == REWORK_SCOPE_FG:
        fg_meta = _get_item_details(item_code)
        required_items.append(
            {
                "item_code": item_code,
                "item_name": fg_meta.get("item_name") or item_code,
                "description": fg_meta.get("description") or item_code,
                "stock_uom": fg_meta.get("stock_uom"),
                "source_warehouse": resolved_source_wh,
                "required_qty": qty_val,
                "custom_is_rework_base_item": 1,
                "custom_source_batch": (source_batch or "").strip() or None,
                "operation": default_op,
                "include_item_in_manufacturing": 1,
            }
        )

    for row in extra_rows:
        extra_item = (row.get("item_code") or "").strip()
        if not extra_item or not frappe.db.exists("Item", extra_item):
            frappe.throw(
                _("Geçerli bir ek hammadde kodu seçilmelidir: {0}").format(
                    extra_item or "-"
                ),
                frappe.ValidationError,
            )

        raw_extra_qty = (
            row.get("qty") if row.get("qty") is not None else row.get("required_qty")
        )
        extra_qty = flt(raw_extra_qty)
        if extra_qty <= 0:
            frappe.throw(
                _("Ek hammadde miktarı sıfırdan büyük olmalıdır: {0}").format(
                    extra_item
                ),
                frappe.ValidationError,
            )

        extra_wh = (row.get("source_warehouse") or "").strip() or default_extra_wh
        if not extra_wh:
            frappe.throw(
                _("Ek hammadde için kaynak depo zorunludur: {0}").format(extra_item),
                frappe.ValidationError,
            )

        extra_meta = _get_item_details(extra_item)
        extra_batch = (
            row.get("source_batch") or row.get("custom_source_batch") or ""
        ).strip() or None
        raw_extra_op = (row.get("operation") or "").strip()
        if raw_extra_op:
            if (
                allowed_operations is not None
                and raw_extra_op not in allowed_operations
            ):
                frappe.throw(
                    _(
                        "Ek hammadde operasyonu ({0}) bu iş emrinin operasyon listesinde yer almamaktadır."
                    ).format(raw_extra_op),
                    frappe.ValidationError,
                )
            extra_op = raw_extra_op
        else:
            extra_op = default_op

        required_items.append(
            {
                "item_code": extra_item,
                "item_name": extra_meta.get("item_name") or extra_item,
                "description": extra_meta.get("description") or extra_item,
                "stock_uom": extra_meta.get("stock_uom"),
                "source_warehouse": extra_wh,
                "required_qty": extra_qty,
                "custom_is_rework_base_item": 0,
                "custom_source_batch": extra_batch,
                "operation": extra_op,
                "include_item_in_manufacturing": 1,
            }
        )

    return required_items


def _resolve_parent_work_order_context(
    rework_scope: str,
    parent_work_order: str | None,
    item_code: str | None,
    company: str | None,
) -> tuple[str | None, str | None, str | None, str | None, str | None]:
    """Resolve item_code, company, bom_no, and warehouses from parent Work Order when applicable."""
    parent_wo_name = (parent_work_order or "").strip() or None
    if not parent_wo_name:
        if rework_scope == REWORK_SCOPE_WIP:
            frappe.throw(
                _("Yarımamul (WIP) İçi rework için Ana İş Emri zorunludur."),
                frappe.ValidationError,
            )
        return item_code, company, None, None, None

    parent_data = frappe.db.get_value(
        "Work Order",
        parent_wo_name,
        [
            "name",
            "production_item",
            "company",
            "bom_no",
            "fg_warehouse",
            "wip_warehouse",
        ],
        as_dict=True,
    )
    if not parent_data:
        frappe.throw(
            _("Ana İş Emri bulunamadı: {0}").format(parent_wo_name),
            frappe.ValidationError,
        )

    if rework_scope == REWORK_SCOPE_WIP:
        if item_code and item_code != parent_data.production_item:
            frappe.throw(
                _(
                    "Seçilen mamul ({0}) Ana İş Emri mamulü ({1}) ile eşleşmelidir."
                ).format(item_code, parent_data.production_item),
                frappe.ValidationError,
            )
        resolved_item = item_code or parent_data.production_item
        resolved_company = company or parent_data.company
        return (
            resolved_item,
            resolved_company,
            parent_data.get("bom_no"),
            parent_data.get("fg_warehouse"),
            parent_data.get("wip_warehouse"),
        )

    return item_code, company, None, None, None


def _resolve_rework_bom(item_code: str, preferred_bom: str | None = None) -> str:
    """Use preferred active submitted BOM if valid for item_code, else resolve default BOM."""
    if preferred_bom:
        bom_meta = frappe.db.get_value(
            "BOM",
            preferred_bom,
            ["name", "item", "is_active", "docstatus"],
            as_dict=True,
        )
        if (
            bom_meta
            and bom_meta.item == item_code
            and cint(bom_meta.is_active) == 1
            and cint(bom_meta.docstatus) == 1
        ):
            return bom_meta.name

    return _resolve_default_bom(item_code)


def create_rework_work_order(
    rework_scope: str,
    rework_reason: str,
    qty: float,
    item_code: str | None = None,
    parent_work_order: str | None = None,
    non_conformance: str | None = None,
    source_warehouse: str | None = None,
    source_batch: str | None = None,
    fg_warehouse: str | None = None,
    operations: list[dict] | str | None = None,
    extra_items: list[dict] | str | None = None,
    planned_start_date: str | None = None,
    planned_end_date: str | None = None,
    company: str | None = None,
) -> dict:
    """Create a Draft Rework Work Order (RWK-WO-.YYYY.-) for Finished Good or In-Process (WIP) scope."""
    frappe.has_permission("Work Order", "create", throw=True)

    scope = (rework_scope or "").strip()
    reason = (rework_reason or "").strip()
    if scope not in VALID_REWORK_REASONS_BY_SCOPE:
        frappe.throw(
            _(
                "Geçersiz Rework Kapsamı: {0}. Finished Good veya In-Process (WIP) seçilmelidir."
            ).format(scope or "-"),
            frappe.ValidationError,
        )

    qty_val = flt(qty)
    if qty_val <= 0:
        frappe.throw(
            _("Üretim miktarı sıfırdan büyük olmalıdır."),
            frappe.ValidationError,
        )

    (
        resolved_item,
        resolved_company_input,
        parent_bom,
        parent_fg_wh,
        parent_wip_wh,
    ) = _resolve_parent_work_order_context(
        rework_scope=scope,
        parent_work_order=parent_work_order,
        item_code=(item_code or "").strip() or None,
        company=(company or "").strip() or None,
    )

    if not resolved_item or not frappe.db.exists("Item", resolved_item):
        frappe.throw(
            _("Geçerli bir mamul kodu (item_code) zorunludur."),
            frappe.ValidationError,
        )

    target_company = _resolve_rework_company(resolved_company_input)
    target_bom = _resolve_rework_bom(resolved_item, preferred_bom=parent_bom)

    start_date = planned_start_date or today()
    lead_days = resolve_manufacturing_lead_days(resolved_item)
    end_date = planned_end_date or add_days(start_date, lead_days)

    resolved_fg_wh = (fg_warehouse or "").strip() or None
    if (
        not resolved_fg_wh
        and parent_fg_wh
        and frappe.db.get_value("Warehouse", parent_fg_wh, "company") == target_company
    ):
        resolved_fg_wh = parent_fg_wh
    if not resolved_fg_wh:
        resolved_fg_wh = _resolve_rework_fg_warehouse(target_company, resolved_item)

    resolved_source_wh = None
    resolved_source_batch = None
    if scope == REWORK_SCOPE_FG:
        resolved_source_wh = (
            source_warehouse or ""
        ).strip() or _resolve_rework_source_warehouse(target_company)
        resolved_source_batch = (source_batch or "").strip() or None

    default_extra_wh = None
    if parent_wip_wh and (
        frappe.db.get_value("Warehouse", parent_wip_wh, "company") == target_company
    ):
        default_extra_wh = parent_wip_wh
    if not default_extra_wh:
        default_extra_wh = _resolve_default_warehouse(
            target_company, "default_wip_warehouse", resolved_item
        )

    parsed_operations = _parse_list_payload(operations, _("Operasyonlar"))
    parsed_extra_items = _parse_list_payload(extra_items, _("Ek Hammaddeler"))

    wo_operations = _build_rework_operations(parsed_operations, target_bom)
    default_op = wo_operations[0]["operation"]
    allowed_operations = {op["operation"] for op in wo_operations}
    required_items = _build_rework_required_items(
        rework_scope=scope,
        item_code=resolved_item,
        qty_val=qty_val,
        resolved_source_wh=resolved_source_wh,
        source_batch=resolved_source_batch,
        extra_rows=parsed_extra_items,
        default_op=default_op,
        default_extra_wh=default_extra_wh,
        allowed_operations=allowed_operations,
    )

    wo = frappe.new_doc("Work Order")
    wo.naming_series = REWORK_NAMING_SERIES
    wo.production_item = resolved_item
    wo.bom_no = target_bom
    wo.qty = qty_val
    wo.company = target_company
    wo.planned_start_date = start_date
    wo.planned_end_date = end_date
    wo.skip_transfer = 1
    wo.use_multi_level_bom = 0
    wo.transfer_material_against = "Work Order"
    if resolved_fg_wh:
        wo.fg_warehouse = resolved_fg_wh

    wo.custom_is_rework = 1
    wo.custom_rework_scope = scope
    wo.custom_rework_reason = reason
    wo.custom_non_conformance = (non_conformance or "").strip() or None
    wo.custom_parent_work_order = (parent_work_order or "").strip() or None
    wo.custom_rework_source_warehouse = resolved_source_wh
    wo.custom_rework_source_batch = resolved_source_batch

    for op in wo_operations:
        wo.append("operations", op)
    for row in required_items:
        wo.append("required_items", row)

    auto_normalize_work_order_operations(wo)
    wo.insert()

    return {
        "name": wo.name,
        "naming_series": wo.naming_series,
        "status": wo.status or "Draft",
        "docstatus": cint(wo.docstatus),
        "production_item": wo.production_item,
        "item_name": wo.item_name or wo.production_item,
        "qty": flt(wo.qty),
        "bom_no": wo.bom_no,
        "company": wo.company,
        "skip_transfer": cint(wo.skip_transfer),
        "fg_warehouse": wo.fg_warehouse,
        "planned_start_date": str(wo.planned_start_date),
        "planned_end_date": str(wo.planned_end_date),
        "lead_days": lead_days,
        "custom_is_rework": cint(wo.custom_is_rework),
        "custom_rework_scope": wo.custom_rework_scope,
        "custom_rework_reason": wo.custom_rework_reason,
        "custom_non_conformance": wo.custom_non_conformance,
        "custom_parent_work_order": wo.custom_parent_work_order,
        "custom_rework_source_warehouse": wo.custom_rework_source_warehouse,
        "custom_rework_source_batch": wo.custom_rework_source_batch,
        "operations_count": len(wo.get("operations") or []),
        "required_items_count": len(wo.get("required_items") or []),
    }


def get_rework_source_stock(
    item_code: str, warehouse: str, batch_no: str | None = None
) -> dict:
    """Return Bin stock and FIFO-ordered batch balances for Finished Good rework source selection."""
    frappe.has_permission("Work Order", "read", throw=True)

    target_item = (item_code or "").strip()
    target_wh = (warehouse or "").strip()
    target_batch = (batch_no or "").strip() or None

    if not target_item or not target_wh:
        return {
            "item_code": target_item or None,
            "warehouse": target_wh or None,
            "batch_no": target_batch,
            "has_batch_no": 0,
            "bin_actual_qty": 0.0,
            "actual_qty": 0.0,
            "batches": [],
        }

    bin_actual_qty = flt(
        frappe.db.get_value(
            "Bin",
            {"item_code": target_item, "warehouse": target_wh},
            "actual_qty",
        )
        or 0.0
    )
    has_batch_no = cint(frappe.db.get_value("Item", target_item, "has_batch_no") or 0)

    batches: list[dict] = []
    if has_batch_no:
        raw_batches = (
            get_available_batches(
                frappe._dict(
                    {
                        "item_code": target_item,
                        "warehouse": target_wh,
                        "posting_date": nowdate(),
                        "posting_time": nowtime(),
                        "based_on": "FIFO",
                    }
                )
            )
            or {}
        )
        positive_batches = [
            (b_no, flt(b_qty)) for b_no, b_qty in raw_batches.items() if flt(b_qty) > 0
        ]
        batch_names = [b_no for b_no, _ in positive_batches]
        expiry_map: dict[str, str | None] = {}
        if batch_names:
            for b_doc in frappe.get_all(
                "Batch",
                filters={"name": ["in", batch_names]},
                fields=["name", "expiry_date"],
            ):
                expiry_map[b_doc["name"]] = (
                    str(b_doc["expiry_date"]) if b_doc.get("expiry_date") else None
                )
        batches = [
            {
                "batch_no": b_no,
                "qty": b_qty,
                "expiry_date": expiry_map.get(b_no),
            }
            for b_no, b_qty in positive_batches
        ]

    if target_batch:
        if has_batch_no:
            matched_qty = next(
                (b["qty"] for b in batches if b["batch_no"] == target_batch),
                None,
            )
            if matched_qty is not None:
                actual_qty = flt(matched_qty)
            else:
                actual_qty = flt(
                    get_batch_qty(
                        batch_no=target_batch,
                        warehouse=target_wh,
                        item_code=target_item,
                    )
                    or 0.0
                )
        else:
            actual_qty = 0.0
    else:
        actual_qty = bin_actual_qty

    return {
        "item_code": target_item,
        "warehouse": target_wh,
        "batch_no": target_batch,
        "has_batch_no": has_batch_no,
        "bin_actual_qty": bin_actual_qty,
        "actual_qty": actual_qty,
        "batches": batches,
    }


def search_open_non_conformances(query: str = "", limit: int = 20) -> list[dict]:
    """Search Open Non Conformance records (excludes Resolved and Cancelled)."""
    frappe.has_permission("Work Order", "read", throw=True)

    or_filters = None
    if query and str(query).strip():
        term = f"%{str(query).strip()}%"
        or_filters = [
            ["Non Conformance", "name", "like", term],
            ["Non Conformance", "subject", "like", term],
            ["Non Conformance", "procedure", "like", term],
        ]

    resolved_limit = max(1, min(cint(limit) or 20, 100))
    return frappe.get_all(
        "Non Conformance",
        filters={"status": "Open"},
        or_filters=or_filters,
        fields=["name", "subject", "status", "procedure", "process_owner", "modified"],
        order_by="modified desc, name desc",
        limit=resolved_limit,
    )


def search_active_parent_work_orders(
    query: str = "", company: str | None = None, limit: int = 20
) -> list[dict]:
    """Search active submitted standard Work Orders eligible as In-Process (WIP) rework parents."""
    frappe.has_permission("Work Order", "read", throw=True)

    filters: dict[str, object] = {
        "docstatus": 1,
        "status": ["in", list(VALID_PARENT_WO_STATUSES)],
    }
    if frappe.db.has_column("Work Order", "custom_is_rework"):
        filters["custom_is_rework"] = 0

    explicit_company = (company or "").strip() or None
    if explicit_company:
        filters["company"] = explicit_company
    elif not frappe.flags.in_test:
        filters["company"] = _resolve_rework_company(None)
    else:
        user_company = frappe.defaults.get_user_default(
            "Company"
        ) or frappe.defaults.get_user_default("company")
        if user_company:
            filters["company"] = user_company

    or_filters = None
    if query and str(query).strip():
        term = f"%{str(query).strip()}%"
        or_filters = [
            ["Work Order", "name", "like", term],
            ["Work Order", "production_item", "like", term],
            ["Work Order", "item_name", "like", term],
        ]

    resolved_limit = max(1, min(cint(limit) or 20, 100))
    rows = frappe.get_all(
        "Work Order",
        filters=filters,
        or_filters=or_filters,
        fields=[
            "name",
            "production_item",
            "item_name",
            "stock_uom",
            "qty",
            "produced_qty",
            "status",
            "bom_no",
            "company",
            "fg_warehouse",
            "wip_warehouse",
            "planned_start_date",
            "planned_end_date",
        ],
        order_by="modified desc, name desc",
        limit=resolved_limit,
    )
    for row in rows:
        row["qty"] = flt(row.get("qty") or 0)
        row["produced_qty"] = flt(row.get("produced_qty") or 0)
    return rows


def get_rework_defaults(
    item_code: str | None = None, company: str | None = None
) -> dict:
    """Return default rework warehouses, REWORK operation, company warehouses, and item BOM operations."""
    frappe.has_permission("Work Order", "read", throw=True)

    target_company = _resolve_rework_company((company or "").strip() or None)
    target_item = (item_code or "").strip() or None

    source_warehouse = _resolve_rework_source_warehouse(target_company)
    fg_warehouse = _resolve_rework_fg_warehouse(target_company, target_item)
    wip_warehouse = _resolve_default_warehouse(
        target_company, "default_wip_warehouse", target_item
    )

    default_ws = (
        frappe.db.get_value("Operation", REWORK_OPERATION, "workstation")
        or REWORK_WORKSTATION
    )
    default_operation = {
        "operation": REWORK_OPERATION,
        "workstation": default_ws,
        "time_in_mins": float(DEFAULT_REWORK_OPERATION_TIME_MINS),
    }

    warehouses = frappe.get_all(
        "Warehouse",
        filters={"company": target_company, "is_group": 0, "disabled": 0},
        fields=["name", "warehouse_name", "is_rejected_warehouse"],
        order_by="name asc",
    )

    item_meta = _get_item_details(target_item) if target_item else {}
    has_batch_no = (
        cint(frappe.db.get_value("Item", target_item, "has_batch_no") or 0)
        if target_item
        else 0
    )

    bom_no = None
    bom_operations: list[dict] = []
    if target_item and frappe.db.exists("Item", target_item):
        bom_no = frappe.db.get_value(
            "BOM",
            {"item": target_item, "is_default": 1, "is_active": 1, "docstatus": 1},
            "name",
        ) or frappe.db.get_value(
            "BOM",
            {"item": target_item, "is_active": 1, "docstatus": 1},
            "name",
            order_by="creation desc",
        )
        if bom_no:
            bom_operations = [
                {
                    "operation": op.operation,
                    "workstation": op.workstation,
                    "time_in_mins": flt(op.time_in_mins or 0),
                    "sequence_id": cint(op.sequence_id or op.idx or 1),
                    "description": op.description or "",
                }
                for op in frappe.get_all(
                    "BOM Operation",
                    filters={"parent": bom_no, "parenttype": "BOM"},
                    fields=[
                        "idx",
                        "operation",
                        "workstation",
                        "time_in_mins",
                        "sequence_id",
                        "description",
                    ],
                    order_by="idx asc",
                )
            ]

    source_stock = (
        get_rework_source_stock(target_item, source_warehouse)
        if (target_item and source_warehouse)
        else None
    )

    return {
        "company": target_company,
        "naming_series": REWORK_NAMING_SERIES,
        "source_warehouse": source_warehouse,
        "fg_warehouse": fg_warehouse,
        "wip_warehouse": wip_warehouse,
        "default_operation": default_operation,
        "warehouses": warehouses,
        "scopes": [REWORK_SCOPE_FG, REWORK_SCOPE_WIP],
        "reasons_by_scope": {
            scope: sorted(reasons)
            for scope, reasons in VALID_REWORK_REASONS_BY_SCOPE.items()
        },
        "item_code": target_item,
        "item_name": item_meta.get("item_name") if item_meta else None,
        "stock_uom": item_meta.get("stock_uom") if item_meta else None,
        "has_batch_no": has_batch_no,
        "bom_no": bom_no,
        "bom_operations": bom_operations,
        "lead_days": resolve_manufacturing_lead_days(target_item)
        if target_item
        else None,
        "source_stock": source_stock,
    }
