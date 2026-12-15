from collections import defaultdict
from datetime import date, datetime, timedelta

import frappe
from frappe.utils import cint, flt, now_datetime

from erpnextkta.kta_mrp.report.report_utils import (
    build_rework_wo_sql_condition,
    get_modern_summary_html,
    normalize_rework_filter,
)


def scrub(txt):
    return txt.lower().replace(" ", "_").replace("-", "_").replace(".", "_")


def hex_blend(color1, color2, ratio):
    def hex_to_rgb(hex_color):
        hex_color = hex_color.lstrip("#")
        return tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))

    def rgb_to_hex(rgb):
        return "#{:02x}{:02x}{:02x}".format(*rgb)

    rgb1 = hex_to_rgb(color1)
    rgb2 = hex_to_rgb(color2)
    blended = tuple(int((1 - ratio) * c1 + ratio * c2) for c1, c2 in zip(rgb1, rgb2))
    return rgb_to_hex(blended)


def get_monday_of_current_week():
    today_dt = now_datetime()
    return (today_dt - timedelta(days=today_dt.weekday())).date()


def iso_week_start(week_str):
    try:
        parts = week_str.lower().replace("w", "").split("_")
        if len(parts) == 2:
            return date.fromisocalendar(int(parts[0]), int(parts[1]), 1)
    except (ValueError, TypeError):
        return None


