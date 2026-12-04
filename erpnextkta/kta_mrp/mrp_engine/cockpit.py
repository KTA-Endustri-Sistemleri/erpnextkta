"""KTA MRP Kokpiti Motoru: Sipariş açılış takvimi, izlenebilirlik, taslak PO/MR ve What-If simülasyonu."""

import copy
import json
from collections import defaultdict
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today

from erpnextkta.kta_mrp.mrp_engine import bom
from erpnextkta.kta_mrp.mrp_engine.capacity import (
    build_capacity_plan,
    get_monday_of_current_week,
)
from erpnextkta.kta_mrp.mrp_engine.demand import ProductionPlan
from erpnextkta.kta_mrp.mrp_engine.lead_time import resolve_shipping_lead_days
from erpnextkta.kta_mrp.mrp_engine.leveling import (
    backward_rampup_smoothing,
    forward_scheduling,
)
from erpnextkta.kta_mrp.mrp_engine.service import (
    GrossRequirements,
    build_material,
    build_pegging,
    get_item_meta,
    get_material_requirements,
    load_supply_context,
)
from erpnextkta.kta_mrp.mrp_engine.settings import resolve_mrp_settings
from erpnextkta.kta_mrp.mrp_engine.supply import get_available_warehouses
from erpnextkta.kta_mrp.mrp_engine.weeks import (
    clamp_to_first_week,
    current_week_key,
    parse_week_key,
    sort_weeks,
    week_key,
    week_label,
    week_start,
)

STATUS_PRIORITY = {
    "overdue": 0,
    "this_week": 1,
    "bonded_rescue": 2,
    "upcoming": 3,
    "sufficient": 4,
}


def _parse_json_arg(val, default):
    if val is None or val == "":
        return default
    if isinstance(val, str):
        return json.loads(val)
    return val


def _build_capacity_filters(filters):
    excluded = {"supplier", "item_group", "hammadde", "item_code"}
    cap_filters = {k: v for k, v in (filters or {}).items() if k not in excluded}
    if not cap_filters.get("from_date"):
        cap_filters["from_date"] = str(get_monday_of_current_week())
    return cap_filters


def compute_order_release_info(mat, weeks, first_week, curr_week=None) -> dict:
    """Malzeme için sipariş açılış tarihi/haftası ve aciliyet statüsünü hesaplar."""
    curr_wk = curr_week or current_week_key()
    planned_orders = getattr(mat.netting, "planned_orders", None) or {}
    need_week = next((w for w in weeks if flt(planned_orders.get(w, 0)) > 0), None)
    if not need_week:
        need_week = mat.netting.first_shortage_week

    if need_week:
        release_dt = week_start(need_week) - timedelta(days=cint(mat.lead_time_days))
        order_release_week = week_key(release_dt)
        order_release_date = release_dt.isoformat()
    else:
        order_release_week = None
        order_release_date = None

    antrepoda = flt((mat.supply_breakdown or {}).get("antrepoda"))
    net_total = flt(mat.netting.net_total)
    is_shortage = net_total > 0
    bonded_rescue_hint = bool(is_shortage and antrepoda > 0)

    if not is_shortage:
        status = "sufficient"
    elif antrepoda > 0 and antrepoda >= net_total * 0.5:
        status = "bonded_rescue"
    elif (
        need_week
        and order_release_week
        and parse_week_key(order_release_week) < parse_week_key(curr_wk)
    ):
        status = "overdue"
    elif need_week and order_release_week == curr_wk:
        status = "this_week"
    else:
        status = "upcoming"

    return {
        "order_release_week": order_release_week,
        "order_release_date": order_release_date,
        "order_release_status": status,
        "bonded_rescue_hint": bonded_rescue_hint,
    }


def _serialize_open_supplies(bd, default_supplier):
    return [
        {
            "type": d.get("type", "PO"),
            "name": d.get("name", ""),
            "po_name": d.get("po_name", ""),
            "supplier": d.get("supplier") or default_supplier,
            "state": d.get("state", "Açık Sipariş"),
            "qty": round(flt(d.get("qty")), 3),
            "date": str(d.get("date")) if d.get("date") else "",
            "week": d.get("week") or "",
            "date_label": d.get("date_label", ""),
            "is_estimated": bool(d.get("is_estimated")),
            "loading_date": str(d.get("loading_date")) if d.get("loading_date") else "",
            "eta_date": str(d.get("eta_date")) if d.get("eta_date") else "",
            "customs_date": str(d.get("customs_date")) if d.get("customs_date") else "",
            "clearance_start_date": (
                str(d.get("clearance_start_date"))
                if d.get("clearance_start_date")
                else ""
            ),
            "dispute_reason": d.get("dispute_reason") or "",
            "dispute_description": d.get("dispute_description") or "",
        }
        for d in bd.get("details", [])
    ]


