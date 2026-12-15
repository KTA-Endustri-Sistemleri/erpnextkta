# Copyright (c) 2026, KTA and Contributors
# See license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt

from erpnextkta.kta_shopfloor.services.backflush_service import BackflushService
from erpnextkta.kta_shopfloor.services.confirmation_service import ConfirmationService

ALLOWED_REVERSAL_ROLES = {
    "System Manager",
    "Manufacturing Manager",
}


def can_cancel_confirmations(user: str | None = None) -> bool:
    """Return True when the given or current user is allowed to cancel confirmations."""
    target_user = user or frappe.session.user or "Administrator"
    if target_user == "Administrator":
        return True
    user_roles = set(frappe.get_roles(target_user))
    return bool(user_roles & ALLOWED_REVERSAL_ROLES)


class ReversalService:
    """Service handling Shopfloor CORS (Cancel Confirmation) reversal logic.

    Cancels linked Stock Entries, rolls back Job Card and Work Order quantities,
    and marks KTA Production Confirmation document as cancelled.
    """

    @staticmethod
    def can_cancel_confirmations(user: str | None = None) -> bool:
        """Check whether the given or current user has reversal permission."""
        return can_cancel_confirmations(user=user)

    @staticmethod
    def cancel_confirmation(confirmation_name: str, user: str | None = None) -> dict:
        _check_permission(user)

        if not confirmation_name or not frappe.db.exists(
            "KTA Production Confirmation", confirmation_name
        ):
            frappe.throw(
                _("Üretim teyidi bulunamadı: {0}").format(confirmation_name),
                frappe.ValidationError,
            )

        conf_doc = frappe.get_doc("KTA Production Confirmation", confirmation_name)

        if conf_doc.docstatus == 2:
            frappe.throw(
                _("Üretim teyidi zaten iptal edilmiş: {0}").format(confirmation_name),
                frappe.ValidationError,
            )

        if conf_doc.docstatus != 1:
            frappe.throw(
                _(
                    "Yalnızca onaylanmış (teslim edilmiş) teyitler iptal edilebilir: {0}"
                ).format(confirmation_name),
                frappe.ValidationError,
            )

        savepoint_name = f"cors_{frappe.generate_hash(length=10)}"

        try:
            frappe.db.savepoint(savepoint_name)

            yield_qty = flt(conf_doc.yield_qty)
            wo_name = conf_doc.work_order
            operation = conf_doc.operation
            job_card_name = conf_doc.job_card

            wo_produced_before = (
                flt(frappe.db.get_value("Work Order", wo_name, "produced_qty"))
                if wo_name
                else 0.0
            )

            # 1. Cancel linked Stock Entries
            cancelled_stock_entries = _cancel_linked_stock_entries(conf_doc)

            # 2. Cancel KTA Production Confirmation document (marks docstatus=2 so get_operation_quantities reflects cancellation)
            conf_doc.flags.ignore_permissions = True
            conf_doc.flags.ignore_links = True
            conf_doc.cancel()

            # 2b. Cancel associated catchup confirmations for preceding operations
            cancelled_catchups = _cancel_catchup_confirmations(
                conf_doc, cancelled_stock_entries
            )

            # 3. Rollback Job Card completed quantity & status
            _rollback_job_card(job_card_name, wo_name, operation, yield_qty)
            for c_doc in cancelled_catchups:
                _rollback_job_card(
                    c_doc.job_card,
                    c_doc.work_order,
                    c_doc.operation,
                    flt(c_doc.yield_qty),
                )

            # 4. Rollback Work Order Operation & Work Order produced quantity / status
            if wo_name and frappe.db.exists("Work Order", wo_name):
                wo = frappe.get_doc("Work Order", wo_name)
                for c_doc in cancelled_catchups:
                    _rollback_work_order_progress(
                        wo, c_doc.operation, flt(c_doc.yield_qty), wo_produced_before
                    )
                _rollback_work_order_progress(
                    wo, operation, yield_qty, wo_produced_before
                )
                if cint(wo.get("custom_is_rework") or 0) == 1:
                    BackflushService.sync_rework_consumed_qty(wo)
                    BackflushService.sync_rework_work_order_reservations(wo)

            frappe.db.release_savepoint(savepoint_name)

            primary_se = conf_doc.stock_entry or (
                cancelled_stock_entries[0] if cancelled_stock_entries else None
            )

            return {
                "success": True,
                "confirmation": confirmation_name,
                "cancelled_stock_entry": primary_se,
                "cancelled_stock_entries": cancelled_stock_entries,
                "cancelled_catchup_confirmations": [c.name for c in cancelled_catchups],
            }

        except Exception:
            frappe.db.rollback(save_point=savepoint_name)
            raise

    @staticmethod
    def bulk_cancel_confirmations(
        confirmation_names: list[str] | str, user: str | None = None
    ) -> dict:
        """Cancel multiple production confirmations in reverse-chronological order."""
        _check_permission(user)
        unique_names = _normalize_confirmation_names(confirmation_names)

        rows = frappe.get_all(
            "KTA Production Confirmation",
            filters={"name": ["in", unique_names]},
            fields=[
                "name",
                "work_order",
                "operation",
                "yield_qty",
                "docstatus",
                "creation",
            ],
        )
        meta_map = {row.name: row for row in rows}
        missing_names = [name for name in unique_names if name not in meta_map]
        sorted_existing = sorted(
            rows,
            key=lambda r: (r.creation, r.name),
            reverse=True,
        )

        cascade_parent_map: dict[str, str] = {}
        cancelled: list[dict] = []
        cascade_cancelled: list[dict] = []
        failed: list[dict] = [
            {
                "confirmation": name,
                "work_order": None,
                "operation": None,
                "yield_qty": 0.0,
                "error": _("Üretim teyidi bulunamadı: {0}").format(name),
            }
            for name in missing_names
        ]
        affected_work_orders: set[str] = set()

        for meta in sorted_existing:
            conf_name = meta.name
            if conf_name in cascade_parent_map:
                if meta.work_order:
                    affected_work_orders.add(meta.work_order)
                cascade_cancelled.append(
                    {
                        "confirmation": conf_name,
                        "work_order": meta.work_order,
                        "operation": meta.operation,
                        "yield_qty": flt(meta.yield_qty or 0),
                        "cancelled_by": cascade_parent_map[conf_name],
                    }
                )
                continue

            _process_single_bulk_cancellation(
                meta=meta,
                user=user,
                cascade_parent_map=cascade_parent_map,
                cancelled=cancelled,
                failed=failed,
                affected_work_orders=affected_work_orders,
            )

        return {
            "success": len(failed) == 0,
            "partial": len(failed) > 0
            and (len(cancelled) > 0 or len(cascade_cancelled) > 0),
            "total_requested": len(unique_names),
            "cancelled_count": len(cancelled),
            "cascade_cancelled_count": len(cascade_cancelled),
            "failed_count": len(failed),
            "cancelled": cancelled,
            "cascade_cancelled": cascade_cancelled,
            "failed": failed,
            "affected_work_orders": sorted(affected_work_orders),
        }


