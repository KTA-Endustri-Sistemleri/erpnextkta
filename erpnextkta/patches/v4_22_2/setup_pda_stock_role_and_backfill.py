# Copyright (c) 2026, KTA Endustri Sistemleri and contributors
# For license information, please see license.txt

"""Setup KTA PDA stock role and apply tiered backfill for warehouse/dispatch operators."""

import frappe

from erpnextkta.kta_stock.setup import (
    PDA_ROLE_STOCK_USER,
    setup_pda_roles_and_permissions,
)

_TARGET_DEPARTMENT_NAMES = ("AMBAR", "AMBAR - KTA", "Sevk")
_BACKFILL_SOURCE_ROLES = {"Stock User", "Stock Manager"}
_PURE_PDA_BASELINE_DESK_ROLES = {"Employee", "Stock User"}


def _is_pure_pda_warehouse_operator(current_roles: set[str], desk_roles: set[str]) -> bool:
    """Return True if user only holds baseline warehouse Desk roles (Employee/Stock User)."""
    return "Stock User" in current_roles and (current_roles & desk_roles).issubset(
        _PURE_PDA_BASELINE_DESK_ROLES
    )


def _convert_user_to_pure_pda(user_doc) -> None:
    """Convert a pure warehouse operator to a Website User with PDA and non-Desk roles."""
    if user_doc.role_profile_name:
        user_doc.role_profile_name = None

    remaining_roles = [
        row
        for row in (user_doc.get("roles") or [])
        if row.role not in _PURE_PDA_BASELINE_DESK_ROLES
    ]
    user_doc.set("roles", remaining_roles)

    if not any(row.role == PDA_ROLE_STOCK_USER for row in user_doc.get("roles") or []):
        user_doc.append("roles", {"role": PDA_ROLE_STOCK_USER})

    user_doc.user_type = "Website User"
    user_doc.save(ignore_permissions=True)


def _grant_pda_role_preserving_desk(user_doc) -> None:
    """Grant KTA PDA Stock User role while preserving existing Desk roles and user_type."""
    user_doc.append("roles", {"role": PDA_ROLE_STOCK_USER})
    user_doc.save(ignore_permissions=True)


def backfill_existing_pda_stock_operators() -> int:
    """Apply tiered PDA stock role backfill for active warehouse/dispatch operators.

    Pure warehouse operators (baseline Desk roles only) are converted to Website Users
    holding KTA PDA Stock User. Hybrid users and Stock Managers keep existing Desk roles
    and additionally receive KTA PDA Stock User.
    """
    target_departments = set(
        frappe.get_all(
            "Department",
            filters={"department_name": ["in", list(_TARGET_DEPARTMENT_NAMES)]},
            pluck="name",
        )
    ) | {"AMBAR - KTA", "Sevk"}

    employee_user_ids = [
        uid
        for uid in frappe.get_all(
            "Employee",
            filters={
                "status": "Active",
                "department": ["in", list(target_departments)],
                "user_id": ["is", "set"],
            },
            distinct=True,
            pluck="user_id",
        )
        if uid
    ]
    if not employee_user_ids:
        return 0

    enabled_users = frappe.get_all(
        "User",
        filters={"name": ["in", employee_user_ids], "enabled": 1},
        pluck="name",
    )
    if not enabled_users:
        return 0

    role_rows = frappe.get_all(
        "Has Role",
        filters={"parent": ["in", enabled_users], "parenttype": "User"},
        fields=["parent", "role"],
    )
    roles_by_user: dict[str, set[str]] = {}
    for row in role_rows:
        roles_by_user.setdefault(row.parent, set()).add(row.role)

    desk_roles = set(
        frappe.get_all(
            "Role",
            filters={"desk_access": 1, "disabled": 0},
            pluck="name",
        )
    )

    updated_count = 0
    for user_id in enabled_users:
        current_roles = roles_by_user.get(user_id, set())
        if not (current_roles & _BACKFILL_SOURCE_ROLES):
            continue

        if _is_pure_pda_warehouse_operator(current_roles, desk_roles):
            user_doc = frappe.get_doc("User", user_id)
            _convert_user_to_pure_pda(user_doc)
            updated_count += 1
        else:
            if PDA_ROLE_STOCK_USER in current_roles:
                continue
            user_doc = frappe.get_doc("User", user_id)
            _grant_pda_role_preserving_desk(user_doc)
            updated_count += 1

    return updated_count


def execute() -> None:
    """Create PDA stock role/permissions and apply tiered backfill for operators."""
    setup_pda_roles_and_permissions()
    backfill_existing_pda_stock_operators()

    if not frappe.flags.in_test:
        frappe.db.commit()
