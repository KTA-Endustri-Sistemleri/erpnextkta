import json

import frappe

MODULE_NAME = "QR Scanner"
LEGACY_APP_NAME = "qr_scanner"
TARGET_APP_NAME = "erpnextkta"
GLOBAL_DEFAULT_PARENT = "__global"
INSTALLED_APPS_KEY = "installed_apps"


def _transfer_module_def_ownership() -> None:
    if not frappe.db.table_exists("Module Def"):
        return

    frappe.db.sql(
        """
        UPDATE `tabModule Def`
        SET app_name = %s
        WHERE name = %s
          AND IFNULL(app_name, '') != %s
        """,
        (TARGET_APP_NAME, MODULE_NAME, TARGET_APP_NAME),
    )


def _delete_legacy_installed_application() -> None:
    if not frappe.db.table_exists("Installed Application"):
        return

    frappe.db.sql(
        """
        DELETE FROM `tabInstalled Application`
        WHERE app_name = %s
        """,
        (LEGACY_APP_NAME,),
    )


def _prune_installed_apps_default_value() -> None:
    if not frappe.db.table_exists("DefaultValue"):
        return

    rows = frappe.db.sql(
        """
        SELECT defvalue
        FROM `tabDefaultValue`
        WHERE parent = %s
          AND defkey = %s
        """,
        (GLOBAL_DEFAULT_PARENT, INSTALLED_APPS_KEY),
    )
    if not rows:
        return

    raw_value = rows[0][0]
    if not raw_value:
        return

    try:
        installed_apps = json.loads(raw_value)
    except (TypeError, ValueError):
        return

    if not isinstance(installed_apps, list) or LEGACY_APP_NAME not in installed_apps:
        return

    pruned_apps = [app for app in installed_apps if app != LEGACY_APP_NAME]
    frappe.db.sql(
        """
        UPDATE `tabDefaultValue`
        SET defvalue = %s
        WHERE parent = %s
          AND defkey = %s
        """,
        (json.dumps(pruned_apps), GLOBAL_DEFAULT_PARENT, INSTALLED_APPS_KEY),
    )
    try:
        cache = frappe.cache()
        cache.delete_value(INSTALLED_APPS_KEY)
        if hasattr(cache, "hdel"):
            cache.hdel("defaults", GLOBAL_DEFAULT_PARENT)
    except Exception as exc:  # noqa: BLE001
        frappe.logger("qr_scanner").warning(
            f"transfer_qr_scanner_module_ownership: cache clear skipped: {exc}"
        )


def execute() -> None:
    """Transfer QR Scanner Module Def ownership to erpnextkta without uninstalling data."""
    _transfer_module_def_ownership()
    _delete_legacy_installed_application()
    _prune_installed_apps_default_value()
    if not getattr(getattr(frappe, "flags", None), "in_test", False):
        frappe.db.commit()
