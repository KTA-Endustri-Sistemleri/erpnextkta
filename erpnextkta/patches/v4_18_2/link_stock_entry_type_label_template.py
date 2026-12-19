import frappe


CUSTOM_FIELD_NAME = "Stock Entry Type-custom_etiket_sablonu"
TARGET_FIELDTYPE = "Link"
TARGET_OPTIONS = "KTA Zebra Templates"


def execute() -> None:
    """Convert Stock Entry Type.custom_etiket_sablonu from Select to Link (KTA Zebra Templates)."""
    if not frappe.db.exists("Custom Field", CUSTOM_FIELD_NAME):
        return

    current = frappe.db.get_value(
        "Custom Field",
        CUSTOM_FIELD_NAME,
        ["fieldtype", "options"],
        as_dict=True,
    )
    if (
        current
        and current.fieldtype == TARGET_FIELDTYPE
        and current.options == TARGET_OPTIONS
    ):
        return

    # Both Select and Link use varchar(140); update metadata directly to bypass
    # CustomizeForm's allow_fieldtype_change guard while preserving existing values.
    frappe.db.set_value(
        "Custom Field",
        CUSTOM_FIELD_NAME,
        {
            "fieldtype": TARGET_FIELDTYPE,
            "options": TARGET_OPTIONS,
        },
        update_modified=True,
    )
    frappe.clear_cache(doctype="Stock Entry Type")
    frappe.db.updatedb("Stock Entry Type")