@frappe.whitelist()
def cancel_confirmation(confirmation_name: str, user: str | None = None) -> dict:
    """Whitelisted endpoint and function alias for CORS production confirmation cancellation."""
    return ReversalService.cancel_confirmation(
        confirmation_name=confirmation_name, user=user
    )


@frappe.whitelist()
def bulk_cancel_confirmations(
    confirmation_names: list[str] | str, user: str | None = None
) -> dict:
    """Whitelisted endpoint and function alias for bulk CORS confirmation cancellation."""
    return ReversalService.bulk_cancel_confirmations(
        confirmation_names=confirmation_names, user=user
    )


def _normalize_confirmation_names(confirmation_names: list[str] | str) -> list[str]:
    """Parse, strip, and deduplicate confirmation names while preserving input order."""
    parsed = confirmation_names
    if isinstance(parsed, str):
        try:
            parsed = frappe.parse_json(parsed)
        except (ValueError, TypeError):
            parsed = None

    if not isinstance(parsed, (list, tuple)):
        frappe.throw(
            _("İptal edilecek en az bir üretim teyidi seçilmelidir."),
            frappe.ValidationError,
        )

    unique_names: list[str] = []
    seen: set[str] = set()
    for raw in parsed:
        name = str(raw).strip() if raw is not None else ""
        if name and name not in seen:
            seen.add(name)
            unique_names.append(name)

    if not unique_names:
        frappe.throw(
            _("İptal edilecek en az bir üretim teyidi seçilmelidir."),
            frappe.ValidationError,
        )

    return unique_names


