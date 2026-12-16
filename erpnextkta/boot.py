from __future__ import annotations

import frappe
from frappe.utils import cint

from erpnextkta.kta_calisma_karti.api_impl import _helpers

DEFAULT_ADMIN_ROLES = (
    "System Manager",
    "Quality Manager",
    "Manufacturing Manager",
)
DEFAULT_LIST_REFRESH_SEC = 30
DEFAULT_DETAIL_REFRESH_SEC = 3


def _get_admin_roles() -> list[str]:
    try:
        raw_roles = (
            frappe.db.get_single_value("KTA Calisma Karti Settings", "admin_roles")
            or ""
        )
    except Exception:  # noqa: BLE001
        return list(DEFAULT_ADMIN_ROLES)

    roles = [r.strip() for r in str(raw_roles).split(",") if r.strip()]
    return roles or list(DEFAULT_ADMIN_ROLES)


def _get_can_view_all_cards() -> bool:
    try:
        return bool(_helpers.has_admin_roles())
    except Exception:  # noqa: BLE001
        return False


def _get_my_employee() -> str | None:
    try:
        return _helpers.get_my_employee_or_none() or None
    except Exception:  # noqa: BLE001
        return None


def _get_positive_refresh_seconds(fieldname: str, default: int) -> int:
    try:
        raw = frappe.db.get_single_value("KTA Calisma Karti Settings", fieldname)
    except Exception:  # noqa: BLE001
        return default

    val = cint(raw)
    return val if val > 0 else default


def boot_session(bootinfo):
    bootinfo.kta_admin_roles = _get_admin_roles()
    bootinfo.kta_can_view_all_cards = _get_can_view_all_cards()
    bootinfo.kta_my_employee = _get_my_employee()
    bootinfo.kta_calisma_karti_refresh = {
        "liste_yenileme_araligi_sn": _get_positive_refresh_seconds(
            "liste_yenileme_araligi_sn", DEFAULT_LIST_REFRESH_SEC
        ),
        "detay_yenileme_araligi_sn": _get_positive_refresh_seconds(
            "detay_yenileme_araligi_sn", DEFAULT_DETAIL_REFRESH_SEC
        ),
    }

    try:
        from erpnextkta.kta_mrp.mrp_engine.settings import get_mrp_settings

        mrp_settings = get_mrp_settings()
        bootinfo.kta_mrp_settings = {
            "planning_horizon_days": mrp_settings.planning_horizon_days,
            "backlog_lookback_days": mrp_settings.backlog_lookback_days,
            "default_production_time_days": mrp_settings.default_production_time_days,
            "urgent_shortage_weeks": mrp_settings.urgent_shortage_weeks,
        }
    except Exception:  # noqa: BLE001
        bootinfo.kta_mrp_settings = {
            "planning_horizon_days": 180,
            "backlog_lookback_days": 360,
            "default_production_time_days": 14,
            "urgent_shortage_weeks": 4,
        }