def _serialize_cockpit_material(
    mat, weeks, pegging_by_mat, urgent_weeks, first_week, curr_wk
):
    netting = mat.netting
    first_shortage = netting.first_shortage_week
    is_shortage = flt(netting.net_total) > 0
    is_urgent = (
        (netting.coverage_weeks < urgent_weeks)
        if (first_shortage and is_shortage)
        else False
    )
    has_po = flt(netting.receipts_total) > 0

    mat_weeks = {
        w: {
            "gross": round(flt(netting.gross.get(w, 0)), 3),
            "po": round(flt(netting.receipts.get(w, 0)), 3),
            "net": round(flt(netting.net.get(w, 0)), 3),
            "order": round(flt(netting.planned_orders.get(w, 0)), 3),
            "projected": round(flt(netting.projected.get(w, 0)), 3),
        }
        for w in weeks
    }

    bd = mat.supply_breakdown or frappe._dict(
        antrepoda=0.0,
        gumruklemede=0.0,
        yolda=0.0,
        po_kalan=0.0,
        uyusmazlikta=0.0,
        total=0.0,
        details=[],
    )
    open_supplies = _serialize_open_supplies(bd, mat.supplier)
    release_info = compute_order_release_info(mat, weeks, first_week, curr_week=curr_wk)
    rel_week = release_info["order_release_week"]

    return {
        "item_code": mat.item_code,
        "item_name": mat.item_name,
        "item_group": getattr(mat, "item_group", "") or "",
        "uom": mat.uom,
        "supplier": mat.supplier,
        "sourcing_strategy": mat.sourcing_strategy,
        "suppliers_quota": [
            {
                "supplier": s.get("supplier"),
                "quota_share": s.get("quota_share", 0),
                "moq": s.get("moq", 0),
                "pack": s.get("pack", 1),
                "price": s.get("price", 0),
                "currency": s.get("currency", ""),
                "lead_time_days": s.get("lead_time_days", 0),
                "is_default": bool(s.get("is_default")),
            }
            for s in (mat.suppliers_quota or [])
        ],
        "planned_orders_by_supplier": {
            sup: {w: round(flt(qty), 3) for w, qty in wk_map.items()}
            for sup, wk_map in (mat.planned_orders_by_supplier or {}).items()
        },
        "actual_stock": round(flt(mat.actual), 3),
        "reserved_stock": round(flt(mat.reserved), 3),
        "free_stock": round(flt(mat.free_stock), 3),
        "capacity_leveled": getattr(mat, "capacity_leveled", False),
        "safety_stock": round(flt(mat.safety_stock), 3),
        "lead_time_days": cint(mat.lead_time_days),
        "moq": flt(mat.moq),
        "pack": flt(mat.pack),
        "unit_price": flt(mat.price),
        "currency": mat.currency or "",
        "planned_order_total": round(flt(netting.planned_order_total), 3),
        "gross_total": round(flt(netting.gross_total), 3),
        "net_total": round(flt(netting.net_total), 3),
        "po_total": round(flt(netting.receipts_total), 3),
        "antrepoda_total": round(flt(bd.get("antrepoda", 0)), 3),
        "gumruklemede_total": round(flt(bd.get("gumruklemede", 0)), 3),
        "yolda_total": round(flt(bd.get("yolda", 0)), 3),
        "po_kalan_total": round(flt(bd.get("po_kalan", 0)), 3),
        "uyusmazlikta_total": round(flt(bd.get("uyusmazlikta", 0)), 3),
        "projected_total": round(
            flt(netting.projected.get(weeks[-1], 0)) if weeks else 0.0, 3
        ),
        "order_amount": round(flt(mat.order_amount), 2),
        "first_shortage_week": week_label(first_shortage) if first_shortage else None,
        "coverage_weeks": netting.coverage_weeks,
        "is_urgent": is_urgent,
        "is_shortage": is_shortage,
        "has_po": has_po,
        "weeks": mat_weeks,
        "pegging": pegging_by_mat.get(mat.item_code, []),
        "open_pos": open_supplies,
        "open_supplies": open_supplies,
        "order_release_week": rel_week,
        "order_release_week_label": week_label(rel_week) if rel_week else None,
        "order_release_date": release_info["order_release_date"],
        "order_release_status": release_info["order_release_status"],
        "bonded_rescue_hint": release_info["bonded_rescue_hint"],
    }


def _build_pegging_map(pegging_rows, weeks):
    pegging_by_mat = defaultdict(list)
    for p in pegging_rows:
        pegging_by_mat[p.material].append(
            {
                "finished_item": p.finished_item,
                "item_name": p.item_name,
                "bom": p.bom,
                "customer_group": p.customer_group,
                "total": round(flt(p.total), 3),
                "weeks": {w: round(flt(p.weeks.get(w, 0)), 3) for w in weeks},
            }
        )
    return pegging_by_mat


def _build_capacity_groups(
    capacity,
    weeks,
    pegging_rows,
    mat_by_code,
    finished_meta,
    ship_by_item=None,
    wos_summary_by_item=None,
):
    group_items = defaultdict(list)
    for it, grp in (capacity.item_groups or {}).items():
        group_items[grp].append(it)

    mats_by_finished = defaultdict(set)
    for p in pegging_rows:
        if flt(p.total) > 0:
            mats_by_finished[p.finished_item].add(p.material)

    groups_out = []
    for group in sorted(group_items):
        items = sorted(group_items[group])
        group_cap = cint((capacity.group_capacity or {}).get(group, 0))
        grp_weeks = _compute_group_weeks(
            capacity, items, weeks, group_cap, ship_by_item=ship_by_item
        )

        item_rows = []
        for it in items:
            item_row = _build_finished_item_summary(
                it,
                capacity,
                weeks,
                mats_by_finished.get(it, set()),
                mat_by_code,
                finished_meta,
                ship_by_item=ship_by_item,
                wos_summary_by_item=wos_summary_by_item,
            )
            if item_row:
                item_rows.append(item_row)

        if item_rows:
            groups_out.append(
                {
                    "item_group": group,
                    "group_capacity": group_cap,
                    "weeks": grp_weeks,
                    "items": item_rows,
                }
            )
    return groups_out


def _compute_group_weeks(capacity, items, weeks, group_cap, ship_by_item=None):
    cum_demand = 0
    cum_planned = 0
    backlog_sum = sum(cint((capacity.item_backlog or {}).get(it, 0)) for it in items)
    ship_map = ship_by_item or {}
    grp_weeks = {}
    for idx, w in enumerate(weeks):
        planned_w = sum(
            cint((capacity.plan or {}).get(it, {}).get(w, 0)) for it in items
        )
        demand_w = sum(
            cint((capacity.item_week_demand or {}).get(it, {}).get(w, 0))
            for it in items
        )
        if idx == 0:
            demand_w += backlog_sum
        ship_w = round(sum(flt(ship_map.get(it, {}).get(w, 0.0)) for it in items))
        cum_demand += demand_w
        cum_planned += planned_w
        util_pct = round((planned_w / group_cap) * 100.0, 1) if group_cap > 0 else 0.0
        grp_weeks[w] = {
            "planned": planned_w,
            "psw_qty": demand_w,
            "ship_qty": ship_w,
            "capacity": group_cap,
            "utilization_pct": util_pct,
            "carry_over": max(0, cum_demand - cum_planned),
        }
    return grp_weeks