def _process_single_bulk_cancellation(
    meta,
    user: str | None,
    cascade_parent_map: dict[str, str],
    cancelled: list[dict],
    failed: list[dict],
    affected_work_orders: set[str],
) -> None:
    """Execute single confirmation reversal and record outcome without aborting batch."""
    conf_name = meta.name
    try:
        res = ReversalService.cancel_confirmation(conf_name, user=user)
    except Exception as exc:  # noqa: BLE001
        frappe.clear_messages()
        err_msg = str(exc).strip() or _("Üretim teyidi iptal edilemedi.")
        failed.append(
            {
                "confirmation": conf_name,
                "work_order": meta.work_order,
                "operation": meta.operation,
                "yield_qty": flt(meta.yield_qty or 0),
                "error": err_msg,
            }
        )
        return

    cancelled_catchups = res.get("cancelled_catchup_confirmations") or []
    for c_name in cancelled_catchups:
        cascade_parent_map.setdefault(c_name, conf_name)
    if meta.work_order:
        affected_work_orders.add(meta.work_order)

    cancelled.append(
        {
            "confirmation": conf_name,
            "work_order": meta.work_order,
            "operation": meta.operation,
            "yield_qty": flt(meta.yield_qty or 0),
            "cancelled_stock_entries": res.get("cancelled_stock_entries") or [],
            "cancelled_catchup_confirmations": cancelled_catchups,
        }
    )


def _check_permission(user: str | None = None) -> None:
    if not can_cancel_confirmations(user=user):
        frappe.throw(
            _("Üretim teyidini iptal etme yetkiniz bulunmamaktadır."),
            frappe.PermissionError,
        )


def _cancel_linked_stock_entries(conf_doc) -> list[str]:
    stock_entries_to_cancel: list[str] = []

    # Direct reference on confirmation document
    if (
        conf_doc.stock_entry
        and frappe.db.exists("Stock Entry", conf_doc.stock_entry)
        and frappe.db.get_value("Stock Entry", conf_doc.stock_entry, "docstatus") == 1
    ):
        stock_entries_to_cancel.append(conf_doc.stock_entry)

    # Reference via custom_confirmation column if present
    if frappe.db.has_column("Stock Entry", "custom_confirmation"):
        custom_entries = frappe.get_all(
            "Stock Entry",
            filters={"custom_confirmation": conf_doc.name, "docstatus": 1},
            pluck="name",
        )
        for se_name in custom_entries:
            if se_name not in stock_entries_to_cancel:
                stock_entries_to_cancel.append(se_name)

    # Reference via remarks containing confirmation name
    remarks_entries = frappe.get_all(
        "Stock Entry",
        filters={"remarks": ["like", f"%{conf_doc.name}%"], "docstatus": 1},
        pluck="name",
    )
    for se_name in remarks_entries:
        if se_name not in stock_entries_to_cancel:
            stock_entries_to_cancel.append(se_name)

    se_docs: list = []
    for se_name in stock_entries_to_cancel:
        se = frappe.get_doc("Stock Entry", se_name)
        if se.docstatus == 1:
            se_docs.append(se)

    # Cancel Manufacture entries first so finished goods / WO status rollback precedes material reversals
    se_docs.sort(key=lambda d: 0 if d.purpose == "Manufacture" else 1)

    cancelled: list[str] = []
    for se in se_docs:
        se.flags.ignore_permissions = True
        se.flags.ignore_links = True
        se.cancel()
        cancelled.append(se.name)

    return cancelled


