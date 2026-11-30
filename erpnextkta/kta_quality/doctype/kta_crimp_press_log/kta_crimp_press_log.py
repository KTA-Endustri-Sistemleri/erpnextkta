# Copyright (c) 2026, KTA Endüstri Sistemleri and contributors
# For license information, please see license.txt

import re
from datetime import timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import cint, cstr, getdate, now_datetime
from frappe.utils.nestedset import get_descendants_of


class KTACrimpPressLog(Document):
    """Document controller for KTA Crimp Press Log."""

    PRODUCT_ITEM_GROUP = "ÜRÜNLER"
    TERMINAL_ITEM_GROUP = "150-Terminals"

    def autoname(self):
        """Generate shift-based chronological ID: CPL-YYYY-MM-DD-{SHIFT}-###."""
        shift_date, shift = _resolve_shift_date_and_number(self.log_date)
        self.name = make_autoname(f"CPL-{shift_date:%Y-%m-%d}-{shift}-.###")

    def validate(self):
        """Normalize inputs and validate counts, product, press, and terminal."""
        self._normalize_fields()
        self._validate_counts()
        self._validate_product()
        self._validate_press_no()
        self._validate_terminal()

    def _normalize_fields(self):
        """Trim string fields and coerce defect quantity to integer."""
        self.mold_no = (self.mold_no or "").strip()
        self.press_no = (self.press_no or "").strip()
        self.defect_qty = cint(self.defect_qty)

    def _validate_counts(self):
        """Ensure defect quantity is non-negative and press count is strictly positive."""
        if cint(self.defect_qty) < 0:
            frappe.throw(_("Defect Qty cannot be negative."))
        if cint(self.press_count) <= 0:
            frappe.throw(_("Press Count must be greater than zero."))

    def _validate_product(self):
        """Verify that selected product belongs to the allowed product item group tree."""
        if not self.item_code:
            return
        item_group = frappe.db.get_value("Item", self.item_code, "item_group")
        if item_group not in self._get_allowed_product_groups():
            frappe.throw(
                _("Product No must belong to the {0} item group.").format(
                    self.PRODUCT_ITEM_GROUP
                )
            )

    def _get_allowed_product_groups(self):
        """Return the product root group and all of its descendant item groups."""
        if not frappe.db.exists("Item Group", self.PRODUCT_ITEM_GROUP):
            return set()
        return {
            self.PRODUCT_ITEM_GROUP,
            *(
                get_descendants_of(
                    "Item Group", self.PRODUCT_ITEM_GROUP, ignore_permissions=True
                )
                or []
            ),
        }

    def _validate_press_no(self):
        """Resolve press machine code to its Asset and normalize Asset ID imports."""
        if not self.press_no:
            return

        asset_name = frappe.db.get_value(
            "Asset", {"custom_makine_no": self.press_no}, "name"
        )
        if asset_name:
            self.asset = asset_name
            return

        asset_row = frappe.db.get_value(
            "Asset", self.press_no, ["name", "custom_makine_no"], as_dict=True
        )
        if asset_row and asset_row.custom_makine_no:
            self.press_no = asset_row.custom_makine_no.strip()
            self.asset = asset_row.name
            return

        frappe.throw(
            _("Press No {0} does not match any Asset machine code.").format(
                self.press_no
            )
        )

    def _validate_terminal(self):
        """Verify that selected terminal belongs to the allowed terminal item group."""
        if not self.terminal:
            return
        item_group = frappe.db.get_value("Item", self.terminal, "item_group")
        if item_group != self.TERMINAL_ITEM_GROUP:
            frappe.throw(
                _("Terminal No must belong to the {0} item group.").format(
                    self.TERMINAL_ITEM_GROUP
                )
            )


def _get_shift_number(dt) -> int:
    """Determine factory shift number (1: 08-16, 2: 16-24, 3: 00-08) from datetime."""
    hour = dt.hour
    if 8 <= hour < 16:
        return 1
    if 16 <= hour < 24:
        return 2
    return 3


def _resolve_shift_date_and_number(log_date, now_dt=None):
    """Resolve production shift date and shift number for log naming."""
    current_dt = now_dt or now_datetime()
    shift = _get_shift_number(current_dt)
    if log_date and getdate(log_date) != current_dt.date():
        shift_date = getdate(log_date)
    else:
        shift_date = (current_dt - timedelta(hours=8)).date()
    return shift_date, shift


def _natural_sort_key(value):
    """Return a natural sort key splitting numeric and casefolded text segments."""
    return [
        int(p) if p.isdigit() else p.casefold() for p in re.split(r"(\d+)", cstr(value))
    ]


@frappe.whitelist()
def get_press_assets():
    """Return Asset machine codes sorted naturally for the Press No autocomplete."""
    frappe.has_permission("KTA Crimp Press Log", "read", throw=True)
    rows = frappe.get_all(
        "Asset",
        filters={"custom_makine_no": ["is", "set"]},
        fields=["name", "asset_name", "custom_makine_no"],
        ignore_permissions=True,
    )
    options = []
    for row in rows:
        code = (row.custom_makine_no or "").strip()
        if not code:
            continue
        options.append(
            {
                "value": code,
                "label": code,
                "description": f"{row.asset_name} ({row.name})"
                if row.asset_name
                else row.name,
                "asset": row.name,
            }
        )
    options.sort(key=lambda opt: _natural_sort_key(opt["value"]))
    return options
