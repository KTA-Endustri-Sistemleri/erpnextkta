from pathlib import Path

import frappe

no_cache = 1
sitemap = 0


def get_context(context):
    context.base_template = None
    manifest_path = Path(
        frappe.get_app_path("erpnextkta", "public", "pda-hub", "manifest.webmanifest")
    )
    context.manifest_json = manifest_path.read_text(encoding="utf-8")
    return context
