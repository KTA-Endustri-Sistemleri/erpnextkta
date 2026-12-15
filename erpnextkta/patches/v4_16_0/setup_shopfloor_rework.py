import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

REWORK_WORKSTATION = "50-0000 Rework / Tamir İstasyonu"
REWORK_OPERATION = "REWORK"
DEFAULT_REWORK_OPERATION_TIME_MINS = 15
REWORK_NAMING_SERIES = "RWK-WO-.YYYY.-"
WORK_ORDER_NAMING_SERIES_OPTIONS = "MFG-WO-.YYYY.-\nRWK-WO-.YYYY.-"

REWORK_STOCK_ENTRY_TYPES = [
    {
        "name": "Rework Material Consumption",
        "purpose": "Material Consumption for Manufacture",
        "is_standard": 0,
        "custom_etiket_basilabilir": 0,
        "custom_etiket_sablonu": None,
    },
    {
        "name": "Rework Material Issue",
        "purpose": "Material Issue",
        "is_standard": 0,
        "custom_etiket_basilabilir": 0,
        "custom_etiket_sablonu": None,
    },
    {
        "name": "Rework Manufacture",
        "purpose": "Manufacture",
        "is_standard": 0,
        "custom_etiket_basilabilir": 1,
        "custom_etiket_sablonu": "İş Emri Etiketi",
    },
]


def get_rework_custom_fields() -> dict[str, list[dict]]:
    """Return Custom Field definitions for Company, Work Order, Work Order Item, and Stock Entry."""
    return {
        "Company": [
            {
                "fieldname": "custom_rework_expense_account",
                "label": "Rework Expense Account",
                "fieldtype": "Link",
                "options": "Account",
                "insert_after": "custom_wip_consumption_account",
                "module": "erpnextkta",
                "description": (
                    "Non-Stock expense account (710/730) used for Quality Defect "
                    "rework material issues and fallback for Operational Shortage."
                ),
            },
            {
                "fieldname": "custom_rework_shortage_account",
                "label": "Rework Shortage Account",
                "fieldtype": "Link",
                "options": "Account",
                "insert_after": "custom_rework_expense_account",
                "module": "erpnextkta",
                "description": (
                    "Optional non-Stock expense account (710/730) used for "
                    "Operational Shortage / Missing Component rework material issues."
                ),
            },
        ],
        "Work Order": [
            {
                "fieldname": "custom_is_rework",
                "label": "Is Rework",
                "fieldtype": "Check",
                "default": "0",
                "read_only": 0,
                "read_only_depends_on": "eval:!doc.__islocal",
                "insert_after": "project",
                "module": "erpnextkta",
            },
            {
                "fieldname": "custom_rework_scope",
                "label": "Rework Scope",
                "fieldtype": "Select",
                "options": "\nFinished Good\nIn-Process (WIP)",
                "depends_on": "eval:doc.custom_is_rework",
                "mandatory_depends_on": "eval:doc.custom_is_rework",
                "insert_after": "custom_is_rework",
                "module": "erpnextkta",
            },
            {
                "fieldname": "custom_rework_reason",
                "label": "Rework Reason",
                "fieldtype": "Select",
                "options": (
                    "\nCustomer / ECO Revision"
                    "\nQuality Defect / Repair"
                    "\nOperational Shortage / Missing Component"
                ),
                "depends_on": "eval:doc.custom_is_rework",
                "mandatory_depends_on": "eval:doc.custom_is_rework",
                "insert_after": "custom_rework_scope",
                "module": "erpnextkta",
            },
            {
                "fieldname": "custom_non_conformance",
                "label": "Non Conformance",
                "fieldtype": "Link",
                "options": "Non Conformance",
                "depends_on": "eval:doc.custom_is_rework",
                "mandatory_depends_on": (
                    "eval:doc.custom_is_rework && "
                    "doc.custom_rework_reason == 'Quality Defect / Repair'"
                ),
                "insert_after": "custom_rework_reason",
                "module": "erpnextkta",
            },
            {
                "fieldname": "custom_parent_work_order",
                "label": "Parent Work Order",
                "fieldtype": "Link",
                "options": "Work Order",
                "depends_on": (
                    "eval:doc.custom_is_rework && "
                    "doc.custom_rework_scope == 'In-Process (WIP)'"
                ),
                "mandatory_depends_on": (
                    "eval:doc.custom_is_rework && "
                    "doc.custom_rework_scope == 'In-Process (WIP)'"
                ),
                "insert_after": "custom_non_conformance",
                "module": "erpnextkta",
            },
            {
                "fieldname": "custom_rework_source_warehouse",
                "label": "Rework Source Warehouse",
                "fieldtype": "Link",
                "options": "Warehouse",
                "depends_on": (
                    "eval:doc.custom_is_rework && "
                    "doc.custom_rework_scope == 'Finished Good'"
                ),
                "mandatory_depends_on": (
                    "eval:doc.custom_is_rework && "
                    "doc.custom_rework_scope == 'Finished Good'"
                ),
                "insert_after": "custom_parent_work_order",
                "module": "erpnextkta",
            },
            {
                "fieldname": "custom_rework_source_batch",
                "label": "Rework Source Batch",
                "fieldtype": "Link",
                "options": "Batch",
                "depends_on": (
                    "eval:doc.custom_is_rework && "
                    "doc.custom_rework_scope == 'Finished Good'"
                ),
                "insert_after": "custom_rework_source_warehouse",
                "module": "erpnextkta",
            },
        ],
        "Work Order Item": [
            {
                "fieldname": "custom_is_rework_base_item",
                "label": "Is Rework Base Item",
                "fieldtype": "Check",
                "default": "0",
                "insert_after": "include_item_in_manufacturing",
                "module": "erpnextkta",
            },
            {
                "fieldname": "custom_source_batch",
                "label": "Source Batch",
                "fieldtype": "Link",
                "options": "Batch",
                "insert_after": "custom_is_rework_base_item",
                "module": "erpnextkta",
            },
        ],
        "Stock Entry": [
            {
                "fieldname": "custom_rework_work_order",
                "label": "Rework Work Order",
                "fieldtype": "Link",
                "options": "Work Order",
                "read_only": 1,
                "insert_after": "work_order",
                "module": "erpnextkta",
            },
        ],
    }


