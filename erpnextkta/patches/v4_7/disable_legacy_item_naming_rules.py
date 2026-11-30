import frappe

LEGACY_ITEM_RULE_KEYS = {("100", 5), ("931", 5), ("932", 5)}


def execute():
    """Disable legacy Item Document Naming Rules superseded by KTAItem.autoname()."""
    rules = frappe.get_all(
        "Document Naming Rule",
        filters={"document_type": "Item", "disabled": 0},
        fields=["name", "prefix", "prefix_digits"],
    )
    disabled_any = False
    for rule in rules:
        if (rule.prefix, int(rule.prefix_digits or 0)) in LEGACY_ITEM_RULE_KEYS:
            frappe.db.set_value("Document Naming Rule", rule.name, "disabled", 1)
            disabled_any = True

    if disabled_any:
        frappe.cache_manager.clear_doctype_map("Document Naming Rule", "Item")
