import re

import frappe
from erpnext.stock.doctype.item.item import Item
from frappe import _
from frappe.utils import cint, cstr, flt

RAW_MATERIAL_GROUP = "HAMMADDELER"
RAW_MATERIAL_PREFIX = "100"
TOOLS_PARENT_GROUP = "930-Tools"
ITEM_CODE_DIGITS = 5
SERIES_KEY_PREFIX = "KTA-ITEM-"
TOOLS_LEAF_PREFIX_RE = re.compile(r"^(\d+)-")


class KTAItem(Item):
    """KTA override for Item supporting dynamic group-based auto-naming."""

    def autoname(self):
        if self.flags.get("kta_skip_auto_naming"):
            super().autoname()
            return

        prefix = _get_auto_naming_prefix(self.item_group)
        if not prefix:
            super().autoname()
            return

        raw_code = (self.item_code or "").strip()
        if frappe.flags.in_import and re.fullmatch(
            rf"{re.escape(prefix)}[0-9]{{{ITEM_CODE_DIGITS}}}", raw_code
        ):
            _sync_series_counter(prefix, cint(raw_code[len(prefix) :]))
            self.item_code = raw_code
            self.name = raw_code
            return

        if not (self.item_name or "").strip() and raw_code:
            self.item_name = raw_code

        generated_code = _generate_next_item_code(prefix, ITEM_CODE_DIGITS)
        self.item_code = generated_code
        self.name = generated_code

    def after_delete(self):
        if hasattr(super(), "after_delete"):
            super().after_delete()
        prefix = _get_auto_naming_prefix(self.item_group)
        if not prefix:
            return
        if re.fullmatch(
            rf"{re.escape(prefix)}[0-9]{{{ITEM_CODE_DIGITS}}}", cstr(self.name)
        ):
            _reconcile_series_after_delete(prefix, ITEM_CODE_DIGITS)


def _get_auto_naming_prefix(item_group: str | None) -> str | None:
    """Resolve auto-naming numeric prefix for HAMMADDELER or 930-Tools leaf groups."""
    if not item_group:
        return None
    if _is_raw_material_group(item_group):
        return RAW_MATERIAL_PREFIX
    return _extract_930_tools_prefix(item_group)


def _is_raw_material_group(item_group: str) -> bool:
    """Return True if item_group is HAMMADDELER itself or any leaf descendant under it."""
    if item_group == RAW_MATERIAL_GROUP:
        return True

    rm_bounds = frappe.db.get_value(
        "Item Group", RAW_MATERIAL_GROUP, ["lft", "rgt"], as_dict=True
    )
    if not rm_bounds:
        return False

    group_info = frappe.db.get_value(
        "Item Group", item_group, ["lft", "rgt", "is_group"], as_dict=True
    )
    if not group_info or cint(group_info.is_group) != 0:
        return False

    return cint(rm_bounds.lft) < cint(group_info.lft) and cint(group_info.rgt) < cint(
        rm_bounds.rgt
    )


def _extract_930_tools_prefix(item_group: str) -> str | None:
    """Return leading numeric prefix when item_group is a leaf directly under 930-Tools."""
    group_info = frappe.db.get_value(
        "Item Group",
        item_group,
        ["parent_item_group", "is_group"],
        as_dict=True,
    )
    if not group_info:
        return None
    if (
        cint(group_info.is_group) != 0
        or group_info.parent_item_group != TOOLS_PARENT_GROUP
    ):
        return None

    match = TOOLS_LEAF_PREFIX_RE.match(item_group)
    return match.group(1) if match else None


def _lock_and_get_series_current(series_key: str) -> int:
    """Ensure series key exists, lock its row for update, and return current sequence."""
    frappe.db.sql(
        "INSERT IGNORE INTO `tabSeries` (name, current) VALUES (%s, 0)",
        (series_key,),
    )
    row = frappe.db.sql(
        "SELECT current FROM `tabSeries` WHERE name = %s FOR UPDATE",
        (series_key,),
    )
    return cint(row[0][0]) if row and row[0] else 0


