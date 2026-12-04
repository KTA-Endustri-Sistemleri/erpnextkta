"""BOM patlatma: bitmiş ürün planını hammadde brüt ihtiyacına ve pegging kırılımına çevirir."""

from collections import defaultdict
from dataclasses import dataclass, field

import frappe
from frappe.utils import cint, flt, today

from erpnextkta.kta_mrp.mrp_engine.rework_filter import (
    IN_PROCESS_WIP_SCOPE,
    REWORK_FILTER_ALL,
    REWORK_FILTER_STANDARD,
    build_rework_wo_sql_condition,
    normalize_rework_filter,
)
from erpnextkta.kta_mrp.mrp_engine.weeks import (
    clamp_to_first_week,
    current_week_key,
    week_key,
)


@dataclass
class BomExplosion:
    gross: dict = field(default_factory=dict)  # {hammadde: {hafta: miktar}}
    pegging: dict = field(
        default_factory=dict
    )  # {(hammadde, bitmiş ürün, bom): {hafta: miktar}}
    uoms: dict = field(default_factory=dict)  # {hammadde: stok birimi}


def get_default_boms(item_codes):
    if not item_codes:
        return {}
    rows = frappe.get_all(
        "BOM",
        filters={"item": ["in", item_codes], "is_default": 1, "is_active": 1},
        fields=["item", "name"],
    )
    return {d.item: d.name for d in rows}


def get_explosion_items(bom_names):
    items = defaultdict(list)
    if not bom_names:
        return items
    rows = frappe.get_all(
        "BOM Explosion Item",
        filters={"parent": ["in", bom_names]},
        fields=["parent", "item_code", "stock_qty", "stock_uom"],
    )
    for d in rows:
        items[d.parent].append(d)
    return items


def _remaining_wo_item_qty(row) -> float:
    """Work Order bileşeni için tüketilmemiş kalan miktarı hesaplar."""
    required = flt(row.required_qty)
    used = (
        flt(row.consumed_qty) if cint(row.skip_transfer) else flt(row.transferred_qty)
    )
    return max(0.0, required - used)


def get_open_work_order_remaining_items(
    finished_items, rework_filter: str | None = None
) -> dict:
    """Açık Work Order'ların henüz tüketilmemiş bileşen kalanlarını döner."""
    db = getattr(frappe, "db", None)
    if not finished_items or not db:
        return {}

    rework_sql, rework_params = build_rework_wo_sql_condition(rework_filter, alias="wo")
    has_base_col = bool(db.has_column("Work Order Item", "custom_is_rework_base_item"))
    base_item_select = (
        "COALESCE(woi.custom_is_rework_base_item, 0) AS is_rework_base_item"
        if has_base_col
        else "0 AS is_rework_base_item"
    )
    base_item_join = (
        "AND COALESCE(woi.custom_is_rework_base_item, 0) = 0" if has_base_col else ""
    )

    rows = db.sql(
        f"""
		SELECT
			wo.name AS work_order,
			wo.production_item AS finished_item,
			wo.bom_no AS bom,
			wo.qty AS wo_qty,
			wo.produced_qty AS produced_qty,
			wo.skip_transfer AS skip_transfer,
			woi.item_code AS material,
			woi.stock_uom AS stock_uom,
			woi.required_qty AS required_qty,
			woi.transferred_qty AS transferred_qty,
			woi.consumed_qty AS consumed_qty,
			{base_item_select}
		FROM `tabWork Order` wo
		LEFT JOIN `tabWork Order Item` woi
		  ON woi.parent = wo.name
		  {base_item_join}
		WHERE wo.docstatus = 1
		  AND wo.status IN ('Not Started', 'In Process')
		  AND wo.qty > wo.produced_qty
		  AND wo.production_item IN %(finished_items)s
		  AND {rework_sql}
		ORDER BY wo.planned_start_date ASC, wo.name ASC, woi.idx ASC
		""",
        {"finished_items": tuple(finished_items), **rework_params},
        as_dict=True,
    )

    result = defaultdict(list)
    wo_map = {}
    for row in rows:
        wo_entry = wo_map.get(row.work_order)
        if wo_entry is None:
            wo_entry = frappe._dict(
                work_order=row.work_order,
                bom=row.bom,
                pending_qty=max(0.0, flt(row.wo_qty) - flt(row.produced_qty)),
                items=[],
            )
            wo_map[row.work_order] = wo_entry
            result[row.finished_item].append(wo_entry)

        is_base = cint(row.get("is_rework_base_item")) or cint(
            row.get("custom_is_rework_base_item")
        )
        remaining = _remaining_wo_item_qty(row)
        if row.material and not is_base and remaining > 1e-9:
            wo_entry["items"].append(
                frappe._dict(
                    item_code=row.material,
                    remaining_qty=remaining,
                    stock_uom=row.stock_uom,
                )
            )

    return dict(result)


