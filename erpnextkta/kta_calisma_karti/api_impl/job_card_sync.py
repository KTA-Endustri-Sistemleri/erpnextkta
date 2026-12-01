"""
job_card_sync.py
~~~~~~~~~~~~~~~~
Çalışma Kartı'nın net çalışma süresini, bağlı Job Card'ın
``time_logs`` child tablosuna (Job Card Time Log) yansıtır.

Mantık:
    Job Card'ın ``validate_time_logs`` metodu her zaman
    ``time_in_mins = (to_time - from_time)`` hesabını yapar ve
    manuel girilen değeri ezdiğinden, doğru net süreyi elde etmek için
    ``to_time = baslangic_saati + net_calisma_suresi`` formülünü kullanırız.

    Bu sayede brüt süre yerine duruşlar düşülmüş net süre Job Card'a taşınır.
"""

import frappe
from frappe.utils import add_to_date, cint, flt, get_datetime, time_diff_in_hours

# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------


def _get_sync_mode() -> str | None:
    """KTA Calisma Karti Settings üzerindeki Job Card senkronizasyon modunu döndürür."""
    return frappe.db.get_single_value(
        "KTA Calisma Karti Settings", "job_card_time_log_sync_modu"
    )


def _is_sync_enabled(mod: str | None) -> bool:
    """Senkronizasyon modunun aktif olup olmadığını döndürür."""
    return bool(mod and mod != "Kapalı")


def _can_sync_job_card(job_card, mod: str) -> bool:
    """Moda göre Job Card üzerinde senkronizasyon yapılıp yapılamayacağını kontrol eder."""
    docstatus = cint(job_card.docstatus)
    if docstatus == 2:
        return False
    if mod == "Sıkı (Hard)" and docstatus != 0:
        return False
    return docstatus in (0, 1)


def _save_synced_job_card(job_card, mod: str) -> None:
    """Moda ve belge durumuna uygun flag'lerle Job Card'ı kaydeder."""
    docstatus = cint(job_card.docstatus)
    if mod == "Esnek (Soft)" and docstatus == 1:
        job_card.flags.ignore_validate_update_after_submit = True

    if docstatus == 0:
        job_card.flags.kta_skip_sequence_validation = True

    job_card.flags.ignore_permissions = True
    job_card.save()

    if docstatus == 1:
        frappe.flags.ignore_permissions = True
        job_card.update_work_order()


def _net_saniye(net_calisma_suresi: str) -> int:
    """'HH:MM:SS' formatındaki string'i toplam saniyeye çevirir."""
    if not net_calisma_suresi or not isinstance(net_calisma_suresi, str):
        return 0
    parts = str(net_calisma_suresi).strip().split(":")
    try:
        if len(parts) == 3:
            h, m, s = parts
            return int(h) * 3600 + int(m) * 60 + int(s)
        elif len(parts) == 2:
            m, s = parts
            return int(m) * 60 + int(s)
    except (ValueError, TypeError):
        pass
    return 0


def _resolve_effective_distribution_qty(doc) -> float:
    """Job Card time_logs satırlarına dağıtılacak efektif toplam miktarı çözer."""
    flags = getattr(doc, "flags", None)
    if flags and flags.get("kta_target_completed_qty") is not None:
        return max(0.0, flt(flags.get("kta_target_completed_qty")))

    if (
        doc.get("work_order")
        and doc.get("operation")
        and frappe.db.exists("Work Order", doc.work_order)
    ):
        from erpnextkta.kta_shopfloor.services.confirmation_service import (
            ConfirmationService,
        )

        op_qtys = ConfirmationService.get_operation_quantities(
            doc.work_order, doc.operation
        )
        confirmed_qty = flt(op_qtys.get("completed_qty") or 0.0)
        co11n_qty = flt(op_qtys.get("co11n_qty") or 0.0)
        legacy_qty = flt(op_qtys.get("legacy_manufacture_qty") or 0.0)
        has_final = bool(op_qtys.get("has_final_confirmation"))

        if cint(doc.get("docstatus") or 0) == 0:
            return max(0.0, confirmed_qty)

        if co11n_qty > 0 or has_final or legacy_qty > 0:
            return max(0.0, confirmed_qty)
        return max(0.0, flt(doc.get("for_quantity")))

    return max(0.0, flt(doc.get("for_quantity")))


