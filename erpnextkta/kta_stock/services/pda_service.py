import hashlib
import hmac
import json
import re
import secrets
from urllib.parse import unquote

import frappe
from erpnext.stock.utils import get_incoming_rate
from frappe import _
from frappe.translate import get_all_translations
from frappe.utils import cint, flt, now_datetime, nowdate, nowtime
from frappe.utils.password import (
    check_password,
    get_decrypted_password,
    set_encrypted_password,
)

from erpnextkta.kta_stock.label_manager import enqueue_print_labels_by_names
from erpnextkta.kta_stock.pda_session_guard import (
    clear_pda_pin_session,
    is_pda_pin_session,
    mark_pda_pin_session,
)
from erpnextkta.kta_stock.services.relabeling_service import (
    create_package_merge_repack,
    create_package_split_repack,
    extract_base_lot,
    get_batch_ledger_balances,
    is_standard_kta_box_batch,
    resolve_item_default_label_type,
    sync_batch_label_to_ledger_balance,
    upsert_box_label,
)
from erpnextkta.kta_stock.setup import PDA_ROLE_STOCK_USER

_SAP_PREFIXED_WAREHOUSE_RE = re.compile(r"^(\d{2,4})-(.+)$")
_BASE_LOT_PREFIX_RE = re.compile(r"^[0-9A-Za-z]{7}$")
_NATURAL_CHUNK_RE = re.compile(r"(\d+)")
_DEPOT_GROUP_CODE_RE = re.compile(r"^(\d{2,3})(?:[\s\-]|$)")
_DEPOT_KEYWORD_RANKS = (
    ("hammadde", 110),
    ("üretim", 150),
    ("uretim", 150),
    ("bitmiş", 170),
    ("bitmis", 170),
    ("sevkiyat", 175),
    ("karantina", 190),
)

PDA_STOCK_ROLES = {PDA_ROLE_STOCK_USER, "Stock Manager", "System Manager"}
PDA_MODULE_REGISTRY = [
    {
        "key": "stock",
        "title": "Stock",
        "icon": "📦",
        "allowed_roles": PDA_STOCK_ROLES,
        "items": [
            {
                "key": "picking",
                "title": "Hat İkmal Toplama",
                "subtitle": "Açık ikmal emirlerini okutarak topla ve hatta aktar",
                "icon": "📦",
                "accent": "accent-blue",
                "allowed_roles": PDA_STOCK_ROLES,
            },
            {
                "key": "split",
                "title": "Koli Bölme ve Etiketleme",
                "subtitle": "Mevcut koliyi böl, yeni parti oluştur ve etiket bas",
                "icon": "✂️",
                "accent": "accent-amber",
                "allowed_roles": PDA_STOCK_ROLES,
            },
            {
                "key": "merge",
                "title": "Koli Birleştirme",
                "subtitle": "Mevcut kolileri tek partide birleştir ve etiket bas",
                "icon": "🔗",
                "accent": "accent-purple",
                "allowed_roles": PDA_STOCK_ROLES,
            },
            {
                "key": "transfer",
                "title": "Depo Raf Transferi",
                "subtitle": "Tek veya birden fazla koliyi okutup tek hedef rafa taşı",
                "icon": "🔄",
                "accent": "accent-green",
                "allowed_roles": PDA_STOCK_ROLES,
            },
            {
                "key": "lookup",
                "title": "Stok ve Etiket Sorgula",
                "subtitle": "Koli, raf veya ürün barkodu ile anlık bakiye görüntüle",
                "icon": "🔍",
                "accent": "accent-indigo",
                "allowed_roles": PDA_STOCK_ROLES,
            },
            {
                "key": "reprint",
                "title": "Koli Etiketi Basımı",
                "subtitle": "Lokasyon, ürün veya parti seçerek kayıp koli etiketlerini tekli veya toplu bas",
                "icon": "🖨️",
                "accent": "accent-teal",
                "allowed_roles": PDA_STOCK_ROLES,
            },
        ],
    }
]


def _compute_all_pda_roles() -> set[str]:
    roles: set[str] = set()
    for category in PDA_MODULE_REGISTRY:
        roles.update(category.get("allowed_roles") or ())
        for item in category.get("items") or ():
            roles.update(item.get("allowed_roles") or ())
    return roles


ALL_PDA_ROLES = _compute_all_pda_roles()
ALLOWED_PDA_ROLES = ALL_PDA_ROLES
PDA_DEVICE_COOKIE = "kta_pda_device"
PDA_DEVICE_TTL_SECONDS = 180 * 24 * 3600
PDA_INACTIVITY_TIMEOUT_SEC = 300
_EPSILON = 1e-6
_LABEL_TYPES = ("Depo Giriş Etiketi", "İş Emri Etiketi")
_REPRINT_LABEL_FIELDS = [
    "name",
    "item_code",
    "batch",
    "sut_barcode",
    "label_type",
    "qty",
    "target_warehouse",
    "quality_ref",
    "print_count",
    "last_printed_at",
]

_PDA_PIN_MAX_FAILURES = 5
_PDA_PIN_LOCKOUT_SECONDS = 300
_PDA_PIN_RE = re.compile(r"^[0-9]{4}$")
_PDA_SUPPORTED_LANGS = ("tr", "en", "de")
_PDA_PIN_ADMIN_ROLES = {"Stock Manager", "System Manager"}
_PDA_DEVICE_ADMIN_ROLES = {"System Manager"}
_PDA_PWD_LOCKOUT_PREFIX = "pda_pwd_fail:"
_PDA_DEVICE_TOUCH_PREFIX = "pda_dev_touch:"
_PDA_DEVICE_TOUCH_TTL_SEC = 300


def _hash_pda_device_token(raw_token: str) -> str:
    """Return hex SHA-256 hash of a raw ASCII PDA device token."""
    return hashlib.sha256(raw_token.encode("ascii")).hexdigest()


def _extract_request_meta() -> tuple[str | None, str | None]:
    """Extract client IP and truncated User-Agent from active request."""
    req = getattr(frappe.local, "request", None)
    ip_addr = getattr(frappe.local, "request_ip", None) or (
        getattr(req, "remote_addr", None) if req else None
    )
    clean_ip = str(ip_addr).strip()[:140] if ip_addr else None
    headers = getattr(req, "headers", None) if req else None
    ua = headers.get("User-Agent") if headers else None
    clean_ua = str(ua).strip()[:140] if ua else None
    return clean_ip, clean_ua


def register_pda_device(
    device_name: str,
    notes: str | None = None,
    authorized_by: str | None = None,
) -> tuple[str, dict]:
    """Create a new DB-backed KTA PDA Device record and return (raw_token, device_dict)."""
    clean_name = (device_name or "").strip()
    if not clean_name:
        frappe.throw(_("Cihaz adı zorunludur."), frappe.ValidationError)

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_pda_device_token(raw_token)
    now = now_datetime()
    ip_addr, user_agent = _extract_request_meta()
    auth_user = (
        authorized_by or getattr(frappe.session, "user", None) or "Administrator"
    )

    doc = frappe.get_doc(
        {
            "doctype": "KTA PDA Device",
            "device_name": clean_name,
            "enabled": 1,
            "notes": (notes or "").strip() or None,
            "token_hash": token_hash,
            "authorized_by": auth_user,
            "authorized_on": now,
            "last_seen_on": now,
            "last_ip": ip_addr,
            "user_agent": user_agent,
        }
    )
    doc.insert(ignore_permissions=True)

    return raw_token, {
        "name": doc.name,
        "device_name": doc.device_name,
        "enabled": cint(doc.enabled),
        "authorized_by": doc.authorized_by,
        "authorized_on": doc.authorized_on,
        "last_seen_on": doc.last_seen_on,
        "last_operator": doc.last_operator,
    }


def issue_pda_device_token(device_id: str | None = None) -> str:
    """Create or update a KTA PDA Device record and return a fresh raw device token."""
    clean_name = (
        device_id or ""
    ).strip() or f"PDA-{frappe.generate_hash(length=8).upper()}"
    if frappe.db.exists("KTA PDA Device", clean_name):
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_pda_device_token(raw_token)
        now = now_datetime()
        ip_addr, user_agent = _extract_request_meta()
        frappe.db.set_value(
            "KTA PDA Device",
            clean_name,
            {
                "enabled": 1,
                "token_hash": token_hash,
                "authorized_by": getattr(frappe.session, "user", None)
                or "Administrator",
                "authorized_on": now,
                "last_seen_on": now,
                "last_ip": ip_addr,
                "user_agent": user_agent,
            },
        )
        return raw_token

    raw_token, _ = register_pda_device(device_name=clean_name)
    return raw_token


def get_valid_pda_device_from_token(token: str | None) -> dict | None:
    """Validate raw device token against enabled KTA PDA Device records."""
    if not token or not isinstance(token, str):
        return None
    clean_token = token.strip()
    if not clean_token or not clean_token.isascii():
        return None

    token_hash = _hash_pda_device_token(clean_token)
    device = frappe.db.get_value(
        "KTA PDA Device",
        {"token_hash": token_hash, "enabled": 1},
        [
            "name",
            "device_name",
            "enabled",
            "authorized_by",
            "authorized_on",
            "last_seen_on",
            "last_operator",
        ],
        as_dict=True,
    )
    return dict(device) if device else None


def verify_pda_device_token(token: str | None) -> bool:
    """Return True if raw token matches an enabled KTA PDA Device record."""
    return bool(get_valid_pda_device_from_token(token))


def get_current_pda_device() -> dict | None:
    """Return active KTA PDA Device record for the request's kta_pda_device cookie."""
    req = getattr(frappe.local, "request", None)
    cookies = getattr(req, "cookies", None) if req else None
    if not cookies:
        return None
    raw_token = cookies.get(PDA_DEVICE_COOKIE)
    if not raw_token:
        return None
    return get_valid_pda_device_from_token(unquote(raw_token))


def has_valid_pda_device_cookie() -> bool:
    """Return True if the active HTTP request carries a valid kta_pda_device cookie."""
    return bool(get_current_pda_device())


def set_pda_device_cookie(
    raw_token: str | None = None, device_id: str | None = None
) -> str:
    """Write a PDA device token as an HTTP-only cookie, issuing one if raw_token is omitted."""
    token = raw_token or issue_pda_device_token(device_id=device_id)
    cookie_manager = getattr(frappe.local, "cookie_manager", None)
    if cookie_manager:
        req = getattr(frappe.local, "request", None)
        cookie_manager.set_cookie(
            PDA_DEVICE_COOKIE,
            token,
            max_age=PDA_DEVICE_TTL_SECONDS,
            httponly=True,
            samesite="Lax",
            secure=bool(getattr(req, "is_secure", False)),
        )
    return token


def clear_pda_device_cookie() -> None:
    """Delete the PDA device authorization cookie if cookie_manager is available."""
    cookie_manager = getattr(frappe.local, "cookie_manager", None)
    if cookie_manager:
        cookie_manager.delete_cookie(PDA_DEVICE_COOKIE)


def _touch_pda_device_usage(device_name: str, operator: str | None = None) -> None:
    """Update device last_seen_on/IP/UA (throttled 300s unless operator is provided)."""
    if not device_name:
        return
    cache_key = f"{_PDA_DEVICE_TOUCH_PREFIX}{device_name}"
    if not operator and frappe.cache().get_value(cache_key, expires=True):
        return

    ip_addr, user_agent = _extract_request_meta()
    updates: dict = {
        "last_seen_on": now_datetime(),
        "last_ip": ip_addr,
        "user_agent": user_agent,
    }
    if operator:
        updates["last_operator"] = operator

    frappe.db.set_value(
        "KTA PDA Device",
        device_name,
        updates,
        update_modified=False,
    )
    frappe.cache().set_value(cache_key, 1, expires_in_sec=_PDA_DEVICE_TOUCH_TTL_SEC)


def _is_authorized_pda_user(user: str | None = None) -> bool:
    """Return True if user is authenticated and holds at least one ALL_PDA_ROLES."""
    target_user = user or getattr(frappe.session, "user", None)
    if not target_user or target_user == "Guest":
        return False
    return bool(set(frappe.get_roles(target_user)).intersection(ALL_PDA_ROLES))


_is_authorized_stock_user = _is_authorized_pda_user


def get_authorized_menu_categories(user: str | None = None) -> list[dict]:
    """Return JSON-serializable PDA menu categories/screens authorized for the user."""
    target_user = user or getattr(frappe.session, "user", None)
    if not target_user or target_user == "Guest":
        return []

    user_roles = set(frappe.get_roles(target_user))
    categories: list[dict] = []
    for category in PDA_MODULE_REGISTRY:
        cat_roles = set(category.get("allowed_roles") or ())
        if cat_roles and not user_roles.intersection(cat_roles):
            continue

        authorized_items = []
        for item in category.get("items") or ():
            item_roles = set(item.get("allowed_roles") or cat_roles)
            if item_roles and not user_roles.intersection(item_roles):
                continue
            authorized_items.append(
                {
                    "key": item["key"],
                    "title": item["title"],
                    "subtitle": item["subtitle"],
                    "icon": item["icon"],
                    "accent": item["accent"],
                }
            )

        if authorized_items:
            categories.append(
                {
                    "key": category["key"],
                    "title": category["title"],
                    "icon": category["icon"],
                    "items": authorized_items,
                }
            )
    return categories


def _require_authorized_device_or_user() -> None:
    """Reject Guest requests lacking a valid device cookie or unauthorized users."""
    if _is_authorized_pda_user():
        return
    if frappe.session.user == "Guest" and has_valid_pda_device_cookie():
        return
    frappe.throw(
        _("Bu PDA terminaline erişim yetkiniz bulunmamaktadır."),
        frappe.PermissionError,
    )


def _employee_has_pda_pin(employee_name: str) -> bool:
    """Return True if an encrypted PDA PIN is stored for the employee."""
    pin = get_decrypted_password(
        "Employee",
        employee_name,
        fieldname="custom_pda_pin",
        raise_exception=False,
    )
    return bool(pin)


