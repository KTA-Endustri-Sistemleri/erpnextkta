import frappe
from frappe.model.document import Document
from frappe.utils import cint

CACHE_KEY = "qr_scanner:client_settings"


class QRScanSettings(Document):
    def on_update(self):
        # Clear cached client settings when QR Scan Settings is updated
        try:
            frappe.cache().delete_value(CACHE_KEY)
        except Exception as exc:  # noqa: BLE001
            frappe.logger("qr_scanner").warning(
                f"QR Scan Settings cache clear failed on update: {exc}"
            )


def get_cached_settings():
    """Cache QR Scan Settings for 60 seconds."""
    cache = frappe.cache()
    data = cache.get_value(CACHE_KEY)
    if not data:
        doc = frappe.get_single("QR Scan Settings").as_dict()
        raw_window = doc.get("consecutive_window_sec")
        raw_expected_len = doc.get("expected_qr_length")
        safe = {
            "success_toast_ms": cint(doc.get("success_toast_ms") or 1500),
            "beep_enabled": 1 if cint(doc.get("beep_enabled")) else 0,
            "vibrate_enabled": 1 if cint(doc.get("vibrate_enabled")) else 0,
            "debounce_ms": cint(doc.get("debounce_ms") or 800),
            "autofocus_back": 1 if cint(doc.get("autofocus_back")) else 0,
            "silence_ms": cint(doc.get("silence_ms") or 120),
            "lock_on_duplicate": 1 if cint(doc.get("lock_on_duplicate")) else 0,
            "consecutive_window_sec": (
                cint(raw_window) if raw_window not in (None, "") else 60
            ),
            "loading_enabled": 1 if cint(doc.get("loading_enabled")) else 0,
            "ui_cooldown_ms": cint(doc.get("ui_cooldown_ms") or 1000),
            "expected_qr_length": (
                cint(raw_expected_len) if raw_expected_len not in (None, "") else 33
            ),
        }
        cache.set_value(CACHE_KEY, safe, expires_in_sec=60)
        data = safe
    return data


def settings_on_update(doc=None, method=None):
    try:
        frappe.cache().delete_value(CACHE_KEY)
    except Exception as exc:  # noqa: BLE001
        frappe.logger("qr_scanner").warning(
            f"QR Scan Settings cache clear failed in hook: {exc}"
        )