def _build_finished_item_summary(
    it,
    capacity,
    weeks,
    component_codes,
    mat_by_code,
    finished_meta,
    ship_by_item=None,
    wos_summary_by_item=None,
):
    item_backlog = cint((capacity.item_backlog or {}).get(it, 0))
    item_ship_map = (ship_by_item or {}).get(it, {})
    item_weeks = {}
    ship_weeks = {}
    total_planned = 0
    total_demand = item_backlog
    total_ship = 0.0
    for idx, w in enumerate(weeks):
        planned_w = cint((capacity.plan or {}).get(it, {}).get(w, 0))
        wo_w = cint((capacity.wo_plan or {}).get(it, {}).get(w, 0))
        kanban_w = cint((capacity.kanban_plan or {}).get(it, {}).get(w, 0))
        raw_w = cint((capacity.item_week_demand or {}).get(it, {}).get(w, 0))
        if idx == 0:
            raw_w += item_backlog
        raw_ship_w = flt(item_ship_map.get(w, 0.0))
        ship_w = round(raw_ship_w)
        total_planned += planned_w
        total_demand += cint((capacity.item_week_demand or {}).get(it, {}).get(w, 0))
        total_ship += raw_ship_w
        ship_weeks[w] = ship_w
        item_weeks[w] = {
            "planned": planned_w,
            "wo": wo_w,
            "new_plan": max(0, planned_w - wo_w),
            "kanban": kanban_w,
            "raw_demand": raw_w,
            "ship_qty": ship_w,
        }

    if total_planned <= 0 and total_demand <= 0 and total_ship <= 0:
        return None

    missing_materials = []
    needs_inbound = False
    for mat_code in sorted(component_codes):
        m = mat_by_code.get(mat_code)
        if not m:
            continue
        if m["is_shortage"]:
            missing_materials.append(
                {
                    "item_code": mat_code,
                    "item_name": m["item_name"],
                    "shortage_qty": m["net_total"],
                    "first_shortage_week": m["first_shortage_week"],
                    "order_release_status": m["order_release_status"],
                }
            )
        elif flt(m["free_stock"]) < flt(m["gross_total"]) + flt(m["safety_stock"]):
            needs_inbound = True

    atp_status = (
        "shortage" if missing_materials else ("inbound" if needs_inbound else "ready")
    )
    return {
        "item_code": it,
        "item_name": (finished_meta.get(it) or {}).get("item_name") or it,
        "weeks": item_weeks,
        "ship_weeks": ship_weeks,
        "work_orders": (wos_summary_by_item or {}).get(it, []),
        "atp_status": atp_status,
        "missing_materials": missing_materials,
    }


def _filter_and_sort_materials(all_serialized, filters):
    hammadde_filter = (
        str(filters.get("hammadde") or filters.get("item_code") or "").strip().lower()
    )
    supplier_filter = str(filters.get("supplier") or "").strip().lower()
    item_group_filter = str(filters.get("item_group") or "").strip().lower()

    filtered = []
    for m in all_serialized:
        if hammadde_filter and (
            hammadde_filter not in (m["item_code"] or "").lower()
            and hammadde_filter not in (m["item_name"] or "").lower()
        ):
            continue
        if supplier_filter and supplier_filter not in (m["supplier"] or "").lower():
            continue
        if (
            item_group_filter
            and item_group_filter not in (m["item_group"] or "").lower()
        ):
            continue
        filtered.append(m)

    filtered.sort(
        key=lambda m: (
            STATUS_PRIORITY.get(m["order_release_status"], 5),
            0 if m["is_shortage"] else 1,
            999 if m["coverage_weeks"] is None else m["coverage_weeks"],
            -flt(m["order_amount"]),
            -flt(m["net_total"]),
            m["item_code"],
        )
    )
    return filtered


@frappe.whitelist()
def get_cockpit_snapshot(filters=None):
    """KTA MRP Kokpiti anlık görüntüsünü (hammadde, KPI, kapasite grupları, filtreler) döner."""
    filters = frappe._dict(_parse_json_arg(filters, {}))
    mrp_settings = resolve_mrp_settings(filters)
    include_po = (
        cint(filters.include_po)
        if "include_po" in filters
        else cint(mrp_settings.default_include_po)
    )

    capacity = build_capacity_plan(
        _build_capacity_filters(filters), settings=mrp_settings
    )
    weeks = sort_weeks(capacity.valid_weeks)
    plan = ProductionPlan(
        weeks=weeks,
        planned={it: dict(wks) for it, wks in (capacity.plan or {}).items()},
        work_orders={it: dict(wks) for it, wks in (capacity.wo_plan or {}).items()},
        capacity_leveled=mrp_settings.is_capacity_leveled_consumption,
    )

    explosion = bom.explode(
        plan, capacity_leveled=mrp_settings.is_capacity_leveled_consumption
    )
    gross_req = GrossRequirements(
        weeks=weeks,
        gross=explosion.gross,
        uoms=explosion.uoms,
        pegging=build_pegging(explosion.pegging),
    )
    item_codes = list(gross_req.gross)
    context = load_supply_context(item_codes, weeks, include_po)

    curr_wk = current_week_key()
    first_week = weeks[0] if weeks else None
    pegging_by_mat = _build_pegging_map(gross_req.pegging, weeks)

    all_serialized = []
    for code in item_codes:
        mat = build_material(code, gross_req, context, settings=mrp_settings)
        all_serialized.append(
            _serialize_cockpit_material(
                mat,
                weeks,
                pegging_by_mat,
                mrp_settings.urgent_shortage_weeks,
                first_week,
                curr_wk,
            )
        )

    mat_by_code = {m["item_code"]: m for m in all_serialized}
    materials_list = _filter_and_sort_materials(all_serialized, filters)

    finished_codes = sorted((capacity.item_groups or {}).keys())
    finished_meta = get_item_meta(finished_codes, ["item_name"])
    ship_by_item = _fetch_shipment_weeks(finished_codes, weeks)
    wos_summary_by_item = _fetch_open_work_orders_summary(finished_codes)
    capacity_groups_list = _build_capacity_groups(
        capacity,
        weeks,
        gross_req.pegging,
        mat_by_code,
        finished_meta,
        ship_by_item=ship_by_item,
        wos_summary_by_item=wos_summary_by_item,
    )

    kpis = {
        "order_now_count": sum(
            1
            for m in materials_list
            if m["order_release_status"] in ("overdue", "this_week")
        ),
        "urgent_shortage_count": sum(1 for m in materials_list if m["is_urgent"]),
        "urgent_order_total": round(
            sum(
                flt(m["planned_order_total"]) for m in materials_list if m["is_urgent"]
            ),
            2,
        ),
        "bonded_rescue_count": sum(
            1 for m in materials_list if m["bonded_rescue_hint"]
        ),
        "dispute_count": sum(
            1 for m in materials_list if flt(m["uyusmazlikta_total"]) > 0
        ),
        "bottleneck_group_count": sum(
            1
            for g in capacity_groups_list
            if any(
                flt(g["weeks"].get(w, {}).get("utilization_pct")) >= 95.0
                for w in weeks[:4]
            )
        ),
    }

    filter_options = {
        "suppliers": sorted(
            {m["supplier"] for m in all_serialized if m.get("supplier")}
        ),
        "item_groups": sorted(
            {m["item_group"] for m in all_serialized if m.get("item_group")}
        ),
        "finished_items": [
            {
                "item_code": code,
                "item_name": (finished_meta.get(code) or {}).get("item_name") or code,
                "item_group": capacity.item_groups[code],
            }
            for code in finished_codes
        ],
    }

    return {
        "weeks": [
            {"key": w, "label": week_label(w), "is_current": (w == curr_wk)}
            for w in weeks
        ],
        "settings": {
            "urgent_weeks": mrp_settings.urgent_shortage_weeks,
            "default_include_po": mrp_settings.default_include_po,
            "deduct_work_order_reservations": mrp_settings.deduct_work_order_reservations,
            "wo_consumption_strategy": mrp_settings.wo_consumption_strategy,
            "is_capacity_leveled_consumption": mrp_settings.is_capacity_leveled_consumption,
            "planning_horizon_days": mrp_settings.planning_horizon_days,
        },
        "kpis": kpis,
        "materials": materials_list,
        "capacity_groups": capacity_groups_list,
        "filter_options": filter_options,
    }