def get_pda_operators(only_with_pin: bool = False) -> list[dict]:
    """Return active employees linked to enabled users holding any PDA module role."""
    employees = frappe.get_all(
        "Employee",
        filters={
            "status": "Active",
            "user_id": ["is", "set"],
        },
        fields=["name", "employee", "employee_name", "department", "user_id"],
        order_by="employee_name asc",
    )
    user_ids = list({emp.user_id for emp in employees if emp.user_id})
    if not user_ids:
        return []

    enabled_users = set(
        frappe.get_all(
            "User",
            filters={"name": ["in", user_ids], "enabled": 1},
            pluck="name",
        )
    )
    if not enabled_users:
        return []

    operators: list[dict] = []
    for emp in employees:
        if emp.user_id not in enabled_users:
            continue
        if not _is_authorized_pda_user(emp.user_id):
            continue
        has_pin = _employee_has_pda_pin(emp.name)
        if only_with_pin and not has_pin:
            continue
        operators.append(
            {
                "employee": emp.employee or emp.name,
                "name": emp.name,
                "employee_name": emp.employee_name,
                "department": emp.department,
                "user_id": emp.user_id,
                "has_pin": has_pin,
            }
        )
    return operators


def _get_active_operator_profile(
    user_id: str | None, operators: list[dict]
) -> dict | None:
    """Return operator dict for the current authenticated user, or None for Guest."""
    if not user_id or user_id == "Guest":
        return None

    for operator in operators:
        if operator["user_id"] == user_id:
            return operator

    emp = frappe.db.get_value(
        "Employee",
        {"user_id": user_id, "status": "Active"},
        ["name", "employee", "employee_name", "department", "user_id"],
        as_dict=True,
    )
    if not emp:
        return None

    return {
        "employee": emp.employee or emp.name,
        "name": emp.name,
        "employee_name": emp.employee_name,
        "department": emp.department,
        "user_id": emp.user_id,
        "has_pin": _employee_has_pda_pin(emp.name),
    }


def _ensure_login_manager():
    """Return active LoginManager, safely bootstrapping request/cookie state in tests."""
    from frappe.auth import CookieManager, LoginManager
    from frappe.utils import set_request

    if not getattr(frappe.local, "request", None):
        set_request(path="/")
    if not getattr(frappe.local, "request_ip", None):
        frappe.local.request_ip = "127.0.0.1"
    if not getattr(frappe.local, "cookie_manager", None):
        frappe.local.cookie_manager = CookieManager()

    login_manager = getattr(frappe.local, "login_manager", None)
    if not login_manager:
        current_user = getattr(frappe.session, "user", None)
        login_manager = LoginManager()
        frappe.local.login_manager = login_manager
        if current_user and current_user != "Guest" and frappe.session.user == "Guest":
            frappe.set_user(current_user)
            login_manager.user = current_user
    return login_manager


def _validate_pda_operator_record(employee: str) -> frappe._dict:
    """Validate that employee is active and linked to an enabled authorized PDA user."""
    emp = frappe.db.get_value(
        "Employee",
        employee,
        ["name", "employee_name", "status", "department", "user_id"],
        as_dict=True,
    )
    if (
        not emp
        or emp.status != "Active"
        or not emp.user_id
        or cint(frappe.db.get_value("User", emp.user_id, "enabled")) != 1
        or not _is_authorized_pda_user(emp.user_id)
    ):
        frappe.throw(
            _("Seçilen personel PDA girişi için yetkili veya aktif değil."),
            frappe.ValidationError,
        )
    return emp


def _verify_pin_with_rate_limit(employee_name: str, clean_pin: str) -> None:
    """Check 4-digit PIN with 5-attempt / 300s rate-limit lockout via cache."""
    fail_key = f"pda_pin_fail:{employee_name}"
    fail_count = cint(frappe.cache().get_value(fail_key, expires=True) or 0)
    if fail_count >= _PDA_PIN_MAX_FAILURES:
        frappe.throw(
            _("Çok fazla hatalı PIN denemesi. Lütfen 5 dakika sonra tekrar deneyin."),
            frappe.ValidationError,
        )

    stored_pin = get_decrypted_password(
        "Employee",
        employee_name,
        fieldname="custom_pda_pin",
        raise_exception=False,
    )
    if not stored_pin:
        frappe.throw(
            _("Bu personel için henüz PDA PIN kodu tanımlanmamış."),
            frappe.ValidationError,
        )

    if not hmac.compare_digest(str(stored_pin), clean_pin):
        new_count = fail_count + 1
        frappe.cache().set_value(
            fail_key, new_count, expires_in_sec=_PDA_PIN_LOCKOUT_SECONDS
        )
        if new_count >= _PDA_PIN_MAX_FAILURES:
            frappe.throw(
                _("Çok fazla hatalı PIN denemesi. Hesap 5 dakika süreyle kilitlendi."),
                frappe.ValidationError,
            )
        remaining = _PDA_PIN_MAX_FAILURES - new_count
        frappe.throw(
            _("Hatalı PIN kodu. Kalan deneme hakkı: {0}.").format(remaining),
            frappe.ValidationError,
        )

    frappe.cache().delete_value(fail_key)


@frappe.whitelist(allow_guest=True)
def get_pda_boot_data() -> dict:
    """Return PDA hub boot payload including lock state, device registration, operators, and menu tree."""
    _require_authorized_device_or_user()
    current_user = frappe.session.user or "Guest"
    device = get_current_pda_device()
    is_registered_device = bool(device)
    if device:
        _touch_pda_device_usage(device["name"])

    operators = get_pda_operators(only_with_pin=True) if is_registered_device else []
    active_operator = _get_active_operator_profile(current_user, operators)
    open_picking_count = frappe.db.count(
        "KTA Line Replenishment Order",
        {"status": ["in", ["Draft", "In Progress"]]},
    )
    return {
        "is_locked": current_user == "Guest",
        "current_user": current_user,
        "active_operator": active_operator,
        "device_authorized": is_registered_device,
        "is_registered_device": is_registered_device,
        "device_name": device["device_name"] if device else None,
        "is_pda_pin_session": is_pda_pin_session(),
        "inactivity_timeout_sec": PDA_INACTIVITY_TIMEOUT_SEC,
        "operators": operators,
        "open_picking_count": cint(open_picking_count),
        "menu_categories": get_authorized_menu_categories(current_user),
    }


@frappe.whitelist(allow_guest=True, methods=["POST"])
def verify_pda_pin(employee: str, pin: str) -> dict:
    """Verify operator 4-digit PIN on a registered terminal and switch session via login_as."""
    device = get_current_pda_device()
    if not device:
        frappe.throw(
            _("Bu cihaz paylaşımlı PDA terminali olarak kayıtlı değil."),
            frappe.PermissionError,
        )

    clean_employee = str(employee or "").strip()
    clean_pin = str(pin or "").strip()
    if not clean_employee:
        frappe.throw(_("Personel seçimi zorunludur."), frappe.ValidationError)
    if not _PDA_PIN_RE.fullmatch(clean_pin):
        frappe.throw(
            _("PIN kodu tam olarak 4 sayısal rakamdan oluşmalıdır."),
            frappe.ValidationError,
        )

    emp = _validate_pda_operator_record(clean_employee)
    _verify_pin_with_rate_limit(emp.name, clean_pin)

    login_manager = _ensure_login_manager()
    frappe.local.flags._kta_pin_login_in_progress = True
    try:
        login_manager.login_as(emp.user_id)
    finally:
        frappe.local.flags._kta_pin_login_in_progress = False

    mark_pda_pin_session()
    _touch_pda_device_usage(device["name"], operator=emp.name)

    csrf_token = frappe.sessions.get_csrf_token()
    open_picking_count = cint(
        frappe.db.count(
            "KTA Line Replenishment Order",
            {"status": ["in", ["Draft", "In Progress"]]},
        )
    )
    trans_payload = _build_pda_translations_payload(emp.user_id)
    frappe.local.lang = trans_payload["lang"]

    return {
        "ok": True,
        "user": emp.user_id,
        "employee": emp.name,
        "employee_name": emp.employee_name,
        "is_pda_pin_session": True,
        "csrf_token": csrf_token,
        "menu_categories": get_authorized_menu_categories(emp.user_id),
        "open_picking_count": open_picking_count,
        **trans_payload,
    }


@frappe.whitelist(allow_guest=True, methods=["POST"])
def pda_handover_logout() -> dict:
    """Log out the active operator session; keep registered device cookie or signal login redirect."""
    _require_authorized_device_or_user()
    device = get_current_pda_device()
    clear_pda_pin_session()

    if frappe.session.user != "Guest":
        login_manager = _ensure_login_manager()
        login_manager.logout()
        if frappe.session.user != "Guest":
            frappe.set_user("Guest")

    is_registered = bool(device)
    if not is_registered:
        clear_pda_device_cookie()

    csrf_token = frappe.sessions.get_csrf_token()
    trans_payload = _build_pda_translations_payload("Guest")
    frappe.local.lang = trans_payload["lang"]

    return {
        "ok": True,
        "is_locked": True,
        "device_authorized": is_registered,
        "is_registered_device": is_registered,
        "redirect_to_login": not is_registered,
        "csrf_token": csrf_token,
        **trans_payload,
    }


def _require_pda_operator() -> str:
    """Ensure the active Frappe session belongs to an authorized PDA user."""
    if not _is_authorized_pda_user():
        frappe.throw(
            _("Bu işlem için yetkili PDA kullanıcı oturumu gereklidir."),
            frappe.PermissionError,
        )
    return frappe.session.user


def _require_pda_screen_access(screen_keys: str | tuple[str, ...]) -> str:
    """Ensure the active session user holds access to at least one requested PDA screen."""
    target_user = _require_pda_operator()
    required = (screen_keys,) if isinstance(screen_keys, str) else tuple(screen_keys)
    authorized_screens = {
        item["key"]
        for category in get_authorized_menu_categories(target_user)
        for item in category.get("items") or ()
    }
    if not authorized_screens.intersection(required):
        frappe.throw(
            _("Bu PDA ekranına erişim yetkiniz bulunmamaktadır."),
            frappe.PermissionError,
        )
    return target_user


def _ancestor_matches_depot_code(warehouse_name: str | None, depot_code: str) -> bool:
    """Return True when a group warehouse name begins with the exact depot code."""
    normalized = (warehouse_name or "").strip().upper()
    code = (depot_code or "").strip().upper()
    if not (normalized and code):
        return False
    return normalized == code or normalized.startswith((f"{code} ", f"{code}-"))


def _warehouse_has_prefix_ancestor(wh: dict, depot_code: str) -> bool:
    """Verify via NestedSet (or parent chain fallback) that wh belongs to depot_code."""
    lft = cint(wh.get("lft"))
    rgt = cint(wh.get("rgt"))
    if lft > 0 and rgt >= lft:
        filters: dict[str, object] = {
            "lft": ["<=", lft],
            "rgt": [">=", rgt],
            "is_group": 1,
        }
        if wh.get("company"):
            filters["company"] = wh.get("company")
        ancestors = frappe.get_all(
            "Warehouse",
            filters=filters,
            fields=["warehouse_name"],
            limit_page_length=50,
        )
        return any(
            _ancestor_matches_depot_code(a.get("warehouse_name"), depot_code)
            for a in ancestors
        )

    parent = wh.get("parent_warehouse")
    visited: set[str] = set()
    while parent and parent not in visited:
        visited.add(parent)
        parent_meta = frappe.db.get_value(
            "Warehouse",
            parent,
            ["warehouse_name", "parent_warehouse"],
            as_dict=True,
        )
        if not parent_meta:
            break
        if _ancestor_matches_depot_code(parent_meta.get("warehouse_name"), depot_code):
            return True
        parent = parent_meta.get("parent_warehouse")
    return False


def _select_warehouse_match(matches: list[dict], code: str) -> dict | None:
    """Select a single Warehouse match, preferring active leaves and guarding ambiguity."""
    if not matches:
        return None

    active_leaf = [m for m in matches if not cint(m.is_group) and not cint(m.disabled)]
    if len(active_leaf) == 1:
        return active_leaf[0]
    if len(active_leaf) > 1:
        default_company = frappe.defaults.get_user_default(
            "Company"
        ) or frappe.db.get_single_value("Global Defaults", "default_company")
        if default_company:
            company_leaf = [m for m in active_leaf if m.company == default_company]
            if len(company_leaf) == 1:
                return company_leaf[0]
        frappe.throw(
            _("Birden fazla depo eşleşti, lütfen şirket ekiyle tarayın: {0}").format(
                code
            ),
            frappe.ValidationError,
        )

    return matches[0]


def _lookup_warehouse_record(barcode: str, company: str | None = None) -> dict | None:
    """Find a Warehouse by exact name, warehouse_name, or SAP depot-prefixed code."""
    code = (barcode or "").strip()
    if not code:
        return None

    fields = [
        "name",
        "warehouse_name",
        "company",
        "is_group",
        "disabled",
        "lft",
        "rgt",
        "parent_warehouse",
    ]
    exact = frappe.db.get_value("Warehouse", {"name": code}, fields, as_dict=True)
    if exact and (not company or exact.company == company):
        return exact

    base_filters: dict[str, object] = {}
    if company:
        base_filters["company"] = company

    matches = frappe.get_all(
        "Warehouse",
        filters={**base_filters, "warehouse_name": code},
        fields=fields,
        order_by="is_group asc, disabled asc, name asc",
        limit_page_length=10,
    )
    if matches:
        return _select_warehouse_match(matches, code)

    sap_match = _SAP_PREFIXED_WAREHOUSE_RE.match(code)
    if not sap_match:
        return None

    depot_code, shelf_code = sap_match.group(1), sap_match.group(2).strip()
    if not shelf_code:
        return None

    candidates = frappe.get_all(
        "Warehouse",
        filters={**base_filters, "warehouse_name": shelf_code},
        fields=fields,
        order_by="is_group asc, disabled asc, name asc",
        limit_page_length=20,
    )
    scoped = [
        candidate
        for candidate in candidates
        if _warehouse_has_prefix_ancestor(candidate, depot_code)
    ]
    return _select_warehouse_match(scoped, code)


def resolve_warehouse_barcode(barcode: str, company: str | None = None) -> dict:
    """Resolve a scanned warehouse barcode to an active non-group Warehouse record."""
    code = (barcode or "").strip()
    wh = _lookup_warehouse_record(code, company=company)
    if not wh:
        frappe.throw(
            _("Depo barkodu bulunamadı: {0}").format(code), frappe.ValidationError
        )
    if cint(wh.disabled):
        frappe.throw(
            _("Depo pasif durumda: {0}").format(wh.name), frappe.ValidationError
        )
    if cint(wh.is_group):
        frappe.throw(
            _("Grup depo seçilemez: {0}").format(wh.name), frappe.ValidationError
        )
    return {
        "name": wh.name,
        "warehouse_name": wh.warehouse_name,
        "company": wh.company,
        "is_group": cint(wh.is_group),
    }


