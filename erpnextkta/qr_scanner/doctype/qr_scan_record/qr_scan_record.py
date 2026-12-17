import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from erpnextkta.kta_calisma_karti.api_impl import qr_sync
from erpnextkta.qr_scanner.api import MANAGER_ROLES, _has_any_role


class QRScanRecord(Document):
    def _is_setting_rejected_status(self) -> bool:
        if self.get("status") != "Rejected":
            return False

        is_new_fn = getattr(self, "is_new", None)
        if callable(is_new_fn) and is_new_fn():
            return True
        if self.get("__islocal") or getattr(
            getattr(self, "flags", None), "in_insert", False
        ):
            return True

        before = (
            self.get_doc_before_save() if hasattr(self, "get_doc_before_save") else None
        )
        if before is not None:
            prev_status = (
                before.get("status")
                if hasattr(before, "get")
                else getattr(before, "status", None)
            )
            return prev_status != "Rejected"

        docname = self.get("name")
        if not docname:
            return True

        prev_status = frappe.db.get_value("QR Scan Record", docname, "status")
        return prev_status != "Rejected"

    def _warn_if_card_closed(self, res: dict | None) -> None:
        if (res or {}).get("card_closed"):
            frappe.msgprint(
                _(
                    "Linked Work Card {0} is already closed or submitted, so its quantity was not automatically decremented. Please adjust manually if needed."
                ).format(self.get("calisma_karti") or ""),
                indicator="orange",
            )

    def validate(self):
        self.qr_code = (self.get("qr_code") or "").strip()
        if not self.qr_code:
            frappe.throw(_("QR Code is required"))
        if not self.get("qr_sync_status"):
            self.qr_sync_status = "Unlinked"
        if self._is_setting_rejected_status() and not _has_any_role(MANAGER_ROLES):
            frappe.throw(
                _("Only QR Scanner Managers can reject QR Scan Records."),
                frappe.PermissionError,
            )

    def on_update(self):
        if self.get("status") == "Rejected" and self.get("qr_sync_status") == "Synced":
            res = qr_sync.reverse_qr_scan_from_card(self, action="rejected")
            self.db_set(
                {
                    "qr_sync_status": "Reversed",
                    "reversed_by": frappe.session.user,
                    "reversed_at": now_datetime(),
                },
                update_modified=False,
            )
            self._warn_if_card_closed(res)

    def on_trash(self):
        if not _has_any_role(MANAGER_ROLES):
            frappe.throw(
                _("Only QR Scanner Managers can delete QR Scan Records."),
                frappe.PermissionError,
            )

        if self.get("qr_sync_status") == "Synced":
            res = qr_sync.reverse_qr_scan_from_card(self, action="deleted")
            self._warn_if_card_closed(res)