def ensure_rework_custom_fields() -> None:
    """Idempotently create or update all shopfloor rework custom fields."""
    custom_fields = get_rework_custom_fields()
    create_custom_fields(custom_fields, ignore_validate=True)
    for doctype in custom_fields:
        frappe.clear_cache(doctype=doctype)


def ensure_work_order_naming_series() -> None:
    """Idempotently ensure RWK-WO-.YYYY.- is present in Work Order naming_series options."""
    ps_name = "Work Order-naming_series-options"
    existing = frappe.db.get_value("Property Setter", ps_name, "value")
    if existing:
        lines = [line.strip() for line in existing.splitlines() if line.strip()]
        if REWORK_NAMING_SERIES in lines:
            return
        lines.append(REWORK_NAMING_SERIES)
        target_value = "\n".join(lines)
        frappe.db.set_value("Property Setter", ps_name, "value", target_value)
    else:
        frappe.make_property_setter(
            "Work Order",
            "naming_series",
            "options",
            WORK_ORDER_NAMING_SERIES_OPTIONS,
            "Text",
            validate_fields_for_doctype=False,
        )

    frappe.clear_cache(doctype="Work Order")


def ensure_rework_workstation_and_operation() -> None:
    """Idempotently create the 50-0000 Rework Workstation and REWORK Operation."""
    if not frappe.db.exists("Workstation", REWORK_WORKSTATION):
        frappe.get_doc(
            {
                "doctype": "Workstation",
                "workstation_name": REWORK_WORKSTATION,
                "production_capacity": 1,
            }
        ).insert(ignore_permissions=True)

    if not frappe.db.exists("Operation", REWORK_OPERATION):
        frappe.get_doc(
            {
                "doctype": "Operation",
                "name": REWORK_OPERATION,
                "workstation": REWORK_WORKSTATION,
            }
        ).insert(ignore_permissions=True)
    else:
        current_ws = frappe.db.get_value("Operation", REWORK_OPERATION, "workstation")
        if current_ws != REWORK_WORKSTATION:
            frappe.db.set_value(
                "Operation", REWORK_OPERATION, "workstation", REWORK_WORKSTATION
            )


def ensure_rework_stock_entry_types() -> None:
    """Idempotently create or normalize the 3 shopfloor rework Stock Entry Types."""
    has_label_flag = frappe.db.has_column(
        "Stock Entry Type", "custom_etiket_basilabilir"
    )
    has_label_template = frappe.db.has_column(
        "Stock Entry Type", "custom_etiket_sablonu"
    )

    for cfg in REWORK_STOCK_ENTRY_TYPES:
        name = cfg["name"]
        values = {
            "purpose": cfg["purpose"],
            "is_standard": cfg["is_standard"],
        }
        if has_label_flag:
            values["custom_etiket_basilabilir"] = cfg["custom_etiket_basilabilir"]
        if has_label_template:
            values["custom_etiket_sablonu"] = cfg["custom_etiket_sablonu"]

        if not frappe.db.exists("Stock Entry Type", name):
            frappe.get_doc(
                {"doctype": "Stock Entry Type", "name": name, **values}
            ).insert(ignore_permissions=True)
        else:
            frappe.db.set_value("Stock Entry Type", name, values)


def execute() -> None:
    """Run idempotent shopfloor rework schema and master data setup."""
    ensure_rework_custom_fields()
    ensure_work_order_naming_series()
    ensure_rework_workstation_and_operation()
    ensure_rework_stock_entry_types()