def _resolve_effective_label_batch(label: dict) -> tuple[str | None, str | None]:
    """Resolve effective box (batch_no, item_code) preferring sut_barcode when it matches a Batch."""
    sut_code = (label.get("sut_barcode") or "").strip()
    if sut_code:
        sut_batch = frappe.db.get_value(
            "Batch", sut_code, ["name", "item"], as_dict=True
        )
        if sut_batch and (
            not label.get("item_code") or sut_batch.item == label.get("item_code")
        ):
            return sut_batch.name, label.get("item_code") or sut_batch.item

    batch_no = (label.get("batch") or "").strip() or None
    if batch_no:
        return batch_no, label.get("item_code") or frappe.db.get_value(
            "Batch", batch_no, "item"
        )
    return None, None


def _resolve_box_label_and_batch(
    barcode: str,
    fallback_label_name: bool = False,
) -> tuple[dict | None, str | None, str | None]:
    """Resolve a box label or batch barcode into (label_doc, batch_no, item_code)."""
    code = (barcode or "").strip()
    if not code:
        return None, None, None

    label_fields = [
        "name",
        "item_code",
        "batch",
        "label_type",
        "sut_barcode",
        "qty",
        "target_warehouse",
    ]
    label = frappe.db.get_value(
        "KTA Stock Label",
        {"sut_barcode": code, "label_type": ["in", list(_LABEL_TYPES)]},
        label_fields,
        as_dict=True,
        order_by="modified desc",
    )
    if label:
        batch_no, item_code = _resolve_effective_label_batch(label)
        if batch_no:
            return label, batch_no, item_code

    batch_doc = frappe.db.get_value(
        "Batch",
        code,
        ["name", "item", "expiry_date", "stock_uom"],
        as_dict=True,
    )
    if batch_doc:
        linked_labels = frappe.get_all(
            "KTA Stock Label",
            filters={
                "item_code": batch_doc.item,
                "label_type": ["in", list(_LABEL_TYPES)],
            },
            or_filters=[
                ["sut_barcode", "=", batch_doc.name],
                ["batch", "=", batch_doc.name],
            ],
            fields=label_fields,
            order_by="modified desc",
            limit_page_length=1,
        )
        linked_label = linked_labels[0] if linked_labels else None
        return linked_label, batch_doc.name, batch_doc.item

    if (
        fallback_label_name
        and code.isascii()
        and code.isdigit()
        and frappe.db.exists("KTA Stock Label", code)
    ):
        by_name = frappe.db.get_value(
            "KTA Stock Label",
            {"name": code, "label_type": ["in", list(_LABEL_TYPES)]},
            label_fields,
            as_dict=True,
        )
        if by_name and str(by_name.name) == code:
            batch_no, item_code = _resolve_effective_label_batch(by_name)
            if batch_no:
                return by_name, batch_no, item_code

    return None, None, None


def _build_batch_scan_payload(
    label: dict | None,
    batch_no: str,
    item_code: str,
    balances: list[dict],
    kind: str | None = None,
) -> dict:
    """Build normalized batch scan response dictionary from label, metadata, and balances."""
    item_meta = (
        frappe.db.get_value("Item", item_code, ["item_name", "stock_uom"], as_dict=True)
        or {}
    )
    batch_meta = (
        frappe.db.get_value(
            "Batch", batch_no, ["expiry_date", "stock_uom"], as_dict=True
        )
        or {}
    )
    expiry_raw = batch_meta.get("expiry_date")
    clean_balances = [
        {"warehouse": b["warehouse"], "qty": flt(b.get("qty"))} for b in balances
    ]
    total_qty = flt(sum(b["qty"] for b in clean_balances))

    payload = {
        "item_code": item_code,
        "item_name": item_meta.get("item_name"),
        "stock_uom": item_meta.get("stock_uom") or batch_meta.get("stock_uom"),
        "batch_no": batch_no,
        "base_lot": extract_base_lot(batch_no)
        if is_standard_kta_box_batch(batch_no)
        else batch_no,
        "is_standard_batch": is_standard_kta_box_batch(batch_no),
        "is_base_lot": False,
        "label_name": str(label.name) if label else None,
        "label_type": label.get("label_type") if label else None,
        "sut_barcode": label.get("sut_barcode") if label else None,
        "expiry_date": str(expiry_raw) if expiry_raw else None,
        "total_qty": total_qty,
        "balances": clean_balances,
        "child_boxes": [],
    }
    if kind:
        payload["kind"] = kind
    return payload


@frappe.whitelist()
def pda_scan_box(barcode: str) -> dict:
    """Resolve a box barcode (sut_barcode or Batch) and return non-empty warehouse balances."""
    _require_pda_screen_access(("split", "merge", "transfer", "lookup"))
    code = (barcode or "").strip()
    label, batch_no, item_code = _resolve_box_label_and_batch(
        code, fallback_label_name=True
    )
    if not batch_no or not item_code:
        frappe.throw(
            _("Koli veya parti barkodu bulunamadı: {0}").format(code),
            frappe.ValidationError,
        )

    balances = get_batch_ledger_balances(item_code, batch_no)
    total_qty = flt(sum(flt(b.get("qty")) for b in balances))
    if not balances or total_qty <= _EPSILON:
        frappe.throw(
            _("Bu partide kullanılabilir stok bakiyesi bulunmamaktadır: {0}").format(
                batch_no
            ),
            frappe.ValidationError,
        )

    return _build_batch_scan_payload(label, batch_no, item_code, balances)


def _parse_split_qtys(split_qtys: list[float] | tuple[float, ...] | str) -> list[float]:
    """Parse and validate positive split quantities from list or JSON string."""
    raw = split_qtys
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            frappe.throw(_("Geçersiz bölme miktarları biçimi."), frappe.ValidationError)

    if not isinstance(raw, (list, tuple)) or not raw:
        frappe.throw(_("En az bir bölme miktarı girilmelidir."), frappe.ValidationError)

    qtys: list[float] = []
    for entry in raw:
        val = flt(entry)
        if val <= _EPSILON:
            frappe.throw(
                _("Bölme miktarları sıfırdan büyük olmalıdır."), frappe.ValidationError
            )
        qtys.append(val)
    return qtys


@frappe.whitelist(methods=["POST"])
def pda_package_split(
    item_code: str,
    source_warehouse: str,
    source_batch: str,
    split_qtys: list[float] | str,
    reprint_source_label: int = 1,
) -> dict:
    """Split quantities out of a box batch into new KTA boxes and optionally reprint source label."""
    _require_pda_screen_access("split")
    clean_item = (item_code or "").strip()
    clean_warehouse = (source_warehouse or "").strip()
    clean_batch = (source_batch or "").strip()
    if not (clean_item and clean_warehouse and clean_batch):
        frappe.throw(
            _("Ürün, kaynak depo ve kaynak parti bilgileri zorunludur."),
            frappe.ValidationError,
        )

    parsed_qtys = _parse_split_qtys(split_qtys)
    balances = get_batch_ledger_balances(clean_item, clean_batch)
    available_qty = flt(
        next(
            (b.get("qty") for b in balances if b.get("warehouse") == clean_warehouse),
            0.0,
        )
    )
    if available_qty <= _EPSILON:
        frappe.throw(
            _("Kaynak depoda bu parti için kullanılabilir stok bulunmamaktadır."),
            frappe.ValidationError,
        )

    total_split_qty = flt(sum(parsed_qtys))
    if total_split_qty - available_qty > _EPSILON:
        frappe.throw(
            _(
                "Bölünecek toplam miktar ({0}) mevcut stoktan ({1}) fazla olamaz."
            ).format(total_split_qty, available_qty),
            frappe.ValidationError,
        )

    if (
        is_standard_kta_box_batch(clean_batch)
        and len(parsed_qtys) == 1
        and abs(total_split_qty - available_qty) <= _EPSILON
    ):
        frappe.throw(
            _("Standart KTA kolisinin tamamı tek bir yeni koliye bölünemez."),
            frappe.ValidationError,
        )

    repack_result = create_package_split_repack(
        item_code=clean_item,
        source_warehouse=clean_warehouse,
        target_warehouse=clean_warehouse,
        source_batch=clean_batch,
        split_qtys=parsed_qtys,
        remarks=_("PDA Koli Bölme: {0} ({1})").format(clean_batch, clean_warehouse),
        ignore_reco_lock=False,
    )

    remaining_qty = flt(max(0.0, available_qty - total_split_qty), 6)
    if remaining_qty <= _EPSILON:
        remaining_qty = 0.0

    source_label_name = None
    source_label_reprinted = False
    queued_reprint_count = 0

    if remaining_qty > _EPSILON and cint(reprint_source_label) == 1:
        src_label = frappe.db.get_value(
            "KTA Stock Label",
            {
                "item_code": clean_item,
                "batch": clean_batch,
                "label_type": ["in", list(_LABEL_TYPES)],
            },
            "name",
            order_by="modified desc",
        )
        if src_label:
            source_label_name = str(src_label)
            print_res = enqueue_print_labels_by_names(
                [source_label_name],
                user=frappe.session.user,
                source_doctype="Stock Entry",
                source_name=repack_result["stock_entry"],
            )
            queued_reprint_count = cint(print_res.get("queued"))
            source_label_reprinted = queued_reprint_count > 0

    return {
        "ok": True,
        "stock_entry": repack_result["stock_entry"],
        "base_lot": repack_result["base_lot"],
        "source_batch": clean_batch,
        "source_warehouse": clean_warehouse,
        "remaining_qty": remaining_qty,
        "created_batches": repack_result["created_batches"],
        "source_label_name": source_label_name,
        "source_label_reprinted": source_label_reprinted,
        "queued_reprint_count": queued_reprint_count,
    }


def _parse_merge_source_boxes(source_boxes: list[dict] | str) -> list[dict]:
    """Parse and validate >= 2 source box dicts from JSON string or Python sequence."""
    raw = source_boxes
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            frappe.throw(
                _("Geçersiz kaynak koli listesi biçimi."), frappe.ValidationError
            )

    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        frappe.throw(
            _("Birleştirme için en az 2 kaynak koli seçilmelidir."),
            frappe.ValidationError,
        )

    parsed: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            frappe.throw(_("Geçersiz kaynak koli girdisi."), frappe.ValidationError)
        batch_no = str(entry.get("batch_no") or "").strip()
        warehouse = str(entry.get("warehouse") or "").strip()
        if not batch_no or not warehouse:
            frappe.throw(
                _("Her kaynak koli için parti ve depo bilgisi zorunludur."),
                frappe.ValidationError,
            )
        parsed_entry: dict[str, object] = {
            "batch_no": batch_no,
            "warehouse": warehouse,
        }
        if "qty" in entry and entry.get("qty") is not None and entry.get("qty") != "":
            parsed_entry["qty"] = entry.get("qty")
        parsed.append(parsed_entry)
    return parsed


@frappe.whitelist(methods=["POST"])
def pda_package_merge(
    source_boxes: list[dict] | str,
    target_warehouse_barcode: str | None = None,
    allow_mixed_lots: int = 0,
) -> dict:
    """Merge 2+ same-item source boxes into one KTA box and print its label once."""
    _require_pda_screen_access("merge")
    parsed_boxes = _parse_merge_source_boxes(source_boxes)

    item_codes: list[str] = []
    for box in parsed_boxes:
        batch_item = frappe.db.get_value("Batch", box["batch_no"], "item")
        if not batch_item:
            frappe.throw(
                _("Parti bulunamadı: {0}").format(box["batch_no"]),
                frappe.ValidationError,
            )
        item_codes.append(batch_item)

    if len(set(item_codes)) != 1:
        frappe.throw(
            _("Farklı ürün kodlarına ait koliler birleştirilemez."),
            frappe.ValidationError,
        )
    item_code = item_codes[0]

    first_wh_meta = resolve_warehouse_barcode(parsed_boxes[0]["warehouse"])
    company = first_wh_meta["company"]
    clean_target_code = (target_warehouse_barcode or "").strip()
    if clean_target_code:
        target_warehouse = resolve_warehouse_barcode(
            clean_target_code, company=company
        )["name"]
    else:
        target_warehouse = first_wh_meta["name"]

    res = create_package_merge_repack(
        item_code=item_code,
        source_boxes=parsed_boxes,
        target_warehouse=target_warehouse,
        allow_mixed_lots=bool(cint(allow_mixed_lots)),
    )

    label_info = frappe.db.get_value(
        "KTA Stock Label",
        {
            "item_code": item_code,
            "batch": res["target_batch"],
            "label_type": ["in", list(_LABEL_TYPES)],
        },
        ["name", "quality_ref"],
        as_dict=True,
        order_by="modified desc",
    )

    return {
        "ok": True,
        **res,
        "target_label_name": str(label_info.name) if label_info else None,
        "quality_ref": label_info.quality_ref
        if label_info
        else ("KARMA LOT" if res["is_mixed_lot"] else None),
        "owner": frappe.session.user,
    }


def _resolve_transfer_rate(
    item_code: str,
    warehouse: str,
    posting_date: str,
    posting_time: str,
    company: str,
    qty: float,
    batch_no: str | None = None,
) -> float:
    """Return incoming valuation rate for transfer, falling back to Bin valuation rate."""
    rate = flt(
        get_incoming_rate(
            {
                "item_code": item_code,
                "warehouse": warehouse,
                "posting_date": posting_date,
                "posting_time": posting_time,
                "company": company,
                "qty": -abs(flt(qty)),
                "batch_no": batch_no,
            },
            raise_error_if_no_rate=False,
        )
    )
    if rate <= 0:
        rate = flt(
            frappe.db.get_value(
                "Bin",
                {"item_code": item_code, "warehouse": warehouse},
                "valuation_rate",
            )
        )
    return rate


