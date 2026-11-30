import frappe


def update_work_order_status(doc, method=None):
    """Set the linked Work Order status to In Process when a Job Card has started."""
    if not doc.get("work_order") or doc.get("docstatus") == 2:
        return

    has_started = any(row.get("from_time") for row in (doc.get("time_logs") or []))
    if not has_started:
        return

    wo = frappe.db.get_value(
        "Work Order",
        doc.work_order,
        ["docstatus", "status"],
        as_dict=True,
    )
    if not wo:
        return

    if wo.docstatus == 1 and wo.status == "Not Started":
        frappe.db.set_value("Work Order", doc.work_order, "status", "In Process")
