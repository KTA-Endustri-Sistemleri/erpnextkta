from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, now_datetime

from erpnextkta.kta_calisma_karti.realtime import publish_calisma_karti_changed

from ._helpers import (
    get_my_employee_or_none,
    is_qc_rejected,
    is_work_order_within_tolerance,
)
from .cards import _handle_bitis

_DEFAULT_AUTO_PAUSE_REASON = (
    "Başka kart başlatıldığı için sistem tarafından otomatik duraklatıldı."
)
_ELIGIBLE_WO_STATUSES = ("Not Started", "In Process", "Stopped")
_SAVEPOINT_AUTO_FINISH = "kta_qr_auto_finish"


def is_qr_integration_enabled() -> bool:
    """Return True when global Calisma Karti QR integration setting is enabled."""
    return (
        cint(
            frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "qr_integration_enabled"
            )
            or 0
        )
        == 1
    )


def _rule_val(obj: dict | object, key: str, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _extract_code_from_qr(qr_code: str | None, rule: dict | object) -> str | None:
    """Extract Item Code / Customer Item Code substring from QR string using rule config."""
    raw = qr_code.strip() if isinstance(qr_code, str) else ""
    if not raw or rule is None:
        return None

    raw_expected = _rule_val(rule, "qr_expected_length", 0)
    expected_len = cint(0 if raw_expected is None else raw_expected)
    if expected_len < 0:
        return None
    if expected_len > 0 and len(raw) != expected_len:
        return None

    raw_len = _rule_val(rule, "qr_item_code_length", 0)
    code_len = cint(0 if raw_len is None else raw_len)
    if code_len <= 0:
        return None

    position = (_rule_val(rule, "qr_item_code_position", "End") or "End").strip()
    if position == "End":
        if len(raw) < code_len:
            return None
        sliced = raw[-code_len:]
    elif position == "Start":
        if len(raw) < code_len:
            return None
        sliced = raw[:code_len]
    elif position == "Range":
        raw_start = _rule_val(rule, "qr_item_code_start", 0)
        start = cint(0 if raw_start is None else raw_start)
        if start < 0 or len(raw) < start + code_len:
            return None
        sliced = raw[start : start + code_len]
    else:
        return None

    cleaned = sliced.strip()
    return cleaned or None


def _natural_wo_key(wo_name: str | None) -> tuple:
    """Sort key putting non-empty Work Orders in natural numeric order, empty last."""
    cleaned = wo_name.strip() if isinstance(wo_name, str) else ""
    if not cleaned:
        return (1, ())
    tokens = re.findall(r"\d+|\D+", cleaned)
    parts = tuple(
        (0, int(tok)) if tok.isdigit() else (1, tok.lower()) for tok in tokens
    )
    return (0, parts)


def _resolve_employee_for_user(user: str | None = None) -> str | None:
    session_user = getattr(getattr(frappe, "session", None), "user", None)
    target_user = (user or session_user or "").strip()
    if not target_user or target_user == "Guest":
        return None
    if target_user == session_user:
        return get_my_employee_or_none()

    try:
        cols = frappe.db.get_table_columns("Employee") or []
    except Exception:  # noqa: BLE001
        cols = []

    fields = [f for f in ("user_id", "company_email", "personal_email") if f in cols]
    if not fields:
        fields = ["user_id", "company_email", "personal_email"]

    for field in fields:
        emp = frappe.db.get_value("Employee", {field: target_user}, "name")
        if emp:
            return emp
    return None


def _get_qr_sub_op_map() -> dict[str, dict]:
    """Return {parent_operation: sub_op_dict} for active QR-enabled sub-operations."""
    rows = frappe.get_all(
        "KTA Calisma Karti Alt Operasyonlari",
        filters={
            "is_active": 1,
            "docstatus": ["<", 2],
            "qr_integration_enabled": 1,
        },
        fields=[
            "name",
            "title",
            "parent_operation",
            "qr_integration_enabled",
            "qr_expected_length",
            "qr_item_code_position",
            "qr_item_code_start",
            "qr_item_code_length",
            "qr_item_code_source",
            "qr_enforce_target_qty_limit",
            "qr_auto_finish_on_switch",
        ],
        limit_page_length=500,
    )
    return {
        row["parent_operation"]: row
        for row in rows
        if isinstance(row, dict) and row.get("parent_operation")
    }


def _get_operation_qc_map(op_names: list[str]) -> dict[str, int]:
    if not op_names:
        return {}
    rows = frappe.get_all(
        "KTA Calisma Karti Operasyonlari",
        filters={"name": ["in", op_names]},
        fields=["name", "alt_operasyon_bazli_kalite"],
        limit_page_length=len(op_names),
    )
    return {
        r["name"]: cint(r.get("alt_operasyon_bazli_kalite") or 0)
        for r in rows
        if r.get("name")
    }


def _get_operator_open_cards(
    employee: str, op_names: list[str], op_qc_map: dict[str, int]
) -> list[dict]:
    if not employee or not op_names:
        return []
    cards = frappe.get_all(
        "Calisma Karti",
        filters={
            "operator": employee,
            "docstatus": 0,
            "bitis_saati": ["is", "not set"],
            "operasyon": ["in", op_names],
        },
        fields=[
            "name",
            "custom_work_order",
            "is_karti",
            "operasyon",
            "urun_kodu",
            "uretilecek_miktar",
            "kalite_kontrol",
            "durum",
            "baslangic_saati",
            "bitis_saati",
            "creation",
        ],
        limit_page_length=500,
    )
    eligible = []
    for card in cards:
        is_alt_qc = cint(op_qc_map.get(card.get("operasyon")) or 0) == 1
        if not is_alt_qc and (card.get("kalite_kontrol") or "").strip() == "Reddedildi":
            continue
        eligible.append(card)
    return eligible


def _get_customer_ref_map(item_codes: list[str]) -> dict[str, set[str]]:
    clean_codes = sorted({(c or "").strip() for c in item_codes if (c or "").strip()})
    if not clean_codes:
        return {}
    rows = frappe.get_all(
        "Item Customer Detail",
        filters={"parenttype": "Item", "parent": ["in", clean_codes]},
        fields=["parent", "ref_code"],
        limit_page_length=1000,
    )
    ref_map: dict[str, set[str]] = {}
    for row in rows:
        parent = (row.get("parent") or "").strip()
        ref = (row.get("ref_code") or "").strip()
        if parent and ref:
            ref_map.setdefault(parent, set()).add(ref)
    return ref_map


def _card_matches_extracted_code(
    card_item: str | None,
    extracted: str | None,
    source: str | None,
    customer_ref_map: dict[str, set[str]] | None = None,
) -> bool:
    item_clean = (card_item or "").strip()
    ext_clean = (extracted or "").strip()
    if not item_clean or not ext_clean:
        return False
    src = (source or "Item Code").strip()
    if src == "Customer Item Code":
        return ext_clean in (customer_ref_map or {}).get(item_clean, set())
    return ext_clean == item_clean


def _match_open_cards(
    qr_code: str, open_cards: list[dict], qr_sub_op_map: dict[str, dict]
) -> list[tuple[dict, dict]]:
    cust_items = [
        c.get("urun_kodu")
        for c in open_cards
        if (
            (qr_sub_op_map.get(c.get("operasyon")) or {}).get("qr_item_code_source")
            or "Item Code"
        ).strip()
        == "Customer Item Code"
    ]
    customer_ref_map = _get_customer_ref_map(cust_items)

    matched: list[tuple[dict, dict]] = []
    for card in open_cards:
        sub_op = qr_sub_op_map.get(card.get("operasyon"))
        if not sub_op:
            continue
        extracted = _extract_code_from_qr(qr_code, sub_op)
        if not extracted:
            continue
        source = sub_op.get("qr_item_code_source") or "Item Code"
        if _card_matches_extracted_code(
            card.get("urun_kodu"), extracted, source, customer_ref_map
        ):
            matched.append((card, sub_op))

    matched.sort(
        key=lambda pair: (
            _natural_wo_key(pair[0].get("custom_work_order")),
            str(pair[0].get("creation") or ""),
            pair[0].get("name") or "",
        )
    )
    return matched


def _is_wo_eligible(wo_row: dict | object | None) -> bool:
    if not wo_row:
        return False
    if cint(_rule_val(wo_row, "docstatus", 0) or 0) != 1:
        return False
    status = (_rule_val(wo_row, "status", "") or "").strip()
    if status in _ELIGIBLE_WO_STATUSES:
        return True
    if status == "Completed":
        wo_name = _rule_val(wo_row, "name")
        return bool(wo_name and is_work_order_within_tolerance(wo_name))
    return False


def _lock_wo_and_card(candidate: dict | object) -> tuple[dict | None, object]:
    """Lock Work Order BEFORE Calisma Karti to prevent cross-transaction deadlocks."""
    wo_name = _rule_val(candidate, "custom_work_order")
    wo_row = None
    if wo_name:
        wo_rows = frappe.db.sql(
            """
            SELECT name, qty, docstatus, status
            FROM `tabWork Order`
            WHERE name = %s
            FOR UPDATE
            """,
            (wo_name,),
            as_dict=True,
        )
        wo_row = wo_rows[0] if wo_rows else None

    card_doc = frappe.get_doc(
        "Calisma Karti", _rule_val(candidate, "name"), for_update=True
    )
    return wo_row, card_doc


def _get_wo_subop_total_qty(
    work_order: str | None, alt_operasyon: str, card_name: str | None = None
) -> float:
    if not alt_operasyon:
        return 0.0
    if work_order:
        scope_sql = "ck.custom_work_order = %s"
        scope_param = work_order
    elif card_name:
        scope_sql = "ck.name = %s"
        scope_param = card_name
    else:
        return 0.0

    rows = frappe.db.sql(
        f"""
        SELECT COALESCE(SUM(aok.islem_adedi_1), 0) AS total
        FROM `tabCalisma Karti Alt Operasyon Kayitlari` aok
        INNER JOIN `tabCalisma Karti` ck ON ck.name = aok.parent
        LEFT JOIN `tabKTA Calisma Karti Operasyonlari` op ON op.name = ck.operasyon
        WHERE {scope_sql}
          AND ck.docstatus != 2
          AND aok.alt_operasyon = %s
          AND IFNULL(aok.quality_inspection_status, '') NOT IN ('Reddedildi', 'Rejected', 'Red')
          AND (IFNULL(op.alt_operasyon_bazli_kalite, 0) = 1 OR IFNULL(ck.kalite_kontrol, '') != 'Reddedildi')
        """,
        (scope_param, alt_operasyon),
        as_dict=True,
    )
    return flt(rows[0].get("total") if rows else 0.0)


def _format_qty(val: float) -> str:
    num = flt(val)
    if num == int(num):
        return str(int(num))
    return str(num)


def _select_target_card(
    matched_candidates: list[tuple[dict, dict]], employee: str
) -> tuple[object | None, dict | None, float, float, dict | None]:
    saw_closed_wo = False
    saw_limit_reached = False
    last_limit_totals: tuple[float, float] = (0.0, 0.0)

    for candidate, sub_op in matched_candidates:
        wo_row, card_doc = _lock_wo_and_card(candidate)

        if _rule_val(candidate, "custom_work_order") and not _is_wo_eligible(wo_row):
            saw_closed_wo = True
            continue

        if (
            cint(card_doc.docstatus) != 0
            or bool(card_doc.bitis_saati)
            or card_doc.get_durum() == "reddedildi"
            or card_doc.operator != employee
        ):
            continue

        wo_target_qty = (
            flt(_rule_val(wo_row, "qty", 0))
            if wo_row
            else flt(card_doc.uretilecek_miktar or 0)
        )
        wo_total_qty = _get_wo_subop_total_qty(
            card_doc.custom_work_order, sub_op["name"], card_name=card_doc.name
        )

        enforce_limit = cint(sub_op.get("qr_enforce_target_qty_limit") or 0) == 1
        if (
            enforce_limit
            and wo_target_qty > 0
            and flt(wo_total_qty + 1.0, 6) > flt(wo_target_qty, 6)
        ):
            saw_limit_reached = True
            last_limit_totals = (wo_total_qty, wo_target_qty)
            continue

        return card_doc, sub_op, wo_total_qty, wo_target_qty, None

    if saw_limit_reached:
        return (
            None,
            None,
            0.0,
            0.0,
            {
                "ok": False,
                "reason": "work_order_limit_reached",
                "msg": _(
                    "Bu ürüne ait açık Çalışma Kartlarının İş Emri hedef adedi ({0}/{1}) doldu. "
                    "Yeni İş Emri için yetkilinizden Çalışma Kartı açmasını isteyin."
                ).format(
                    _format_qty(last_limit_totals[0]),
                    _format_qty(last_limit_totals[1]),
                ),
            },
        )
    if saw_closed_wo:
        return (
            None,
            None,
            0.0,
            0.0,
            {
                "ok": False,
                "reason": "work_order_closed",
                "msg": _(
                    "Bu ürüne ait açık Çalışma Kartlarının İş Emri kapalı veya iptal edilmiş. "
                    "Yeni İş Emri için yetkilinizden Çalışma Kartı açmasını isteyin."
                ),
            },
        )
    return (
        None,
        None,
        0.0,
        0.0,
        {
            "ok": False,
            "reason": "no_open_work_card",
            "msg": _(
                "Bu ürün için açık Çalışma Kartınız bulunamadı. "
                "Lütfen yetkilinizden Çalışma Kartı açmasını isteyin."
            ),
        },
    )


def _is_card_breakdown_locked(doc) -> bool:
    if doc.get_durum() != "durusta" or not doc.duruslar:
        return False
    last_row = doc.duruslar[-1]
    if last_row.get("durus_bitis") or last_row.get("durus_nedeni") != "Arıza":
        return False
    ariza_modu = frappe.db.get_single_value(
        "KTA Calisma Karti Settings", "ariza_devam_modu"
    )
    if ariza_modu != "Katı (Hard)":
        return False
    open_log = frappe.db.get_value(
        "Asset Maintenance Log",
        {
            "custom_calisma_karti_ref": doc.name,
            "maintenance_status": ["not in", ["Completed", "Cancelled"]],
            "custom_ariza_nedeni": ["is", "set"],
            "docstatus": ["<", 2],
        },
        "name",
    )
    return bool(open_log)


def _get_subop_rule_by_name(sub_op_name: str, subop_by_name: dict[str, dict]) -> dict:
    if sub_op_name in subop_by_name:
        return subop_by_name[sub_op_name]
    row = frappe.db.get_value(
        "KTA Calisma Karti Alt Operasyonlari",
        sub_op_name,
        ["name", "qr_auto_finish_on_switch", "qr_integration_enabled"],
        as_dict=True,
    )
    return row or {}


def _should_auto_finish_running_card(prev_doc, subop_by_name: dict[str, dict]) -> bool:
    if cint(prev_doc.docstatus) != 0:
        return False

    for row in prev_doc.get("alt_operasyon_kayitlari") or []:
        if cint(row.get("is_qr_synced") or 0) != 1:
            continue
        if is_qc_rejected(row.get("quality_inspection_status")):
            continue
        sub_op_name = (row.get("alt_operasyon") or "").strip()
        if not sub_op_name:
            continue
        rule = _get_subop_rule_by_name(sub_op_name, subop_by_name)
        if cint(rule.get("qr_auto_finish_on_switch") or 0) != 1:
            continue

        if prev_doc.custom_work_order:
            target_qty = flt(
                frappe.db.get_value("Work Order", prev_doc.custom_work_order, "qty")
                or 0
            )
        else:
            target_qty = flt(prev_doc.uretilecek_miktar or 0)

        if target_qty <= 0:
            continue

        total_qty = _get_wo_subop_total_qty(
            prev_doc.custom_work_order, sub_op_name, card_name=prev_doc.name
        )
        if flt(total_qty, 6) >= flt(target_qty, 6):
            return True

    return False


def _can_auto_finish_classic_qc(prev_doc) -> bool:
    alt_op_qc = cint(
        frappe.db.get_value(
            "KTA Calisma Karti Operasyonlari",
            prev_doc.operasyon,
            "alt_operasyon_bazli_kalite",
        )
        or 0
    )
    if alt_op_qc == 0:
        return (prev_doc.kalite_kontrol or "").strip() == "Onaylandı"
    return True


def _auto_pause_card(prev_doc, now) -> None:
    p_reason = (
        frappe.db.get_single_value(
            "KTA Calisma Karti Settings", "auto_pause_durus_nedeni"
        )
        or _DEFAULT_AUTO_PAUSE_REASON
    )
    prev_doc.append(
        "duruslar",
        {
            "durus_nedeni": p_reason,
            "durus_baslangic": now,
        },
    )
    prev_doc.update_durum()
    prev_doc.flags.kta_defer_realtime = True
    prev_doc.flags.ignore_permissions = True

    if cint(prev_doc.docstatus) == 1:
        prev_doc.flags.ignore_validate_update_after_submit = True
        prev_doc.save(ignore_permissions=True)
        frappe.db.set_value(
            "Calisma Karti",
            prev_doc.name,
            {
                "durum": prev_doc.durum,
                "toplam_sure": prev_doc.toplam_sure,
                "toplam_durus": prev_doc.toplam_durus,
                "net_calisma_suresi": prev_doc.net_calisma_suresi,
            },
            update_modified=False,
        )
    else:
        prev_doc.save(ignore_permissions=True)

    publish_calisma_karti_changed(
        prev_doc.name,
        reason="auto_pause",
        operator=getattr(prev_doc, "operator", None),
        include_list=True,
    )


def _auto_finish_or_pause_card(
    prev_doc, subop_by_name: dict[str, dict], now
) -> tuple[bool, bool]:
    """Try savepoint auto-finish when eligible; fall back to clean reload + auto-pause."""
    if _should_auto_finish_running_card(
        prev_doc, subop_by_name
    ) and _can_auto_finish_classic_qc(prev_doc):
        frappe.db.savepoint(_SAVEPOINT_AUTO_FINISH)
        prev_ignore = getattr(frappe.flags, "ignore_permissions", False)
        frappe.flags.ignore_permissions = True
        try:
            prev_doc.flags.kta_defer_realtime = True
            _handle_bitis(prev_doc, now, aciklama=None, qty=0)
            publish_calisma_karti_changed(
                prev_doc.name,
                reason="qr_scan:auto_finish",
                operator=getattr(prev_doc, "operator", None),
                include_list=True,
            )
            return True, False
        except Exception:  # noqa: BLE001
            frappe.db.rollback(save_point=_SAVEPOINT_AUTO_FINISH)
            frappe.clear_messages()
            frappe.log_error(
                title=f"QR Auto-Finish Fallback ({prev_doc.name})",
                message=frappe.get_traceback(),
            )
            prev_doc = frappe.get_doc("Calisma Karti", prev_doc.name, for_update=True)
        finally:
            frappe.flags.ignore_permissions = prev_ignore

    _auto_pause_card(prev_doc, now)
    return False, True


def _handle_other_running_cards(
    target_doc, employee: str, qr_sub_op_map: dict[str, dict], now
) -> tuple[list[str], list[str]]:
    if not employee:
        return [], []

    other_cards = frappe.get_all(
        "Calisma Karti",
        filters={
            "operator": employee,
            "name": ["!=", target_doc.name],
            "docstatus": ["in", [0, 1]],
            "bitis_saati": ["is", "not set"],
        },
        fields=["name"],
        order_by="name asc",
        limit_page_length=200,
    )
    subop_by_name = {
        cfg["name"]: cfg for cfg in qr_sub_op_map.values() if cfg.get("name")
    }
    auto_finished: list[str] = []
    auto_paused: list[str] = []

    for row in other_cards:
        prev_doc = frappe.get_doc("Calisma Karti", row["name"], for_update=True)
        if prev_doc.get_durum() != "calisiyor":
            continue
        finished, paused = _auto_finish_or_pause_card(prev_doc, subop_by_name, now)
        if finished:
            auto_finished.append(prev_doc.name)
        elif paused:
            auto_paused.append(prev_doc.name)

    return auto_finished, auto_paused


def _transition_target_card_to_running(doc, now) -> tuple[bool, bool, bool]:
    durum = doc.get_durum()
    if durum == "hazir":
        doc.baslangic_saati = now
        return True, False, True
    if durum == "durusta":
        if doc.duruslar:
            last_row = doc.duruslar[-1]
            if not last_row.get("durus_bitis"):
                last_row.durus_bitis = now
                start_dt = get_datetime(last_row.durus_baslangic)
                end_dt = get_datetime(last_row.durus_bitis)
                last_row.durus_suresi = (end_dt - start_dt).total_seconds() / 60
        return False, True, True
    return False, False, False


def _default_qr_uom() -> str | None:
    if frappe.db.exists("UOM", "Adet"):
        return "Adet"
    if frappe.db.exists("UOM", "Nos"):
        return "Nos"
    return None


def _increment_subop_row(doc, sub_op_name: str):
    """Increment existing active QR row (including approved mid-shift QC) or append new."""
    for row in doc.get("alt_operasyon_kayitlari") or []:
        if (row.get("alt_operasyon") or "").strip() != sub_op_name:
            continue
        if cint(row.get("is_qr_synced") or 0) != 1:
            continue
        if is_qc_rejected(row.get("quality_inspection_status")):
            continue

        new_qty = flt(row.get("islem_adedi_1") or 0) + 1.0
        row.islem_adedi_1 = new_qty
        row.adet = new_qty
        row.uom = row.get("uom") or _default_qr_uom()
        return row

    return doc.append(
        "alt_operasyon_kayitlari",
        {
            "alt_operasyon": sub_op_name,
            "islem_adedi_1": 1.0,
            "adet": 1.0,
            "uom": _default_qr_uom(),
            "is_qr_synced": 1,
        },
    )


def resolve_and_apply_qr_scan(qr_code: str, user: str) -> dict:
    """Match QR scan to operator's FIFO Work Card and apply +1 inside caller transaction."""
    prev_defer_hurda_commit = getattr(frappe.flags, "kta_defer_hurda_commit", False)
    frappe.flags.kta_defer_hurda_commit = True
    try:
        employee = _resolve_employee_for_user(user)
        if not employee:
            return {
                "ok": False,
                "reason": "no_employee",
                "msg": _(
                    "Kullanıcınıza bağlı Çalışan (Employee) kaydı bulunamadı. "
                    "Lütfen yöneticinizden kullanıcı eşleşmesini tamamlamasını isteyin."
                ),
            }

        qr_sub_op_map = _get_qr_sub_op_map()
        if not qr_sub_op_map:
            return {
                "ok": False,
                "reason": "no_open_work_card",
                "msg": _(
                    "Bu ürün için açık Çalışma Kartınız bulunamadı. "
                    "Lütfen yetkilinizden Çalışma Kartı açmasını isteyin."
                ),
            }

        op_names = sorted(qr_sub_op_map.keys())
        op_qc_map = _get_operation_qc_map(op_names)
        open_cards = _get_operator_open_cards(employee, op_names, op_qc_map)
        matched = _match_open_cards(qr_code, open_cards, qr_sub_op_map)
        if not matched:
            return {
                "ok": False,
                "reason": "no_open_work_card",
                "msg": _(
                    "Bu ürün için açık Çalışma Kartınız bulunamadı. "
                    "Lütfen yetkilinizden Çalışma Kartı açmasını isteyin."
                ),
            }

        target_doc, sub_op, pre_wo_total, wo_target_qty, failure = _select_target_card(
            matched, employee
        )
        if failure:
            return failure

        if _is_card_breakdown_locked(target_doc):
            return {
                "ok": False,
                "reason": "breakdown_locked",
                "msg": _(
                    "Bakım ekibi bildirilen arızayı tamamlamadan bu kartta üretime devam edilemez."
                ),
            }

        now = now_datetime()
        auto_finished_cards, auto_paused_cards = _handle_other_running_cards(
            target_doc, employee, qr_sub_op_map, now
        )

        card_started, card_resumed, state_changed = _transition_target_card_to_running(
            target_doc, now
        )
        row = _increment_subop_row(target_doc, sub_op["name"])

        target_doc.flags.kta_defer_realtime = True
        target_doc.flags.ignore_permissions = True
        target_doc.update_durum()
        target_doc.save(ignore_permissions=True)

        publish_calisma_karti_changed(
            target_doc.name,
            reason="qr_scan:increment",
            operator=getattr(target_doc, "operator", None),
            include_list=state_changed,
        )

        new_wo_total = flt(pre_wo_total) + 1.0
        target_reached = bool(
            wo_target_qty > 0 and flt(new_wo_total, 6) >= flt(wo_target_qty, 6)
        )

        return {
            "ok": True,
            "calisma_karti": target_doc.name,
            "work_order": target_doc.custom_work_order or None,
            "item_code": target_doc.urun_kodu,
            "alt_operasyon": sub_op["name"],
            "alt_operasyon_title": sub_op.get("title") or sub_op["name"],
            "alt_operasyon_row": row.name,
            "card_qty": flt(row.islem_adedi_1),
            "wo_total_qty": flt(new_wo_total),
            "wo_target_qty": flt(wo_target_qty),
            "target_reached": target_reached,
            "card_started": card_started,
            "card_resumed": card_resumed,
            "auto_finished_cards": auto_finished_cards,
            "auto_paused_cards": auto_paused_cards,
        }
    finally:
        frappe.flags.kta_defer_hurda_commit = prev_defer_hurda_commit


def reverse_qr_scan_from_card(scan_doc, action: str = "rejected") -> dict:
    """Decrement -1 from an open Draft card row when a synced QR Scan Record is reversed."""
    prev_defer_hurda_commit = getattr(frappe.flags, "kta_defer_hurda_commit", False)
    frappe.flags.kta_defer_hurda_commit = True
    try:
        ck_name = _rule_val(scan_doc, "calisma_karti")
        if not ck_name or not frappe.db.exists("Calisma Karti", ck_name):
            return {"card_updated": False, "card_closed": False}

        doc = frappe.get_doc("Calisma Karti", ck_name, for_update=True)
        if (
            cint(doc.docstatus) != 0
            or bool(doc.bitis_saati)
            or doc.get_durum() in ("bitmis", "reddedildi", "iptal_edildi")
        ):
            return {"card_updated": False, "card_closed": True}

        target_row_name = _rule_val(scan_doc, "alt_operasyon_row")
        if not target_row_name:
            return {"card_updated": False, "card_closed": False}

        target_row = next(
            (
                r
                for r in (doc.get("alt_operasyon_kayitlari") or [])
                if r.get("name") == target_row_name
            ),
            None,
        )
        if not target_row:
            return {"card_updated": False, "card_closed": False}

        new_qty = max(0.0, flt(target_row.get("islem_adedi_1") or 0) - 1.0)
        target_row.islem_adedi_1 = new_qty
        target_row.adet = new_qty
        has_qi = bool((target_row.get("quality_inspection") or "").strip())
        if new_qty <= 0 and not has_qi:
            doc.remove(target_row)

        doc.flags.kta_defer_realtime = True
        doc.flags.ignore_permissions = True
        doc.update_durum()
        doc.save(ignore_permissions=True)

        publish_calisma_karti_changed(
            doc.name,
            reason=f"qr_scan:{action}",
            operator=getattr(doc, "operator", None),
            include_list=False,
        )
        return {"card_updated": True, "card_closed": False}
    finally:
        frappe.flags.kta_defer_hurda_commit = prev_defer_hurda_commit


def _build_card_status_summary(
    card: dict,
    sub_op: dict,
    wo_qty_map: dict[str, float],
    paused_cards: set[str],
    card_qty_map: dict[tuple[str, str], float],
) -> dict:
    wo_name = card.get("custom_work_order") or None
    wo_target_qty = (
        flt(wo_qty_map.get(wo_name) or 0)
        if wo_name
        else flt(card.get("uretilecek_miktar") or 0)
    )
    wo_total_qty = _get_wo_subop_total_qty(
        wo_name, sub_op["name"], card_name=card.get("name")
    )
    if not card.get("baslangic_saati"):
        durum_label = "Hazır"
    elif card.get("name") in paused_cards:
        durum_label = "Duruşta"
    else:
        durum_label = "Çalışıyor"

    return {
        "calisma_karti": card.get("name"),
        "name": card.get("name"),
        "work_order": wo_name,
        "item_code": card.get("urun_kodu"),
        "operasyon": card.get("operasyon"),
        "alt_operasyon": sub_op["name"],
        "alt_operasyon_title": sub_op.get("title") or sub_op["name"],
        "durum": durum_label,
        "card_qty": flt(card_qty_map.get((card.get("name"), sub_op["name"]), 0.0)),
        "wo_total_qty": flt(wo_total_qty),
        "wo_target_qty": flt(wo_target_qty),
        "target_reached": bool(
            wo_target_qty > 0 and flt(wo_total_qty, 6) >= flt(wo_target_qty, 6)
        ),
        "enforce_target_qty_limit": bool(
            cint(sub_op.get("qr_enforce_target_qty_limit") or 0)
        ),
    }


def _get_open_card_context(
    eligible_cards: list[dict],
) -> tuple[dict[str, float], set[str], dict[tuple[str, str], float]]:
    wo_names = sorted(
        {
            c.get("custom_work_order")
            for c in eligible_cards
            if c.get("custom_work_order")
        }
    )
    wo_qty_map: dict[str, float] = {}
    if wo_names:
        wo_rows = frappe.get_all(
            "Work Order",
            filters={"name": ["in", wo_names]},
            fields=["name", "qty"],
            limit_page_length=len(wo_names),
        )
        wo_qty_map = {w["name"]: flt(w.get("qty") or 0) for w in wo_rows}

    card_names = [c["name"] for c in eligible_cards]
    open_downtimes = (
        frappe.get_all(
            "Operasyon Duruslari",
            filters={
                "parent": ["in", card_names],
                "parenttype": "Calisma Karti",
                "durus_bitis": ["is", "not set"],
            },
            fields=["parent"],
            limit_page_length=len(card_names),
        )
        if card_names
        else []
    )
    paused_cards = {d["parent"] for d in open_downtimes if d.get("parent")}

    qr_rows = (
        frappe.get_all(
            "Calisma Karti Alt Operasyon Kayitlari",
            filters={
                "parent": ["in", card_names],
                "parenttype": "Calisma Karti",
                "is_qr_synced": 1,
            },
            fields=[
                "parent",
                "alt_operasyon",
                "islem_adedi_1",
                "quality_inspection_status",
            ],
            limit_page_length=1000,
        )
        if card_names
        else []
    )
    card_qty_map: dict[tuple[str, str], float] = {}
    for row in qr_rows:
        if is_qc_rejected(row.get("quality_inspection_status")):
            continue
        key = (row.get("parent") or "", (row.get("alt_operasyon") or "").strip())
        card_qty_map[key] = card_qty_map.get(key, 0.0) + flt(
            row.get("islem_adedi_1") or 0
        )

    return wo_qty_map, paused_cards, card_qty_map


def get_operator_qr_work_card_status(user: str | None = None) -> dict:
    """Return active and upcoming eligible QR work cards for the status bar."""
    if not is_qr_integration_enabled():
        return {
            "enabled": False,
            "employee": None,
            "active_card": None,
            "upcoming_cards": [],
        }

    employee = _resolve_employee_for_user(user)
    if not employee:
        return {
            "enabled": True,
            "employee": None,
            "active_card": None,
            "upcoming_cards": [],
        }

    qr_sub_op_map = _get_qr_sub_op_map()
    if not qr_sub_op_map:
        return {
            "enabled": True,
            "employee": employee,
            "active_card": None,
            "upcoming_cards": [],
        }

    op_names = sorted(qr_sub_op_map.keys())
    op_qc_map = _get_operation_qc_map(op_names)
    open_cards = _get_operator_open_cards(employee, op_names, op_qc_map)

    wo_names = sorted(
        {c.get("custom_work_order") for c in open_cards if c.get("custom_work_order")}
    )
    wo_by_name: dict[str, dict] = {}
    if wo_names:
        wo_rows = frappe.get_all(
            "Work Order",
            filters={"name": ["in", wo_names]},
            fields=["name", "qty", "docstatus", "status"],
            limit_page_length=len(wo_names),
        )
        wo_by_name = {w["name"]: w for w in wo_rows if w.get("name")}

    eligible_cards = [
        c
        for c in open_cards
        if not c.get("custom_work_order")
        or _is_wo_eligible(wo_by_name.get(c.get("custom_work_order")))
    ]
    if not eligible_cards:
        return {
            "enabled": True,
            "employee": employee,
            "active_card": None,
            "upcoming_cards": [],
        }

    eligible_cards.sort(
        key=lambda c: (
            _natural_wo_key(c.get("custom_work_order")),
            str(c.get("creation") or ""),
            c.get("name") or "",
        )
    )

    wo_qty_map, paused_cards, card_qty_map = _get_open_card_context(eligible_cards)
    summaries = [
        _build_card_status_summary(
            card,
            qr_sub_op_map[card["operasyon"]],
            wo_qty_map,
            paused_cards,
            card_qty_map,
        )
        for card in eligible_cards
        if card.get("operasyon") in qr_sub_op_map
    ]

    running_idx = next(
        (i for i, s in enumerate(summaries) if s["durum"] == "Çalışıyor"),
        0 if summaries else None,
    )
    if running_idx is None:
        return {
            "enabled": True,
            "employee": employee,
            "active_card": None,
            "upcoming_cards": [],
        }

    active_card = summaries[running_idx]
    upcoming_cards = [s for i, s in enumerate(summaries) if i != running_idx]
    return {
        "enabled": True,
        "employee": employee,
        "active_card": active_card,
        "upcoming_cards": upcoming_cards,
    }
