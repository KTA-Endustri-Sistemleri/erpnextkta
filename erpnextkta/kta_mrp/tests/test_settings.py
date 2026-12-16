# Copyright (c) 2026, KTA Endüstri Sistemleri and Contributors
# See license.txt

"""mrp_engine.settings birim testleri."""

import json
from pathlib import Path
from unittest.mock import patch

import frappe

from erpnextkta.kta_mrp.mrp_engine.settings import (
    WO_STRATEGY_CAPACITY_LEVELED,
    WO_STRATEGY_CLASSIC,
    MrpSettings,
    get_mrp_settings,
    resolve_mrp_settings,
)
from erpnextkta.tests.test_utils import KTAUnitTestCase


class TestMrpSettings(KTAUnitTestCase):
    def test_default_settings_fallbacks(self):
        s = MrpSettings()
        self.assertTrue(s.enable_leveling_by_default)
        self.assertTrue(s.enable_rampup_by_default)
        self.assertEqual(s.default_rampup_weeks, 3)
        self.assertEqual(s.rampup_trigger_utilization, 70.0)
        self.assertEqual(s.rampup_max_capacity_limit, 95.0)
        self.assertEqual(s.min_smoothing_qty, 10)
        self.assertEqual(s.planning_horizon_days, 180)
        self.assertEqual(s.backlog_lookback_days, 360)
        self.assertEqual(s.default_production_time_days, 14)
        self.assertEqual(s.default_delivery_time_days, 2)
        self.assertEqual(s.antrepo_clearance_days, 4)
        self.assertEqual(s.available_warehouse_type, "Kullanılabilir Stok")
        self.assertTrue(s.default_include_po)
        self.assertEqual(s.wo_consumption_strategy, WO_STRATEGY_CAPACITY_LEVELED)
        self.assertTrue(s.is_capacity_leveled_consumption)
        self.assertFalse(s.deduct_work_order_reservations)

    def test_resolve_settings_with_no_filters(self):
        s = resolve_mrp_settings()
        self.assertIsInstance(s, MrpSettings)
        self.assertEqual(s.default_rampup_weeks, 3)

    def test_resolve_settings_filters_override(self):
        filters = {
            "dengeleme_yapilsin": 0,
            "ramp_up_aktif": 0,
            "ramp_up_weeks": 5,
            "include_po": 0,
            "wo_consumption_strategy": WO_STRATEGY_CLASSIC,
        }
        s = resolve_mrp_settings(filters)
        self.assertFalse(s.enable_leveling_by_default)
        self.assertFalse(s.enable_rampup_by_default)
        self.assertEqual(s.default_rampup_weeks, 5)
        self.assertFalse(s.default_include_po)
        self.assertEqual(s.wo_consumption_strategy, WO_STRATEGY_CLASSIC)
        self.assertFalse(s.is_capacity_leveled_consumption)
        self.assertTrue(s.deduct_work_order_reservations)
        self.assertEqual(s.default_delivery_time_days, 2)

    def test_get_mrp_settings_from_doctype(self):
        fake_doc = {
            "enable_leveling_by_default": 1,
            "enable_rampup_by_default": 1,
            "default_rampup_weeks": 4,
            "rampup_trigger_utilization": 80.0,
            "rampup_max_capacity_limit": 90.0,
            "min_smoothing_qty": 15,
            "planning_horizon_days": 120,
            "backlog_lookback_days": 180,
            "default_production_time_days": 10,
            "default_delivery_time_days": 3,
            "urgent_shortage_weeks": 2,
            "available_warehouse_type": "Kullanılabilir Stok",
            "default_include_po": 1,
            "wo_consumption_strategy": WO_STRATEGY_CLASSIC,
            "antrepo_clearance_days": 5,
        }
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe, "get_single", return_value=fake_doc),
        ):
            s = get_mrp_settings()
            self.assertEqual(s.wo_consumption_strategy, WO_STRATEGY_CLASSIC)
            self.assertFalse(s.is_capacity_leveled_consumption)
            self.assertTrue(s.deduct_work_order_reservations)
            self.assertEqual(s.default_delivery_time_days, 3)
            self.assertEqual(s.antrepo_clearance_days, 5)

    def test_get_mrp_settings_graceful_on_db_exception(self):
        with patch.object(frappe, "get_single", side_effect=Exception("DB Down")):
            s = get_mrp_settings()
            self.assertIsInstance(s, MrpSettings)
            self.assertEqual(s.available_warehouse_type, "Kullanılabilir Stok")
            self.assertEqual(s.wo_consumption_strategy, WO_STRATEGY_CAPACITY_LEVELED)
            self.assertTrue(s.is_capacity_leveled_consumption)

    def test_wo_consumption_strategy_default(self):
        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe, "get_single", return_value={}),
        ):
            settings = get_mrp_settings()
            self.assertEqual(
                settings.wo_consumption_strategy, WO_STRATEGY_CAPACITY_LEVELED
            )
            self.assertTrue(settings.is_capacity_leveled_consumption)
            self.assertFalse(settings.deduct_work_order_reservations)
            self.assertEqual(settings.planning_horizon_days, 180)
            self.assertEqual(settings.backlog_lookback_days, 360)
            self.assertEqual(settings.antrepo_clearance_days, 4)

    def test_wo_consumption_strategy_classic_override(self):
        filters = {"wo_consumption_strategy": WO_STRATEGY_CLASSIC}
        settings = resolve_mrp_settings(filters)
        self.assertEqual(settings.wo_consumption_strategy, WO_STRATEGY_CLASSIC)
        self.assertFalse(settings.is_capacity_leveled_consumption)
        self.assertTrue(settings.deduct_work_order_reservations)

    def test_wo_consumption_strategy_capacity_leveled(self):
        filters = {"wo_consumption_strategy": WO_STRATEGY_CAPACITY_LEVELED}
        settings = resolve_mrp_settings(filters)
        self.assertEqual(settings.wo_consumption_strategy, WO_STRATEGY_CAPACITY_LEVELED)
        self.assertTrue(settings.is_capacity_leveled_consumption)

    def test_schema_defaults_match_python_fallbacks(self):
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "doctype"
            / "kta_mrp_settings"
            / "kta_mrp_settings.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        defaults = MrpSettings()
        value_types = {"Check", "Int", "Percent", "Float", "Select", "Data"}

        for field in schema.get("fields", []):
            ftype = field.get("fieldtype")
            if ftype not in value_types:
                continue
            fieldname = field["fieldname"]
            self.assertIn("default", field, f"Missing JSON default for {fieldname}")
            self.assertTrue(
                hasattr(defaults, fieldname),
                f"MrpSettings missing attribute {fieldname}",
            )
            raw = field["default"]
            actual = getattr(defaults, fieldname)
            if ftype == "Check":
                expected = bool(int(raw))
            elif ftype == "Int":
                expected = int(raw)
            elif ftype in {"Percent", "Float"}:
                expected = float(raw)
            else:
                expected = str(raw)
            self.assertEqual(
                actual,
                expected,
                f"Default mismatch for {fieldname}: Python={actual!r}, JSON={expected!r}",
            )