def _fetch_shipment_weeks(finished_items, weeks) -> dict:
    """Açık Satış Siparişlerinden mamul bazlı haftalık sevk miktarlarını hesaplar."""
    if not finished_items or not weeks or not getattr(frappe, "db", None):
        return {}

    rows = frappe.db.sql(
        """
        SELECT
            soi.item_code,
            so.customer,
            so.shipping_address_name,
            COALESCE(soi.delivery_date, so.delivery_date) AS delivery_date,
            (soi.qty - soi.delivered_qty) AS pending_qty
        FROM `tabSales Order Item` soi
        INNER JOIN `tabSales Order` so ON soi.parent = so.name
        WHERE so.docstatus = 1
          AND so.status NOT IN ('Closed', 'Completed', 'Cancelled')
          AND soi.qty > soi.delivered_qty
          AND soi.item_code IN %(finished_items)s
        """,
        {"finished_items": tuple(finished_items)},
        as_dict=True,
    )
    if not rows:
        return {}

    lead_cache = {}
    weeks_set = set(weeks)
    first_week = weeks[0]
    ship_by_item = defaultdict(lambda: defaultdict(float))

    for row in rows:
        delivery_date = row.get("delivery_date")
        if not delivery_date:
            continue
        cache_key = (row.get("shipping_address_name"), row.get("customer"))
        if cache_key not in lead_cache:
            ship_days, _ = resolve_shipping_lead_days(
                address=cache_key[0],
                customer=cache_key[1],
            )
            lead_cache[cache_key] = cint(ship_days)
        ship_date = getdate(delivery_date) - timedelta(days=lead_cache[cache_key])
        ship_wk = clamp_to_first_week(week_key(ship_date), first_week)
        if ship_wk in weeks_set:
            ship_by_item[row.get("item_code")][ship_wk] += flt(row.get("pending_qty"))

    return {it: dict(wk_map) for it, wk_map in ship_by_item.items()}


def _fetch_open_work_orders_summary(finished_items) -> dict:
    """Açık iş emirlerini ve operasyon bazlı tamamlanma yüzdelerini mamule göre toplar."""
    if not finished_items or not getattr(frappe, "db", None):
        return {}

    wos = frappe.db.sql(
        """
        SELECT name, production_item, status, qty, produced_qty
        FROM `tabWork Order`
        WHERE docstatus = 1
          AND status IN ('Not Started', 'In Process')
          AND qty > produced_qty
          AND production_item IN %(finished_items)s
        ORDER BY planned_start_date ASC, name ASC
        """,
        {"finished_items": tuple(finished_items)},
        as_dict=True,
    )
    if not wos:
        return {}

    wo_names = tuple(wo.get("name") for wo in wos)
    op_rows = frappe.db.sql(
        """
        SELECT parent, operation, completed_qty, status, idx
        FROM `tabWork Order Operation`
        WHERE parent IN %(wo_names)s
        ORDER BY idx ASC
        """,
        {"wo_names": wo_names},
        as_dict=True,
    )
    raw_ops_by_wo = defaultdict(list)
    for op in op_rows:
        raw_ops_by_wo[op.get("parent")].append(op)

    by_finished = defaultdict(list)
    for wo in wos:
        wo_name = wo.get("name")
        wo_qty = flt(wo.get("qty"))
        operations = [
            {
                "operation": op.get("operation"),
                "completed_qty": flt(op.get("completed_qty")),
                "status": op.get("status") or "",
                "progress_pct": (
                    round((flt(op.get("completed_qty")) / wo_qty) * 100.0, 1)
                    if wo_qty > 0
                    else 0.0
                ),
            }
            for op in raw_ops_by_wo.get(wo_name, [])
        ]
        by_finished[wo.get("production_item")].append(
            {
                "work_order": wo_name,
                "status": wo.get("status") or "",
                "qty": wo_qty,
                "produced_qty": flt(wo.get("produced_qty")),
                "operations": operations,
            }
        )
    return dict(by_finished)


def _fetch_open_work_orders(finished_items, item_code):
    if not finished_items or not getattr(frappe, "db", None):
        return {}

    wos = frappe.db.sql(
        """
		SELECT name, production_item, qty, produced_qty, planned_start_date, status, bom_no
		FROM `tabWork Order`
		WHERE docstatus = 1
		  AND status IN ('Not Started', 'In Process')
		  AND qty > produced_qty
		  AND production_item IN %(finished_items)s
		ORDER BY planned_start_date ASC, name ASC
		""",
        {"finished_items": tuple(finished_items)},
        as_dict=True,
    )
    if not wos:
        return {}

    wo_names = tuple(w.name for w in wos)
    op_rows = frappe.db.sql(
        """
		SELECT parent, operation, completed_qty, status
		FROM `tabWork Order Operation`
		WHERE parent IN %(wo_names)s
		ORDER BY idx ASC
		""",
        {"wo_names": wo_names},
        as_dict=True,
    )
    ops_by_wo = defaultdict(list)
    for op in op_rows:
        ops_by_wo[op.parent].append(
            {
                "operation": op.operation,
                "completed_qty": flt(op.completed_qty),
                "status": op.status or "",
            }
        )

    item_rows = frappe.db.sql(
        """
		SELECT parent, item_code, required_qty, consumed_qty, transferred_qty
		FROM `tabWork Order Item`
		WHERE parent IN %(wo_names)s
		  AND item_code = %(item_code)s
		""",
        {"wo_names": wo_names, "item_code": item_code},
        as_dict=True,
    )
    mat_by_wo = {}
    for r in item_rows:
        req = flt(r.required_qty)
        cons = flt(r.consumed_qty)
        mat_by_wo[r.parent] = {
            "item_code": r.item_code,
            "required_qty": round(req, 3),
            "consumed_qty": round(cons, 3),
            "remaining_qty": round(max(0.0, req - cons), 3),
        }

    by_finished = defaultdict(list)
    for wo in wos:
        by_finished[wo.production_item].append(
            {
                "work_order": wo.name,
                "status": wo.status,
                "qty": flt(wo.qty),
                "produced_qty": flt(wo.produced_qty),
                "pending_qty": round(max(0.0, flt(wo.qty) - flt(wo.produced_qty)), 3),
                "planned_start_date": str(wo.planned_start_date)
                if wo.planned_start_date
                else None,
                "operations": ops_by_wo.get(wo.name, []),
                "material_item": mat_by_wo.get(wo.name),
            }
        )
    return dict(by_finished)


