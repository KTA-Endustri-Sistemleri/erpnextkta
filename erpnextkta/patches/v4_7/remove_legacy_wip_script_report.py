from __future__ import annotations

import frappe

REPORT_NAME = "KTA WIP Valuation Report"


def _delete_prepared_reports() -> None:
    """Delete Prepared Report records linked to the legacy WIP script report."""
    if not frappe.db.exists("DocType", "Prepared Report"):
        return

    if frappe.db.has_column("Prepared Report", "report_name"):
        frappe.db.delete("Prepared Report", {"report_name": REPORT_NAME})

    if frappe.db.has_column("Prepared Report", "ref_report_doctype"):
        frappe.db.delete("Prepared Report", {"ref_report_doctype": REPORT_NAME})


def _delete_custom_roles() -> None:
    """Delete Custom Role records linked to the legacy WIP script report."""
    if frappe.db.exists("DocType", "Custom Role") and frappe.db.has_column(
        "Custom Role", "report"
    ):
        frappe.db.delete("Custom Role", {"report": REPORT_NAME})


def execute() -> None:
    """Idempotently remove legacy Desk Script Report 'KTA WIP Valuation Report'."""
    _delete_prepared_reports()
    _delete_custom_roles()

    if frappe.db.exists("Report", REPORT_NAME):
        frappe.delete_doc("Report", REPORT_NAME, ignore_permissions=True, force=True)