def _generate_next_item_code(prefix: str, digits: int = ITEM_CODE_DIGITS) -> str:
    """Atomically compute and reserve the next zero-padded item code for prefix."""
    series_key = f"{SERIES_KEY_PREFIX}{prefix}"
    series_current = _lock_and_get_series_current(series_key)
    max_existing = _get_max_existing_sequence(prefix, digits)
    next_seq = max(series_current, max_existing) + 1
    frappe.db.sql(
        "UPDATE `tabSeries` SET current = %s WHERE name = %s",
        (next_seq, series_key),
    )
    return f"{prefix}{next_seq:0{digits}d}"


def _sync_series_counter(prefix: str, seq: int) -> None:
    """Advance series counter upward to seq if seq exceeds the stored counter."""
    series_key = f"{SERIES_KEY_PREFIX}{prefix}"
    series_current = _lock_and_get_series_current(series_key)
    target_seq = cint(seq)
    if target_seq > series_current:
        frappe.db.sql(
            "UPDATE `tabSeries` SET current = %s WHERE name = %s",
            (target_seq, series_key),
        )


def _reconcile_series_after_delete(prefix: str, digits: int = ITEM_CODE_DIGITS) -> None:
    """Reset series counter to the highest remaining Item code after a deletion."""
    series_key = f"{SERIES_KEY_PREFIX}{prefix}"
    if not frappe.db.exists("Series", series_key):
        return
    _lock_and_get_series_current(series_key)
    max_existing = _get_max_existing_sequence(prefix, digits)
    frappe.db.sql(
        "UPDATE `tabSeries` SET current = %s WHERE name = %s",
        (max_existing, series_key),
    )


def _get_max_existing_sequence(prefix: str, digits: int = ITEM_CODE_DIGITS) -> int:
    """Return the highest numeric suffix among existing Items matching prefix + digits."""
    digits = cint(digits)
    if not prefix or digits <= 0:
        return 0

    pattern = f"^{re.escape(prefix)}[0-9]{{{digits}}}$"
    row = frappe.db.sql(
        "SELECT MAX(CAST(SUBSTRING(name, %s) AS UNSIGNED)) FROM `tabItem` WHERE name REGEXP %s",
        (len(prefix) + 1, pattern),
    )
    return cint(row[0][0]) if row and row[0] else 0


STRATEGY_DEFAULT = "Varsayılan Tedarikçi (%100)"
STRATEGY_QUOTA = "Kotalı Dağılım (% Paylaşım)"
STRATEGY_LEAST_COST = "En Düşük Fiyat Öncelikli"
STRATEGY_LEAD_TIME = "Termin Süresi Öncelikli"

MULTI_SUPPLIER_STRATEGIES = (
    STRATEGY_QUOTA,
    STRATEGY_LEAST_COST,
    STRATEGY_LEAD_TIME,
)


def validate_item_sourcing_strategy(doc, method=None):
    """Çoklu tedarikçi stratejisi ve kota toplamı doğrulama kuralı."""
    suppliers = doc.get("supplier_items") or []
    supplier_count = len(suppliers)

    if supplier_count <= 1:
        doc.custom_sourcing_strategy = STRATEGY_DEFAULT
        return

    # 2 veya daha fazla tedarikçi varsa
    strategy = doc.get("custom_sourcing_strategy")
    if not strategy or strategy == STRATEGY_DEFAULT:
        frappe.throw(
            _(
                "Birden Fazla Tedarikçisi Olan Kalemlerde Tedarik Stratejisi Belirlenmelidir. "
                "Lütfen Kotalı Dağılım, En Düşük Fiyat veya Termin Süresi Stratejilerinden Birini Seçiniz."
            )
        )

    if strategy == STRATEGY_QUOTA:
        total_quota = sum(flt(d.get("custom_quota_share") or 0) for d in suppliers)
        if abs(total_quota - 100.0) > 0.01:
            frappe.throw(
                _(
                    "Kotalı Dağılım Stratejisinde Tedarikçi Kotaları Toplamı %100 Olmalıdır. "
                    "Şu Anki Toplam: %{0}"
                ).format(round(total_quota, 2))
            )