def _fetch_open_sales_orders(finished_items, limit_per_item=10):
    if not finished_items or not getattr(frappe, "db", None):
        return {}

    rows = frappe.db.sql(
        """
		SELECT
			so.name AS sales_order,
			so.customer AS customer,
			soi.item_code AS item_code,
			COALESCE(soi.delivery_date, so.delivery_date) AS delivery_date,
			(soi.qty - soi.delivered_qty) AS pending_qty
		FROM `tabSales Order Item` soi
		INNER JOIN `tabSales Order` so ON soi.parent = so.name
		WHERE so.docstatus = 1
		  AND so.status NOT IN ('Closed', 'Completed', 'Cancelled')
		  AND soi.qty > soi.delivered_qty
		  AND soi.item_code IN %(finished_items)s
		ORDER BY COALESCE(soi.delivery_date, so.delivery_date) ASC, so.name ASC
		""",
        {"finished_items": tuple(finished_items)},
        as_dict=True,
    )

    by_finished = defaultdict(list)
    for r in rows:
        bucket = by_finished[r.item_code]
        if len(bucket) >= limit_per_item:
            continue
        del_week = week_key(r.delivery_date) if r.delivery_date else None
        bucket.append(
            {
                "sales_order": r.sales_order,
                "customer": r.customer,
                "delivery_date": str(r.delivery_date) if r.delivery_date else None,
                "pending_qty": round(flt(r.pending_qty), 3),
                "delivery_week": del_week,
                "delivery_week_label": week_label(del_week) if del_week else None,
            }
        )
    return dict(by_finished)


def _build_capacity_context(finished_items, filters, mrp_settings):
    if not finished_items:
        return []

    meta = get_item_meta(finished_items, ["item_group"])
    target_groups = {
        (meta.get(it) or {}).get("item_group")
        for it in finished_items
        if (meta.get(it) or {}).get("item_group")
    }
    if not target_groups:
        return []

    capacity = build_capacity_plan(
        _build_capacity_filters(filters), settings=mrp_settings
    )
    weeks = sort_weeks(capacity.valid_weeks)
    group_items = defaultdict(list)
    for it, grp in (capacity.item_groups or {}).items():
        group_items[grp].append(it)

    contexts = []
    for grp in sorted(target_groups):
        cap = cint((capacity.group_capacity or {}).get(grp, 0))
        items = group_items.get(grp, [])
        bottleneck_weeks = []
        for w in weeks:
            planned_w = sum(
                cint((capacity.plan or {}).get(it, {}).get(w, 0)) for it in items
            )
            util_pct = round((planned_w / cap) * 100.0, 1) if cap > 0 else 0.0
            if util_pct >= 95.0:
                bottleneck_weeks.append(
                    {
                        "week_label": week_label(w),
                        "planned": planned_w,
                        "capacity": cap,
                        "utilization_pct": util_pct,
                    }
                )
        contexts.append(
            {
                "item_group": grp,
                "group_capacity": cap,
                "bottleneck_weeks": bottleneck_weeks,
            }
        )
    return contexts


@frappe.whitelist()
def get_material_traceability(item_code, filters=None):
    """Belirli bir hammadde için bitmiş ürün pegging, açık iş emri, satış siparişi ve kapasite bağlamını döner."""
    filters = frappe._dict(_parse_json_arg(filters, {}))
    mrp_settings = resolve_mrp_settings(filters)
    include_po = (
        cint(filters.include_po)
        if "include_po" in filters
        else cint(mrp_settings.default_include_po)
    )

    result = get_material_requirements(
        filters, include_po=include_po, settings=mrp_settings
    )
    pegging_rows = [p for p in result.pegging if p.material == item_code]
    finished_items = list(dict.fromkeys(p.finished_item for p in pegging_rows))

    wos_by_item = _fetch_open_work_orders(finished_items, item_code)
    sos_by_item = _fetch_open_sales_orders(finished_items, limit_per_item=10)
    capacity_context = _build_capacity_context(finished_items, filters, mrp_settings)

    chain = [
        {
            "finished_item": p.finished_item,
            "item_name": p.item_name,
            "bom": p.bom,
            "customer_group": p.customer_group,
            "total": round(flt(p.total), 3),
            "weeks": {w: round(flt(p.weeks.get(w, 0)), 3) for w in result.weeks},
            "work_orders": wos_by_item.get(p.finished_item, []),
            "sales_orders": sos_by_item.get(p.finished_item, []),
        }
        for p in pegging_rows
    ]

    return {
        "item_code": item_code,
        "chain": chain,
        "capacity_context": capacity_context,
    }


