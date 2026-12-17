import os

import frappe
from frappe.modules.import_file import import_file_by_path

from erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings import CACHE_KEY


def _reload_all():
    targets = [
        ("page", "qr_scanner"),
        ("page", "qr_scanner_locked_users"),
        ("doctype", "qr_scan_record"),
        ("doctype", "qr_scan_settings"),
        ("doctype", "qr_scan_lock_log"),
    ]
    for doctype, name in targets:
        try:
            frappe.reload_doc("qr_scanner", doctype, name)
        except Exception:  # noqa: BLE001
            frappe.log_error(
                frappe.get_traceback(),
                f"QR Scanner: reload {doctype} {name} failed",
            )


def _ensure_roles():
    """Create QR Scanner User and QR Scanner Manager roles if absent."""
    required = ["QR Scanner User", "QR Scanner Manager"]
    for role in required:
        if not frappe.db.exists("Role", role):
            doc = frappe.get_doc(
                {"doctype": "Role", "role_name": role, "desk_access": 1}
            )
            doc.insert(ignore_permissions=True)
    frappe.db.commit()


def _ensure_unique_index():
    """Ensure DB-level UNIQUE Property Setter on QR Scan Record.qr_code."""
    try:
        from frappe.custom.doctype.property_setter.property_setter import (
            make_property_setter,
        )

        make_property_setter("QR Scan Record", "qr_code", "unique", "1", "Check")
    except Exception:  # noqa: BLE001
        frappe.log_error(
            frappe.get_traceback(), "QR Scanner: DB UNIQUE index setup failed"
        )


def _ensure_settings_defaults():
    """Populate missing or empty QR Scan Settings defaults idempotently."""
    try:
        doc = frappe.get_single("QR Scan Settings")
        defaults = {
            "success_toast_ms": 1500,
            "beep_enabled": 1,
            "vibrate_enabled": 1,
            "debounce_ms": 800,
            "autofocus_back": 1,
            "silence_ms": 120,
            "lock_on_duplicate": 1,
            "consecutive_window_sec": 60,
            "loading_enabled": 1,
            "ui_cooldown_ms": 1000,
            "expected_qr_length": 33,
        }
        existing_fields = {
            field: value
            for field, value in frappe.db.sql(
                "SELECT field, value FROM `tabSingles` WHERE doctype=%s",
                ("QR Scan Settings",),
            )
        }
        dirty = False
        for k, v in defaults.items():
            if k not in existing_fields or existing_fields[k] in (None, ""):
                doc.set(k, v)
                dirty = True
        if dirty:
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            frappe.cache().delete_value(CACHE_KEY)
    except Exception:  # noqa: BLE001
        frappe.log_error(
            frappe.get_traceback(), "QR Scanner: ensure settings defaults failed"
        )


def _import_workspace_json():
    """Import shipped QR Scanner workspace JSON idempotently."""
    try:
        path = frappe.get_app_path(
            "erpnextkta", "qr_scanner", "workspace", "qr_scanner", "qr_scanner.json"
        )
        if os.path.exists(path):
            import_file_by_path(
                path,
                ignore_version=True,
                reset_permissions=False,
                for_sync=True,
            )
            frappe.db.commit()
    except Exception:  # noqa: BLE001
        frappe.log_error(
            frappe.get_traceback(), "QR Scanner: import workspace json failed"
        )


def setup():
    """Run idempotent setup for the QR Scanner module (invoked by after_migrate)."""
    _reload_all()
    _ensure_roles()
    _ensure_unique_index()
    _ensure_settings_defaults()
    _import_workspace_json()
