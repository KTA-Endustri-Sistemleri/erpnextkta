import frappe
from frappe import _
from werkzeug.exceptions import HTTPException
from werkzeug.utils import redirect as werkzeug_redirect

PDA_PIN_SESSION_CACHE_PREFIX = "pda_pin_sid:"
PDA_PIN_SESSION_TTL_SEC = 24 * 3600

_EXACT_ALLOWED_PATHS = frozenset(
    {
        "/pda",
        "/pda/",
        "/pda-manifest.webmanifest",
        "/pda-sw.js",
        "/login",
        "/logout",
        "/api/method/logout",
        "/api/method/frappe.handler.logout",
    }
)

_ALLOWED_PATH_PREFIXES = (
    "/assets/",
    "/files/",
    "/api/method/erpnextkta.kta_stock.services.pda_service.",
    "/api/method/erpnextkta.kta_stock.page.line_replenishment_picking.line_replenishment_picking.",
    "/api/method/erpnextkta.kta_stock.line_replenishment_service.",
)

_ALLOWED_CMD_PREFIXES = (
    "erpnextkta.kta_stock.services.pda_service.",
    "erpnextkta.kta_stock.page.line_replenishment_picking.line_replenishment_picking.",
    "erpnextkta.kta_stock.line_replenishment_service.",
)

_ALLOWED_EXACT_CMDS = frozenset({"logout", "frappe.handler.logout"})


def _get_current_sid(sid: str | None = None) -> str | None:
    """Resolve active session ID, ignoring empty values and Guest."""
    raw_sid = (
        sid
        or getattr(getattr(frappe, "session", None), "sid", None)
        or getattr(getattr(frappe.local, "session", None), "sid", None)
    )
    clean_sid = str(raw_sid or "").strip()
    if not clean_sid or clean_sid == "Guest":
        return None
    return clean_sid


def mark_pda_pin_session(sid: str | None = None) -> None:
    """Mark a session ID as PIN-authenticated in Redis and session data."""
    target_sid = _get_current_sid(sid)
    if target_sid:
        frappe.cache().set_value(
            f"{PDA_PIN_SESSION_CACHE_PREFIX}{target_sid}",
            1,
            expires_in_sec=PDA_PIN_SESSION_TTL_SEC,
        )

    current_sid = _get_current_sid()
    if sid is None or (target_sid and target_sid == current_sid):
        session = getattr(frappe.local, "session", None)
        session_data = getattr(session, "data", None)
        if isinstance(session_data, dict):
            session_data["pda_pin_only"] = 1
        session_obj = getattr(frappe.local, "session_obj", None)
        if session_obj and callable(getattr(session_obj, "update", None)):
            session_obj.update()


def clear_pda_pin_session(sid: str | None = None) -> None:
    """Clear PIN-authenticated marker from Redis and session data."""
    target_sid = _get_current_sid(sid)
    if target_sid:
        frappe.cache().delete_value(f"{PDA_PIN_SESSION_CACHE_PREFIX}{target_sid}")

    current_sid = _get_current_sid()
    if sid is None or (target_sid and target_sid == current_sid):
        session = getattr(frappe.local, "session", None)
        session_data = getattr(session, "data", None)
        if isinstance(session_data, dict) and "pda_pin_only" in session_data:
            session_data.pop("pda_pin_only", None)
            session_obj = getattr(frappe.local, "session_obj", None)
            if session_obj and callable(getattr(session_obj, "update", None)):
                session_obj.update()


def is_pda_pin_session(sid: str | None = None) -> bool:
    """Return True if the target or current session was authenticated via PDA PIN."""
    if sid is None:
        current_user = getattr(getattr(frappe, "session", None), "user", None)
        if current_user in (None, "", "Guest"):
            return False
        session_data = getattr(getattr(frappe.local, "session", None), "data", None)
        if isinstance(session_data, dict) and session_data.get("pda_pin_only"):
            return True

    target_sid = _get_current_sid(sid)
    if not target_sid:
        return False

    if sid is not None and target_sid == _get_current_sid():
        session_data = getattr(getattr(frappe.local, "session", None), "data", None)
        if isinstance(session_data, dict) and session_data.get("pda_pin_only"):
            return True

    return bool(
        frappe.cache().get_value(
            f"{PDA_PIN_SESSION_CACHE_PREFIX}{target_sid}",
            expires=True,
        )
    )


def on_session_creation(login_manager=None) -> None:
    """Ensure password-based logins clear any stale PIN-only isolation flag."""
    if not getattr(frappe.local.flags, "_kta_pin_login_in_progress", False):
        clear_pda_pin_session()


def on_logout(login_manager=None) -> None:
    """Clear PIN-only isolation flag when logging out."""
    clear_pda_pin_session()


def _is_allowed_pda_request(path: str, cmd: str) -> bool:
    """Return True if path/cmd is allowed for a PIN-authenticated PDA session."""
    if path in _EXACT_ALLOWED_PATHS:
        return True
    if path.startswith(_ALLOWED_PATH_PREFIXES):
        return True
    if path in ("/", "/api/method", "/api/method/"):
        return cmd in _ALLOWED_EXACT_CMDS or cmd.startswith(_ALLOWED_CMD_PREFIXES)
    return False


def enforce_pda_pin_session_isolation() -> None:
    """Block Desk pages and non-PDA APIs for sessions authenticated via 4-digit PIN."""
    if getattr(getattr(frappe, "session", None), "user", None) in (None, "", "Guest"):
        return
    req = getattr(frappe.local, "request", None)
    if not req or not is_pda_pin_session():
        return

    path = (getattr(req, "path", None) or "").strip()
    cmd = str((getattr(frappe, "form_dict", None) or {}).get("cmd") or "").strip()
    if _is_allowed_pda_request(path, cmd):
        return

    if path.startswith("/api/") or bool(cmd) or bool(getattr(req, "is_json", False)):
        frappe.throw(
            _(
                "PIN oturumu yalnızca PDA ekranlarına erişebilir. ERPNext Desk için şifrenizle giriş yapın."
            ),
            frappe.PermissionError,
        )

    frappe.local.flags.redirect_location = "/pda"
    response = werkzeug_redirect("/pda", code=302)
    response.headers["Cache-Control"] = "no-store"
    raise HTTPException(response=response)
