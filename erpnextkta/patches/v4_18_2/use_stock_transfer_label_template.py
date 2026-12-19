import frappe

TEMPLATE_NAME = "Stock Transfer"
LEGACY_TEMPLATE_NAME = "Depo Giriş Etiketi"
TARGET_STOCK_ENTRY_TYPES = (
    "Return from Production Supply",
    "Package Split",
    "Package Merge",
)


def execute() -> None:
    """Point existing printable Repack/Return Stock Entry Types to the Stock Transfer template."""
    if not frappe.db.exists("KTA Zebra Templates", TEMPLATE_NAME):
        return

    for se_type in TARGET_STOCK_ENTRY_TYPES:
        if not frappe.db.exists("Stock Entry Type", se_type):
            continue
        current = frappe.db.get_value(
            "Stock Entry Type", se_type, "custom_etiket_sablonu"
        )
        if current == LEGACY_TEMPLATE_NAME:
            frappe.db.set_value(
                "Stock Entry Type",
                se_type,
                "custom_etiket_sablonu",
                TEMPLATE_NAME,
            )