def _cancel_catchup_confirmations(conf_doc, cancelled_stock_entries: list[str]) -> list:
    """Find and cancel any preceding operation catchup confirmations associated with this confirmation."""
    wo_name = conf_doc.work_order
    if not wo_name:
        return []

    catchup_names: set[str] = set()

    # 1. By milestone_confirmation link if column exists
    if frappe.db.has_column("KTA Production Confirmation", "milestone_confirmation"):
        linked = frappe.get_all(
            "KTA Production Confirmation",
            filters={
                "work_order": wo_name,
                "milestone_confirmation": conf_doc.name,
                "docstatus": 1,
            },
            pluck="name",
        )
        for name in linked:
            if name != conf_doc.name:
                catchup_names.add(name)

    # 2. By stock_entry in cancelled_stock_entries (e.g. shared consumption stock entry)
    if cancelled_stock_entries:
        se_linked = frappe.get_all(
            "KTA Production Confirmation",
            filters={
                "work_order": wo_name,
                "stock_entry": ["in", cancelled_stock_entries],
                "docstatus": 1,
            },
            pluck="name",
        )
        for name in se_linked:
            if name != conf_doc.name:
                catchup_names.add(name)

    cancelled_docs = []
    for c_name in catchup_names:
        c_doc = frappe.get_doc("KTA Production Confirmation", c_name)
        if c_doc.docstatus == 1:
            if (
                c_doc.stock_entry
                and frappe.db.exists("Stock Entry", c_doc.stock_entry)
                and frappe.db.get_value("Stock Entry", c_doc.stock_entry, "docstatus")
                == 1
            ):
                se = frappe.get_doc("Stock Entry", c_doc.stock_entry)
                se.flags.ignore_permissions = True
                se.flags.ignore_links = True
                se.cancel()
                if c_doc.stock_entry not in cancelled_stock_entries:
                    cancelled_stock_entries.append(c_doc.stock_entry)

            c_doc.flags.ignore_permissions = True
            c_doc.flags.ignore_links = True
            c_doc.cancel()
            cancelled_docs.append(c_doc)

    return cancelled_docs


def _rollback_job_card(
    job_card_name: str | None,
    wo_name: str,
    operation: str,
    yield_qty: float,
) -> None:
    if not job_card_name and wo_name and operation:
        job_card_name = frappe.db.get_value(
            "Job Card",
            {"work_order": wo_name, "operation": operation},
            "name",
        )

    if not job_card_name or not frappe.db.exists("Job Card", job_card_name):
        return

    jc_docstatus = frappe.db.get_value("Job Card", job_card_name, "docstatus")
    if jc_docstatus != 0:
        return

    if wo_name and operation:
        op_qtys = ConfirmationService.get_operation_quantities(wo_name, operation)
        target_qty = flt(op_qtys["completed_qty"])
        effective_final = bool(op_qtys.get("has_final_confirmation"))
    else:
        current_qty = flt(
            frappe.db.get_value("Job Card", job_card_name, "total_completed_qty")
        )
        target_qty = max(0.0, current_qty - flt(yield_qty))
        effective_final = False

    from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import (
        redistribute_job_card_time_logs,
    )

    redistribute_job_card_time_logs(job_card_name, target_qty, is_final=effective_final)


def _rollback_work_order_progress(
    wo, operation: str, yield_qty: float, wo_produced_before: float
) -> None:
    wo_qty = flt(wo.qty)

    # 1. Rollback operation completed quantity and status using single source of truth
    op_qtys = ConfirmationService.get_operation_quantities(wo, operation)
    for op in wo.get("operations") or []:
        if op.operation == operation:
            op_vals = {
                "completed_qty": op_qtys["completed_qty"],
                "status": op_qtys["status"],
            }
            frappe.db.set_value("Work Order Operation", op.name, op_vals)
            op.completed_qty = op_qtys["completed_qty"]
            op.status = op_qtys["status"]
            break

    # 2. Rollback milestone / finished goods progress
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

    wo_produced_after = flt(frappe.db.get_value("Work Order", wo.name, "produced_qty"))
    new_produced = wo_produced_after
    if is_milestone and wo_produced_after == wo_produced_before:
        # Stock Entry cancellation did not decrement produced_qty directly
        new_produced = max(0.0, wo_produced_before - yield_qty)
        frappe.db.set_value("Work Order", wo.name, "produced_qty", new_produced)

    wo_status = frappe.db.get_value("Work Order", wo.name, "status")
    if hasattr(wo, "get_status") and wo_status not in (
        "Closed",
        "Stopped",
        "Cancelled",
    ):
        wo.produced_qty = new_produced
        target_status = wo.get_status(wo_status)
        if (
            isinstance(target_status, str)
            and target_status
            and target_status != wo_status
        ):
            frappe.db.set_value("Work Order", wo.name, "status", target_status)
    elif (
        is_milestone
        and wo_status == "Completed"
        and (not wo_qty or new_produced < wo_qty)
    ):
        frappe.db.set_value("Work Order", wo.name, "status", "In Process")