def _parse_transfer_boxes(
    boxes: list[dict] | str | None,
    item_code: str | None = None,
    batch_no: str | None = None,
    source_warehouse: str | None = None,
    qty: float | None = None,
) -> list[dict]:
    """Parse and validate 1+ transfer box dicts from batch list or legacy singular kwargs."""
    if boxes is not None:
        raw = boxes
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                frappe.throw(
                    _("Geçersiz transfer koli listesi biçimi."),
                    frappe.ValidationError,
                )

        if not isinstance(raw, (list, tuple)) or len(raw) < 1:
            frappe.throw(
                _("Transfer için en az 1 koli seçilmelidir."),
                frappe.ValidationError,
            )

        parsed: list[dict] = []
        for entry in raw:
            if not isinstance(entry, dict):
                frappe.throw(
                    _("Geçersiz transfer koli girdisi."),
                    frappe.ValidationError,
                )
            clean_item = str(entry.get("item_code") or "").strip()
            clean_batch = str(entry.get("batch_no") or "").strip()
            clean_source_wh = str(
                entry.get("source_warehouse") or entry.get("warehouse") or ""
            ).strip()
            if not (clean_item and clean_batch and clean_source_wh):
                frappe.throw(
                    _(
                        "Her transfer kolisi için ürün, parti ve kaynak depo bilgisi zorunludur."
                    ),
                    frappe.ValidationError,
                )
            parsed_entry: dict[str, object] = {
                "item_code": clean_item,
                "batch_no": clean_batch,
                "source_warehouse": clean_source_wh,
            }
            if (
                "qty" in entry
                and entry.get("qty") is not None
                and entry.get("qty") != ""
            ):
                parsed_entry["qty"] = entry.get("qty")
            parsed.append(parsed_entry)
    else:
        clean_item = (item_code or "").strip()
        clean_batch = (batch_no or "").strip()
        clean_source_wh = (source_warehouse or "").strip()
        if not (clean_item and clean_batch and clean_source_wh):
            frappe.throw(
                _("Ürün, parti, kaynak depo ve hedef depo bilgileri zorunludur."),
                frappe.ValidationError,
            )
        single_entry: dict[str, object] = {
            "item_code": clean_item,
            "batch_no": clean_batch,
            "source_warehouse": clean_source_wh,
        }
        if qty is not None and qty != "":
            single_entry["qty"] = qty
        parsed = [single_entry]

    seen_pairs: set[tuple[str, str]] = set()
    for entry in parsed:
        pair = (str(entry["batch_no"]), str(entry["source_warehouse"]))
        if pair in seen_pairs:
            frappe.throw(
                _(
                    "Aynı parti ve kaynak depo birden fazla kez transfer edilemez: {0} ({1})"
                ).format(pair[0], pair[1]),
                frappe.ValidationError,
            )
        seen_pairs.add(pair)

    return parsed


def _get_valid_source_warehouse_meta(
    source_warehouse: str, wh_cache: dict[str, dict]
) -> dict:
    """Resolve and validate active non-group source warehouse using local cache."""
    if source_warehouse not in wh_cache:
        meta = frappe.db.get_value(
            "Warehouse",
            source_warehouse,
            ["name", "company", "is_group", "disabled"],
            as_dict=True,
        )
        if not meta:
            frappe.throw(
                _("Kaynak depo bulunamadı: {0}").format(source_warehouse),
                frappe.ValidationError,
            )
        if cint(meta.is_group) or cint(meta.disabled):
            frappe.throw(
                _("Kaynak depo işlem için uygun değil: {0}").format(source_warehouse),
                frappe.ValidationError,
            )
        wh_cache[source_warehouse] = meta
    return wh_cache[source_warehouse]


def _validate_and_resolve_transfer_rows(
    parsed_boxes: list[dict], target_warehouse_barcode: str
) -> tuple[str, dict, list[dict]]:
    """Validate source warehouses, single company, target shelf, and full-box qtys."""
    wh_cache: dict[str, dict] = {}
    company: str | None = None

    for entry in parsed_boxes:
        meta = _get_valid_source_warehouse_meta(entry["source_warehouse"], wh_cache)
        if company is None:
            company = meta.company
        elif meta.company != company:
            frappe.throw(
                _("Farklı şirketlere ait koliler aynı transferde birleştirilemez."),
                frappe.ValidationError,
            )

    target_wh = resolve_warehouse_barcode(target_warehouse_barcode, company=company)
    target_warehouse = target_wh["name"]
    resolved_rows: list[dict] = []

    for entry in parsed_boxes:
        clean_item = entry["item_code"]
        clean_batch = entry["batch_no"]
        clean_source_wh = entry["source_warehouse"]

        if target_warehouse == clean_source_wh:
            frappe.throw(
                _("Hedef depo kaynak depo ile aynı olamaz: {0}").format(clean_batch),
                frappe.ValidationError,
            )

        balances = get_batch_ledger_balances(clean_item, clean_batch)
        available_qty = flt(
            next(
                (
                    b.get("qty")
                    for b in balances
                    if b.get("warehouse") == clean_source_wh
                ),
                0.0,
            )
        )
        if available_qty <= _EPSILON:
            frappe.throw(
                _(
                    "Kaynak depoda bu parti için kullanılabilir stok bulunmamaktadır: {0}"
                ).format(clean_batch),
                frappe.ValidationError,
            )

        raw_qty = entry.get("qty")
        if raw_qty is None or raw_qty == "":
            transfer_qty = available_qty
        else:
            transfer_qty = flt(raw_qty)
            if transfer_qty <= _EPSILON:
                frappe.throw(
                    _("Transfer miktarı sıfırdan büyük olmalıdır."),
                    frappe.ValidationError,
                )
            if abs(transfer_qty - available_qty) > _EPSILON:
                frappe.throw(
                    _(
                        "PDA depolar arası transfer işleminde kolinin tamamı ({0}) transfer edilmelidir: {1}"
                    ).format(available_qty, clean_batch),
                    frappe.ValidationError,
                )

        resolved_rows.append(
            {
                "item_code": clean_item,
                "batch_no": clean_batch,
                "source_warehouse": clean_source_wh,
                "qty": transfer_qty,
                "other_warehouses": [
                    b["warehouse"]
                    for b in balances
                    if b.get("warehouse")
                    and b["warehouse"] != clean_source_wh
                    and abs(flt(b.get("qty"))) > _EPSILON
                ],
            }
        )

    return company or "", target_wh, resolved_rows