@frappe.whitelist()
def create_draft_purchase_orders(items, doc_type="Purchase Order"):
    """Seçilen malzemeler için yalnızca Taslak (docstatus=0) Purchase Order veya Material Request oluşturur."""
    if doc_type not in ("Purchase Order", "Material Request"):
        frappe.throw(_("Geçersiz belge tipi: {0}").format(doc_type))

    if not frappe.has_permission(doc_type, "create"):
        frappe.throw(
            _("Bu işlem için {0} oluşturma yetkiniz yok.").format(doc_type),
            frappe.PermissionError,
        )

    parsed_items = _parse_json_arg(items, []) or []
    valid_items = [
        row for row in parsed_items if row.get("item_code") and flt(row.get("qty")) > 0
    ]
    if not valid_items:
        frappe.throw(
            _("Sipariş oluşturmak için miktarı 0'dan büyük en az bir kalem seçiniz.")
        )

    company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
        "Global Defaults", "default_company"
    )
    warehouses = get_available_warehouses()
    default_warehouse = warehouses[0] if warehouses else None

    created = []
    if doc_type == "Purchase Order":
        by_supplier = defaultdict(list)
        for row in valid_items:
            sup = (row.get("supplier") or "").strip()
            if not sup:
                frappe.throw(
                    _("{0} kalemi için tedarikçi belirtilmelidir.").format(
                        row["item_code"]
                    )
                )
            by_supplier[sup].append(row)

        for sup in sorted(by_supplier):
            rows = by_supplier[sup]
            doc = _insert_draft_order_doc(
                "Purchase Order", rows, company, default_warehouse, supplier=sup
            )
            created.append(
                {
                    "doctype": "Purchase Order",
                    "name": doc.name,
                    "supplier": sup,
                    "item_count": len(rows),
                    "total_qty": round(sum(flt(r.get("qty")) for r in rows), 3),
                }
            )
    else:
        doc = _insert_draft_order_doc(
            "Material Request", valid_items, company, default_warehouse
        )
        created.append(
            {
                "doctype": "Material Request",
                "name": doc.name,
                "supplier": None,
                "item_count": len(valid_items),
                "total_qty": round(sum(flt(r.get("qty")) for r in valid_items), 3),
            }
        )

    return {"created": created}


def _insert_draft_order_doc(doc_type, rows, company, default_warehouse, supplier=None):
    doc = frappe.new_doc(doc_type)
    if company:
        doc.company = company
    if doc_type == "Purchase Order":
        doc.supplier = supplier
        if default_warehouse:
            doc.set_warehouse = default_warehouse
    else:
        doc.material_request_type = "Purchase"

    schedule_dates = [str(r.get("schedule_date") or today()) for r in rows]
    doc.schedule_date = min(schedule_dates) if schedule_dates else today()

    for row in rows:
        item_entry = {
            "item_code": row["item_code"],
            "qty": flt(row.get("qty")),
            "schedule_date": str(row.get("schedule_date") or today()),
        }
        if row.get("uom"):
            item_entry["uom"] = row["uom"]
        if default_warehouse:
            item_entry["warehouse"] = default_warehouse
        doc.append("items", item_entry)

    doc.insert()
    return doc


def _copy_nested_int_dict(source):
    copied = defaultdict(lambda: defaultdict(int))
    for key, wk_map in (source or {}).items():
        copied[key] = defaultdict(int, {w: cint(v) for w, v in wk_map.items()})
    return copied


def _apply_demand_additions(
    demand_additions,
    sim_weeks,
    sim_item_week_demand,
    sim_item_backlog,
    sim_item_groups,
    sim_group_capacity,
):
    missing_items = [
        a.get("item_code")
        for a in demand_additions
        if a.get("item_code") and a.get("item_code") not in sim_item_groups
    ]
    if missing_items and getattr(frappe, "db", None):
        meta = get_item_meta(missing_items, ["item_group", "custom_weekly_production"])
        for code, d in meta.items():
            grp = d.get("item_group") or "Diğer"
            sim_item_groups[code] = grp
            cap = cint(flt(d.get("custom_weekly_production") or 0))
            if grp not in sim_group_capacity or cap > sim_group_capacity[grp]:
                sim_group_capacity[grp] = cap

    first_week = sim_weeks[0] if sim_weeks else None
    for add in demand_additions:
        it = add.get("item_code")
        qty = cint(flt(add.get("qty")))
        wk = add.get("week")
        if not it or qty <= 0 or not wk:
            continue
        if it not in sim_item_groups:
            sim_item_groups[it] = "Diğer"
            sim_group_capacity.setdefault("Diğer", 0)
        if first_week and parse_week_key(wk) < parse_week_key(first_week):
            sim_item_backlog[it] += qty
        else:
            if wk not in sim_weeks:
                sim_weeks.append(wk)
            sim_item_week_demand[it][wk] += qty

    return sort_weeks(sim_weeks)


def _apply_supply_shocks(supply_shocks, sim_receipts, sim_breakdown, weeks):
    if not supply_shocks:
        return
    first_week = weeks[0] if weeks else None
    for shock in supply_shocks:
        stype = shock.get("type")
        item_code = shock.get("item_code")
        if not item_code or not stype:
            continue

        if stype == "release_bonded":
            qty = flt(shock.get("qty"))
            target_wk = shock.get("target_week") or first_week
            if qty <= 0 or not target_wk:
                continue
            if first_week:
                target_wk = clamp_to_first_week(target_wk, first_week)
            bd = sim_breakdown.get(item_code)
            avail_bonded = flt(bd.get("antrepoda")) if bd else 0.0
            release_qty = min(qty, avail_bonded) if avail_bonded > 0 else qty
            if bd and avail_bonded > 0:
                bd["antrepoda"] = max(0.0, avail_bonded - release_qty)
            sim_receipts[item_code][target_wk] += release_qty

        elif stype == "delay_supply":
            delay_wks = cint(shock.get("delay_weeks"))
            if delay_wks <= 0:
                continue
            target_wk = shock.get("target_week")
            req_qty = flt(shock.get("qty"))
            item_rcpts = sim_receipts.get(item_code)
            if not item_rcpts:
                continue
            source_weeks = (
                [target_wk]
                if target_wk
                else sorted(item_rcpts.keys(), key=parse_week_key)
            )
            for src_wk in source_weeks:
                avail = flt(item_rcpts.get(src_wk, 0))
                if avail <= 0:
                    continue
                shift_qty = min(avail, req_qty) if req_qty > 0 else avail
                item_rcpts[src_wk] = max(0.0, avail - shift_qty)
                new_dt = week_start(src_wk) + timedelta(days=7 * delay_wks)
                new_wk = week_key(new_dt)
                item_rcpts[new_wk] += shift_qty


def _build_action_hint(b_net, s_net, b_order, s_order):
    net_delta = s_net - b_net
    order_delta = s_order - b_order
    if net_delta < -1e-6 and s_net <= 1e-6:
        return _("Açık tamamen kapandı")
    if net_delta < -1e-6:
        return _("Açık azaldı")
    if b_net <= 1e-6 and s_net > 1e-6:
        return _("Yeni malzeme açığı oluştu")
    if net_delta > 1e-6:
        return _("Açık ve sipariş ihtiyacı arttı")
    if order_delta > 1e-6:
        return _("Önerilen sipariş arttı")
    if order_delta < -1e-6:
        return _("Önerilen sipariş azaldı")
    return _("Termin haftası veya statü değişti")


