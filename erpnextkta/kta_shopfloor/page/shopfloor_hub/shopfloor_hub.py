# Copyright (c) 2026, KTA and Contributors
# See license.txt

import frappe
from frappe import _

from erpnextkta.kta_shopfloor.services.wip_valuation_service import (
    can_view_wip_valuation_report,
)


def get_context(context):
    if not (
        frappe.has_permission("Work Order", "read") or can_view_wip_valuation_report()
    ):
        frappe.throw(
            _("Bu sayfaya erişim yetkiniz bulunmamaktadır."),
            frappe.PermissionError,
        )