def _allocate_wo_to_week_slots(
    wo_pending: float, slots: list[list]
) -> list[tuple[str, float]]:
    """Açık iş emri miktarını plan.weeks sırasıyla FIFO hafta slotlarına dağıtır."""
    need = flt(wo_pending)
    allocs = []
    for slot in slots:
        if need <= 1e-9:
            break
        avail = flt(slot[1])
        if avail <= 1e-9:
            continue
        taken = min(need, avail)
        slot[1] = avail - taken
        need -= taken
        allocs.append((slot[0], taken))
    return allocs


def _add_open_wo_requirements(
    plan, finished_item, default_bom, wo_entries, gross, pegging, uoms
):
    """Açık Work Order kalanlarını kapasite planındaki WO haftalarına orantılı dağıtır."""
    slots = [
        [w, flt(plan.wo_qty(finished_item, w))]
        for w in plan.weeks
        if flt(plan.wo_qty(finished_item, w)) > 0
    ]
    for wo in wo_entries:
        wo_pending = flt(wo.pending_qty)
        if wo_pending <= 1e-9:
            continue
        allocs = _allocate_wo_to_week_slots(wo_pending, slots)
        if not allocs:
            break
        wo_bom = wo.bom or default_bom or ""
        for rm in wo.get("items", []):
            rem = flt(rm.remaining_qty)
            if rem <= 1e-9:
                continue
            for week, taken in allocs:
                qty = rem * (taken / wo_pending)
                gross[rm.item_code][week] += qty
                pegging[(rm.item_code, finished_item, wo_bom)][week] += qty
                uoms.setdefault(rm.item_code, rm.stock_uom)


def _explode_default_bom(
    finished_item, bom, weeks, qty_fn, explosion_items, gross, pegging, uoms
):
    """Varsayılan BOM reçetesini verilen miktar fonksiyonuna göre haftalara patlatır."""
    if not bom:
        return
    bom_rows = explosion_items.get(bom, [])
    if not bom_rows:
        return
    for week in weeks:
        qty = flt(qty_fn(finished_item, week))
        if qty <= 0:
            continue
        for d in bom_rows:
            material_qty = flt(d.stock_qty) * qty
            gross[d.item_code][week] += material_qty
            pegging[(d.item_code, finished_item, bom)][week] += material_qty
            uoms.setdefault(d.item_code, d.stock_uom)


def _add_in_process_rework_requirements(
    plan,
    gross,
    pegging,
    uoms,
    bom_map=None,
    excluded_work_orders=None,
):
    """Açık In-Process (WIP) Rework Work Order ek hammadde kalanlarını brüt ihtiyaca ekler."""
    rework_mode = normalize_rework_filter(getattr(plan, "rework_filter", None))
    if rework_mode == REWORK_FILTER_STANDARD:
        return

    db = getattr(frappe, "db", None)
    if not db:
        return

    if not (
        db.has_column("Work Order", "custom_is_rework")
        and db.has_column("Work Order", "custom_rework_scope")
    ):
        return

    has_base_col = bool(db.has_column("Work Order Item", "custom_is_rework_base_item"))
    base_item_select = (
        "COALESCE(woi.custom_is_rework_base_item, 0) AS is_rework_base_item"
        if has_base_col
        else "0 AS is_rework_base_item"
    )
    base_item_where = (
        "AND COALESCE(woi.custom_is_rework_base_item, 0) = 0" if has_base_col else ""
    )

    item_conditions = []
    params: dict[str, object] = {"rework_wip_scope": IN_PROCESS_WIP_SCOPE}
    item_group = getattr(plan, "item_group", None)
    if item_group:
        item_conditions.append("fg.item_group = %(item_group)s")
        params["item_group"] = item_group
    customer_group = getattr(plan, "custom_musteri_grubu", None)
    if customer_group:
        item_conditions.append("fg.custom_musteri_grubu = %(custom_musteri_grubu)s")
        params["custom_musteri_grubu"] = customer_group
    item_join = (
        "LEFT JOIN `tabItem` fg ON fg.name = wo.production_item"
        if item_conditions
        else ""
    )
    item_where = f"AND {' AND '.join(item_conditions)}" if item_conditions else ""

    rows = db.sql(
        f"""
		SELECT
			wo.name AS work_order,
			wo.production_item AS finished_item,
			wo.bom_no AS bom,
			wo.skip_transfer AS skip_transfer,
			wo.planned_start_date AS planned_start_date,
			woi.item_code AS material,
			woi.stock_uom AS stock_uom,
			woi.required_qty AS required_qty,
			woi.transferred_qty AS transferred_qty,
			woi.consumed_qty AS consumed_qty,
			{base_item_select}
		FROM `tabWork Order` wo
		INNER JOIN `tabWork Order Item` woi ON woi.parent = wo.name
		{item_join}
		WHERE wo.docstatus = 1
		  AND wo.status IN ('Not Started', 'In Process')
		  AND wo.qty > wo.produced_qty
		  AND COALESCE(wo.custom_is_rework, 0) = 1
		  AND COALESCE(wo.custom_rework_scope, '') = %(rework_wip_scope)s
		  {base_item_where}
		  {item_where}
		ORDER BY wo.planned_start_date ASC, wo.name ASC, woi.idx ASC
		""",
        params,
        as_dict=True,
    )
    if not rows:
        return

    first_week = plan.weeks[0] if getattr(plan, "weeks", None) else current_week_key()
    for row in rows:
        if excluded_work_orders and row.work_order in excluded_work_orders:
            continue
        is_base = cint(row.get("is_rework_base_item")) or cint(
            row.get("custom_is_rework_base_item")
        )
        if not row.material or is_base:
            continue
        rem = _remaining_wo_item_qty(row)
        if rem <= 1e-9:
            continue
        wk = clamp_to_first_week(
            week_key(row.planned_start_date or today()), first_week
        )
        wo_bom = row.bom or (bom_map or {}).get(row.finished_item) or ""
        gross[row.material][wk] += rem
        pegging[(row.material, row.finished_item, wo_bom)][wk] += rem
        uoms.setdefault(row.material, row.stock_uom)