def _compute_capacity_deltas(
    weeks,
    base_capacity,
    sim_item_groups,
    sim_group_capacity,
    sim_plan_dict,
    sim_item_week_demand,
    sim_item_backlog,
):
    base_groups = defaultdict(list)
    for it, grp in (base_capacity.item_groups or {}).items():
        base_groups[grp].append(it)
    sim_groups = defaultdict(list)
    for it, grp in sim_item_groups.items():
        sim_groups[grp].append(it)

    all_groups = sorted(set(base_groups) | set(sim_groups))
    deltas = []
    for grp in all_groups:
        b_cap = cint((base_capacity.group_capacity or {}).get(grp, 0))
        s_cap = cint(sim_group_capacity.get(grp, b_cap))
        b_weeks = _compute_group_weeks(
            base_capacity, base_groups.get(grp, []), weeks, b_cap
        )
        sim_cap_obj = frappe._dict(
            plan=sim_plan_dict,
            item_week_demand=sim_item_week_demand,
            item_backlog=sim_item_backlog,
        )
        s_weeks = _compute_group_weeks(
            sim_cap_obj, sim_groups.get(grp, []), weeks, s_cap
        )

        week_rows = []
        changed = False
        for w in weeks:
            bp = b_weeks.get(w, {}).get("planned", 0)
            sp = s_weeks.get(w, {}).get("planned", 0)
            bpct = b_weeks.get(w, {}).get("utilization_pct", 0.0)
            spct = s_weeks.get(w, {}).get("utilization_pct", 0.0)
            co_delta = s_weeks.get(w, {}).get("carry_over", 0) - b_weeks.get(w, {}).get(
                "carry_over", 0
            )
            if bp != sp or co_delta != 0:
                changed = True
            week_rows.append(
                {
                    "week": w,
                    "week_label": week_label(w),
                    "baseline_planned": bp,
                    "scenario_planned": sp,
                    "baseline_pct": bpct,
                    "scenario_pct": spct,
                    "carry_over_delta": co_delta,
                }
            )
        if changed:
            deltas.append(
                {"item_group": grp, "group_capacity": s_cap, "weeks": week_rows}
            )
    return deltas


def _compute_at_risk_orders(
    material_deltas, capacity_deltas, sim_pegging, sim_item_groups
):
    worsened_mats = {
        d["item_code"]: d
        for d in material_deltas
        if d["net_delta"] > 1e-6 or d["order_delta"] > 1e-6
    }
    tight_groups = {
        g["item_group"]
        for g in capacity_deltas
        if any(
            w["carry_over_delta"] > 0
            or (w["scenario_pct"] >= 95.0 and w["scenario_pct"] > w["baseline_pct"])
            for w in g["weeks"]
        )
    }

    item_reasons = defaultdict(list)
    for p in sim_pegging:
        if p.material in worsened_mats and flt(p.total) > 0:
            d = worsened_mats[p.material]
            item_reasons[p.finished_item].append(
                (
                    "high",
                    _("{0} hammaddesinde açık/ihtiyaç artışı").format(d["item_code"]),
                )
            )

    for it, grp in sim_item_groups.items():
        if grp in tight_groups:
            item_reasons[it].append(
                ("medium", _("{0} grubunda kapasite sıkışıklığı").format(grp))
            )

    affected_items = list(item_reasons.keys())
    if not affected_items or not getattr(frappe, "db", None):
        return []

    sos_by_item = _fetch_open_sales_orders(affected_items, limit_per_item=10)
    at_risk = []
    seen = set()
    for it in affected_items:
        reasons = item_reasons[it]
        severity = "high" if any(sev == "high" for sev, _msg in reasons) else "medium"
        reason_text = "; ".join(dict.fromkeys(msg for _sev, msg in reasons))
        for so in sos_by_item.get(it, []):
            key = (so["sales_order"], it)
            if key in seen:
                continue
            seen.add(key)
            at_risk.append(
                {
                    "sales_order": so["sales_order"],
                    "customer": so["customer"],
                    "item_code": it,
                    "delivery_date": so["delivery_date"],
                    "risk_reason": reason_text,
                    "severity": severity,
                }
            )
    at_risk.sort(
        key=lambda r: (
            0 if r["severity"] == "high" else 1,
            r["delivery_date"] or "",
            r["sales_order"],
        )
    )
    return at_risk[:50]