def _partition_transfer_rows_for_multi_warehouse(
    resolved_rows: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Route partial-warehouse moves of shared batches to sibling splits, keeping single/reunited moves direct."""
    moving_sources_by_pair: dict[tuple[str, str], set[str]] = {}
    for row in resolved_rows:
        pair = (row["item_code"], row["batch_no"])
        moving_sources_by_pair.setdefault(pair, set()).add(row["source_warehouse"])

    direct_rows: list[dict] = []
    split_rows: list[dict] = []
    for row in resolved_rows:
        pair = (row["item_code"], row["batch_no"])
        moving_sources = moving_sources_by_pair[pair]
        remaining_other_whs = [
            wh for wh in (row.get("other_warehouses") or []) if wh not in moving_sources
        ]
        if remaining_other_whs:
            split_rows.append(row)
        else:
            direct_rows.append(row)

    return direct_rows, split_rows


def _submit_direct_transfer_stock_entry(
    direct_rows: list[dict],
    *,
    company: str,
    target_warehouse: str,
    posting_date: str,
    posting_time: str,
):
    """Create and submit one Material Transfer Stock Entry for direct_rows and sync their box labels."""
    se_items = []
    for row in direct_rows:
        rate = _resolve_transfer_rate(
            item_code=row["item_code"],
            warehouse=row["source_warehouse"],
            posting_date=posting_date,
            posting_time=posting_time,
            company=company,
            qty=row["qty"],
            batch_no=row["batch_no"],
        )
        se_items.append(
            {
                "item_code": row["item_code"],
                "s_warehouse": row["source_warehouse"],
                "t_warehouse": target_warehouse,
                "qty": row["qty"],
                "batch_no": row["batch_no"],
                "use_serial_batch_fields": 1,
                "basic_rate": rate,
                "allow_zero_valuation_rate": 1 if rate <= 0 else 0,
            }
        )

    distinct_sources = list(dict.fromkeys(r["source_warehouse"] for r in direct_rows))
    header_from_wh = distinct_sources[0] if len(distinct_sources) == 1 else None
    if len(direct_rows) == 1:
        r0 = direct_rows[0]
        remarks = _("PDA Depo Transferi: {0} ({1} -> {2})").format(
            r0["batch_no"], r0["source_warehouse"], target_warehouse
        )
    else:
        batch_list = ", ".join(r["batch_no"] for r in direct_rows)
        remarks = _("PDA Toplu Depo Transferi ({0} Koli -> {1}): {2}").format(
            len(direct_rows), target_warehouse, batch_list
        )

    se_payload: dict[str, object] = {
        "doctype": "Stock Entry",
        "stock_entry_type": "Material Transfer",
        "company": company,
        "posting_date": posting_date,
        "posting_time": posting_time,
        "to_warehouse": target_warehouse,
        "remarks": remarks,
        "items": se_items,
    }
    if header_from_wh:
        se_payload["from_warehouse"] = header_from_wh

    se = frappe.get_doc(se_payload)
    se.insert(ignore_permissions=True)
    se.submit()

    _sync_transferred_box_labels(direct_rows, target_warehouse)
    return se


def _sync_transferred_box_labels(
    resolved_rows: list[dict], target_warehouse: str
) -> None:
    """Sync ledger balance and source/target warehouses on transferred KTA Stock Labels."""
    for row in resolved_rows:
        sync_batch_label_to_ledger_balance(row["item_code"], row["batch_no"])
        label_names = frappe.get_all(
            "KTA Stock Label",
            filters={
                "item_code": row["item_code"],
                "label_type": ["in", list(_LABEL_TYPES)],
            },
            or_filters=[
                ["batch", "=", row["batch_no"]],
                ["sut_barcode", "=", row["batch_no"]],
            ],
            pluck="name",
        )
        for label_name in label_names:
            frappe.db.set_value(
                "KTA Stock Label",
                label_name,
                {
                    "source_warehouse": row["source_warehouse"],
                    "target_warehouse": target_warehouse,
                },
                update_modified=False,
            )


@frappe.whitelist(methods=["POST"])
def pda_material_transfer(
    item_code: str | None = None,
    batch_no: str | None = None,
    source_warehouse: str | None = None,
    target_warehouse_barcode: str | None = None,
    qty: float | None = None,
    boxes: list[dict] | str | None = None,
) -> dict:
    """Transfer one or multiple entire box batches to a target shelf in one Stock Entry."""
    _require_pda_screen_access("transfer")
    clean_target_code = (target_warehouse_barcode or "").strip()
    if not clean_target_code:
        frappe.throw(
            _("Ürün, parti, kaynak depo ve hedef depo bilgileri zorunludur."),
            frappe.ValidationError,
        )

    parsed_boxes = _parse_transfer_boxes(
        boxes,
        item_code=item_code,
        batch_no=batch_no,
        source_warehouse=source_warehouse,
        qty=qty,
    )
    company, target_wh, resolved_rows = _validate_and_resolve_transfer_rows(
        parsed_boxes, clean_target_code
    )
    target_warehouse = target_wh["name"]

    posting_date = nowdate()
    posting_time = nowtime()
    direct_rows, split_rows = _partition_transfer_rows_for_multi_warehouse(
        resolved_rows
    )

    direct_se = (
        _submit_direct_transfer_stock_entry(
            direct_rows,
            company=company,
            target_warehouse=target_warehouse,
            posting_date=posting_date,
            posting_time=posting_time,
        )
        if direct_rows
        else None
    )

    split_stock_entries: list[str] = []
    split_outcomes: dict[int, tuple[str, str]] = {}
    for row in split_rows:
        split_res = create_package_split_repack(
            item_code=row["item_code"],
            source_warehouse=row["source_warehouse"],
            target_warehouse=target_warehouse,
            source_batch=row["batch_no"],
            split_qtys=[row["qty"]],
            remarks=_(
                "PDA Çoklu Depo Koli Transferi (Kardeş Koli): {0} ({1} -> {2})"
            ).format(row["batch_no"], row["source_warehouse"], target_warehouse),
        )
        split_se_name = split_res["stock_entry"]
        created = split_res.get("created_batches") or []
        result_batch_no = created[0]["batch_no"] if created else row["batch_no"]
        split_stock_entries.append(split_se_name)
        split_outcomes[id(row)] = (result_batch_no, split_se_name)

    result_items: list[dict] = []
    for row in resolved_rows:
        split_outcome = split_outcomes.get(id(row))
        if split_outcome is not None:
            result_batch_no, row_se_name = split_outcome
            routing = "split"
        else:
            result_batch_no = row["batch_no"]
            row_se_name = direct_se.name if direct_se else None
            routing = "transfer"

        result_items.append(
            {
                "item_code": row["item_code"],
                "batch_no": row["batch_no"],
                "result_batch_no": result_batch_no,
                "source_warehouse": row["source_warehouse"],
                "target_warehouse": target_warehouse,
                "qty": flt(row["qty"]),
                "routing": routing,
                "stock_entry": row_se_name,
            }
        )

    stock_entries = ([direct_se.name] if direct_se else []) + split_stock_entries
    distinct_sources = list(dict.fromkeys(r["source_warehouse"] for r in resolved_rows))
    header_from_wh = distinct_sources[0] if len(distinct_sources) == 1 else None
    total_qty = flt(sum(r["qty"] for r in resolved_rows))
    return {
        "ok": True,
        "stock_entry": direct_se.name if direct_se else split_stock_entries[0],
        "stock_entries": stock_entries,
        "split_stock_entries": split_stock_entries,
        "target_warehouse": target_warehouse,
        "transferred_count": len(resolved_rows),
        "total_qty": total_qty,
        "items": result_items,
        "owner": direct_se.owner if direct_se else frappe.session.user,
        "item_code": resolved_rows[0]["item_code"],
        "batch_no": result_items[0]["result_batch_no"],
        "qty": flt(resolved_rows[0]["qty"]) if len(resolved_rows) == 1 else total_qty,
        "source_warehouse": header_from_wh or resolved_rows[0]["source_warehouse"],
    }


def _natural_sort_key(text: str | None) -> tuple:
    """Split text into numeric and case-folded chunks for natural ascending sort."""
    raw = str(text or "").strip()
    if not raw:
        return ()
    return tuple(
        (0, int(part)) if part.isdecimal() else (1, part.lower())
        for part in _NATURAL_CHUNK_RE.split(raw)
        if part
    )


def _extract_depot_rank_from_group_name(name: str | None) -> tuple[int, int] | None:
    """Extract (0, code) rank from a depot group prefix or Turkish depot keyword."""
    cleaned = str(name or "").strip()
    if not cleaned:
        return None
    match = _DEPOT_GROUP_CODE_RE.match(cleaned)
    if match:
        return (0, int(match.group(1)))
    normalized = cleaned.lower().replace("\u0307", "")
    for keyword, rank in _DEPOT_KEYWORD_RANKS:
        if keyword in normalized:
            return (0, rank)
    return None


def _fallback_warehouse_sort_key(wh_name: str) -> tuple:
    """Return fallback warehouse sort key when no depot group rank is resolved."""
    return (1, 0, _natural_sort_key(wh_name), (wh_name or "").lower())


def _resolve_warehouse_depot_rank(
    wh: dict | None,
    wh_name: str,
    group_rows: list[dict],
    group_by_name: dict[str, dict],
) -> tuple[int, int]:
    """Resolve depot rank from non-root ancestor groups or warehouse_name fallback."""
    if not wh:
        return _extract_depot_rank_from_group_name(wh_name) or (1, 0)

    lft = cint(wh.get("lft"))
    rgt = cint(wh.get("rgt"))
    company = wh.get("company")
    if lft > 0 and rgt >= lft:
        for group in group_rows:
            if not group.get("parent_warehouse"):
                continue
            if company and group.get("company") != company:
                continue
            if cint(group.get("lft")) < lft and cint(group.get("rgt")) > rgt:
                rank = _extract_depot_rank_from_group_name(group.get("warehouse_name"))
                if rank:
                    return rank
    else:
        ancestors: list[dict] = []
        visited: set[str] = set()
        parent = wh.get("parent_warehouse")
        while parent and parent not in visited:
            visited.add(parent)
            parent_doc = group_by_name.get(parent)
            if not parent_doc:
                break
            if parent_doc.get("parent_warehouse"):
                ancestors.append(parent_doc)
            parent = parent_doc.get("parent_warehouse")

        for group in reversed(ancestors):
            rank = _extract_depot_rank_from_group_name(group.get("warehouse_name"))
            if rank:
                return rank

    return _extract_depot_rank_from_group_name(wh.get("warehouse_name")) or (1, 0)


def _build_warehouse_sort_key_map(warehouse_names: list[str]) -> dict[str, tuple]:
    """Build deterministic depot-rank + natural-order sort keys for warehouses."""
    unique_names = list(dict.fromkeys(w for w in warehouse_names if w))
    if not unique_names:
        return {}

    wh_rows = frappe.get_all(
        "Warehouse",
        filters={"name": ["in", unique_names]},
        fields=["name", "warehouse_name", "parent_warehouse", "lft", "rgt", "company"],
        limit_page_length=len(unique_names),
    )
    wh_by_name = {row.name: row for row in wh_rows}

    companies = list({row.company for row in wh_rows if row.get("company")})
    group_filters: dict[str, object] = {"is_group": 1}
    if companies:
        group_filters["company"] = ["in", companies]
    group_rows = frappe.get_all(
        "Warehouse",
        filters=group_filters,
        fields=["name", "warehouse_name", "parent_warehouse", "lft", "rgt", "company"],
        order_by="lft asc",
    )
    group_by_name = {row.name: row for row in group_rows}

    result: dict[str, tuple] = {}
    for wh_name in unique_names:
        wh = wh_by_name.get(wh_name)
        rank = _resolve_warehouse_depot_rank(wh, wh_name, group_rows, group_by_name)
        label = (wh.get("warehouse_name") if wh else None) or wh_name
        result[wh_name] = (rank[0], rank[1], _natural_sort_key(label), wh_name.lower())
    return result


def _lookup_warehouse_stock(wh: dict) -> dict:
    """Return positive Bin item balances for a non-group Warehouse."""
    if cint(wh.is_group):
        frappe.throw(
            _("Grup depo sorgulanamaz: {0}").format(wh.name), frappe.ValidationError
        )

    bins = frappe.get_all(
        "Bin",
        filters={"warehouse": wh.name, "actual_qty": [">", 0]},
        fields=["item_code", "actual_qty", "reserved_qty", "stock_uom"],
        order_by="actual_qty desc, item_code asc",
        limit_page_length=200,
    )
    item_codes = [b.item_code for b in bins]
    item_names = {}
    if item_codes:
        item_names = dict(
            frappe.get_all(
                "Item",
                filters={"name": ["in", item_codes]},
                fields=["name", "item_name"],
                as_list=True,
            )
        )
    items = [
        {
            "item_code": b.item_code,
            "item_name": item_names.get(b.item_code),
            "stock_uom": b.stock_uom,
            "actual_qty": flt(b.actual_qty),
            "reserved_qty": flt(b.reserved_qty),
        }
        for b in bins
    ]
    items.sort(key=lambda item: _natural_sort_key(item["item_code"]))
    return {
        "kind": "warehouse",
        "warehouse": wh.name,
        "warehouse_name": wh.warehouse_name,
        "company": wh.company,
        "items": items,
    }


def _get_item_batch_balances(item_code: str) -> list[dict]:
    """Return positive batch balances across warehouses for an item from SLE and SABB."""
    legacy_rows = frappe.db.sql(
        """
        SELECT warehouse, batch_no, SUM(actual_qty) AS qty
        FROM `tabStock Ledger Entry`
        WHERE item_code = %(item_code)s
          AND is_cancelled = 0
          AND IFNULL(serial_and_batch_bundle, '') = ''
          AND IFNULL(batch_no, '') != ''
        GROUP BY warehouse, batch_no
        """,
        {"item_code": item_code},
        as_dict=True,
    )
    bundle_rows = frappe.db.sql(
        """
        SELECT sle.warehouse AS warehouse, sbe.batch_no AS batch_no, SUM(sbe.qty) AS qty
        FROM `tabSerial and Batch Entry` sbe
        INNER JOIN `tabStock Ledger Entry` sle
          ON sle.serial_and_batch_bundle = sbe.parent
        WHERE sle.item_code = %(item_code)s
          AND sle.is_cancelled = 0
          AND sbe.docstatus = 1
          AND IFNULL(sbe.batch_no, '') != ''
        GROUP BY sle.warehouse, sbe.batch_no
        """,
        {"item_code": item_code},
        as_dict=True,
    )

    combined: dict[tuple[str, str], float] = {}
    for row in legacy_rows + bundle_rows:
        key = (row.warehouse, row.batch_no)
        combined[key] = flt(combined.get(key, 0.0) + flt(row.qty))

    result = [
        {
            "warehouse": wh,
            "batch_no": batch_no,
            "qty": flt(qty),
            "is_standard_batch": is_standard_kta_box_batch(batch_no),
        }
        for (wh, batch_no), qty in combined.items()
        if flt(qty) > _EPSILON
    ]
    result.sort(key=lambda r: (-r["qty"], r["batch_no"], r["warehouse"]))
    return result


def _lookup_item_stock(item_code: str) -> dict:
    """Return warehouse and batch balances for an Item."""
    item_meta = (
        frappe.db.get_value(
            "Item",
            item_code,
            ["item_name", "stock_uom", "has_batch_no"],
            as_dict=True,
        )
        or {}
    )
    bins = frappe.get_all(
        "Bin",
        filters={"item_code": item_code, "actual_qty": [">", 0]},
        fields=["warehouse", "actual_qty", "reserved_qty"],
        order_by="actual_qty desc, warehouse asc",
    )
    warehouses = [
        {
            "warehouse": b.warehouse,
            "qty": flt(b.actual_qty),
            "reserved_qty": flt(b.reserved_qty),
        }
        for b in bins
    ]
    batches = _get_item_batch_balances(item_code)
    wh_sort_keys = _build_warehouse_sort_key_map(
        [w["warehouse"] for w in warehouses] + [b["warehouse"] for b in batches]
    )
    warehouses.sort(
        key=lambda w: wh_sort_keys.get(
            w["warehouse"], _fallback_warehouse_sort_key(w["warehouse"])
        )
    )
    batches.sort(
        key=lambda b: (
            wh_sort_keys.get(
                b["warehouse"], _fallback_warehouse_sort_key(b["warehouse"])
            ),
            _natural_sort_key(b["batch_no"]),
        )
    )
    total_qty = flt(sum(w["qty"] for w in warehouses))
    return {
        "kind": "item",
        "item_code": item_code,
        "item_name": item_meta.get("item_name"),
        "stock_uom": item_meta.get("stock_uom"),
        "has_batch_no": cint(item_meta.get("has_batch_no")),
        "total_qty": total_qty,
        "warehouses": warehouses,
        "batches": batches,
    }


def _summarize_child_box_balances(
    child_boxes: list[dict],
    wh_sort_keys: dict[str, tuple] | None = None,
) -> list[dict]:
    """Aggregate child box quantities and box counts per warehouse."""
    wh_totals: dict[str, float] = {}
    wh_counts: dict[str, int] = {}
    for box in child_boxes:
        wh = box["warehouse"]
        wh_totals[wh] = flt(wh_totals.get(wh, 0.0) + flt(box["qty"]))
        wh_counts[wh] = wh_counts.get(wh, 0) + 1
    balances = [
        {
            "warehouse": wh,
            "qty": flt(wh_qty),
            "box_count": wh_counts[wh],
        }
        for wh, wh_qty in wh_totals.items()
    ]
    sort_keys = wh_sort_keys
    if sort_keys is None:
        sort_keys = _build_warehouse_sort_key_map([b["warehouse"] for b in balances])
    balances.sort(
        key=lambda b: sort_keys.get(
            b["warehouse"], _fallback_warehouse_sort_key(b["warehouse"])
        )
    )
    return balances


def _lookup_base_lot_stock(
    base_lot: str,
    item_code: str,
    direct_balances: list[dict] | None = None,
) -> dict | None:
    """Aggregate active 7+4 child box balances for a 7-char base lot."""
    normalized_lot = (base_lot or "").strip().upper()
    if not normalized_lot:
        return None

    child_boxes = [
        {
            "batch_no": r["batch_no"],
            "warehouse": r["warehouse"],
            "qty": flt(r["qty"]),
        }
        for r in _get_item_batch_balances(item_code)
        if extract_base_lot(r.get("batch_no")) == normalized_lot
        and flt(r.get("qty")) > _EPSILON
    ]
    if not child_boxes:
        return None

    for b in direct_balances or ():
        qty = flt(b.get("qty"))
        if qty > _EPSILON and b.get("warehouse"):
            child_boxes.append(
                {
                    "batch_no": normalized_lot,
                    "warehouse": b["warehouse"],
                    "qty": qty,
                }
            )
    wh_sort_keys = _build_warehouse_sort_key_map([c["warehouse"] for c in child_boxes])
    child_boxes.sort(
        key=lambda c: (
            wh_sort_keys.get(
                c["warehouse"], _fallback_warehouse_sort_key(c["warehouse"])
            ),
            _natural_sort_key(c["batch_no"]),
        )
    )

    balances = _summarize_child_box_balances(child_boxes, wh_sort_keys=wh_sort_keys)
    total_qty = flt(sum(c["qty"] for c in child_boxes))
    item_meta = (
        frappe.db.get_value("Item", item_code, ["item_name", "stock_uom"], as_dict=True)
        or {}
    )
    batch_meta = frappe.db.get_value(
        "Batch", normalized_lot, ["expiry_date", "stock_uom"], as_dict=True
    )
    if not batch_meta:
        batch_meta = frappe.db.get_value(
            "Batch",
            child_boxes[0]["batch_no"],
            ["expiry_date", "stock_uom"],
            as_dict=True,
        )
    batch_meta = batch_meta or {}
    expiry_raw = batch_meta.get("expiry_date")

    return {
        "kind": "batch",
        "is_base_lot": True,
        "item_code": item_code,
        "item_name": item_meta.get("item_name"),
        "stock_uom": item_meta.get("stock_uom") or batch_meta.get("stock_uom"),
        "batch_no": normalized_lot,
        "base_lot": normalized_lot,
        "is_standard_batch": False,
        "label_name": None,
        "label_type": None,
        "sut_barcode": None,
        "expiry_date": str(expiry_raw) if expiry_raw else None,
        "total_qty": total_qty,
        "balances": balances,
        "child_boxes": child_boxes,
    }


def _find_base_lot_item_from_children(code: str) -> str | None:
    """Find the single (or first active) item_code owning 7+4 child batches for code."""
    if not _BASE_LOT_PREFIX_RE.fullmatch(code or ""):
        return None
    prefix = code.upper()
    rows = frappe.get_all(
        "Batch",
        filters={"name": ["like", f"{prefix}%"]},
        fields=["name", "item"],
        limit_page_length=50,
    )
    items = [
        row.item
        for row in rows
        if row.get("item")
        and is_standard_kta_box_batch(row.get("name"))
        and extract_base_lot(row.get("name")) == prefix
    ]
    if not items:
        return None
    unique_items = list(dict.fromkeys(items))
    if len(unique_items) == 1:
        return unique_items[0]
    for candidate_item in unique_items:
        if _lookup_base_lot_stock(prefix, candidate_item):
            return candidate_item
    return unique_items[0]


def _lookup_resolved_batch_or_lot(
    label: dict | None,
    batch_no: str,
    item_code: str,
) -> dict:
    """Resolve a matched Batch/label into either a base-lot rollup or single-box payload."""
    balances = get_batch_ledger_balances(item_code, batch_no)
    if not is_standard_kta_box_batch(batch_no):
        lot_payload = _lookup_base_lot_stock(
            batch_no, item_code, direct_balances=balances
        )
        if lot_payload:
            return lot_payload

    total_qty = flt(sum(flt(b.get("qty")) for b in balances))
    if not balances or total_qty <= _EPSILON:
        frappe.throw(
            _("Bu parti için aktif stok bakiyesi bulunmamaktadır: {0}").format(
                batch_no
            ),
            frappe.ValidationError,
        )

    wh_sort_keys = _build_warehouse_sort_key_map(
        [b["warehouse"] for b in balances if b.get("warehouse")]
    )
    sorted_balances = sorted(
        balances,
        key=lambda b: wh_sort_keys.get(
            b["warehouse"], _fallback_warehouse_sort_key(b["warehouse"])
        ),
    )
    return _build_batch_scan_payload(
        label, batch_no, item_code, sorted_balances, kind="batch"
    )


@frappe.whitelist()
def pda_stock_lookup(barcode: str) -> dict:
    """Resolve any scanned barcode (box/batch, warehouse, or item) into stock balances."""
    _require_pda_screen_access("lookup")
    code = (barcode or "").strip()
    if not code:
        frappe.throw(_("Barkod boş olamaz."), frappe.ValidationError)

    label, batch_no, item_code = _resolve_box_label_and_batch(
        code, fallback_label_name=False
    )
    if batch_no and item_code:
        return _lookup_resolved_batch_or_lot(label, batch_no, item_code)

    wh = _lookup_warehouse_record(code)
    if wh:
        return _lookup_warehouse_stock(wh)

    barcode_item = frappe.db.get_value("Item Barcode", {"barcode": code}, "parent")
    resolved_item = barcode_item or (code if frappe.db.exists("Item", code) else None)
    if resolved_item:
        return _lookup_item_stock(resolved_item)

    label, batch_no, item_code = _resolve_box_label_and_batch(
        code, fallback_label_name=True
    )
    if batch_no and item_code:
        return _lookup_resolved_batch_or_lot(label, batch_no, item_code)

    if _BASE_LOT_PREFIX_RE.fullmatch(code):
        child_item = _find_base_lot_item_from_children(code)
        if child_item:
            lot_payload = _lookup_base_lot_stock(code, child_item)
            if lot_payload:
                return lot_payload
            frappe.throw(
                _("Bu parti için aktif stok bakiyesi bulunmamaktadır: {0}").format(
                    code
                ),
                frappe.ValidationError,
            )

    frappe.throw(
        _("Barkod sistemde bulunamadı: {0}").format(code), frappe.ValidationError
    )


def _get_user_printer_summary(user: str) -> tuple[bool, str | None]:
    """Return (printer_configured, active_printer_name) for the given user."""
    if not user or not frappe.db.exists("DocType", "KTA User Zebra Printers"):
        return False, None
    prefs = frappe.db.get_value(
        "KTA User Zebra Printers",
        user,
        ["printer", "fallback_printer", "disabled"],
        as_dict=True,
    )
    if not prefs or cint(prefs.disabled) == 1:
        return False, None
    printer = (
        (prefs.printer or "").strip() or (prefs.fallback_printer or "").strip() or None
    )
    if not printer:
        return False, None
    return True, printer


def _get_warehouse_batch_balances(warehouse: str) -> list[dict]:
    """Return positive net batch balances in warehouse across SLE and v15 SBE/SABB."""
    if not warehouse:
        return []

    rows = frappe.db.sql(
        """
        SELECT item_code, batch_no, SUM(qty) AS qty
        FROM (
            SELECT
                sle.item_code AS item_code,
                sle.batch_no AS batch_no,
                SUM(sle.actual_qty) AS qty
            FROM `tabStock Ledger Entry` sle
            WHERE sle.is_cancelled = 0
              AND (sle.serial_and_batch_bundle IS NULL OR sle.serial_and_batch_bundle = '')
              AND sle.warehouse = %(warehouse)s
              AND IFNULL(sle.batch_no, '') != ''
            GROUP BY sle.item_code, sle.batch_no

            UNION ALL

            SELECT
                sabb.item_code AS item_code,
                sabe.batch_no AS batch_no,
                SUM(sabe.qty) AS qty
            FROM `tabSerial and Batch Entry` sabe
            INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.name = sabe.parent
            WHERE sabb.docstatus = 1
              AND sabb.is_cancelled = 0
              AND COALESCE(NULLIF(sabe.warehouse, ''), sabb.warehouse) = %(warehouse)s
              AND IFNULL(sabe.batch_no, '') != ''
            GROUP BY sabb.item_code, sabe.batch_no
        ) ledger_entries
        GROUP BY item_code, batch_no
        HAVING SUM(qty) > %(epsilon)s
        """,
        {"warehouse": warehouse, "epsilon": _EPSILON},
        as_dict=True,
    )
    return [
        {
            "item_code": row.item_code,
            "batch_no": row.batch_no,
            "warehouse": warehouse,
            "qty": flt(row.qty),
        }
        for row in rows
        if row.item_code and row.batch_no and flt(row.qty) > _EPSILON
    ]


def _find_box_label_for_batch(item_code: str, batch_no: str) -> dict | None:
    """Find best matching Depo Giriş / İş Emri Etiketi for (item_code, batch_no)."""
    if not item_code or not batch_no:
        return None

    exact = frappe.db.get_value(
        "KTA Stock Label",
        {
            "item_code": item_code,
            "sut_barcode": batch_no,
            "label_type": ["in", list(_LABEL_TYPES)],
        },
        _REPRINT_LABEL_FIELDS,
        as_dict=True,
        order_by="modified desc",
    )
    if exact:
        return exact

    candidates = frappe.get_all(
        "KTA Stock Label",
        filters={
            "item_code": item_code,
            "batch": batch_no,
            "label_type": ["in", list(_LABEL_TYPES)],
        },
        fields=_REPRINT_LABEL_FIELDS,
        order_by="modified desc",
        limit_page_length=10,
    )
    for candidate in candidates:
        sut_code = (candidate.get("sut_barcode") or "").strip()
        if sut_code and sut_code != batch_no and frappe.db.exists("Batch", sut_code):
            continue
        return candidate

    return None


def _load_printable_label_maps(
    item_codes: list[str], batch_nos: list[str]
) -> tuple[dict[tuple[str, str], dict], dict[tuple[str, str], dict]]:
    """Bulk-load KTA Stock Labels and index exact sut_barcode vs safe batch fallbacks."""
    if not item_codes or not batch_nos:
        return {}, {}

    labels = frappe.get_all(
        "KTA Stock Label",
        filters={
            "item_code": ["in", item_codes],
            "label_type": ["in", list(_LABEL_TYPES)],
        },
        or_filters=[
            ["sut_barcode", "in", batch_nos],
            ["batch", "in", batch_nos],
        ],
        fields=_REPRINT_LABEL_FIELDS,
        order_by="modified desc",
    )
    if not labels:
        return {}, {}

    candidate_suts = list(
        {
            (lbl.get("sut_barcode") or "").strip()
            for lbl in labels
            if (lbl.get("sut_barcode") or "").strip()
            and (lbl.get("sut_barcode") or "").strip()
            != (lbl.get("batch") or "").strip()
        }
    )
    existing_sut_batches = (
        set(
            frappe.get_all(
                "Batch",
                filters={"name": ["in", candidate_suts]},
                pluck="name",
                limit_page_length=len(candidate_suts),
            )
        )
        if candidate_suts
        else set()
    )

    batch_set = set(batch_nos)
    exact_map: dict[tuple[str, str], dict] = {}
    fallback_map: dict[tuple[str, str], dict] = {}

    for lbl in labels:
        ic = lbl.get("item_code")
        if not ic:
            continue
        sut_code = (lbl.get("sut_barcode") or "").strip()
        batch_val = (lbl.get("batch") or "").strip()

        if sut_code and sut_code in batch_set:
            key = (ic, sut_code)
            if key not in exact_map:
                exact_map[key] = lbl

        if batch_val and batch_val in batch_set:
            if sut_code and sut_code != batch_val and sut_code in existing_sut_batches:
                continue
            key = (ic, batch_val)
            if key not in fallback_map:
                fallback_map[key] = lbl

    return exact_map, fallback_map


def _enrich_printable_boxes(raw_rows: list[dict]) -> list[dict]:
    """Enrich active ledger box rows with Item, Batch, and KTA Stock Label metadata in bulk."""
    if not raw_rows:
        return []

    item_codes = list(
        dict.fromkeys(r["item_code"] for r in raw_rows if r.get("item_code"))
    )
    batch_nos = list(
        dict.fromkeys(r["batch_no"] for r in raw_rows if r.get("batch_no"))
    )

    item_map = (
        {
            row.name: row
            for row in frappe.get_all(
                "Item",
                filters={"name": ["in", item_codes]},
                fields=["name", "item_name", "stock_uom"],
                limit_page_length=len(item_codes),
            )
        }
        if item_codes
        else {}
    )
    batch_map = (
        {
            row.name: row
            for row in frappe.get_all(
                "Batch",
                filters={"name": ["in", batch_nos]},
                fields=["name", "expiry_date", "stock_uom"],
                limit_page_length=len(batch_nos),
            )
        }
        if batch_nos
        else {}
    )
    exact_labels, fallback_labels = _load_printable_label_maps(item_codes, batch_nos)
    default_label_types: dict[str, str] = {}

    enriched: list[dict] = []
    for row in raw_rows:
        item_code = row["item_code"]
        batch_no = row["batch_no"]
        warehouse = row["warehouse"]
        item_meta = item_map.get(item_code) or {}
        batch_meta = batch_map.get(batch_no) or {}
        expiry_raw = batch_meta.get("expiry_date")

        lbl = exact_labels.get((item_code, batch_no)) or fallback_labels.get(
            (item_code, batch_no)
        )
        lbl_type = lbl.get("label_type") if lbl else None
        if not lbl_type:
            if item_code not in default_label_types:
                default_label_types[item_code] = resolve_item_default_label_type(
                    item_code
                )
            lbl_type = default_label_types[item_code]

        is_std = is_standard_kta_box_batch(batch_no)
        lbl_name = lbl.get("name") if lbl else None
        enriched.append(
            {
                "item_code": item_code,
                "item_name": item_meta.get("item_name"),
                "stock_uom": item_meta.get("stock_uom") or batch_meta.get("stock_uom"),
                "batch_no": batch_no,
                "base_lot": extract_base_lot(batch_no) if is_std else batch_no,
                "is_standard_batch": is_std,
                "warehouse": warehouse,
                "qty": flt(row.get("qty")),
                "expiry_date": str(expiry_raw) if expiry_raw else None,
                "label_name": str(lbl_name) if lbl_name is not None else None,
                "label_type": lbl_type,
                "quality_ref": lbl.get("quality_ref") if lbl else None,
                "print_count": cint(lbl.get("print_count")) if lbl else 0,
                "last_printed_at": (
                    str(lbl.get("last_printed_at"))
                    if (lbl and lbl.get("last_printed_at"))
                    else None
                ),
                "has_label_record": bool(lbl),
            }
        )
    return enriched


def _get_warehouse_non_batch_items(warehouse: str) -> list[dict]:
    """Return positive non-batch Bin rows for a warehouse sorted naturally by item_code."""
    if not warehouse:
        return []

    bins = frappe.get_all(
        "Bin",
        filters={"warehouse": warehouse, "actual_qty": [">", 0]},
        fields=["item_code", "actual_qty", "stock_uom"],
    )
    if not bins:
        return []

    item_codes = list(dict.fromkeys(b.item_code for b in bins if b.item_code))
    item_map = (
        {
            row.name: row
            for row in frappe.get_all(
                "Item",
                filters={"name": ["in", item_codes]},
                fields=["name", "item_name", "stock_uom", "has_batch_no"],
                limit_page_length=len(item_codes),
            )
        }
        if item_codes
        else {}
    )

    items: list[dict] = []
    for b in bins:
        meta = item_map.get(b.item_code) or {}
        if cint(meta.get("has_batch_no")) != 0:
            continue
        qty = flt(b.actual_qty)
        if qty <= _EPSILON:
            continue
        items.append(
            {
                "item_code": b.item_code,
                "item_name": meta.get("item_name"),
                "stock_uom": meta.get("stock_uom") or b.stock_uom,
                "warehouse": warehouse,
                "qty": qty,
            }
        )
    items.sort(key=lambda item: _natural_sort_key(item["item_code"]))
    return items


def _parse_reprint_boxes(boxes: list[dict] | str) -> list[dict]:
    """Parse and validate 1+ reprint box entries without duplicate batches."""
    raw = boxes
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            frappe.throw(
                _("Geçersiz koli listesi biçimi."),
                frappe.ValidationError,
            )

    if raw is None:
        frappe.throw(
            _("Yazdırılacak en az 1 koli seçilmelidir."),
            frappe.ValidationError,
        )
    if not isinstance(raw, (list, tuple)):
        frappe.throw(
            _("Geçersiz koli listesi biçimi."),
            frappe.ValidationError,
        )
    if not raw:
        frappe.throw(
            _("Yazdırılacak en az 1 koli seçilmelidir."),
            frappe.ValidationError,
        )

    parsed: list[dict] = []
    seen_batches: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            frappe.throw(_("Geçersiz koli girdisi."), frappe.ValidationError)
        item_code = str(entry.get("item_code") or "").strip()
        batch_no = str(entry.get("batch_no") or "").strip()
        warehouse = str(entry.get("warehouse") or "").strip()
        if not (item_code and batch_no and warehouse):
            frappe.throw(
                _("Her koli için ürün, parti ve depo bilgisi zorunludur."),
                frappe.ValidationError,
            )
        pair = (batch_no, warehouse)
        if pair in seen_pairs or batch_no in seen_batches:
            frappe.throw(
                _(
                    "Aynı parti tek toplu basımda birden fazla kez seçilemez: {0}"
                ).format(batch_no),
                frappe.ValidationError,
            )
        seen_pairs.add(pair)
        seen_batches.add(batch_no)
        parsed.append(
            {
                "item_code": item_code,
                "batch_no": batch_no,
                "warehouse": warehouse,
            }
        )
    return parsed


def _build_printable_boxes_response(
    scope: str,
    title: str,
    subtitle: str | None,
    printer_configured: bool,
    printer_name: str | None,
    boxes: list[dict],
    non_batch_items: list[dict] | None = None,
    warehouse: str | None = None,
    warehouse_name: str | None = None,
    company: str | None = None,
    item_code: str | None = None,
    item_name: str | None = None,
    batch_no: str | None = None,
) -> dict:
    """Build normalized pda_list_printable_boxes response payload."""
    return {
        "scope": scope,
        "title": title,
        "subtitle": subtitle,
        "warehouse": warehouse,
        "warehouse_name": warehouse_name,
        "company": company,
        "item_code": item_code,
        "item_name": item_name,
        "batch_no": batch_no,
        "printer_configured": printer_configured,
        "printer_name": printer_name,
        "boxes": boxes,
        "non_batch_items": non_batch_items if non_batch_items is not None else [],
    }


def _build_base_lot_printable_response(
    lot_payload: dict,
    item_code: str,
    printer_configured: bool,
    printer_name: str | None,
) -> dict:
    """Build scope='base_lot' reprint response from _lookup_base_lot_stock output."""
    raw_rows = [
        {
            "item_code": item_code,
            "batch_no": child["batch_no"],
            "warehouse": child["warehouse"],
            "qty": flt(child["qty"]),
        }
        for child in (lot_payload.get("child_boxes") or [])
        if flt(child.get("qty")) > _EPSILON and child.get("warehouse")
    ]
    boxes = _enrich_printable_boxes(raw_rows)
    item_name = lot_payload.get("item_name") or frappe.db.get_value(
        "Item", item_code, "item_name"
    )
    subtitle = f"{item_code} · {item_name}" if item_name else item_code
    return _build_printable_boxes_response(
        scope="base_lot",
        title=lot_payload["base_lot"],
        subtitle=subtitle,
        printer_configured=printer_configured,
        printer_name=printer_name,
        boxes=boxes,
        item_code=item_code,
        item_name=item_name,
        batch_no=lot_payload["base_lot"],
    )


def _resolve_printable_batch_or_lot_response(
    batch_no: str,
    item_code: str,
    printer_configured: bool,
    printer_name: str | None,
) -> dict:
    """Build scope='base_lot' or scope='batch' reprint listing for a resolved Batch."""
    balances = get_batch_ledger_balances(item_code, batch_no)
    if not is_standard_kta_box_batch(batch_no):
        lot_payload = _lookup_base_lot_stock(
            batch_no, item_code, direct_balances=balances
        )
        if lot_payload:
            return _build_base_lot_printable_response(
                lot_payload, item_code, printer_configured, printer_name
            )

    active_balances = [
        b for b in balances if flt(b.get("qty")) > _EPSILON and b.get("warehouse")
    ]
    total_qty = flt(sum(flt(b.get("qty")) for b in active_balances))
    if not active_balances or total_qty <= _EPSILON:
        frappe.throw(
            _("Bu parti için aktif stok bakiyesi bulunmamaktadır: {0}").format(
                batch_no
            ),
            frappe.ValidationError,
        )

    wh_sort_keys = _build_warehouse_sort_key_map(
        [b["warehouse"] for b in active_balances]
    )
    sorted_balances = sorted(
        active_balances,
        key=lambda b: wh_sort_keys.get(
            b["warehouse"], _fallback_warehouse_sort_key(b["warehouse"])
        ),
    )
    boxes = _enrich_printable_boxes(
        [
            {
                "item_code": item_code,
                "batch_no": batch_no,
                "warehouse": b["warehouse"],
                "qty": flt(b["qty"]),
            }
            for b in sorted_balances
        ]
    )
    item_name = (
        boxes[0]["item_name"]
        if boxes
        else frappe.db.get_value("Item", item_code, "item_name")
    )
    subtitle = f"{item_code} · {item_name}" if item_name else item_code
    return _build_printable_boxes_response(
        scope="batch",
        title=batch_no,
        subtitle=subtitle,
        printer_configured=printer_configured,
        printer_name=printer_name,
        boxes=boxes,
        item_code=item_code,
        item_name=item_name,
        batch_no=batch_no,
    )


def _resolve_printable_warehouse_response(
    wh: dict,
    printer_configured: bool,
    printer_name: str | None,
) -> dict:
    """Validate active non-group warehouse and build scope='warehouse' reprint listing."""
    if cint(wh.disabled):
        frappe.throw(
            _("Depo pasif durumda: {0}").format(wh.name), frappe.ValidationError
        )
    if cint(wh.is_group):
        frappe.throw(
            _("Grup depo sorgulanamaz: {0}").format(wh.name), frappe.ValidationError
        )

    raw_rows = _get_warehouse_batch_balances(wh.name)
    raw_rows.sort(
        key=lambda row: (
            _natural_sort_key(row["item_code"]),
            _natural_sort_key(row["batch_no"]),
        )
    )
    boxes = _enrich_printable_boxes(raw_rows)
    non_batch_items = _get_warehouse_non_batch_items(wh.name)
    subtitle = f"{wh.name} · {wh.company}" if wh.company else wh.name
    return _build_printable_boxes_response(
        scope="warehouse",
        title=wh.warehouse_name or wh.name,
        subtitle=subtitle,
        printer_configured=printer_configured,
        printer_name=printer_name,
        boxes=boxes,
        non_batch_items=non_batch_items,
        warehouse=wh.name,
        warehouse_name=wh.warehouse_name,
        company=wh.company,
    )


def _resolve_printable_item_response(
    item_code: str,
    printer_configured: bool,
    printer_name: str | None,
) -> dict:
    """Build scope='item' reprint listing for a batch-tracked or non-batch Item."""
    item_meta = (
        frappe.db.get_value(
            "Item",
            item_code,
            ["item_name", "stock_uom", "has_batch_no"],
            as_dict=True,
        )
        or {}
    )
    item_name = item_meta.get("item_name")
    subtitle = item_name or item_code

    if cint(item_meta.get("has_batch_no")) == 0:
        bins = frappe.get_all(
            "Bin",
            filters={"item_code": item_code, "actual_qty": [">", 0]},
            fields=["warehouse", "actual_qty", "stock_uom"],
        )
        wh_sort_keys = _build_warehouse_sort_key_map(
            [b.warehouse for b in bins if b.warehouse]
        )
        non_batch_items = [
            {
                "item_code": item_code,
                "item_name": item_name,
                "stock_uom": item_meta.get("stock_uom") or b.stock_uom,
                "warehouse": b.warehouse,
                "qty": flt(b.actual_qty),
            }
            for b in bins
            if b.warehouse and flt(b.actual_qty) > _EPSILON
        ]
        non_batch_items.sort(
            key=lambda row: wh_sort_keys.get(
                row["warehouse"], _fallback_warehouse_sort_key(row["warehouse"])
            )
        )
        return _build_printable_boxes_response(
            scope="item",
            title=item_code,
            subtitle=subtitle,
            printer_configured=printer_configured,
            printer_name=printer_name,
            boxes=[],
            non_batch_items=non_batch_items,
            item_code=item_code,
            item_name=item_name,
        )

    batches = _get_item_batch_balances(item_code)
    wh_sort_keys = _build_warehouse_sort_key_map(
        [b["warehouse"] for b in batches if b.get("warehouse")]
    )
    batches.sort(
        key=lambda b: (
            wh_sort_keys.get(
                b["warehouse"], _fallback_warehouse_sort_key(b["warehouse"])
            ),
            _natural_sort_key(b["batch_no"]),
        )
    )
    boxes = _enrich_printable_boxes(
        [
            {
                "item_code": item_code,
                "batch_no": b["batch_no"],
                "warehouse": b["warehouse"],
                "qty": flt(b["qty"]),
            }
            for b in batches
        ]
    )
    return _build_printable_boxes_response(
        scope="item",
        title=item_code,
        subtitle=subtitle,
        printer_configured=printer_configured,
        printer_name=printer_name,
        boxes=boxes,
        item_code=item_code,
        item_name=item_name,
    )


@frappe.whitelist()
def pda_list_printable_boxes(barcode: str) -> dict:
    """Resolve scanned warehouse, item, base lot, or box barcode into printable box rows."""
    user = _require_pda_screen_access("reprint")
    code = (barcode or "").strip()
    if not code:
        frappe.throw(_("Barkod boş olamaz."), frappe.ValidationError)

    printer_configured, printer_name = _get_user_printer_summary(user)

    _label, batch_no, item_code = _resolve_box_label_and_batch(
        code, fallback_label_name=False
    )
    if batch_no and item_code:
        return _resolve_printable_batch_or_lot_response(
            batch_no, item_code, printer_configured, printer_name
        )

    wh = _lookup_warehouse_record(code)
    if wh:
        return _resolve_printable_warehouse_response(
            wh, printer_configured, printer_name
        )

    barcode_item = frappe.db.get_value("Item Barcode", {"barcode": code}, "parent")
    resolved_item = barcode_item or (code if frappe.db.exists("Item", code) else None)
    if resolved_item:
        return _resolve_printable_item_response(
            resolved_item, printer_configured, printer_name
        )

    _label, batch_no, item_code = _resolve_box_label_and_batch(
        code, fallback_label_name=True
    )
    if batch_no and item_code:
        return _resolve_printable_batch_or_lot_response(
            batch_no, item_code, printer_configured, printer_name
        )

    if _BASE_LOT_PREFIX_RE.fullmatch(code):
        child_item = _find_base_lot_item_from_children(code)
        if child_item:
            lot_payload = _lookup_base_lot_stock(code, child_item)
            if lot_payload:
                return _build_base_lot_printable_response(
                    lot_payload, child_item, printer_configured, printer_name
                )
            frappe.throw(
                _("Bu parti için aktif stok bakiyesi bulunmamaktadır: {0}").format(
                    code
                ),
                frappe.ValidationError,
            )

    frappe.throw(
        _("Barkod sistemde bulunamadı: {0}").format(code), frappe.ValidationError
    )


def _validate_reprint_entries(parsed_boxes: list[dict]) -> list[dict]:
    """Atomically validate active leaf warehouses, batch ownership, and live stock before mutation."""
    wh_cache: dict[str, dict] = {}
    validated: list[dict] = []

    for entry in parsed_boxes:
        item_code = entry["item_code"]
        batch_no = entry["batch_no"]
        warehouse = entry["warehouse"]

        _get_valid_source_warehouse_meta(warehouse, wh_cache)

        batch_item = frappe.db.get_value("Batch", batch_no, "item")
        if not batch_item:
            frappe.throw(
                _("Parti bulunamadı: {0}").format(batch_no),
                frappe.ValidationError,
            )
        if batch_item != item_code:
            frappe.throw(
                _("Parti {0} ürün {1} ile eşleşmiyor.").format(batch_no, item_code),
                frappe.ValidationError,
            )

        balances = get_batch_ledger_balances(item_code, batch_no)
        live_qty = flt(
            next(
                (b.get("qty") for b in balances if b.get("warehouse") == warehouse),
                0.0,
            )
        )
        if live_qty <= _EPSILON:
            frappe.throw(
                _(
                    "Bu depoda parti için aktif stok bakiyesi bulunmamaktadır: {0} ({1})"
                ).format(batch_no, warehouse),
                frappe.ValidationError,
            )

        validated.append(
            {
                "item_code": item_code,
                "batch_no": batch_no,
                "warehouse": warehouse,
                "qty": live_qty,
            }
        )
    return validated


def _sync_or_create_reprint_labels(validated_entries: list[dict]) -> list[dict]:
    """Update existing box label qty/warehouse or create missing label without Stock Entry."""
    resolved: list[dict] = []
    for entry in validated_entries:
        item_code = entry["item_code"]
        batch_no = entry["batch_no"]
        warehouse = entry["warehouse"]
        live_qty = flt(entry["qty"])

        existing = _find_box_label_for_batch(item_code, batch_no)
        if existing:
            frappe.db.set_value(
                "KTA Stock Label",
                existing.name,
                {
                    "qty": live_qty,
                    "target_warehouse": warehouse,
                },
            )
            label_name = str(existing.name)
            label_type = existing.get("label_type")
            created = False
        else:
            label_name = str(
                upsert_box_label(
                    item_code=item_code,
                    batch_no=batch_no,
                    qty=live_qty,
                    target_warehouse=warehouse,
                    fallback_ref="ATLA 5/1",
                )
            )
            label_type = frappe.db.get_value(
                "KTA Stock Label", label_name, "label_type"
            ) or resolve_item_default_label_type(item_code)
            created = True

        resolved.append(
            {
                "item_code": item_code,
                "batch_no": batch_no,
                "warehouse": warehouse,
                "qty": live_qty,
                "label_name": label_name,
                "label_type": label_type,
                "created": created,
            }
        )
    return resolved


@frappe.whitelist(methods=["POST"])
def pda_reprint_box_labels(boxes: list[dict] | str) -> dict:
    """Sync live balance/warehouse on box labels and enqueue single batch Zebra reprint."""
    user = _require_pda_screen_access("reprint")
    parsed_boxes = _parse_reprint_boxes(boxes)

    from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinterManager

    if not ZebraPrinterManager.get_printer_for_user(user=user):
        frappe.throw(
            _(
                "Kullanıcı için aktif Zebra yazıcı bulunamadı. Lütfen Ayarlar bölümünden yazıcı seçin."
            ),
            frappe.ValidationError,
        )

    validated_entries = _validate_reprint_entries(parsed_boxes)
    resolved = _sync_or_create_reprint_labels(validated_entries)
    label_names = list(dict.fromkeys(r["label_name"] for r in resolved))
    print_res = enqueue_print_labels_by_names(label_names, user=user)

    return {
        "ok": True,
        "queued_count": cint(print_res.get("queued")),
        "label_names": label_names,
        "printed_boxes": resolved,
        "printed_by": user,
    }


def _normalize_pda_lang(raw_lang: str | None) -> str:
    """Normalize a user/locale language string into tr, en, or de (default tr)."""
    cleaned = str(raw_lang or "").strip().lower().replace("_", "-")
    prefix = cleaned.split("-", 1)[0] if cleaned else ""
    if prefix in _PDA_SUPPORTED_LANGS:
        return prefix
    return "tr"


def _build_pda_translations_payload(user_or_lang: str | None = None) -> dict:
    """Build live translation payload (lang + message dict) for a user or language code."""
    if user_or_lang in _PDA_SUPPORTED_LANGS:
        resolved_lang = str(user_or_lang)
    elif (
        user_or_lang
        and user_or_lang != "Guest"
        and frappe.db.exists("User", user_or_lang)
    ):
        resolved_lang = _normalize_pda_lang(
            frappe.db.get_value("User", user_or_lang, "language")
        )
    else:
        resolved_lang = "tr"

    messages = dict(get_all_translations(resolved_lang) or {})
    return {"lang": resolved_lang, "messages": messages}


def _get_manageable_pda_operators(caller_user: str) -> list[dict]:
    """Return active PDA operators whose PIN the caller is authorized to reset."""
    caller_roles = set(frappe.get_roles(caller_user))
    if not caller_roles.intersection(_PDA_PIN_ADMIN_ROLES):
        return []

    is_sys_mgr = "System Manager" in caller_roles
    manageable: list[dict] = []
    for op in get_pda_operators():
        target_user = op.get("user_id")
        if not target_user or target_user == caller_user:
            continue
        if not is_sys_mgr and set(frappe.get_roles(target_user)).intersection(
            _PDA_PIN_ADMIN_ROLES
        ):
            continue
        manageable.append(op)
    return manageable


def _get_authorized_zebra_printers(user: str) -> list[dict]:
    """Return all KTA Zebra Printers that the given user is permitted to print to."""
    if not frappe.db.exists("DocType", "KTA Zebra Printers"):
        return []

    from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinterManager

    rows = frappe.get_all(
        "KTA Zebra Printers",
        fields=["name", "printer_name", "ip", "port"],
        order_by="name asc",
    )
    return [
        {
            "name": row.name,
            "printer_name": row.printer_name or row.name,
            "ip": row.ip,
            "port": cint(row.port or 9100),
        }
        for row in rows
        if ZebraPrinterManager._user_can_print(user, row.name)
    ]


def _verify_account_password_with_rate_limit(
    user: str, account_password: str | None
) -> None:
    """Verify Frappe account password with 5-attempt / 300s lockout via cache."""
    pwd_fail_key = f"{_PDA_PWD_LOCKOUT_PREFIX}{user}"
    fail_count = cint(frappe.cache().get_value(pwd_fail_key, expires=True) or 0)
    if fail_count >= _PDA_PIN_MAX_FAILURES:
        frappe.throw(
            _(
                "Çok fazla hatalı hesap şifresi denemesi. Lütfen 5 dakika sonra tekrar deneyin."
            ),
            frappe.ValidationError,
        )

    raw_pwd = str(account_password or "")
    if not raw_pwd:
        frappe.throw(_("Hesap şifresi zorunludur."), frappe.ValidationError)

    try:
        check_password(user, raw_pwd)
    except frappe.AuthenticationError:
        new_count = fail_count + 1
        frappe.cache().set_value(
            pwd_fail_key, new_count, expires_in_sec=_PDA_PIN_LOCKOUT_SECONDS
        )
        if new_count >= _PDA_PIN_MAX_FAILURES:
            frappe.throw(
                _(
                    "Çok fazla hatalı hesap şifresi denemesi. Hesap 5 dakika süreyle kilitlendi."
                ),
                frappe.ValidationError,
            )
        remaining = _PDA_PIN_MAX_FAILURES - new_count
        frappe.throw(
            _("Hesap şifresi hatalı. Kalan deneme hakkı: {0}.").format(remaining),
            frappe.ValidationError,
        )

    frappe.cache().delete_value(pwd_fail_key)


@frappe.whitelist()
def pda_get_settings_data() -> dict:
    """Return self-service settings payload, Zebra printers, and RBAC-filtered operators."""
    user = _require_pda_operator()
    emp = frappe.db.get_value(
        "Employee",
        {"user_id": user, "status": "Active"},
        ["name", "employee_name", "department"],
        as_dict=True,
    )

    prefs = None
    if frappe.db.exists("DocType", "KTA User Zebra Printers"):
        prefs = frappe.db.get_value(
            "KTA User Zebra Printers",
            user,
            ["printer", "fallback_printer", "disabled"],
            as_dict=True,
        )
    if not prefs or cint(prefs.disabled) == 1:
        printer_preferences = {
            "printer": None,
            "fallback_printer": None,
            "disabled": 1,
        }
    else:
        printer_preferences = {
            "printer": prefs.printer or None,
            "fallback_printer": prefs.fallback_printer or None,
            "disabled": 0,
        }

    user_roles = set(frappe.get_roles(user))
    device = get_current_pda_device()
    pin_session = is_pda_pin_session()
    is_sys_mgr = bool(user_roles.intersection(_PDA_DEVICE_ADMIN_ROLES))

    return {
        "has_employee": bool(emp),
        "employee": emp.name if emp else None,
        "employee_name": emp.employee_name if emp else None,
        "department": emp.department if emp else None,
        "has_pin": _employee_has_pda_pin(emp.name) if emp else False,
        "can_manage_operator_pins": bool(user_roles & _PDA_PIN_ADMIN_ROLES),
        "can_manage_pda_devices": bool(is_sys_mgr and not pin_session),
        "is_device_admin_role": is_sys_mgr,
        "is_registered_device": bool(device),
        "device_name": device["device_name"] if device else None,
        "device_authorized_by": device["authorized_by"] if device else None,
        "device_authorized_on": (
            str(device["authorized_on"])
            if device and device.get("authorized_on")
            else None
        ),
        "is_pda_pin_session": pin_session,
        "authorized_printers": _get_authorized_zebra_printers(user),
        "printer_preferences": printer_preferences,
        "user_language": _normalize_pda_lang(
            frappe.db.get_value("User", user, "language")
        ),
        "manageable_operators": _get_manageable_pda_operators(user),
    }


@frappe.whitelist(methods=["POST"])
def pda_register_current_device(device_name: str, notes: str | None = None) -> dict:
    """Register the active browser as a shared KTA PDA Device (System Manager password session only)."""
    user = _require_pda_operator()
    if not set(frappe.get_roles(user)).intersection(_PDA_DEVICE_ADMIN_ROLES):
        frappe.throw(
            _("Bu işlem için System Manager yetkisi gereklidir."),
            frappe.PermissionError,
        )
    if is_pda_pin_session():
        frappe.throw(
            _(
                "Cihaz kaydı yalnızca ERPNext parolası ile açılmış oturumlarda yapılabilir."
            ),
            frappe.PermissionError,
        )
    if get_current_pda_device():
        frappe.throw(
            _("Bu cihaz zaten kayıtlı bir PDA terminalidir."),
            frappe.ValidationError,
        )

    clean_name = (device_name or "").strip()
    if not clean_name:
        frappe.throw(_("Cihaz adı zorunludur."), frappe.ValidationError)
    if frappe.db.exists("KTA PDA Device", clean_name):
        frappe.throw(
            _("Bu cihaz adı zaten kullanılıyor: {0}").format(clean_name),
            frappe.ValidationError,
        )

    raw_token, device = register_pda_device(
        device_name=clean_name,
        notes=notes,
        authorized_by=user,
    )
    set_pda_device_cookie(raw_token=raw_token)
    return {
        "ok": True,
        "is_registered_device": True,
        "device_name": device["device_name"],
        "device_authorized_by": device["authorized_by"],
        "device_authorized_on": str(device["authorized_on"]),
    }


@frappe.whitelist(methods=["POST"])
def pda_revoke_current_device() -> dict:
    """Disable the current KTA PDA Device and delete its browser cookie (System Manager password session only)."""
    user = _require_pda_operator()
    if not set(frappe.get_roles(user)).intersection(_PDA_DEVICE_ADMIN_ROLES):
        frappe.throw(
            _("Bu işlem için System Manager yetkisi gereklidir."),
            frappe.PermissionError,
        )
    if is_pda_pin_session():
        frappe.throw(
            _(
                "Cihaz yetkisi yalnızca ERPNext parolası ile açılmış oturumlarda iptal edilebilir."
            ),
            frappe.PermissionError,
        )

    device = get_current_pda_device()
    if device:
        frappe.db.set_value("KTA PDA Device", device["name"], "enabled", 0)
    clear_pda_device_cookie()
    return {
        "ok": True,
        "is_registered_device": False,
        "device_name": None,
    }


@frappe.whitelist(methods=["POST"])
def pda_update_own_pin(
    new_pin: str,
    confirm_pin: str,
    mode: str = "initial",
    current_pin: str | None = None,
    account_password: str | None = None,
) -> dict:
    """Allow an authorized operator to set or update their own 4-digit PIN without Employee.save()."""
    user = _require_pda_operator()
    emp = frappe.db.get_value(
        "Employee",
        {"user_id": user, "status": "Active"},
        ["name", "employee_name"],
        as_dict=True,
    )
    if not emp:
        frappe.throw(
            _("Bu kullanıcıya bağlı aktif personel kaydı bulunamadı."),
            frappe.ValidationError,
        )

    clean_new = str(new_pin or "").strip()
    clean_confirm = str(confirm_pin or "").strip()
    if not _PDA_PIN_RE.fullmatch(clean_new):
        frappe.throw(
            _("PIN kodu tam olarak 4 sayısal rakamdan oluşmalıdır."),
            frappe.ValidationError,
        )
    if clean_new != clean_confirm:
        frappe.throw(
            _("Yeni PIN kodları birbiriyle eşleşmiyor."),
            frappe.ValidationError,
        )

    if _employee_has_pda_pin(emp.name):
        clean_mode = str(mode or "").strip()
        if clean_mode == "current_pin":
            clean_current = str(current_pin or "").strip()
            if not _PDA_PIN_RE.fullmatch(clean_current):
                frappe.throw(
                    _("PIN kodu tam olarak 4 sayısal rakamdan oluşmalıdır."),
                    frappe.ValidationError,
                )
            _verify_pin_with_rate_limit(emp.name, clean_current)
        elif clean_mode == "account_password":
            _verify_account_password_with_rate_limit(user, account_password)
        else:
            frappe.throw(
                _("Mevcut PIN veya hesap şifresi doğrulaması zorunludur."),
                frappe.ValidationError,
            )

    set_encrypted_password("Employee", emp.name, clean_new, fieldname="custom_pda_pin")
    frappe.cache().delete_value(f"pda_pin_fail:{emp.name}")
    return {"ok": True, "employee": emp.name, "has_pin": True}


@frappe.whitelist(methods=["POST"])
def pda_admin_reset_operator_pin(
    target_employee: str,
    new_pin: str,
    confirm_pin: str,
) -> dict:
    """Allow Stock/System Managers to reset subordinate operators' PINs under strict RBAC."""
    caller = _require_pda_operator()
    caller_roles = set(frappe.get_roles(caller))
    if not caller_roles.intersection(_PDA_PIN_ADMIN_ROLES):
        frappe.throw(
            _("Operatör PIN sıfırlama yetkiniz bulunmamaktadır."),
            frappe.PermissionError,
        )

    clean_target = str(target_employee or "").strip()
    if not clean_target:
        frappe.throw(_("Personel seçimi zorunludur."), frappe.ValidationError)

    emp = _validate_pda_operator_record(clean_target)
    if emp.user_id == caller:
        frappe.throw(
            _("Kendi PIN kodunuzu yönetici sıfırlamasıyla değiştiremezsiniz."),
            frappe.PermissionError,
        )
    if "System Manager" not in caller_roles and set(
        frappe.get_roles(emp.user_id)
    ).intersection(_PDA_PIN_ADMIN_ROLES):
        frappe.throw(
            _("Bu operatörün PIN kodunu sıfırlama yetkiniz bulunmamaktadır."),
            frappe.PermissionError,
        )

    clean_new = str(new_pin or "").strip()
    clean_confirm = str(confirm_pin or "").strip()
    if not _PDA_PIN_RE.fullmatch(clean_new):
        frappe.throw(
            _("PIN kodu tam olarak 4 sayısal rakamdan oluşmalıdır."),
            frappe.ValidationError,
        )
    if clean_new != clean_confirm:
        frappe.throw(
            _("Yeni PIN kodları birbiriyle eşleşmiyor."),
            frappe.ValidationError,
        )

    set_encrypted_password("Employee", emp.name, clean_new, fieldname="custom_pda_pin")
    frappe.cache().delete_value(f"pda_pin_fail:{emp.name}")
    frappe.cache().delete_value(f"{_PDA_PWD_LOCKOUT_PREFIX}{emp.user_id}")
    return {
        "ok": True,
        "employee": emp.name,
        "employee_name": emp.employee_name,
        "has_pin": True,
    }


@frappe.whitelist(methods=["POST"])
def pda_save_printer_preferences(
    printer: str | None = None,
    fallback_printer: str | None = None,
) -> dict:
    """Save or clear the current user's default and fallback Zebra printer preferences."""
    user = _require_pda_operator()
    p1 = (printer or "").strip() or None
    p2 = (fallback_printer or "").strip() or None
    if p1 and p2 and p1 == p2:
        frappe.throw(
            _("Varsayılan ve yedek yazıcı aynı olamaz."),
            frappe.ValidationError,
        )

    from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinterManager

    for p_name in (p for p in (p1, p2) if p):
        if not frappe.db.exists("KTA Zebra Printers", p_name):
            frappe.throw(
                _("Zebra yazıcı bulunamadı: {0}").format(p_name),
                frappe.ValidationError,
            )
        if not ZebraPrinterManager._user_can_print(user, p_name):
            frappe.throw(
                _("Seçilen yazıcı için yazdırma yetkiniz yok: {0}").format(p_name),
                frappe.PermissionError,
            )

    disabled = 0 if (p1 or p2) else 1
    if frappe.db.exists("KTA User Zebra Printers", user):
        pref_doc = frappe.get_doc("KTA User Zebra Printers", user)
        pref_doc.printer = p1
        pref_doc.fallback_printer = p2
        pref_doc.disabled = disabled
        pref_doc.save(ignore_permissions=True)
    else:
        frappe.get_doc(
            {
                "doctype": "KTA User Zebra Printers",
                "user": user,
                "printer": p1,
                "fallback_printer": p2,
                "disabled": disabled,
            }
        ).insert(ignore_permissions=True)

    return {
        "ok": True,
        "printer": p1,
        "fallback_printer": p2,
        "disabled": disabled,
    }


@frappe.whitelist(methods=["POST"])
def pda_test_printer_connection(printer_name: str) -> dict:
    """Check Zebra printer connection status without dispatching any print job or log."""
    user = _require_pda_operator()
    clean_name = (printer_name or "").strip()
    if not clean_name or not frappe.db.exists("KTA Zebra Printers", clean_name):
        frappe.throw(
            _("Zebra yazıcı bulunamadı: {0}").format(clean_name),
            frappe.ValidationError,
        )

    from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinterManager

    if not ZebraPrinterManager._user_can_print(user, clean_name):
        frappe.throw(
            _("Seçilen yazıcı için yazdırma yetkiniz yok: {0}").format(clean_name),
            frappe.PermissionError,
        )

    status_info = ZebraPrinterManager().check_printer_status(clean_name) or {}
    status_text = str(status_info.get("status") or "")
    online = bool(
        status_info.get("color") == "green"
        or status_text.lower() in ("ready", "online", "ok", "connected")
    )
    return {
        "ok": True,
        "printer": clean_name,
        "online": online,
        "status": status_text or "Error",
        "message": str(status_info.get("message") or ""),
    }


@frappe.whitelist(methods=["POST"])
def pda_update_user_language(language: str) -> dict:
    """Update the active user's User.language and return fresh translation dict for 0ms UI swap."""
    user = _require_pda_operator()
    clean_lang = str(language or "").strip().lower()
    if clean_lang not in _PDA_SUPPORTED_LANGS:
        frappe.throw(
            _("Desteklenmeyen dil seçimi: {0}").format(clean_lang),
            frappe.ValidationError,
        )

    frappe.db.set_value("User", user, "language", clean_lang)
    frappe.clear_cache(user=user)
    trans_payload = _build_pda_translations_payload(clean_lang)
    frappe.local.lang = trans_payload["lang"]
    return {"ok": True, **trans_payload}