def apply_time_proportional_qty_distribution(doc, total_qty: float) -> float:
    """Verilen toplam miktarı doc.time_logs satırlarına süre ağırlıklı olarak dağıtır."""
    qty_precision = 2
    total_time_in_mins = 0.0

    for row in doc.time_logs:
        if row.from_time and row.to_time:
            row.time_in_mins = flt(
                time_diff_in_hours(row.to_time, row.from_time) * 60, 2
            )
            total_time_in_mins += row.time_in_mins
        else:
            row.time_in_mins = 0.0

    total_qty = max(0.0, flt(total_qty))
    if total_qty <= 0:
        for row in doc.time_logs:
            row.completed_qty = 0.0
        doc.total_time_in_mins = total_time_in_mins
        doc.total_completed_qty = 0.0
        return total_time_in_mins

    num_logs = len(doc.time_logs)
    if num_logs == 0:
        doc.total_time_in_mins = total_time_in_mins
        doc.total_completed_qty = 0.0
        return total_time_in_mins

    base_qty = flt(total_qty / num_logs, qty_precision)
    distributed_so_far = 0.0

    for i, row in enumerate(doc.time_logs):
        calculated_qty = (
            (total_qty * (row.time_in_mins / total_time_in_mins))
            if total_time_in_mins > 0
            else base_qty
        )
        if i == num_logs - 1:
            remainder = max(0.0, total_qty - distributed_so_far)
            row.completed_qty = flt(remainder, qty_precision)
        else:
            row.completed_qty = flt(calculated_qty, qty_precision)
            distributed_so_far += row.completed_qty

    doc.total_time_in_mins = total_time_in_mins
    doc.total_completed_qty = flt(total_qty, qty_precision)
    return total_time_in_mins


# ---------------------------------------------------------------------------
# Ana fonksiyonlar
# ---------------------------------------------------------------------------


def sync_time_log_to_job_card(calisma_karti_doc) -> None:
    """
    Settings aktifse net_calisma_suresi → to_time = baslangic + net_saniye
    Job Card'a upsert eder.
    """
    mod = _get_sync_mode()
    if not _is_sync_enabled(mod):
        return

    doc = calisma_karti_doc

    if not doc.is_karti:
        return
    if not doc.baslangic_saati:
        return
    if not doc.net_calisma_suresi:
        return

    net_sn = _net_saniye(doc.net_calisma_suresi)
    if net_sn <= 0:
        return

    baslangic_dt = get_datetime(doc.baslangic_saati)

    # to_time = baslangic_saati + net_calisma_suresi
    # → Job Card validate'i (to_time - from_time) ile time_in_mins hesaplar
    # → Duruşlar düşülmüş net süre otomatik olarak doğru çıkar
    bitis_dt = add_to_date(baslangic_dt, seconds=net_sn)

    try:
        job_card = frappe.get_doc("Job Card", doc.is_karti)
    except frappe.DoesNotExistError:
        frappe.log_error(
            title="Job Card Sync — Job Card bulunamadı",
            message=f"Calisma Karti: {doc.name}, is_karti: {doc.is_karti}",
        )
        return

    if not _can_sync_job_card(job_card, mod):
        return

    # Mevcut satırı bul (idempotent upsert)
    existing_row = None
    for row in job_card.time_logs:
        if row.get("custom_calisma_karti") == doc.name:
            existing_row = row
            break

    alt_op_str = None
    if hasattr(doc, "alt_operasyon_kayitlari") and doc.alt_operasyon_kayitlari:
        alt_ops = [
            r.alt_operasyon for r in doc.alt_operasyon_kayitlari if r.alt_operasyon
        ]
        if alt_ops:
            alt_op_str = ", ".join(alt_ops)
            if len(alt_op_str) > 140:
                alt_op_str = alt_op_str[:137] + "..."

    if existing_row:
        existing_row.from_time = baslangic_dt
        existing_row.to_time = bitis_dt
        existing_row.completed_qty = 0
        existing_row.employee = doc.operator
        existing_row.custom_operasyon = (
            doc.operasyon if hasattr(doc, "operasyon") else None
        )
        existing_row.custom_alt_operasyon = alt_op_str
    else:
        job_card.append(
            "time_logs",
            {
                "from_time": baslangic_dt,
                "to_time": bitis_dt,
                "completed_qty": 0,
                "employee": doc.operator,
                "custom_calisma_karti": doc.name,
                "custom_operasyon": doc.operasyon
                if hasattr(doc, "operasyon")
                else None,
                "custom_alt_operasyon": alt_op_str,
            },
        )

    _save_synced_job_card(job_card, mod)