@frappe.whitelist()
def run_what_if_simulation(demand_additions=None, supply_shocks=None, filters=None):
    """Saf bellek içi What-If simülasyonu çalıştırır (veritabanına asla yazmaz)."""
    demand_additions = _parse_json_arg(demand_additions, []) or []
    supply_shocks = _parse_json_arg(supply_shocks, []) or []
    filters = frappe._dict(_parse_json_arg(filters, {}))

    mrp_settings = resolve_mrp_settings(filters)
    include_po = (
        cint(filters.include_po)
        if "include_po" in filters
        else cint(mrp_settings.default_include_po)
    )

    base_capacity = build_capacity_plan(
        _build_capacity_filters(filters), settings=mrp_settings
    )
    base_weeks = sort_weeks(base_capacity.valid_weeks)
    base_plan = ProductionPlan(
        weeks=base_weeks,
        planned={it: dict(wks) for it, wks in (base_capacity.plan or {}).items()},
        work_orders={
            it: dict(wks) for it, wks in (base_capacity.wo_plan or {}).items()
        },
        capacity_leveled=mrp_settings.is_capacity_leveled_consumption,
    )
    base_explosion = bom.explode(
        base_plan, capacity_leveled=mrp_settings.is_capacity_leveled_consumption
    )
    base_gross_req = GrossRequirements(
        weeks=base_weeks,
        gross=base_explosion.gross,
        uoms=base_explosion.uoms,
        pegging=build_pegging(base_explosion.pegging),
    )

    sim_item_week_demand = _copy_nested_int_dict(base_capacity.item_week_demand)
    sim_item_backlog = defaultdict(
        int, {k: cint(v) for k, v in (base_capacity.item_backlog or {}).items()}
    )
    sim_item_week_kanban = _copy_nested_int_dict(base_capacity.get("item_week_kanban"))
    sim_item_backlog_kanban = defaultdict(
        int,
        {
            k: cint(v)
            for k, v in (base_capacity.get("item_backlog_kanban") or {}).items()
        },
    )
    sim_item_week_wo = _copy_nested_int_dict(base_capacity.get("item_week_wo"))
    sim_item_backlog_wo = defaultdict(
        int,
        {k: cint(v) for k, v in (base_capacity.get("item_backlog_wo") or {}).items()},
    )
    sim_item_groups = dict(base_capacity.item_groups or {})
    sim_group_capacity = dict(base_capacity.group_capacity or {})

    sim_weeks = _apply_demand_additions(
        demand_additions,
        list(base_weeks),
        sim_item_week_demand,
        sim_item_backlog,
        sim_item_groups,
        sim_group_capacity,
    )
    sim_group_items = defaultdict(list)
    for it, grp in sim_item_groups.items():
        sim_group_items[grp].append(it)

    sim_plan_dict, sim_kanban_dict, sim_wo_dict = forward_scheduling(
        valid_weeks=sim_weeks,
        group_items=sim_group_items,
        group_capacity=sim_group_capacity,
        item_backlog=sim_item_backlog,
        item_week_demand=sim_item_week_demand,
        item_backlog_kanban=sim_item_backlog_kanban,
        item_week_kanban=sim_item_week_kanban,
        item_backlog_wo=sim_item_backlog_wo,
        item_week_wo=sim_item_week_wo,
        leveling_enabled=mrp_settings.enable_leveling_by_default,
    )
    if mrp_settings.enable_rampup_by_default:
        backward_rampup_smoothing(
            valid_weeks=sim_weeks,
            group_items=sim_group_items,
            group_capacity=sim_group_capacity,
            item_final_plan=sim_plan_dict,
            item_final_kanban_plan=sim_kanban_dict,
            item_final_wo_plan=sim_wo_dict,
            ramp_weeks=mrp_settings.default_rampup_weeks,
            trigger_ratio=mrp_settings.rampup_trigger_utilization / 100.0,
            max_capacity_ratio=mrp_settings.rampup_max_capacity_limit / 100.0,
            min_smoothing_qty=mrp_settings.min_smoothing_qty,
        )

    sim_plan = ProductionPlan(
        weeks=sim_weeks,
        planned={it: dict(wks) for it, wks in sim_plan_dict.items()},
        work_orders={it: dict(wks) for it, wks in sim_wo_dict.items()},
        capacity_leveled=mrp_settings.is_capacity_leveled_consumption,
    )
    sim_explosion = bom.explode(
        sim_plan, capacity_leveled=mrp_settings.is_capacity_leveled_consumption
    )
    sim_gross_req = GrossRequirements(
        weeks=sim_weeks,
        gross=sim_explosion.gross,
        uoms=sim_explosion.uoms,
        pegging=build_pegging(sim_explosion.pegging),
    )

    all_mat_codes = list(
        dict.fromkeys([*base_gross_req.gross.keys(), *sim_gross_req.gross.keys()])
    )
    base_context = load_supply_context(all_mat_codes, sim_weeks, include_po)

    sim_receipts = defaultdict(lambda: defaultdict(float))
    for code, wk_map in (base_context.receipts or {}).items():
        sim_receipts[code] = defaultdict(float, {w: flt(q) for w, q in wk_map.items()})
    sim_breakdown = copy.deepcopy(base_context.supply_breakdown or {})
    _apply_supply_shocks(supply_shocks, sim_receipts, sim_breakdown, sim_weeks)

    sim_context = frappe._dict(
        item_meta=base_context.item_meta,
        suppliers=base_context.suppliers,
        sourcing_configs=base_context.sourcing_configs,
        terms=base_context.terms,
        stock=base_context.stock,
        receipts=sim_receipts,
        supply_breakdown=sim_breakdown,
    )

    for code in all_mat_codes:
        base_gross_req.gross.setdefault(code, {})
        sim_gross_req.gross.setdefault(code, {})

    curr_wk = current_week_key()
    base_first = base_weeks[0] if base_weeks else None
    sim_first = sim_weeks[0] if sim_weeks else None

    material_deltas = []
    for code in all_mat_codes:
        b_mat = build_material(
            code, base_gross_req, base_context, settings=mrp_settings
        )
        s_mat = build_material(code, sim_gross_req, sim_context, settings=mrp_settings)

        b_order = round(flt(b_mat.netting.planned_order_total), 3)
        s_order = round(flt(s_mat.netting.planned_order_total), 3)
        b_net = round(flt(b_mat.netting.net_total), 3)
        s_net = round(flt(s_mat.netting.net_total), 3)
        order_delta = round(s_order - b_order, 3)
        net_delta = round(s_net - b_net, 3)

        b_short = (
            week_label(b_mat.netting.first_shortage_week)
            if b_mat.netting.first_shortage_week
            else None
        )
        s_short = (
            week_label(s_mat.netting.first_shortage_week)
            if s_mat.netting.first_shortage_week
            else None
        )

        b_status = compute_order_release_info(b_mat, base_weeks, base_first, curr_wk)[
            "order_release_status"
        ]
        s_status = compute_order_release_info(s_mat, sim_weeks, sim_first, curr_wk)[
            "order_release_status"
        ]

        if (
            abs(order_delta) > 1e-6
            or abs(net_delta) > 1e-6
            or b_short != s_short
            or b_status != s_status
        ):
            material_deltas.append(
                {
                    "item_code": code,
                    "item_name": s_mat.item_name or b_mat.item_name,
                    "uom": s_mat.uom or b_mat.uom,
                    "baseline_order": b_order,
                    "scenario_order": s_order,
                    "order_delta": order_delta,
                    "baseline_net": b_net,
                    "scenario_net": s_net,
                    "net_delta": net_delta,
                    "baseline_shortage_week": b_short,
                    "scenario_shortage_week": s_short,
                    "status_change": f"{b_status} -> {s_status}"
                    if b_status != s_status
                    else b_status,
                    "action_hint": _build_action_hint(b_net, s_net, b_order, s_order),
                }
            )

    material_deltas.sort(
        key=lambda d: (-abs(d["net_delta"]), -abs(d["order_delta"]), d["item_code"])
    )

    capacity_deltas = _compute_capacity_deltas(
        sim_weeks,
        base_capacity,
        sim_item_groups,
        sim_group_capacity,
        sim_plan_dict,
        sim_item_week_demand,
        sim_item_backlog,
    )

    at_risk_orders = _compute_at_risk_orders(
        material_deltas, capacity_deltas, sim_gross_req.pegging, sim_item_groups
    )

    return {
        "material_deltas": material_deltas,
        "capacity_deltas": capacity_deltas,
        "at_risk_orders": at_risk_orders,
    }