def explode(plan, capacity_leveled: bool | None = None) -> BomExplosion:
    """plan: demand.ProductionPlan"""
    if capacity_leveled is None:
        capacity_leveled = getattr(plan, "capacity_leveled", False)

    all_finished_items = list(
        dict.fromkeys([*plan.planned.keys(), *plan.work_orders.keys()])
    )
    bom_map = get_default_boms(all_finished_items)
    explosion_items = get_explosion_items(list(set(bom_map.values())))

    rework_mode = normalize_rework_filter(getattr(plan, "rework_filter", None))
    if capacity_leveled:
        wo_items_needed = [
            item
            for item in all_finished_items
            if any(flt(plan.wo_qty(item, w)) > 0 for w in plan.weeks)
        ]
        if rework_mode != REWORK_FILTER_ALL:
            open_wos_by_item = get_open_work_order_remaining_items(
                wo_items_needed, rework_filter=rework_mode
            )
        else:
            open_wos_by_item = get_open_work_order_remaining_items(wo_items_needed)
    else:
        open_wos_by_item = {}

    gross = defaultdict(lambda: defaultdict(float))
    pegging = defaultdict(lambda: defaultdict(float))
    uoms = {}

    for finished_item in all_finished_items:
        default_bom = bom_map.get(finished_item)
        if not capacity_leveled:
            _explode_default_bom(
                finished_item,
                default_bom,
                plan.weeks,
                lambda item, w: plan.material_driving_qty(
                    item, w, capacity_leveled=False
                ),
                explosion_items,
                gross,
                pegging,
                uoms,
            )
        elif finished_item in open_wos_by_item:
            _explode_default_bom(
                finished_item,
                default_bom,
                plan.weeks,
                plan.new_production_qty,
                explosion_items,
                gross,
                pegging,
                uoms,
            )
            _add_open_wo_requirements(
                plan,
                finished_item,
                default_bom,
                open_wos_by_item[finished_item],
                gross,
                pegging,
                uoms,
            )
        else:
            _explode_default_bom(
                finished_item,
                default_bom,
                plan.weeks,
                lambda item, w: plan.material_driving_qty(
                    item, w, capacity_leveled=True
                ),
                explosion_items,
                gross,
                pegging,
                uoms,
            )

    if capacity_leveled:
        processed_wos = {
            wo.work_order
            for entries in open_wos_by_item.values()
            for wo in entries
            if wo.get("work_order")
        }
        _add_in_process_rework_requirements(
            plan,
            gross,
            pegging,
            uoms,
            bom_map=bom_map,
            excluded_work_orders=processed_wos,
        )

    return BomExplosion(gross=gross, pegging=pegging, uoms=uoms)
