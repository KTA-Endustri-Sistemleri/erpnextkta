from __future__ import annotations

import frappe
from frappe.realtime import get_doc_room, get_doctype_room
from frappe.utils import cint

_EMPLOYEE_USER_FIELDS = ("user_id", "company_email", "personal_email")


def _get_employee_candidate_fields() -> list[str]:
    try:
        cols = frappe.db.get_table_columns("Employee") or []
    except Exception:  # noqa: BLE001
        cols = []
    fields = [f for f in _EMPLOYEE_USER_FIELDS if f in cols]
    return fields or list(_EMPLOYEE_USER_FIELDS)


def _resolve_user_for_employee(employee: str | None) -> str | None:
    if not employee or not isinstance(employee, str):
        return None

    emp_name = employee.strip()
    if not emp_name:
        return None

    fields = _get_employee_candidate_fields()
    emp_row = frappe.db.get_value("Employee", emp_name, fields, as_dict=True)
    if not isinstance(emp_row, dict):
        return None

    seen: set[str] = set()
    for field in fields:
        raw_val = emp_row.get(field)
        candidate = raw_val.strip() if isinstance(raw_val, str) else ""
        if not candidate or candidate == "Guest" or candidate in seen:
            continue
        seen.add(candidate)

        user_row = frappe.db.get_value(
            "User", candidate, ["name", "enabled"], as_dict=True
        )
        if isinstance(user_row, dict) and cint(user_row.get("enabled")) == 1:
            return user_row.get("name") or candidate

    return None


def _get_buffer() -> dict[str, dict]:
    buf = getattr(frappe.local, "_kta_ck_realtime_buffer", None)
    if buf is None:
        buf = {}
        frappe.local._kta_ck_realtime_buffer = buf
    return buf


def _clear_buffered_realtime() -> None:
    buf = getattr(frappe.local, "_kta_ck_realtime_buffer", None)
    if buf:
        buf.clear()


def _flush_buffered_realtime() -> None:
    buf = getattr(frappe.local, "_kta_ck_realtime_buffer", None)
    if not buf:
        return
    entries = list(buf.items())
    buf.clear()
    for docname, entry in entries:
        _emit_now(docname, entry)


def _safe_publish(
    docname: str,
    event: str,
    payload: dict,
    *,
    user: str | None = None,
    room: str | None = None,
) -> None:
    kwargs: dict[str, str] = {}
    if user:
        kwargs["user"] = user
    elif room:
        kwargs["room"] = room
    else:
        return

    try:
        frappe.publish_realtime(event, payload, **kwargs)
    except Exception:  # noqa: BLE001
        frappe.log_error(
            title=f"Calisma Karti realtime error ({docname}: {event})",
            message=frappe.get_traceback(),
        )


def _emit_now(docname: str, entry: dict) -> None:
    payload = {
        "name": docname,
        "reason": entry.get("reason") or "updated",
        "operator": entry.get("operator"),
        "triggered_by": entry.get("triggered_by"),
    }

    target_users: list[str] = []
    for emp in entry.get("operators") or []:
        target_user = _resolve_user_for_employee(emp)
        if target_user and target_user not in target_users:
            target_users.append(target_user)

    for target_user in target_users:
        _safe_publish(
            docname, "kta_calisma_karti:my_cards_changed", payload, user=target_user
        )

    if entry.get("include_list"):
        _safe_publish(
            docname,
            "kta_calisma_karti:list_changed",
            payload,
            room=get_doctype_room("Calisma Karti"),
        )

    _safe_publish(
        docname,
        "kta_calisma_karti:doc_changed",
        payload,
        room=get_doc_room("Calisma Karti", docname),
    )


def _clean_str(value: str | None) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value or None


def publish_calisma_karti_changed(
    docname: str,
    reason: str = "updated",
    operator: str | None = None,
    previous_operator: str | None = None,
    include_list: bool = True,
) -> None:
    if not docname:
        return

    if operator is None:
        operator = frappe.db.get_value("Calisma Karti", docname, "operator")

    operator_clean = _clean_str(operator)
    prev_clean = _clean_str(previous_operator)
    triggered_by = getattr(getattr(frappe, "session", None), "user", None)

    buf = _get_buffer()
    was_empty = len(buf) == 0

    entry = buf.get(docname)
    if entry is None:
        entry = {
            "operators": [],
            "include_list": False,
            "reason": reason,
            "operator": operator_clean,
            "triggered_by": triggered_by,
        }
        buf[docname] = entry

    for emp in (prev_clean, operator_clean):
        if emp and emp not in entry["operators"]:
            entry["operators"].append(emp)

    entry["include_list"] = entry["include_list"] or bool(include_list)
    entry["reason"] = reason
    if operator_clean is not None:
        entry["operator"] = operator_clean
    entry["triggered_by"] = triggered_by

    after_commit = getattr(frappe.db, "after_commit", None)
    after_rollback = getattr(frappe.db, "after_rollback", None)
    if after_commit is not None and hasattr(after_commit, "add"):
        if was_empty:
            after_commit.add(_flush_buffered_realtime)
            if after_rollback is not None and hasattr(after_rollback, "add"):
                after_rollback.add(_clear_buffered_realtime)
    else:
        _flush_buffered_realtime()
