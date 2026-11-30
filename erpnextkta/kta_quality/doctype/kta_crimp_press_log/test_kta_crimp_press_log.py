# Copyright (c) 2026, KTA Endüstri Sistemleri and contributors
# For license information, please see license.txt

from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.utils import today

from erpnextkta.kta_quality.doctype.kta_crimp_press_log.kta_crimp_press_log import (
    get_press_assets,
)
from erpnextkta.tests.test_utils import KTABaseTestCase, create_test_company


class TestKTACrimpPressLog(KTABaseTestCase):
    """Unit tests for KTA Crimp Press Log."""

    PRODUCT_ITEM = "TEST-CPL-PRODUCT-01"
    TERMINAL_ITEM = "TEST-CPL-TERMINAL-01"
    NON_TERMINAL_ITEM = "TEST-CPL-NON-TERM-01"
    FIXED_ASSET_ITEM = "TEST-CPL-PRESS-ITEM"
    ASSET_CATEGORY = "_Test CPL Asset Category"
    ASSET_LOCATION = "_Test CPL Location"
    PRESS_ASSET_NAME = "TEST-CPL-PRESS-01"
    PRESS_MACHINE_CODE = "PRS-TEST-01"
    PRODUCT_ROOT_GROUP = "ÜRÜNLER"
    PRODUCT_LEAF_GROUP = "_Test CPL Product Group"
    TERMINAL_GROUP = "150-Terminals"
    PARENT_GROUP = "HAMMADDELER"
    OTHER_GROUP = "_Test CPL Other Group"

    def setUp(self):
        """Prepare isolated idempotent fixtures for each test."""
        super().setUp()
        self._ensure_fixtures()

    def _get_root_item_group(self):
        """Return an existing root Item Group or create All Item Groups."""
        if frappe.db.exists("Item Group", "All Item Groups"):
            return "All Item Groups"
        root = frappe.db.get_value(
            "Item Group",
            {"parent_item_group": ["in", ["", None]], "is_group": 1},
            "name",
        )
        if root:
            return root
        self._ensure_item_group("All Item Groups", parent="", is_group=1)
        return "All Item Groups"

    def _ensure_fixtures(self):
        """Create required Item Groups, Items, and Asset if not already present."""
        root_group = self._get_root_item_group()
        self._ensure_item_group(self.PRODUCT_ROOT_GROUP, parent=root_group, is_group=1)

        product_root_is_group = frappe.db.get_value(
            "Item Group", self.PRODUCT_ROOT_GROUP, "is_group"
        )
        if product_root_is_group:
            self._ensure_item_group(
                self.PRODUCT_LEAF_GROUP, parent=self.PRODUCT_ROOT_GROUP, is_group=0
            )
            product_item_group = self.PRODUCT_LEAF_GROUP
        else:
            product_item_group = self.PRODUCT_ROOT_GROUP

        self._ensure_item_group(self.PARENT_GROUP, parent=root_group, is_group=1)
        parent_is_group = frappe.db.get_value(
            "Item Group", self.PARENT_GROUP, "is_group"
        )
        terminal_parent = self.PARENT_GROUP if parent_is_group else root_group
        self._ensure_item_group(self.TERMINAL_GROUP, parent=terminal_parent, is_group=0)
        self._ensure_item_group(self.OTHER_GROUP, parent=root_group, is_group=0)

        self._ensure_asset_category()
        self._ensure_location()

        self._ensure_item(self.PRODUCT_ITEM, product_item_group, is_stock_item=1)
        self._ensure_item(self.TERMINAL_ITEM, self.TERMINAL_GROUP, is_stock_item=1)
        self._ensure_item(self.NON_TERMINAL_ITEM, self.OTHER_GROUP, is_stock_item=1)
        self._ensure_item(
            self.FIXED_ASSET_ITEM,
            self.OTHER_GROUP,
            is_stock_item=0,
            is_fixed_asset=1,
            asset_category=self.ASSET_CATEGORY,
        )

        self.press_asset = self._ensure_press_asset()

    def _ensure_item_group(self, name, parent, is_group):
        """Ensure an Item Group exists without altering existing records."""
        if not frappe.db.exists("Item Group", name):
            doc = frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": name,
                    "parent_item_group": parent,
                    "is_group": is_group,
                }
            )
            doc.flags.ignore_permissions = True
            doc.flags.ignore_mandatory = True
            doc.insert()

    def _ensure_asset_category(self):
        """Ensure a non-depreciable Asset Category exists for test fixed asset items."""
        if not frappe.db.exists("Asset Category", self.ASSET_CATEGORY):
            doc = frappe.get_doc(
                {
                    "doctype": "Asset Category",
                    "asset_category_name": self.ASSET_CATEGORY,
                    "enable_cwip_accounting": 0,
                    "non_depreciable_category": 1,
                }
            )
            doc.flags.ignore_permissions = True
            doc.flags.ignore_mandatory = True
            doc.insert()

    def _ensure_location(self):
        """Ensure a test Location exists for test assets."""
        if not frappe.db.exists("Location", self.ASSET_LOCATION):
            doc = frappe.get_doc(
                {
                    "doctype": "Location",
                    "location_name": self.ASSET_LOCATION,
                }
            )
            doc.flags.ignore_permissions = True
            doc.flags.ignore_mandatory = True
            doc.insert()

    def _ensure_cost_center(self, company):
        """Return an existing non-group Cost Center for company or create one."""
        cost_center = frappe.db.get_value(
            "Cost Center", {"company": company, "is_group": 0}, "name"
        )
        if cost_center:
            return cost_center

        parent_cc = frappe.db.get_value(
            "Cost Center", {"company": company, "is_group": 1}, "name"
        )
        doc = frappe.get_doc(
            {
                "doctype": "Cost Center",
                "cost_center_name": "_Test CPL Cost Center",
                "company": company,
                "is_group": 0,
                "parent_cost_center": parent_cc or "",
            }
        )
        doc.flags.ignore_permissions = True
        doc.flags.ignore_mandatory = True
        doc.insert()
        return doc.name

    def _ensure_item(
        self,
        item_code,
        item_group,
        is_stock_item=1,
        is_fixed_asset=0,
        asset_category=None,
    ):
        """Ensure a test Item exists with the expected item group."""
        if not frappe.db.exists("Item", item_code):
            payload = {
                "doctype": "Item",
                "item_code": item_code,
                "item_name": item_code,
                "item_group": item_group,
                "stock_uom": "Nos",
                "is_stock_item": is_stock_item,
                "is_fixed_asset": is_fixed_asset,
            }
            if asset_category:
                payload["asset_category"] = asset_category
            doc = frappe.get_doc(payload)
            doc.flags.ignore_permissions = True
            doc.flags.ignore_mandatory = True
            doc.flags.kta_skip_auto_naming = True
            doc.insert()
        else:
            frappe.db.set_value("Item", item_code, "item_group", item_group)

    def _ensure_press_asset(self):
        """Ensure a draft Asset with custom_makine_no exists for press log tests."""
        existing = frappe.db.get_value(
            "Asset", {"asset_name": self.PRESS_ASSET_NAME}, "name"
        )
        if existing:
            frappe.db.set_value(
                "Asset", existing, "custom_makine_no", self.PRESS_MACHINE_CODE
            )
            return existing

        company = create_test_company()
        cost_center = self._ensure_cost_center(company)
        asset = frappe.get_doc(
            {
                "doctype": "Asset",
                "asset_name": self.PRESS_ASSET_NAME,
                "item_code": self.FIXED_ASSET_ITEM,
                "asset_category": self.ASSET_CATEGORY,
                "company": company,
                "cost_center": cost_center,
                "location": self.ASSET_LOCATION,
                "is_existing_asset": 1,
                "calculate_depreciation": 0,
                "gross_purchase_amount": 1000,
                "purchase_date": today(),
                "available_for_use_date": today(),
                "custom_makine_no": self.PRESS_MACHINE_CODE,
            }
        )
        asset.flags.ignore_permissions = True
        asset.flags.ignore_mandatory = True
        asset.insert()
        return asset.name

    def _make_log(self, **overrides):
        """Build a new KTA Crimp Press Log document with valid defaults."""
        payload = {
            "doctype": "KTA Crimp Press Log",
            "log_date": today(),
            "item_code": self.PRODUCT_ITEM,
            "mold_no": "181",
            "press_no": self.PRESS_MACHINE_CODE,
            "terminal": self.TERMINAL_ITEM,
            "defect_qty": 0,
            "press_count": 5000,
        }
        payload.update(overrides)
        return frappe.get_doc(payload)

    def test_create_valid_log_with_zero_defects(self):
        """Allow saving a log with zero defects and verify naming, normalization, and asset link."""
        doc = self._make_log(mold_no=" 181 ", defect_qty=0, press_count=5000)
        doc.insert()

        self.assertRegex(doc.name, r"^CPL-\d{4}-\d{2}-\d{2}-[123]-\d{3}$")
        self.assertEqual(doc.mold_no, "181")
        self.assertEqual(doc.press_no, self.PRESS_MACHINE_CODE)
        self.assertEqual(doc.asset, self.press_asset)
        self.assertEqual(doc.defect_qty, 0)
        self.assertEqual(doc.press_count, 5000)

    def test_create_valid_log_with_defects(self):
        """Allow multiple logs for the same date, product, mold, press, and terminal."""
        first = self._make_log(defect_qty=0, press_count=5000)
        first.insert()

        second = self._make_log(defect_qty=14, press_count=5100)
        second.insert()

        self.assertNotEqual(first.name, second.name)
        self.assertEqual(second.defect_qty, 14)
        self.assertEqual(second.press_count, 5100)
        self.assertEqual(second.asset, self.press_asset)

    def test_press_no_accepts_asset_name_and_normalizes(self):
        """Normalize an imported Asset ID in press_no to its custom machine code and link asset."""
        doc = self._make_log(press_no=self.press_asset)
        doc.insert()

        self.assertEqual(doc.press_no, self.PRESS_MACHINE_CODE)
        self.assertEqual(doc.asset, self.press_asset)

    def test_reject_invalid_press_no(self):
        """Reject press numbers that do not match any Asset machine code or ID."""
        doc = self._make_log(press_no="INVALID-PRESS-999")
        with self.assertRaises(frappe.ValidationError):
            doc.insert()

    def test_reject_non_product_item(self):
        """Reject product items outside the ÜRÜNLER item group hierarchy."""
        for invalid_item in (self.TERMINAL_ITEM, self.NON_TERMINAL_ITEM):
            doc = self._make_log(item_code=invalid_item)
            with self.assertRaises(frappe.ValidationError):
                doc.insert()

    def test_reject_non_terminal_item(self):
        """Reject terminal items that do not belong to the 150-Terminals item group."""
        for invalid_terminal in (self.PRODUCT_ITEM, self.NON_TERMINAL_ITEM):
            doc = self._make_log(terminal=invalid_terminal)
            with self.assertRaises(frappe.ValidationError):
                doc.insert()

    def test_reject_negative_defect_qty(self):
        """Reject negative defect quantities."""
        doc = self._make_log(defect_qty=-1)
        with self.assertRaises(frappe.ValidationError):
            doc.insert()

    def test_reject_non_positive_press_count(self):
        """Reject zero or negative press counts."""
        for invalid_count in (0, -5):
            doc = self._make_log(press_count=invalid_count)
            with self.assertRaises(frappe.ValidationError):
                doc.insert()

    def test_get_press_assets_returns_machine_codes(self):
        """Return machine code options containing the test press asset."""
        options = get_press_assets()
        matches = [opt for opt in options if opt.get("asset") == self.press_asset]

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["value"], self.PRESS_MACHINE_CODE)
        self.assertEqual(matches[0]["label"], self.PRESS_MACHINE_CODE)
        self.assertEqual(matches[0]["asset"], self.press_asset)

    def _reset_test_series(self):
        """Clear deterministic naming series keys used by autoname tests."""
        for prefix in ("CPL-2026-11-30-%", "CPL-2026-12-31-%", "CPL-2026-01-05-%"):
            frappe.db.sql("DELETE FROM `tabSeries` WHERE name LIKE %s", (prefix,))
            frappe.db.delete("KTA Crimp Press Log", {"name": ["like", prefix]})

    def test_autoname_shift_1_and_sequential_counter(self):
        """Generate Shift 1 IDs with sequential counter from 08:00 to 15:59."""
        self._reset_test_series()
        target = "erpnextkta.kta_quality.doctype.kta_crimp_press_log.kta_crimp_press_log.now_datetime"

        with patch(target, return_value=datetime(2026, 11, 30, 8, 0, 0)):
            first = self._make_log(log_date="2026-11-30")
            first.insert()

        with patch(target, return_value=datetime(2026, 11, 30, 15, 59, 59)):
            second = self._make_log(log_date="2026-11-30")
            second.insert()

        self.assertEqual(first.name, "CPL-2026-11-30-1-001")
        self.assertEqual(second.name, "CPL-2026-11-30-1-002")

    def test_autoname_shift_2(self):
        """Generate Shift 2 IDs from 16:00 to 23:59."""
        self._reset_test_series()
        target = "erpnextkta.kta_quality.doctype.kta_crimp_press_log.kta_crimp_press_log.now_datetime"

        with patch(target, return_value=datetime(2026, 11, 30, 16, 0, 0)):
            first = self._make_log(log_date="2026-11-30")
            first.insert()

        with patch(target, return_value=datetime(2026, 11, 30, 23, 59, 59)):
            second = self._make_log(log_date="2026-11-30")
            second.insert()

        self.assertEqual(first.name, "CPL-2026-11-30-2-001")
        self.assertEqual(second.name, "CPL-2026-11-30-2-002")

    def test_autoname_shift_3_overnight_rolls_to_previous_day(self):
        """Roll Shift 3 (00:00-07:59) to previous production day across month and year ends."""
        self._reset_test_series()
        target = "erpnextkta.kta_quality.doctype.kta_crimp_press_log.kta_crimp_press_log.now_datetime"

        with patch(target, return_value=datetime(2026, 12, 1, 0, 0, 0)):
            first = self._make_log(log_date="2026-12-01")
            first.insert()

        with patch(target, return_value=datetime(2026, 12, 1, 7, 59, 59)):
            second = self._make_log(log_date="2026-12-01")
            second.insert()

        with patch(target, return_value=datetime(2027, 1, 1, 2, 30, 0)):
            year_end = self._make_log(log_date="2027-01-01")
            year_end.insert()

        self.assertEqual(first.name, "CPL-2026-11-30-3-001")
        self.assertEqual(second.name, "CPL-2026-11-30-3-002")
        self.assertEqual(year_end.name, "CPL-2026-12-31-3-001")

    def test_autoname_backdated_log_date_uses_selected_date(self):
        """Use the explicitly selected backdated log_date while keeping current shift."""
        self._reset_test_series()
        target = "erpnextkta.kta_quality.doctype.kta_crimp_press_log.kta_crimp_press_log.now_datetime"

        with patch(target, return_value=datetime(2026, 11, 30, 18, 0, 0)):
            doc = self._make_log(log_date="2026-01-05")
            doc.insert()

        self.assertEqual(doc.name, "CPL-2026-01-05-2-001")
