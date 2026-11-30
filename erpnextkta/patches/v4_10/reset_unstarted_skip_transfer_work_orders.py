import frappe
from frappe.utils import flt

_MANUFACTURING_PURPOSES = (
    "Material Transfer for Manufacture",
    "Manufacture",
    "Material Consumption for Manufacture",
)


def execute():
    """Reset skip_transfer Work Orders erroneously marked In Process back to Not Started."""
    candidates = frappe.get_all(
        "Work Order",
        filters={
            "docstatus": 1,
            "status": "In Process",
            "skip_transfer": 1,
        },
        fields=[
            "name",
            "produced_qty",
            "process_loss_qty",
            "material_transferred_for_manufacturing",
        ],
    )

    has_confirmation_table = frappe.db.table_exists("KTA Production Confirmation")

    for wo in candidates:
        if not _is_unstarted_work_order(wo, has_confirmation_table):
            continue
        frappe.db.set_value(
            "Work Order", wo.name, "status", "Not Started", update_modified=False
        )


def _is_unstarted_work_order(wo, has_confirmation_table):
    if (
        flt(wo.produced_qty) != 0
        or flt(wo.process_loss_qty) != 0
        or flt(wo.material_transferred_for_manufacturing) != 0
    ):
        return False

    if _has_submitted_manufacturing_stock_entry(wo.name):
        return False

    if _has_started_job_card(wo.name):
        return False

    return not (has_confirmation_table and _has_submitted_confirmation(wo.name))


def _has_submitted_manufacturing_stock_entry(work_order_name):
    return bool(
        frappe.db.exists(
            "Stock Entry",
            {
                "work_order": work_order_name,
                "docstatus": 1,
                "purpose": ["in", list(_MANUFACTURING_PURPOSES)],
            },
        )
    )


def _has_started_job_card(work_order_name):
    if frappe.db.exists(
        "Job Card",
        {
            "work_order": work_order_name,
            "docstatus": ["<", 2],
            "status": ["in", ["Work In Progress", "Completed"]],
        },
    ):
        return True

    jc_names = frappe.get_all(
        "Job Card",
        filters={"work_order": work_order_name, "docstatus": ["<", 2]},
        pluck="name",
    )
    if not jc_names:
        return False

    return bool(
        frappe.db.exists(
            "Job Card Time Log",
            {
                "parent": ["in", jc_names],
                "parenttype": "Job Card",
                "from_time": ["is", "set"],
            },
        )
    )


def _has_submitted_confirmation(work_order_name):
    return bool(
        frappe.db.exists(
            "KTA Production Confirmation",
            {"work_order": work_order_name, "docstatus": 1},
        )
    )
