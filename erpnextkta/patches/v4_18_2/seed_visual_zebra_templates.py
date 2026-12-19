import json
from pathlib import Path

import frappe

TEMPLATES_JSON_PATH = Path(__file__).with_name("visual_zebra_templates.json")


def execute() -> None:
    """Seed Visual KTA Zebra Templates idempotently without overwriting live edits."""
    if not frappe.db.exists("DocType", "KTA Zebra Templates"):
        return

    if not frappe.db.has_column("KTA Zebra Templates", "layout_json"):
        raise RuntimeError(
            "KTA Zebra Templates visual fields are missing; "
            "deploy and migrate kta_system_utils before erpnextkta."
        )

    records = json.loads(TEMPLATES_JSON_PATH.read_text(encoding="utf-8"))
    for item in records:
        name = item["doctype_name"]
        if frappe.db.exists("KTA Zebra Templates", name):
            continue

        doc = frappe.get_doc(
            {
                "doctype": "KTA Zebra Templates",
                "doctype_name": name,
                "editor_mode": item["editor_mode"],
                "primary_doctype": item.get("primary_doctype"),
                "label_width_mm": item["label_width_mm"],
                "label_height_mm": item["label_height_mm"],
                "dpi": item["dpi"],
                "print_darkness": item.get("print_darkness"),
                "print_speed": item.get("print_speed"),
                "layout_json": json.dumps(item["layout_json"], ensure_ascii=False),
                "data_sources_json": json.dumps(
                    item["data_sources_json"], ensure_ascii=False
                ),
            }
        )
        doc.insert(ignore_permissions=True)
