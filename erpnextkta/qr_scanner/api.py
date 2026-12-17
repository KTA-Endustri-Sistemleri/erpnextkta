import json
from typing import Any

import frappe
from frappe import _
from frappe.realtime import get_doctype_room
from frappe.utils import cint, get_datetime, now_datetime

from erpnextkta.kta_calisma_karti.api_impl import qr_sync

SCANNER_ROLES = {"QR Scanner User", "QR Scanner Manager", "System Manager"}
MANAGER_ROLES = {"QR Scanner Manager", "System Manager"}

_DEFAULT_CLIENT_SETTINGS = {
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

_ACTIVE_LOCK_LOG_FIELDS = (
    "name",
    "locked_user",
    "status",
    "locked_at",
    "duplicate_type",
    "duplicate_qr_code",
    "original_scan_time",
    "original_scanned_by",
    "device_label",
    "ip_address",
)

_LOCK_LOG_FIELDS = (
    *_ACTIVE_LOCK_LOG_FIELDS,
    "unlocked_by",
    "unlocked_at",
)


def _has_any_role(
    roles: set[str] | list[str] | tuple[str, ...], user: str | None = None
) -> bool:
    """Return True if user (default current session user) holds any role in `roles`."""
    user_roles = set(frappe.get_roles(user or frappe.session.user))
    return bool(user_roles & set(roles))


def _get_settings() -> dict:
    """Load QR Scan Settings via cache with safe defaults fallback."""
    settings = dict(_DEFAULT_CLIENT_SETTINGS)
    try:
        from erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings import (
            get_cached_settings,
        )

        data = get_cached_settings() or {}
        if isinstance(data, dict):
            for key in settings:
                if key in data and data.get(key) not in (None, ""):
                    settings[key] = data.get(key)
    except Exception as exc:  # noqa: BLE001
        frappe.logger("qr_scanner").warning(
            f"QR Scanner: fallback to default settings: {exc}"
        )
    return settings


def _serialize_lock_info(row) -> dict | None:
    """Serialize a QR Scan Lock Log row or Document into the client lock_info payload."""
    if not row:
        return None
    orig_user = row.get("original_scanned_by")
    full_name = row.get("original_scanned_by_full_name")
    if full_name is None and orig_user:
        full_name = frappe.db.get_value("User", orig_user, "full_name") or orig_user
    locked_at = row.get("locked_at")
    orig_time = row.get("original_scan_time")
    return {
        "name": row.get("name"),
        "locked_user": row.get("locked_user"),
        "locked_at": str(locked_at) if locked_at else None,
        "duplicate_type": row.get("duplicate_type"),
        "duplicate_qr_code": row.get("duplicate_qr_code"),
        "original_scan_time": str(orig_time) if orig_time else None,
        "original_scanned_by": orig_user,
        "original_scanned_by_full_name": full_name,
    }


def _get_active_lock(user: str) -> dict | None:
    """Return the latest active (status='Locked') QR Scan Lock Log entry for `user`, or None."""
    if not user:
        return None
    rows = frappe.get_all(
        "QR Scan Lock Log",
        filters={"locked_user": user, "status": "Locked"},
        fields=[
            "name",
            "locked_user",
            "locked_at",
            "duplicate_type",
            "duplicate_qr_code",
            "original_scan_time",
            "original_scanned_by",
        ],
        order_by="locked_at desc, creation desc",
        limit=1,
    )
    if not rows:
        return None
    return _serialize_lock_info(rows[0])


def _classify_duplicate(qr_code: str, current_user: str, window_sec: int) -> dict:
    """Classify a duplicate QR scan as 'Consecutive' or 'Historical'."""
    orig = frappe.db.get_value(
        "QR Scan Record",
        {"qr_code": qr_code},
        ["name", "scanned_by", "scan_time", "creation"],
        as_dict=True,
    )
    if not orig:
        return {
            "duplicate_type": "Historical",
            "duplicate_qr_code": None,
            "original_scan_time": None,
            "original_scanned_by": None,
        }

    original_scanned_by = orig.get("scanned_by")
    raw_orig_time = orig.get("scan_time") or orig.get("creation")
    original_scan_time = get_datetime(raw_orig_time) if raw_orig_time else None

    latest_rows = frappe.get_all(
        "QR Scan Record",
        filters={"scanned_by": current_user},
        fields=["name", "creation", "scan_time"],
        order_by="creation desc",
        limit=1,
    )
    latest_name = latest_rows[0]["name"] if latest_rows else None

    is_consecutive = False
    if original_scanned_by == current_user and latest_name == orig.get("name"):
        if window_sec <= 0:
            is_consecutive = True
        elif original_scan_time is not None:
            elapsed = (now_datetime() - original_scan_time).total_seconds()
            if 0 <= elapsed <= window_sec:
                is_consecutive = True

    return {
        "duplicate_type": "Consecutive" if is_consecutive else "Historical",
        "duplicate_qr_code": orig.get("name"),
        "original_scan_time": original_scan_time,
        "original_scanned_by": original_scanned_by,
    }


def _create_lock_log(
    qr_code: str, user: str, client_meta: dict, ip_addr: str | None
) -> dict:
    """Classify duplicate scan, insert a Locked QR Scan Lock Log, commit, and publish update."""
    settings = _get_settings()
    raw_window = settings.get("consecutive_window_sec")
    window_sec = cint(raw_window) if raw_window is not None else 60

    classification = _classify_duplicate(qr_code, user, window_sec)
    lock_doc = frappe.get_doc(
        {
            "doctype": "QR Scan Lock Log",
            "locked_user": user,
            "status": "Locked",
            "locked_at": now_datetime(),
            "duplicate_type": classification["duplicate_type"],
            "duplicate_qr_code": classification["duplicate_qr_code"],
            "original_scan_time": classification["original_scan_time"],
            "original_scanned_by": classification["original_scanned_by"],
            "device_label": (client_meta or {}).get("device_label"),
            "ip_address": ip_addr,
        }
    )
    lock_doc.insert(ignore_permissions=True)
    frappe.db.commit()

    lock_info = _serialize_lock_info(lock_doc)
    _publish_realtime_safe(
        "qr_lock_updated",
        {"user": user, "status": "locked"},
        room=get_doctype_room("QR Scan Lock Log"),
    )
    return lock_info


def _publish_realtime_safe(
    event: str,
    message: dict,
    user: str | None = None,
    room: str | None = None,
) -> None:
    """Publish a realtime event safely so transport errors never break committed writes."""
    try:
        kwargs: dict[str, Any] = {"event": event, "message": message}
        if user is not None:
            kwargs["user"] = user
        if room is not None:
            kwargs["room"] = room
        frappe.publish_realtime(**kwargs)
    except Exception:  # noqa: BLE001
        frappe.log_error(
            frappe.get_traceback(), f"QR Scanner: realtime publish failed ({event})"
        )


def _enrich_user_names(
    rows: list[dict], user_fields: list[str] | tuple[str, ...]
) -> list[dict]:
    """Batch-fetch User.full_name for user reference fields in a single query."""
    if not rows:
        return rows

    user_ids = {
        row.get(field) for row in rows for field in user_fields if row.get(field)
    }
    name_map: dict[str, str] = {}
    if user_ids:
        users = frappe.get_all(
            "User",
            filters={"name": ["in", list(user_ids)]},
            fields=["name", "full_name"],
        )
        name_map = {u["name"]: (u.get("full_name") or u["name"]) for u in users}

    for row in rows:
        for field in user_fields:
            uid = row.get(field)
            row[f"{field}_full_name"] = name_map.get(uid, uid) if uid else None

    return rows


def _handle_duplicate(
    qr_code: str,
    user: str,
    client_meta: dict,
    ip_addr: str | None,
    msg: str | None = None,
) -> dict:
    """Enforce lock_on_duplicate setting and return standardized duplicate response."""
    settings = _get_settings()
    raw_lock = settings.get("lock_on_duplicate")
    lock_on_duplicate = cint(raw_lock) if raw_lock is not None else 1

    if not lock_on_duplicate:
        res = {"ok": True, "created": False, "reason": "duplicate", "locked": False}
        if msg:
            res["msg"] = msg
        return res

    lock_info = _create_lock_log(qr_code, user, client_meta, ip_addr)
    res = {
        "ok": True,
        "created": False,
        "reason": "duplicate",
        "locked": True,
        "lock_info": lock_info,
    }
    if msg:
        res["msg"] = msg
    return res


@frappe.whitelist()
def get_client_settings():
    """Return safe client settings (never includes passwords)."""
    settings = _get_settings()
    raw_expected_len = settings.get("expected_qr_length")
    settings["expected_qr_length"] = (
        cint(raw_expected_len) if raw_expected_len not in (None, "") else 33
    )
    try:
        active_lock = _get_active_lock(frappe.session.user)
    except Exception as exc:  # noqa: BLE001
        frappe.logger("qr_scanner").warning(
            f"QR Scanner: active lock check failed: {exc}"
        )
        active_lock = None
    settings["server_locked"] = bool(active_lock)
    settings["lock_info"] = active_lock
    try:
        settings["qr_integration_enabled"] = (
            1 if qr_sync.is_qr_integration_enabled() else 0
        )
    except Exception as exc:  # noqa: BLE001
        frappe.logger("qr_scanner").warning(
            f"QR Scanner: integration flag check failed: {exc}"
        )
        settings["qr_integration_enabled"] = 0
    return settings


@frappe.whitelist()
def get_active_work_card_status() -> dict:
    """Return the current scanner operator's active and upcoming QR work cards."""
    if not _has_any_role(SCANNER_ROLES):
        frappe.throw(
            _("You do not have permission to access work card status."),
            frappe.PermissionError,
        )

    return qr_sync.get_operator_qr_work_card_status(frappe.session.user)


@frappe.whitelist()
def get_lock_status() -> dict:
    """Return the current session user's read-only active lock status."""
    if not _has_any_role(SCANNER_ROLES):
        frappe.throw(
            _("You do not have permission to check lock status."),
            frappe.PermissionError,
        )

    lock_info = _get_active_lock(frappe.session.user)
    return {"locked": bool(lock_info), "lock_info": lock_info}


@frappe.whitelist()
def remote_unlock(target_user: str, lock_name: str | None = None) -> dict:
    """Unlock all active locks for `target_user` (manager roles only)."""
    if not _has_any_role(MANAGER_ROLES):
        return {"ok": False, "msg": _("You do not have permission to unlock users.")}

    target_user = target_user.strip() if isinstance(target_user, str) else ""
    if not target_user:
        return {"ok": False, "msg": _("Target user is required.")}

    if not frappe.db.exists("User", target_user):
        return {"ok": False, "msg": _("Target user does not exist.")}

    if lock_name is not None:
        clean_lock_name = lock_name.strip() if isinstance(lock_name, str) else ""
        if clean_lock_name:
            lock_owner = frappe.db.get_value(
                "QR Scan Lock Log", clean_lock_name, "locked_user"
            )
            if lock_owner is None:
                return {"ok": False, "msg": _("Lock record not found.")}
            if lock_owner != target_user:
                return {
                    "ok": False,
                    "msg": _("Lock record does not belong to target user."),
                }

    open_locks = frappe.db.get_values(
        "QR Scan Lock Log",
        filters={"locked_user": target_user, "status": "Locked"},
        fieldname="name",
        order_by="name asc",
        pluck=True,
        for_update=True,
    )
    if not open_locks:
        return {"ok": False, "msg": _("No active lock found for this user.")}

    unlock_time = now_datetime()
    unlocked_by = frappe.session.user
    unlocked_count = 0
    for name in open_locks:
        lock_doc = frappe.get_doc("QR Scan Lock Log", name, for_update=True)
        if lock_doc.status != "Locked":
            continue
        lock_doc.status = "Unlocked"
        lock_doc.unlocked_by = unlocked_by
        lock_doc.unlocked_at = unlock_time
        lock_doc.save(ignore_permissions=True)
        unlocked_count += 1

    if not unlocked_count:
        return {"ok": False, "msg": _("No active lock found for this user.")}

    frappe.db.commit()

    _publish_realtime_safe(
        "qr_unlock_remote",
        {"user": target_user, "status": "unlocked"},
        user=target_user,
    )
    _publish_realtime_safe(
        "qr_lock_updated",
        {"user": target_user, "status": "unlocked"},
        room=get_doctype_room("QR Scan Lock Log"),
    )

    return {"ok": True, "msg": _("Unlock signal sent.")}


@frappe.whitelist()
def get_locked_users() -> list[dict]:
    """Return active (status='Locked') lock logs enriched with user full names."""
    if not _has_any_role(MANAGER_ROLES):
        return []

    rows = frappe.get_all(
        "QR Scan Lock Log",
        filters={"status": "Locked"},
        fields=_ACTIVE_LOCK_LOG_FIELDS,
        order_by="locked_at desc, creation desc",
    )
    return _enrich_user_names(rows, ["locked_user", "original_scanned_by"])


@frappe.whitelist()
def get_lock_history(limit: Any = 50) -> list[dict]:
    """Return recent QR Scan Lock Log entries enriched with user full names."""
    if not _has_any_role(MANAGER_ROLES):
        return []

    try:
        if isinstance(limit, bool):
            safe_limit = 50
        else:
            safe_limit = max(1, min(int(limit), 200))
    except (TypeError, ValueError):
        safe_limit = 50

    rows = frappe.get_all(
        "QR Scan Lock Log",
        fields=_LOCK_LOG_FIELDS,
        order_by="locked_at desc, creation desc",
        limit_page_length=safe_limit,
    )
    return _enrich_user_names(
        rows, ["locked_user", "unlocked_by", "original_scanned_by"]
    )


def _extract_client_ip():
    """Extract the most accurate client IP from request context or proxy headers."""
    try:
        ip = getattr(frappe.local, "request_ip", None)
        if ip:
            return ip

        req = getattr(frappe.local, "request", None)
        headers = (req.headers if req and hasattr(req, "headers") else None) or {}

        xff = headers.get("X-Forwarded-For")
        if xff:
            return xff.split(",")[0].strip()

        ip = headers.get("CF-Connecting-IP") or headers.get("X-Real-IP")
        if ip:
            return ip

        return getattr(req, "remote_addr", None)
    except Exception as exc:  # noqa: BLE001
        frappe.logger("qr_scanner").debug(
            f"QR Scanner: client IP extraction failed: {exc}"
        )
        return None


def _parse_client_meta(client_meta: str | dict | None) -> dict:
    if isinstance(client_meta, str):
        try:
            client_meta = json.loads(client_meta)
        except (ValueError, TypeError):
            client_meta = None
    return client_meta if isinstance(client_meta, dict) else {}


def _safe_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (ValueError, TypeError):
        return None


def _build_scan_record_payload(
    qr_code: str,
    scanned_via: str,
    device_id: str | None,
    meta_dict: dict,
    ip_addr: str | None,
    sync_res: dict | None = None,
) -> dict:
    """Build QR Scan Record payload, attaching Work Card link fields when synced."""
    payload: dict[str, Any] = {
        "doctype": "QR Scan Record",
        "qr_code": qr_code,
        "scanned_via": scanned_via,
        "device_id": device_id,
        "scanned_by": frappe.session.user,
        "status": "Validated",
        "is_duplicate": 0,
        "qr_sync_status": "Synced" if sync_res else "Unlinked",
        "input_method": meta_dict.get("input_method"),
        "device_uuid": meta_dict.get("device_uuid"),
        "device_label": meta_dict.get("device_label"),
        "device_vendor": meta_dict.get("device_vendor"),
        "device_model": meta_dict.get("device_model"),
        "client_platform": meta_dict.get("client_platform"),
        "client_lang": meta_dict.get("client_lang"),
        "client_hw_threads": _safe_int(meta_dict.get("client_hw_threads")),
        "client_screen": meta_dict.get("client_screen"),
        "client_user_agent": meta_dict.get("client_user_agent"),
        "ip_address": ip_addr,
    }
    if sync_res:
        payload.update(
            {
                "calisma_karti": sync_res.get("calisma_karti"),
                "work_order": sync_res.get("work_order"),
                "item_code": sync_res.get("item_code"),
                "alt_operasyon": sync_res.get("alt_operasyon"),
                "alt_operasyon_row": sync_res.get("alt_operasyon_row"),
            }
        )
    return payload


@frappe.whitelist()
def create_scan(
    qr_code: str,
    scanned_via: str = "USB Scanner",
    device_id: str | None = None,
    client_meta: str | dict | None = None,
):
    """Create a QR Scan Record with length, lock, duplicate, and Work Card sync."""
    if not _has_any_role(SCANNER_ROLES):
        frappe.throw(
            _("You do not have permission to scan QR codes."), frappe.PermissionError
        )

    qr_code = (qr_code or "").strip()
    if not qr_code:
        frappe.throw(_("Empty QR code"))

    settings = _get_settings()
    raw_expected_len = settings.get("expected_qr_length")
    expected_len = cint(raw_expected_len) if raw_expected_len not in (None, "") else 33
    if expected_len > 0 and len(qr_code) != expected_len:
        return {
            "ok": False,
            "created": False,
            "reason": "invalid_length",
            "msg": _("QR code must be exactly {0} characters.").format(expected_len),
        }

    meta_dict = _parse_client_meta(client_meta)

    active_lock = _get_active_lock(frappe.session.user)
    if active_lock:
        return {
            "ok": False,
            "created": False,
            "reason": "already_locked",
            "msg": _("A duplicate was previously scanned. Please unlock first."),
            "lock_info": active_lock,
        }

    ip_addr = _extract_client_ip()

    if frappe.db.exists("QR Scan Record", {"qr_code": qr_code}):
        return _handle_duplicate(qr_code, frappe.session.user, meta_dict, ip_addr)

    try:
        sync_res: dict | None = None
        if qr_sync.is_qr_integration_enabled():
            sync_res = qr_sync.resolve_and_apply_qr_scan(qr_code, frappe.session.user)
            if not sync_res.get("ok"):
                frappe.db.rollback()
                return {
                    "ok": False,
                    "created": False,
                    "reason": sync_res.get("reason") or "no_open_work_card",
                    "msg": sync_res.get("msg") or "",
                }

        doc = frappe.get_doc(
            _build_scan_record_payload(
                qr_code,
                scanned_via,
                device_id,
                meta_dict,
                ip_addr,
                sync_res=sync_res,
            )
        )
        doc.insert(ignore_permissions=True)
        frappe.db.commit()

        result: dict[str, Any] = {"ok": True, "created": True, "name": doc.name}
        if sync_res:
            result["work_card"] = sync_res
        return result

    except (frappe.UniqueValidationError, frappe.DuplicateEntryError):
        frappe.db.rollback()
        frappe.clear_messages()
        return _handle_duplicate(
            qr_code,
            frappe.session.user,
            meta_dict,
            ip_addr,
            msg=_(
                "Concurrent duplicate scan blocked; the QR code was already scanned."
            ),
        )

    except Exception as e:  # noqa: BLE001
        frappe.db.rollback()
        frappe.log_error(
            title="QR Scanner: create_scan failed",
            message=frappe.get_traceback(),
        )
        return {"ok": False, "created": False, "reason": "error", "msg": str(e)}