def remove_time_log_from_job_card(calisma_karti_doc) -> None:
    """
    Çalışma Kartı iptal edildiğinde Job Card'ın time_logs tablosundaki
    ilgili satırı temizler.
    """
    mod = _get_sync_mode()
    if not _is_sync_enabled(mod):
        return

    doc = calisma_karti_doc

    if not doc.is_karti:
        return

    try:
        job_card = frappe.get_doc("Job Card", doc.is_karti)
    except frappe.DoesNotExistError:
        return

    if not _can_sync_job_card(job_card, mod):
        return

    rows_to_keep = [
        row for row in job_card.time_logs if row.get("custom_calisma_karti") != doc.name
    ]

    if len(rows_to_keep) == len(job_card.time_logs):
        # Silinecek satır yok, işlem yapma
        return

    job_card.time_logs = rows_to_keep
    _save_synced_job_card(job_card, mod)


def distribute_completed_qty(doc, method=None):
    """
    Job Card'ın efektif tamamlanan miktarını time_logs satırlarına süre ağırlıklı böler.
    Küsürat kaynaklı hataları engellemek için kalan miktarı son satıra ekler.
    Bu metod hooks.py üzerinden Job Card'ın 'validate' event'ine bağlıdır.
    """
    if doc.flags.get("kta_sync_mode"):
        return

    mod = _get_sync_mode()
    if not _is_sync_enabled(mod):
        return

    if not doc.time_logs:
        if doc.get("work_order") and doc.get("operation"):
            effective_qty = _resolve_effective_distribution_qty(doc)
            if effective_qty > 0:
                doc.total_completed_qty = effective_qty
        return

    total_qty = _resolve_effective_distribution_qty(doc)
    apply_time_proportional_qty_distribution(doc, total_qty)


def redistribute_job_card_time_logs(
    job_card_name: str | None, target_qty: float, is_final: bool = False
) -> None:
    """
    Shopfloor teyitleri sonrasında taslak Job Card'ın time_logs satırlarına
    güncel toplam miktarı süre ağırlıklı olarak yeniden dağıtır.
    """
    if not job_card_name or not frappe.db.exists("Job Card", job_card_name):
        return

    jc_meta = frappe.db.get_value(
        "Job Card", job_card_name, ["docstatus", "for_quantity", "status"], as_dict=True
    )
    if not jc_meta or cint(jc_meta.docstatus) != 0:
        return

    target_qty = max(0.0, flt(target_qty))
    time_logs = frappe.get_all(
        "Job Card Time Log",
        filters={"parent": job_card_name},
        fields=["name", "from_time", "to_time", "time_in_mins", "completed_qty"],
        order_by="idx asc",
    )
    for_qty = flt(jc_meta.for_quantity)

    if is_final or (for_qty > 0 and target_qty >= for_qty):
        target_status = "Completed"
    elif target_qty > 0 or bool(time_logs):
        target_status = "Work In Progress"
    else:
        target_status = "Open"

    mod = _get_sync_mode()
    if _is_sync_enabled(mod) and time_logs:
        container = frappe._dict(
            {
                "time_logs": [frappe._dict(r) for r in time_logs],
                "total_time_in_mins": 0.0,
                "total_completed_qty": 0.0,
            }
        )
        apply_time_proportional_qty_distribution(container, target_qty)
        for row in container.time_logs:
            frappe.db.set_value(
                "Job Card Time Log",
                row.name,
                {
                    "completed_qty": row.completed_qty,
                    "time_in_mins": row.time_in_mins,
                },
                update_modified=False,
            )
        frappe.db.set_value(
            "Job Card",
            job_card_name,
            {
                "total_completed_qty": target_qty,
                "total_time_in_mins": container.total_time_in_mins,
                "status": target_status,
            },
        )
    else:
        frappe.db.set_value(
            "Job Card",
            job_card_name,
            {
                "total_completed_qty": target_qty,
                "status": target_status,
            },
        )
