"""Shared Rework Work Order filter helpers for MRP engine and reports."""

import frappe
from frappe import _

REWORK_FILTER_ALL = "all"
REWORK_FILTER_STANDARD = "standard"
REWORK_FILTER_REWORK = "rework"

_REWORK_FILTER_ALIASES = {
    "": REWORK_FILTER_ALL,
    "all": REWORK_FILTER_ALL,
    "tümü": REWORK_FILTER_ALL,
    "tumu": REWORK_FILTER_ALL,
    "hepsi": REWORK_FILTER_ALL,
    "standard": REWORK_FILTER_STANDARD,
    "standart": REWORK_FILTER_STANDARD,
    "rework": REWORK_FILTER_REWORK,
    "revizyon": REWORK_FILTER_REWORK,
}

IN_PROCESS_WIP_SCOPE = "In-Process (WIP)"


def _has_work_order_rework_columns() -> bool:
    """Return True when Work Order rework columns exist or DB is absent in unit tests."""
    db = getattr(frappe, "db", None)
    if db is None:
        return True
    return bool(
        db.has_column("Work Order", "custom_is_rework")
        and db.has_column("Work Order", "custom_rework_scope")
    )


def normalize_rework_filter(rework_filter: str | None = None) -> str:
    """Normalize rework filter values across English and Turkish aliases."""
    if rework_filter is None:
        return REWORK_FILTER_ALL
    raw = str(rework_filter).strip().lower()
    if raw in _REWORK_FILTER_ALIASES:
        return _REWORK_FILTER_ALIASES[raw]
    frappe.throw(
        _("Invalid rework filter: {0}").format(rework_filter),
        frappe.ValidationError,
    )


def build_rework_wo_sql_condition(
    rework_filter: str | None = None, alias: str = ""
) -> tuple[str, dict]:
    """Build parameterized SQL condition that always excludes In-Process (WIP) rework WOs."""
    normalized = normalize_rework_filter(rework_filter)
    if not _has_work_order_rework_columns():
        if normalized == REWORK_FILTER_REWORK:
            return "1=0", {}
        return "1=1", {}

    clean_alias = (alias or "").strip().rstrip(".")
    prefix = f"{clean_alias}." if clean_alias else ""
    col_is_rework = f"{prefix}custom_is_rework"
    col_scope = f"{prefix}custom_rework_scope"

    conditions = [
        f"NOT (COALESCE({col_is_rework}, 0) = 1 AND COALESCE({col_scope}, '') = %(rework_wip_scope)s)"
    ]
    params: dict[str, object] = {"rework_wip_scope": IN_PROCESS_WIP_SCOPE}

    if normalized == REWORK_FILTER_STANDARD:
        conditions.append(f"COALESCE({col_is_rework}, 0) = %(rework_is_rework)s")
        params["rework_is_rework"] = 0
    elif normalized == REWORK_FILTER_REWORK:
        conditions.append(f"COALESCE({col_is_rework}, 0) = %(rework_is_rework)s")
        params["rework_is_rework"] = 1

    return " AND ".join(conditions), params


def build_rework_wo_orm_filters(
    rework_filter: str | None = None,
) -> tuple[dict, list | None]:
    """Build Frappe ORM (filters, or_filters) pair matching build_rework_wo_sql_condition."""
    normalized = normalize_rework_filter(rework_filter)
    if not _has_work_order_rework_columns():
        if normalized == REWORK_FILTER_REWORK:
            return {"docstatus": -99}, None
        return {}, None

    if normalized == REWORK_FILTER_STANDARD:
        return {}, [
            ["Work Order", "custom_is_rework", "=", 0],
            ["Work Order", "custom_is_rework", "is", "not set"],
        ]
    if normalized == REWORK_FILTER_REWORK:
        return {
            "custom_is_rework": 1,
            "custom_rework_scope": ["!=", IN_PROCESS_WIP_SCOPE],
        }, None
    return {}, [
        ["Work Order", "custom_is_rework", "=", 0],
        ["Work Order", "custom_is_rework", "is", "not set"],
        ["Work Order", "custom_rework_scope", "!=", IN_PROCESS_WIP_SCOPE],
    ]