def execute(filters=None):
    if not filters:
        filters = {}
    today_monday = get_monday_of_current_week()
    from_date = filters.get("from_date")
    if from_date:
        if isinstance(from_date, str):
            from_date_obj = datetime.strptime(from_date, "%Y-%m-%d").date()
        else:
            from_date_obj = from_date
        if from_date_obj < today_monday:
            frappe.throw(
                frappe._(
                    "Geçmiş tarihler için rapor çalıştırılamaz. {0} sonrası seçiniz."
                ).format(today_monday)
            )
    else:
        from_date_obj = today_monday

    min_to_date = from_date_obj + timedelta(days=90)
    to_date = filters.get("to_date")
    if to_date:
        if isinstance(to_date, str):
            to_date_obj = datetime.strptime(to_date, "%Y-%m-%d").date()
        else:
            to_date_obj = to_date
    else:
        to_date_obj = min_to_date

    rework_mode = normalize_rework_filter(filters.get("rework_filter"))

    from erpnextkta.kta_mrp.report.production_start_week.production_start_week import (
        ProductionStartWeekReport,
    )

    today = now_datetime().date()
    psw_filters = {
        "from_date": (today - timedelta(days=270)).strftime("%Y-%m-%d"),
        "to_date": to_date_obj.strftime("%Y-%m-%d"),
        "group_by_item_only": 1,
        "rework_filter": filters.get("rework_filter"),
    }
    if filters.get("item_group"):
        psw_filters["item_group"] = filters["item_group"]

    psw_report = ProductionStartWeekReport(psw_filters)
    columns_psw, data_psw, *_ = psw_report.run()

    # 1. Başlangıç verilerini hazırla
    item_filters = {"custom_ara_malzeme_grubu": "ÜRÜN"}
    if filters.get("item_group"):
        item_filters["item_group"] = filters["item_group"]
    if filters.get("custom_musteri_grubu"):
        item_filters["custom_musteri_grubu"] = filters["custom_musteri_grubu"]

    item_meta = frappe.get_all(
        "Item",
        filters=item_filters,
        fields=["name", "custom_weekly_production", "item_group"],
    )
    item_groups = {i.name: i.item_group or "Diğer" for i in item_meta}

    # Grup bazlı kapasiteyi belirle
    group_capacity = {}
    for i in item_meta:
        group = i.item_group or "Diğer"
        cap = int(float(i.custom_weekly_production or 0))
        if group not in group_capacity or cap > group_capacity[group]:
            group_capacity[group] = cap

    week_fields = [
        c["fieldname"]
        for c in columns_psw
        if c.get("fieldtype") == "Int"
        and c["fieldname"] not in ("total", "stock_covered", "to_produce")
    ]
    valid_weeks = [
        f
        for f in week_fields
        if iso_week_start(f) and iso_week_start(f) >= from_date_obj
    ]

    # 2. Talepleri topla
    item_week_demand = defaultdict(lambda: defaultdict(int))
    item_backlog = defaultdict(int)  # Ürün bazlı geçmiş yük

    # Kanban ayrımı için yeni değişkenler
    item_week_kanban = defaultdict(lambda: defaultdict(int))
    item_backlog_kanban = defaultdict(int)

    if rework_mode != "rework":
        for row in data_psw:
            item = row.get("item_code")
            if not item or item not in item_groups:
                continue

            for field in week_fields:
                qty = int(row.get(field, 0) or 0)
                ws = iso_week_start(field)
                if ws:
                    if ws >= from_date_obj:
                        item_week_demand[item][field] += qty
                    else:
                        item_backlog[item] += qty

    # 2.1 Kanban/MR Taleplerini Ekle
    if rework_mode == "rework":
        mr_data = []
    else:
        mr_data = frappe.db.sql(
            """
            SELECT mri.item_code, (mri.qty - mri.ordered_qty) as pending_qty, mr.schedule_date
            FROM `tabMaterial Request` mr
            JOIN `tabMaterial Request Item` mri ON mr.name = mri.parent
            WHERE mr.material_request_type = 'Manufacture'
              AND mr.docstatus = 1
              AND mr.status NOT IN ('Completed', 'Stopped', 'Cancelled')
              AND mri.qty > mri.ordered_qty
        """,
            as_dict=True,
        )

    # 2.2 İş Emri (WIP) Taleplerini Ekle
    rework_sql, rework_params = build_rework_wo_sql_condition(
        filters.get("rework_filter")
    )
    wo_data = frappe.db.sql(
        f"""
        SELECT production_item as item_code, (qty - produced_qty) as pending_qty, planned_start_date as schedule_date
        FROM `tabWork Order`
        WHERE docstatus = 1
          AND status IN ('Not Started', 'In Process')
          AND qty > produced_qty
          AND {rework_sql}
        """,
        rework_params,
        as_dict=True,
    )

    raw_mr_demands = defaultdict(lambda: defaultdict(int))

    # Tüm itemleri birleştir
    all_kanban_items = list(
        {d.item_code for d in mr_data} | {d.item_code for d in wo_data}
    )

    missing_items = [item for item in all_kanban_items if item not in item_groups]
    if missing_items:
        mr_item_meta = frappe.get_all(
            "Item",
            filters={"name": ["in", missing_items]},
            fields=["name", "custom_weekly_production", "item_group"],
        )
        for i in mr_item_meta:
            if filters.get("item_group") and i.item_group != filters.get("item_group"):
                continue
            item_groups[i.name] = i.item_group or "Diğer"
            cap = int(float(i.custom_weekly_production or 0))
            if (
                item_groups[i.name] not in group_capacity
                or cap > group_capacity[item_groups[i.name]]
            ):
                group_capacity[item_groups[i.name]] = cap

    item_customer_map = {}
    for item in all_kanban_items:
        customer = frappe.db.get_value(
            "Item Customer Detail", {"parent": item}, "customer_name"
        )
        if not customer:
            customer = frappe.db.get_value("Item", item, "custom_musteri_grubu")
        item_customer_map[item] = customer

    sevk_map = psw_report.sevk_map if hasattr(psw_report, "sevk_map") else {}

    from frappe.utils import add_days, getdate, today

    item_week_wo = defaultdict(lambda: defaultdict(int))
    item_backlog_wo = defaultdict(int)

    def process_kanban_data(data, is_work_order=False):
        for d in data:
            item = d.item_code
            if item not in item_groups:
                continue
            qty = int(flt(d.pending_qty))

            s_date = getdate(d.schedule_date or today())

            if is_work_order:
                prod_start = s_date
            else:
                production_time = 14
                customer_name = item_customer_map.get(item)
                if customer_name:
                    sevk_params = sevk_map.get(customer_name)
                    if sevk_params and sevk_params.get("production_time"):
                        production_time = int(sevk_params.get("production_time"))
                prod_start = (
                    add_days(s_date, -production_time)
                    if production_time > 0
                    else s_date
                )

            iso_year, iso_week, _ = prod_start.isocalendar()
            field = f"{iso_year}_w{iso_week:02d}"

            ws = iso_week_start(field)
            if ws:
                raw_mr_demands[item][field] += qty
                if ws >= from_date_obj:
                    item_week_demand[item][field] += qty
                    if is_work_order:
                        item_week_wo[item][field] += qty
                    else:
                        item_week_kanban[item][field] += qty
                    if field not in valid_weeks:
                        valid_weeks.append(field)
                else:
                    item_backlog[item] += qty
                    if is_work_order:
                        item_backlog_wo[item] += qty
                    else:
                        item_backlog_kanban[item] += qty

    process_kanban_data(mr_data, is_work_order=False)
    process_kanban_data(wo_data, is_work_order=True)

    valid_weeks.sort()

    # 2.5 Dengeleme ve Ramp-up Algoritmaları (Multi-Pass)
    def distribute_proportional(total_qty, weights):
        """Largest Remainder Method ile kesin orantısal dağıtım."""
        total_weight = sum(weights.values())
        if total_weight == 0 or total_qty == 0:
            return {k: 0 for k in weights}
        raw = {k: total_qty * (w / total_weight) for k, w in weights.items()}
        floored = {k: int(v) for k, v in raw.items()}
        remainders = {k: raw[k] - floored[k] for k in raw}
        diff = total_qty - sum(floored.values())
        for k in sorted(remainders, key=remainders.get, reverse=True):
            if diff <= 0:
                break
            floored[k] += 1
            diff -= 1
        return floored

    dengeleme_aktif = filters.get("dengeleme_yapilsin", 0)
    item_final_plan = defaultdict(lambda: defaultdict(int))
    item_final_kanban_plan = defaultdict(lambda: defaultdict(int))
    item_final_wo_plan = defaultdict(lambda: defaultdict(int))

    item_carry_over = item_backlog.copy()
    item_carry_over_kanban = item_backlog_kanban.copy()
    item_carry_over_wo = item_backlog_wo.copy()

    # PASS 1: Forward Scheduling (Dengeleme)
    for week in valid_weeks:
        processed_groups = set()
        for it, group in item_groups.items():
            if group in processed_groups:
                continue
            processed_groups.add(group)

            cap = group_capacity.get(group, 0)
            items_in_group = [i for i, g in item_groups.items() if g == group]

            if dengeleme_aktif:
                remaining_cap = cap

                # 1. Backlog dağıtımı
                total_item_backlogs = {
                    i: item_carry_over[i]
                    for i in items_in_group
                    if item_carry_over[i] > 0
                }
                sum_backlog = sum(total_item_backlogs.values())

                if sum_backlog > 0 and remaining_cap > 0:
                    backlog_to_produce = min(sum_backlog, remaining_cap)
                    shares = distribute_proportional(
                        backlog_to_produce, total_item_backlogs
                    )

                    for i, share in shares.items():
                        k_ratio = 0
                        w_ratio = 0
                        if share > 0 and item_carry_over[i] > 0:
                            k_ratio = item_carry_over_kanban[i] / item_carry_over[i]
                            w_ratio = item_carry_over_wo[i] / item_carry_over[i]
                        k_share = round(share * k_ratio)
                        w_share = round(share * w_ratio)

                        item_final_plan[i][week] += share
                        item_carry_over[i] -= share

                        item_final_kanban_plan[i][week] += k_share
                        item_carry_over_kanban[i] -= k_share

                        item_final_wo_plan[i][week] += w_share
                        item_carry_over_wo[i] -= w_share

                        remaining_cap -= share

                # 2. Mevcut hafta dağıtımı
                total_item_current = {
                    i: item_week_demand[i].get(week, 0)
                    for i in items_in_group
                    if item_week_demand[i].get(week, 0) > 0
                }
                sum_current = sum(total_item_current.values())

                if sum_current > 0:
                    if remaining_cap > 0:
                        current_to_produce = min(sum_current, remaining_cap)
                        shares = distribute_proportional(
                            current_to_produce, total_item_current
                        )

                        for i, share in shares.items():
                            k_ratio = 0
                            w_ratio = 0
                            if share > 0 and total_item_current[i] > 0:
                                k_ratio = (
                                    item_week_kanban[i].get(week, 0)
                                    / total_item_current[i]
                                )
                                w_ratio = (
                                    item_week_wo[i].get(week, 0) / total_item_current[i]
                                )
                            k_share = round(share * k_ratio)
                            w_share = round(share * w_ratio)

                            item_final_plan[i][week] += share
                            item_carry_over[i] += total_item_current[i] - share

                            item_final_kanban_plan[i][week] += k_share
                            item_carry_over_kanban[i] += (
                                item_week_kanban[i].get(week, 0) - k_share
                            )

                            item_final_wo_plan[i][week] += w_share
                            item_carry_over_wo[i] += (
                                item_week_wo[i].get(week, 0) - w_share
                            )
                    else:
                        for i in items_in_group:
                            item_carry_over[i] += item_week_demand[i].get(week, 0)
                            item_carry_over_kanban[i] += item_week_kanban[i].get(
                                week, 0
                            )
            else:
                for i in items_in_group:
                    val = item_carry_over[i] + item_week_demand[i].get(week, 0)
                    k_val = item_carry_over_kanban[i] + item_week_kanban[i].get(week, 0)
                    w_val = item_carry_over_wo[i] + item_week_wo[i].get(week, 0)
                    if week != valid_weeks[0]:
                        val = item_week_demand[i].get(week, 0)
                        k_val = item_week_kanban[i].get(week, 0)
                        w_val = item_week_wo[i].get(week, 0)
                    item_final_plan[i][week] = val
                    item_final_kanban_plan[i][week] = k_val
                    item_final_wo_plan[i][week] = w_val

    # PASS 2 & 3: Backward Fill ve Ramp-up
    if filters.get("ramp_up_aktif"):
        ramp_weeks = max(int(filters.get("ramp_up_weeks") or 3), 1)

        for group, cap in group_capacity.items():
            if cap <= 0:
                continue
            items = [it for it, gr in item_groups.items() if gr == group]

            # Yeni Multi-Pass Smoothing (Hareketli Ortalama/Moving Average Filtresi)
            # Testere dişi (sawtooth) dalgalanmasını engellemek için pik noktaları
            # geriye doğru yumuşatıyoruz (diffuse). Küçük siparişlere dokunmuyoruz.
            for _ in range(ramp_weeks):
                for w in reversed(range(1, len(valid_weeks))):
                    curr_w = valid_weeks[w]
                    prev_w = valid_weeks[w - 1]

                    curr_load = sum(item_final_plan[it].get(curr_w, 0) for it in items)
                    prev_load = sum(item_final_plan[it].get(prev_w, 0) for it in items)

                    move_qty = 0

                    # Sadece yüksek doluluk varsa (tepe noktası) VEYA
                    # önceki hafta zaten yüksekse (yayılma devam ediyorsa) yumuşat.
                    if (
                        curr_load > cap * 0.70 or prev_load > cap * 0.70
                    ) and curr_load > prev_load:
                        avg = (curr_load + prev_load) / 2
                        move_qty = curr_load - avg

                        # Önceki haftanın kapasitesini taşırma (maks %95)
                        if prev_load + move_qty > cap * 0.95:
                            move_qty = max(0, (cap * 0.95) - prev_load)

                    if move_qty > 10:
                        curr_item_loads = {
                            it: item_final_plan[it].get(curr_w, 0)
                            for it in items
                            if item_final_plan[it].get(curr_w, 0) > 0
                        }
                        shares = distribute_proportional(move_qty, curr_item_loads)

                        for it, share in shares.items():
                            if share <= 0:
                                continue

                            k_ratio = 0
                            w_ratio = 0
                            if item_final_plan[it].get(curr_w, 0) > 0:
                                k_ratio = item_final_kanban_plan[it].get(
                                    curr_w, 0
                                ) / item_final_plan[it].get(curr_w, 0)
                                w_ratio = item_final_wo_plan[it].get(
                                    curr_w, 0
                                ) / item_final_plan[it].get(curr_w, 0)
                            k_share = round(share * k_ratio)
                            w_share = round(share * w_ratio)

                            item_final_plan[it][curr_w] -= share
                            item_final_plan[it][prev_w] += share

                            item_final_kanban_plan[it][curr_w] -= k_share
                            item_final_kanban_plan[it][prev_w] += k_share

                            item_final_wo_plan[it][curr_w] -= w_share
                            item_final_wo_plan[it][prev_w] += w_share

    # 4. Verileri tablo formatına dönüştür
    data = []
    week_totals = {f: 0 for f in valid_weeks}
    for it in sorted(item_groups.keys()):
        group = item_groups[it]
        cap = group_capacity.get(group, 0)
        row = {
            "item_group": group,
            "item_code": it,
            "weekly_capacity": cap,
            "_style": {},
        }
        row_total = 0
        for f in valid_weeks:
            val = item_final_plan[it].get(f, 0)
            row[f] = val if val > 0 else None
            row_total += val
            week_totals[f] += val

            # Renklendirme
            color = get_cell_color(val, cap)
            if color:
                row["_style"][f] = f"background-color: {color}; color: white"

        row["total"] = row_total
        data.append(row)

    total_row = {
        "item_group": "<b>TOPLAM</b>",
        "item_code": None,
        "weekly_capacity": None,
    }
    for f in valid_weeks:
        total_row[f] = week_totals[f]
    total_row["total"] = sum(week_totals.values())
    if data:
        data.append(total_row)

    datasets = [{"name": "Planlanan", "values": [week_totals[f] for f in valid_weeks]}]
    colors = ["#27ae60"]

    if cint(filters.get("dengeleme_yapilsin")) or cint(filters.get("ramp_up_aktif")):
        datasets[0]["name"] = "Planlanan (Dengelenmiş)"
        raw_week_totals = {f: 0 for f in valid_weeks}
        for it in item_groups:
            for i, f in enumerate(valid_weeks):
                val = item_week_demand[it].get(f, 0)
                if i == 0:
                    val += item_backlog[it]
                raw_week_totals[f] += val

        datasets.append(
            {
                "name": "Ham Talep (Dengelenmemiş)",
                "values": [raw_week_totals[f] for f in valid_weeks],
            }
        )
        colors.append("#e74c3c")

    chart = {
        "data": {
            "labels": [f.replace("_", "-W") for f in valid_weeks],
            "datasets": datasets,
        },
        "type": "line",
        "colors": colors,
    }

    summary = [
        {
            "value": total_row["total"],
            "label": "Toplam Planlanan",
            "indicator": "Green",
        },
        {"value": len(data) - 1, "label": "Ürün Sayısı", "indicator": "Blue"},
    ]

    html_summary = get_modern_summary_html(summary)

    cols = (
        get_columns()
        + [
            {
                "label": f.replace("_", "-").upper(),
                "fieldname": f,
                "fieldtype": "Int",
                "width": 100,
            }
            for f in valid_weeks
        ]
        + [{"label": "Toplam", "fieldname": "total", "fieldtype": "Int", "width": 100}]
    )

    # Return exactly 6 elements to satisfy Frappe's ljust_list(res, 6)
    return (
        cols,
        data,
        html_summary,
        chart,
        None,
        (item_final_kanban_plan, raw_mr_demands, item_final_wo_plan),
    )


def get_columns():
    return [
        {
            "label": "Ürün Grubu",
            "fieldname": "item_group",
            "fieldtype": "Data",
            "width": 140,
        },
        {
            "label": "Ürün",
            "fieldname": "item_code",
            "fieldtype": "Link",
            "options": "Item",
            "width": 180,
        },
        {
            "label": "Haftalık Kapasite",
            "fieldname": "weekly_capacity",
            "fieldtype": "Int",
            "width": 150,
        },
    ]


def get_cell_color(value, cap):
    if not cap or not value:
        return None
    if value > cap:
        return "#4B4B4B"
    ratio = min(value / cap, 1.0)
    return hex_blend("#90EE90", "#006400", ratio)
