# Copyright (c) 2026, KTA Endüstri Sistemleri and Contributors
# See license.txt

from collections import defaultdict
from unittest.mock import MagicMock, patch

import frappe

from erpnextkta.kta_mrp.mrp_engine import bom, cockpit
from erpnextkta.kta_mrp.mrp_engine.netting import net_material
from erpnextkta.kta_mrp.mrp_engine.service import (
    MaterialRequirement,
    MaterialRequirementResult,
    Pegging,
)
from erpnextkta.kta_mrp.mrp_engine.settings import MrpSettings
from erpnextkta.tests.test_utils import KTAUnitTestCase

WEEKS = ["2026_w45", "2026_w46", "2026_w47", "2026_w48"]


def _make_material(
    item_code="RM-1",
    gross_map=None,
    receipts=None,
    free_stock=0.0,
    lead_time_days=0,
    antrepoda=0.0,
    uyusmazlikta=0.0,
    supplier="SUP-A",
    item_group="Kablo Grubu",
    moq=0.0,
    pack=1.0,
    price=2.0,
):
    gross_map = gross_map or {}
    receipts = receipts or {}
    netting = net_material(
        WEEKS,
        gross_map,
        free_stock=free_stock,
        receipts=receipts,
        moq=moq,
        pack=pack,
    )
    return MaterialRequirement(
        item_code=item_code,
        item_name=f"Name {item_code}",
        uom="Nos",
        supplier=supplier,
        actual=free_stock,
        reserved=0.0,
        netting=netting,
        supply_breakdown=frappe._dict(
            antrepoda=antrepoda,
            gumruklemede=0.0,
            yolda=0.0,
            po_kalan=sum(receipts.values()),
            uyusmazlikta=uyusmazlikta,
            total=antrepoda + uyusmazlikta + sum(receipts.values()),
            details=[],
        ),
        moq=moq,
        pack=pack,
        price=price,
        currency="EUR",
        lead_time_days=lead_time_days,
        item_group=item_group,
    )


class TestOrderReleaseInfo(KTAUnitTestCase):
    def test_status_overdue(self):
        # Need in w45 (2026-11-02), lead time 14 days -> release in w43 (< curr_week w45)
        mat = _make_material(gross_map={"2026_w45": 50}, lead_time_days=14)
        info = cockpit.compute_order_release_info(
            mat, WEEKS, WEEKS[0], curr_week="2026_w45"
        )
        self.assertEqual(info["order_release_status"], "overdue")
        self.assertEqual(info["order_release_week"], "2026_w43")
        self.assertEqual(info["order_release_date"], "2026-10-19")
        self.assertFalse(info["bonded_rescue_hint"])

    def test_status_this_week_with_partial_bonded_hint(self):
        # Need in w46 (2026-11-09), lead time 7 days -> release in w45 (== curr_week w45)
        # Antrepo 10 < 50% of net_total (50) -> still this_week, but bonded_rescue_hint is True
        mat = _make_material(
            gross_map={"2026_w46": 50}, lead_time_days=7, antrepoda=10.0
        )
        info = cockpit.compute_order_release_info(
            mat, WEEKS, WEEKS[0], curr_week="2026_w45"
        )
        self.assertEqual(info["order_release_status"], "this_week")
        self.assertEqual(info["order_release_week"], "2026_w45")
        self.assertEqual(info["order_release_date"], "2026-11-02")
        self.assertTrue(info["bonded_rescue_hint"])

    def test_status_bonded_rescue(self):
        # Antrepo 30 >= 50% of net_total (50) -> bonded_rescue
        mat = _make_material(
            gross_map={"2026_w45": 50}, lead_time_days=14, antrepoda=30.0
        )
        info = cockpit.compute_order_release_info(
            mat, WEEKS, WEEKS[0], curr_week="2026_w45"
        )
        self.assertEqual(info["order_release_status"], "bonded_rescue")
        self.assertTrue(info["bonded_rescue_hint"])

    def test_status_upcoming(self):
        # Need in w48 (2026-11-23), lead time 7 days -> release in w47 (> curr_week w45)
        mat = _make_material(gross_map={"2026_w48": 40}, lead_time_days=7)
        info = cockpit.compute_order_release_info(
            mat, WEEKS, WEEKS[0], curr_week="2026_w45"
        )
        self.assertEqual(info["order_release_status"], "upcoming")
        self.assertEqual(info["order_release_week"], "2026_w47")
        self.assertEqual(info["order_release_date"], "2026-11-16")

    def test_status_sufficient(self):
        mat = _make_material(gross_map={"2026_w45": 20}, free_stock=50)
        info = cockpit.compute_order_release_info(
            mat, WEEKS, WEEKS[0], curr_week="2026_w45"
        )
        self.assertEqual(info["order_release_status"], "sufficient")
        self.assertIsNone(info["order_release_week"])
        self.assertIsNone(info["order_release_date"])
        self.assertFalse(info["bonded_rescue_hint"])


class TestCockpitSnapshot(KTAUnitTestCase):
    def _build_mock_capacity(self):
        return frappe._dict(
            valid_weeks=list(WEEKS),
            item_groups={"FG-SHORT": "GRP-A", "FG-INB": "GRP-A", "FG-READY": "GRP-B"},
            group_capacity={"GRP-A": 100, "GRP-B": 100},
            plan={
                "FG-SHORT": {"2026_w45": 60},
                "FG-INB": {"2026_w45": 40},
                "FG-READY": {"2026_w46": 20},
            },
            kanban_plan={"FG-SHORT": {"2026_w45": 10}, "FG-INB": {}, "FG-READY": {}},
            wo_plan={"FG-SHORT": {"2026_w45": 20}, "FG-INB": {}, "FG-READY": {}},
            raw_mr_demands={},
            item_week_demand={
                "FG-SHORT": {"2026_w45": 60},
                "FG-INB": {"2026_w45": 40},
                "FG-READY": {"2026_w46": 20},
            },
            item_backlog={"FG-SHORT": 10, "FG-INB": 0, "FG-READY": 0},
            item_week_wo={"FG-SHORT": {"2026_w45": 20}},
            item_backlog_wo={},
            item_week_kanban={"FG-SHORT": {"2026_w45": 10}},
            item_backlog_kanban={},
        )

    def test_snapshot_kpis_materials_and_capacity_groups(self):
        cap = self._build_mock_capacity()
        explosion_items = {
            "BOM-SHORT": [
                frappe._dict(item_code="RM-OVERDUE", stock_qty=1, stock_uom="Nos"),
                frappe._dict(item_code="RM-BONDED", stock_qty=1, stock_uom="Nos"),
            ],
            "BOM-INB": [frappe._dict(item_code="RM-INB", stock_qty=1, stock_uom="Nos")],
            "BOM-READY": [
                frappe._dict(item_code="RM-READY", stock_qty=1, stock_uom="Nos")
            ],
        }
        boms = {"FG-SHORT": "BOM-SHORT", "FG-INB": "BOM-INB", "FG-READY": "BOM-READY"}

        sourcing_cfg = {
            "RM-OVERDUE": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-1",
                suppliers=[],
            ),
            "RM-BONDED": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-2",
                suppliers=[],
            ),
            "RM-INB": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-1",
                suppliers=[],
            ),
            "RM-READY": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-3",
                suppliers=[],
            ),
        }
        terms = {
            "RM-OVERDUE": frappe._dict(
                moq=10, pack=1, price=5.0, currency="EUR", lead_time_days=14
            ),
            "RM-BONDED": frappe._dict(
                moq=0, pack=1, price=3.0, currency="EUR", lead_time_days=7
            ),
            "RM-INB": frappe._dict(
                moq=0, pack=1, price=1.0, currency="EUR", lead_time_days=7
            ),
            "RM-READY": frappe._dict(
                moq=0, pack=1, price=1.0, currency="EUR", lead_time_days=7
            ),
        }
        stock = {
            "RM-OVERDUE": frappe._dict(actual=0, reserved=0),
            "RM-BONDED": frappe._dict(actual=0, reserved=0),
            "RM-INB": frappe._dict(actual=0, reserved=0),
            "RM-READY": frappe._dict(actual=100, reserved=0),
        }
        receipts = {"RM-INB": {"2026_w45": 40}}
        breakdown = {
            "RM-OVERDUE": frappe._dict(
                antrepoda=0.0,
                gumruklemede=0.0,
                yolda=0.0,
                po_kalan=0.0,
                uyusmazlikta=5.0,
                total=5.0,
                details=[],
            ),
            "RM-BONDED": frappe._dict(
                antrepoda=40.0,
                gumruklemede=0.0,
                yolda=0.0,
                po_kalan=0.0,
                uyusmazlikta=0.0,
                total=40.0,
                details=[],
            ),
            "RM-INB": frappe._dict(
                antrepoda=0.0,
                gumruklemede=0.0,
                yolda=0.0,
                po_kalan=40.0,
                uyusmazlikta=0.0,
                total=40.0,
                details=[],
            ),
        }
        item_meta = {
            "RM-OVERDUE": frappe._dict(
                item_name="Overdue Mat",
                stock_uom="Nos",
                safety_stock=0,
                item_group="Tel",
            ),
            "RM-BONDED": frappe._dict(
                item_name="Bonded Mat",
                stock_uom="Nos",
                safety_stock=0,
                item_group="Konnektör",
            ),
            "RM-INB": frappe._dict(
                item_name="Inbound Mat",
                stock_uom="Nos",
                safety_stock=0,
                item_group="Tel",
            ),
            "RM-READY": frappe._dict(
                item_name="Ready Mat",
                stock_uom="Nos",
                safety_stock=0,
                item_group="Etiket",
            ),
            "FG-SHORT": frappe._dict(item_name="Product Short"),
            "FG-INB": frappe._dict(item_name="Product Inb"),
            "FG-READY": frappe._dict(item_name="Product Ready"),
        }

        with (
            patch.object(cockpit, "resolve_mrp_settings", return_value=MrpSettings()),
            patch.object(cockpit, "build_capacity_plan", return_value=cap),
            patch.object(cockpit, "current_week_key", return_value="2026_w45"),
            patch.object(bom, "get_default_boms", return_value=boms),
            patch.object(bom, "get_explosion_items", return_value=explosion_items),
            patch.object(bom, "get_open_work_order_remaining_items", return_value={}),
            patch(
                "erpnextkta.kta_mrp.mrp_engine.cockpit.load_supply_context",
                return_value=frappe._dict(
                    item_meta=item_meta,
                    suppliers={k: v.default_supplier for k, v in sourcing_cfg.items()},
                    sourcing_configs=sourcing_cfg,
                    terms=terms,
                    stock=stock,
                    receipts=receipts,
                    supply_breakdown=breakdown,
                ),
            ),
            patch.object(cockpit, "get_item_meta", return_value=item_meta),
        ):
            snap = cockpit.get_cockpit_snapshot({"from_date": "2026-11-02"})

        # KPI assertions
        kpis = snap["kpis"]
        self.assertEqual(kpis["order_now_count"], 1)  # RM-OVERDUE is overdue
        self.assertEqual(kpis["urgent_shortage_count"], 2)  # RM-OVERDUE, RM-BONDED
        self.assertEqual(kpis["urgent_order_total"], 120.0)  # 60 + 60
        self.assertEqual(kpis["bonded_rescue_count"], 1)  # RM-BONDED
        self.assertEqual(kpis["dispute_count"], 1)  # RM-OVERDUE has uyusmazlikta=5
        self.assertEqual(kpis["bottleneck_group_count"], 1)  # GRP-A has 100% in w45

        # Material ordering: overdue -> bonded_rescue -> sufficient
        codes = [m["item_code"] for m in snap["materials"]]
        self.assertEqual(codes[0], "RM-OVERDUE")
        self.assertEqual(codes[1], "RM-BONDED")
        self.assertIn("order_release_week_label", snap["materials"][0])
        self.assertEqual(snap["materials"][0]["order_release_status"], "overdue")
        self.assertEqual(snap["materials"][1]["order_release_status"], "bonded_rescue")

        # Capacity groups ATP statuses and carry_over
        grp_map = {g["item_group"]: g for g in snap["capacity_groups"]}
        self.assertEqual(
            grp_map["GRP-A"]["weeks"]["2026_w45"]["utilization_pct"], 100.0
        )
        self.assertEqual(
            grp_map["GRP-A"]["weeks"]["2026_w45"]["carry_over"], 10
        )  # backlog 10

        items_a = {it["item_code"]: it for it in grp_map["GRP-A"]["items"]}
        self.assertEqual(items_a["FG-SHORT"]["atp_status"], "shortage")
        self.assertEqual(len(items_a["FG-SHORT"]["missing_materials"]), 2)
        self.assertEqual(
            items_a["FG-SHORT"]["weeks"]["2026_w45"]["new_plan"], 40
        )  # 60 - 20 wo
        self.assertEqual(items_a["FG-INB"]["atp_status"], "inbound")

        items_b = {it["item_code"]: it for it in grp_map["GRP-B"]["items"]}
        self.assertEqual(items_b["FG-READY"]["atp_status"], "ready")

        # Filter options
        self.assertEqual(
            snap["filter_options"]["suppliers"], ["SUP-1", "SUP-2", "SUP-3"]
        )
        self.assertEqual(
            snap["filter_options"]["item_groups"], ["Etiket", "Konnektör", "Tel"]
        )

    def test_snapshot_material_filters(self):
        cap = self._build_mock_capacity()
        explosion_items = {
            "BOM-SHORT": [frappe._dict(item_code="RM-1", stock_qty=1, stock_uom="Nos")],
            "BOM-READY": [frappe._dict(item_code="RM-2", stock_qty=1, stock_uom="Nos")],
        }
        boms = {"FG-SHORT": "BOM-SHORT", "FG-READY": "BOM-READY"}
        sourcing_cfg = {
            "RM-1": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-A",
                suppliers=[],
            ),
            "RM-2": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-B",
                suppliers=[],
            ),
        }
        item_meta = {
            "RM-1": frappe._dict(
                item_name="Wire", stock_uom="Nos", safety_stock=0, item_group="Kablo"
            ),
            "RM-2": frappe._dict(
                item_name="Label", stock_uom="Nos", safety_stock=0, item_group="Etiket"
            ),
        }
        with (
            patch.object(cockpit, "resolve_mrp_settings", return_value=MrpSettings()),
            patch.object(cockpit, "build_capacity_plan", return_value=cap),
            patch.object(cockpit, "current_week_key", return_value="2026_w45"),
            patch.object(bom, "get_default_boms", return_value=boms),
            patch.object(bom, "get_explosion_items", return_value=explosion_items),
            patch.object(bom, "get_open_work_order_remaining_items", return_value={}),
            patch(
                "erpnextkta.kta_mrp.mrp_engine.cockpit.load_supply_context",
                return_value=frappe._dict(
                    item_meta=item_meta,
                    suppliers={"RM-1": "SUP-A", "RM-2": "SUP-B"},
                    sourcing_configs=sourcing_cfg,
                    terms={},
                    stock={},
                    receipts={},
                    supply_breakdown={},
                ),
            ),
            patch.object(cockpit, "get_item_meta", return_value=item_meta),
        ):
            snap = cockpit.get_cockpit_snapshot(
                {"supplier": "SUP-B", "item_group": "Etiket"}
            )

        self.assertEqual([m["item_code"] for m in snap["materials"]], ["RM-2"])
        self.assertEqual(snap["filter_options"]["suppliers"], ["SUP-A", "SUP-B"])

    def test_snapshot_populates_psw_ship_weeks_and_work_orders(self):
        cap = self._build_mock_capacity()
        cap.item_groups["FG-STOCK"] = "GRP-B"
        cap.item_backlog["FG-STOCK"] = 0

        explosion_items = {
            "BOM-SHORT": [frappe._dict(item_code="RM-1", stock_qty=1, stock_uom="Nos")],
            "BOM-INB": [frappe._dict(item_code="RM-1", stock_qty=1, stock_uom="Nos")],
            "BOM-READY": [frappe._dict(item_code="RM-1", stock_qty=1, stock_uom="Nos")],
        }
        boms = {"FG-SHORT": "BOM-SHORT", "FG-INB": "BOM-INB", "FG-READY": "BOM-READY"}
        sourcing_cfg = {
            "RM-1": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-A",
                suppliers=[],
            )
        }
        item_meta = {
            "RM-1": frappe._dict(
                item_name="Wire", stock_uom="Nos", safety_stock=0, item_group="Kablo"
            ),
            "FG-SHORT": frappe._dict(item_name="Product Short"),
            "FG-INB": frappe._dict(item_name="Product Inb"),
            "FG-READY": frappe._dict(item_name="Product Ready"),
            "FG-STOCK": frappe._dict(item_name="Stock Shipped Item"),
        }
        ship_by_item = {
            "FG-SHORT": {"2026_w45": 35.0, "2026_w46": 25.0},
            "FG-INB": {"2026_w47": 10.0},
            "FG-STOCK": {"2026_w46": 15.0},
        }
        wos_summary = {
            "FG-SHORT": [
                {
                    "work_order": "WO-1001",
                    "status": "In Process",
                    "qty": 50.0,
                    "produced_qty": 20.0,
                    "operations": [
                        {
                            "operation": "Kesim",
                            "completed_qty": 30.0,
                            "status": "Work in Progress",
                            "progress_pct": 60.0,
                        },
                        {
                            "operation": "Montaj",
                            "completed_qty": 0.0,
                            "status": "Pending",
                            "progress_pct": 0.0,
                        },
                    ],
                }
            ]
        }

        with (
            patch.object(cockpit, "resolve_mrp_settings", return_value=MrpSettings()),
            patch.object(cockpit, "build_capacity_plan", return_value=cap),
            patch.object(cockpit, "current_week_key", return_value="2026_w45"),
            patch.object(bom, "get_default_boms", return_value=boms),
            patch.object(bom, "get_explosion_items", return_value=explosion_items),
            patch.object(bom, "get_open_work_order_remaining_items", return_value={}),
            patch(
                "erpnextkta.kta_mrp.mrp_engine.cockpit.load_supply_context",
                return_value=frappe._dict(
                    item_meta=item_meta,
                    suppliers={"RM-1": "SUP-A"},
                    sourcing_configs=sourcing_cfg,
                    terms={},
                    stock={},
                    receipts={},
                    supply_breakdown={},
                ),
            ),
            patch.object(cockpit, "get_item_meta", return_value=item_meta),
            patch.object(cockpit, "_fetch_shipment_weeks", return_value=ship_by_item),
            patch.object(
                cockpit, "_fetch_open_work_orders_summary", return_value=wos_summary
            ),
        ):
            snap = cockpit.get_cockpit_snapshot({"from_date": "2026-11-02"})

        grp_map = {g["item_group"]: g for g in snap["capacity_groups"]}

        # Group-level planned vs psw_qty (includes backlog in w45) vs ship_qty
        grp_a_w45 = grp_map["GRP-A"]["weeks"]["2026_w45"]
        self.assertEqual(grp_a_w45["planned"], 100)
        self.assertEqual(grp_a_w45["psw_qty"], 110)  # 60 + 40 + 10 backlog
        self.assertEqual(grp_a_w45["ship_qty"], 35)
        self.assertEqual(grp_map["GRP-A"]["weeks"]["2026_w46"]["ship_qty"], 25)
        self.assertEqual(grp_map["GRP-A"]["weeks"]["2026_w47"]["ship_qty"], 10)

        # Item-level raw_demand, planned, ship_qty, ship_weeks and work_orders
        items_a = {it["item_code"]: it for it in grp_map["GRP-A"]["items"]}
        fg_short = items_a["FG-SHORT"]
        self.assertEqual(fg_short["weeks"]["2026_w45"]["planned"], 60)
        self.assertEqual(fg_short["weeks"]["2026_w45"]["raw_demand"], 70)
        self.assertEqual(fg_short["weeks"]["2026_w45"]["ship_qty"], 35)
        self.assertEqual(fg_short["weeks"]["2026_w46"]["ship_qty"], 25)
        self.assertEqual(
            fg_short["ship_weeks"],
            {"2026_w45": 35, "2026_w46": 25, "2026_w47": 0, "2026_w48": 0},
        )
        self.assertEqual(len(fg_short["work_orders"]), 1)
        self.assertEqual(fg_short["work_orders"][0]["work_order"], "WO-1001")
        self.assertEqual(
            fg_short["work_orders"][0]["operations"][0]["progress_pct"], 60.0
        )
        self.assertEqual(
            fg_short["work_orders"][0]["operations"][1]["progress_pct"], 0.0
        )

        # Stock-shipped item with 0 planned & 0 demand must still appear
        items_b = {it["item_code"]: it for it in grp_map["GRP-B"]["items"]}
        self.assertIn("FG-STOCK", items_b)
        self.assertEqual(items_b["FG-STOCK"]["weeks"]["2026_w46"]["planned"], 0)
        self.assertEqual(items_b["FG-STOCK"]["weeks"]["2026_w46"]["ship_qty"], 15)
        self.assertEqual(items_b["FG-STOCK"]["ship_weeks"]["2026_w46"], 15)
        self.assertEqual(items_b["FG-STOCK"]["work_orders"], [])


class TestFetchShipmentWeeksAndWorkOrdersSummary(KTAUnitTestCase):
    def test_fetch_shipment_weeks_shifts_by_transit_and_clamps_past_due(self):
        # 2026_w45 starts 2026-11-02; 2026_w46 starts 2026-11-09; 2026_w47 starts 2026-11-16
        rows = [
            # 2026-11-16 (w47) minus 4 days -> 2026-11-12 (w46)
            frappe._dict(
                item_code="FG-1",
                customer="CUST-A",
                shipping_address_name="ADDR-A",
                delivery_date="2026-11-16",
                pending_qty=20.0,
            ),
            # Same (ADDR-A, CUST-A) pair -> uses lead_cache; 2026-11-03 minus 4 days -> 2026-10-30 (w44) -> clamped to w45
            frappe._dict(
                item_code="FG-1",
                customer="CUST-A",
                shipping_address_name="ADDR-A",
                delivery_date="2026-11-03",
                pending_qty=12.0,
            ),
            # Past-due 2026-10-20 minus 2 days -> clamped to w45
            frappe._dict(
                item_code="FG-2",
                customer="CUST-B",
                shipping_address_name=None,
                delivery_date="2026-10-20",
                pending_qty=8.0,
            ),
            # Beyond horizon (2026-12-21 -> w52) -> excluded
            frappe._dict(
                item_code="FG-2",
                customer="CUST-B",
                shipping_address_name=None,
                delivery_date="2026-12-21",
                pending_qty=50.0,
            ),
            # Missing delivery_date -> skipped
            frappe._dict(
                item_code="FG-2",
                customer="CUST-B",
                shipping_address_name=None,
                delivery_date=None,
                pending_qty=5.0,
            ),
        ]

        def fake_resolve(address=None, customer=None, **_kwargs):
            return (4, "Address") if address == "ADDR-A" else (2, "Default Settings")

        with (
            patch.object(frappe.db, "sql", return_value=rows),
            patch.object(
                cockpit, "resolve_shipping_lead_days", side_effect=fake_resolve
            ) as mock_resolve,
        ):
            result = cockpit._fetch_shipment_weeks(["FG-1", "FG-2"], WEEKS)

        self.assertEqual(result["FG-1"], {"2026_w46": 20.0, "2026_w45": 12.0})
        self.assertEqual(result["FG-2"], {"2026_w45": 8.0})
        # 2 unique (address, customer) keys despite 4 rows with dates
        self.assertEqual(mock_resolve.call_count, 2)

    def test_fetch_shipment_weeks_empty_inputs(self):
        self.assertEqual(cockpit._fetch_shipment_weeks([], WEEKS), {})
        self.assertEqual(cockpit._fetch_shipment_weeks(["FG-1"], []), {})

    def test_fetch_open_work_orders_summary_computes_operation_progress(self):
        wos = [
            frappe._dict(
                name="WO-1",
                production_item="FG-1",
                status="In Process",
                qty=40.0,
                produced_qty=10.0,
            ),
            frappe._dict(
                name="WO-2",
                production_item="FG-2",
                status="Not Started",
                qty=0.0,
                produced_qty=0.0,
            ),
        ]
        op_rows = [
            frappe._dict(
                parent="WO-1",
                operation="Kesim",
                completed_qty=30.0,
                status="Work in Progress",
                idx=1,
            ),
            frappe._dict(
                parent="WO-2",
                operation="Montaj",
                completed_qty=0.0,
                status="Pending",
                idx=1,
            ),
        ]

        with patch.object(frappe.db, "sql", side_effect=[wos, op_rows]):
            summary = cockpit._fetch_open_work_orders_summary(["FG-1", "FG-2"])

        self.assertEqual(len(summary["FG-1"]), 1)
        self.assertEqual(summary["FG-1"][0]["work_order"], "WO-1")
        self.assertEqual(summary["FG-1"][0]["qty"], 40.0)
        self.assertEqual(summary["FG-1"][0]["produced_qty"], 10.0)
        self.assertEqual(
            summary["FG-1"][0]["operations"],
            [
                {
                    "operation": "Kesim",
                    "completed_qty": 30.0,
                    "status": "Work in Progress",
                    "progress_pct": 75.0,
                }
            ],
        )
        self.assertEqual(summary["FG-2"][0]["operations"][0]["progress_pct"], 0.0)


class TestWhatIfSimulation(KTAUnitTestCase):
    def test_demand_addition_and_bonded_release_zero_db_writes(self):
        cap = frappe._dict(
            valid_weeks=["2026_w45", "2026_w46"],
            item_groups={"FG-1": "GRP-1"},
            group_capacity={"GRP-1": 100},
            plan={"FG-1": defaultdict(int, {"2026_w45": 50, "2026_w46": 0})},
            kanban_plan={"FG-1": defaultdict(int)},
            wo_plan={"FG-1": defaultdict(int)},
            raw_mr_demands={},
            item_week_demand={
                "FG-1": defaultdict(int, {"2026_w45": 50, "2026_w46": 0})
            },
            item_backlog=defaultdict(int),
            item_week_wo={},
            item_backlog_wo={},
            item_week_kanban={},
            item_backlog_kanban={},
        )
        explosion_items = {
            "BOM-1": [
                frappe._dict(item_code="RM-NEED", stock_qty=2, stock_uom="Nos"),
                frappe._dict(item_code="RM-BONDED", stock_qty=1, stock_uom="Nos"),
            ]
        }
        sourcing_cfg = {
            "RM-NEED": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-A",
                suppliers=[],
            ),
            "RM-BONDED": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-B",
                suppliers=[],
            ),
        }
        stock = {
            "RM-NEED": frappe._dict(
                actual=100, reserved=0
            ),  # exactly covers baseline (50*2=100)
            "RM-BONDED": frappe._dict(actual=0, reserved=0),
        }
        breakdown = {
            "RM-BONDED": frappe._dict(
                antrepoda=100.0,
                gumruklemede=0.0,
                yolda=0.0,
                po_kalan=0.0,
                uyusmazlikta=0.0,
                total=100.0,
                details=[],
            )
        }
        item_meta = {
            "RM-NEED": frappe._dict(
                item_name="Need Mat", stock_uom="Nos", safety_stock=0, item_group="Tel"
            ),
            "RM-BONDED": frappe._dict(
                item_name="Bonded Mat",
                stock_uom="Nos",
                safety_stock=0,
                item_group="Tel",
            ),
        }
        open_sos = {
            "FG-1": [
                {
                    "sales_order": "SO-0001",
                    "customer": "CUST-1",
                    "delivery_date": "2026-11-12",
                    "pending_qty": 25.0,
                    "delivery_week": "2026_w46",
                    "delivery_week_label": "2026-W46",
                }
            ]
        }

        with (
            patch.object(cockpit, "resolve_mrp_settings", return_value=MrpSettings()),
            patch.object(cockpit, "build_capacity_plan", return_value=cap),
            patch.object(cockpit, "current_week_key", return_value="2026_w45"),
            patch.object(bom, "get_default_boms", return_value={"FG-1": "BOM-1"}),
            patch.object(bom, "get_explosion_items", return_value=explosion_items),
            patch.object(bom, "get_open_work_order_remaining_items", return_value={}),
            patch(
                "erpnextkta.kta_mrp.mrp_engine.cockpit.load_supply_context",
                return_value=frappe._dict(
                    item_meta=item_meta,
                    suppliers={"RM-NEED": "SUP-A", "RM-BONDED": "SUP-B"},
                    sourcing_configs=sourcing_cfg,
                    terms={},
                    stock=stock,
                    receipts={},
                    supply_breakdown=breakdown,
                ),
            ),
            patch.object(cockpit, "_fetch_open_sales_orders", return_value=open_sos),
            patch.object(
                frappe, "new_doc", side_effect=AssertionError("DB write not allowed!")
            ),
            patch.object(
                frappe.db,
                "commit",
                side_effect=AssertionError("DB commit not allowed!"),
            ),
        ):
            res = cockpit.run_what_if_simulation(
                demand_additions=[{"item_code": "FG-1", "qty": 60, "week": "2026_w45"}],
                supply_shocks=[
                    {
                        "type": "release_bonded",
                        "item_code": "RM-BONDED",
                        "qty": 100,
                        "target_week": "2026_w45",
                    }
                ],
            )

        mat_deltas = {d["item_code"]: d for d in res["material_deltas"]}
        # RM-NEED: baseline gross 100 covered by stock 100 (net 0).
        # Scenario demand: 50 + 60 = 110 -> cap 100 in w45, 10 carry-over to w46 -> gross 220, net 120!
        self.assertEqual(mat_deltas["RM-NEED"]["baseline_net"], 0.0)
        self.assertEqual(mat_deltas["RM-NEED"]["scenario_net"], 120.0)
        self.assertEqual(mat_deltas["RM-NEED"]["order_delta"], 120.0)

        # RM-BONDED: baseline net 50, scenario gross 110 -> release 100 bonded in w45 -> net 10 (reduced by 40)
        self.assertEqual(mat_deltas["RM-BONDED"]["baseline_net"], 50.0)
        self.assertEqual(mat_deltas["RM-BONDED"]["scenario_net"], 10.0)
        self.assertEqual(mat_deltas["RM-BONDED"]["net_delta"], -40.0)

        # Capacity deltas
        self.assertEqual(len(res["capacity_deltas"]), 1)
        cap_w45 = res["capacity_deltas"][0]["weeks"][0]
        self.assertEqual(cap_w45["baseline_planned"], 50)
        self.assertEqual(cap_w45["scenario_planned"], 100)
        self.assertEqual(cap_w45["carry_over_delta"], 10)

        # At risk orders
        self.assertEqual(len(res["at_risk_orders"]), 1)
        self.assertEqual(res["at_risk_orders"][0]["sales_order"], "SO-0001")
        self.assertEqual(res["at_risk_orders"][0]["severity"], "high")

    def test_delay_supply_shock_increases_shortage(self):
        cap = frappe._dict(
            valid_weeks=["2026_w45", "2026_w46"],
            item_groups={"FG-1": "GRP-1"},
            group_capacity={"GRP-1": 100},
            plan={"FG-1": defaultdict(int, {"2026_w45": 50, "2026_w46": 0})},
            kanban_plan={"FG-1": defaultdict(int)},
            wo_plan={"FG-1": defaultdict(int)},
            raw_mr_demands={},
            item_week_demand={
                "FG-1": defaultdict(int, {"2026_w45": 50, "2026_w46": 0})
            },
            item_backlog=defaultdict(int),
            item_week_wo={},
            item_backlog_wo={},
            item_week_kanban={},
            item_backlog_kanban={},
        )
        explosion_items = {
            "BOM-1": [frappe._dict(item_code="RM-1", stock_qty=1, stock_uom="Nos")]
        }
        sourcing_cfg = {
            "RM-1": frappe._dict(
                strategy="Varsayılan Tedarikçi (%100)",
                default_supplier="SUP-A",
                suppliers=[],
            )
        }
        item_meta = {
            "RM-1": frappe._dict(
                item_name="Mat 1", stock_uom="Nos", safety_stock=0, item_group="Tel"
            )
        }

        with (
            patch.object(cockpit, "resolve_mrp_settings", return_value=MrpSettings()),
            patch.object(cockpit, "build_capacity_plan", return_value=cap),
            patch.object(cockpit, "current_week_key", return_value="2026_w45"),
            patch.object(bom, "get_default_boms", return_value={"FG-1": "BOM-1"}),
            patch.object(bom, "get_explosion_items", return_value=explosion_items),
            patch.object(bom, "get_open_work_order_remaining_items", return_value={}),
            patch(
                "erpnextkta.kta_mrp.mrp_engine.cockpit.load_supply_context",
                return_value=frappe._dict(
                    item_meta=item_meta,
                    suppliers={"RM-1": "SUP-A"},
                    sourcing_configs=sourcing_cfg,
                    terms={},
                    stock={"RM-1": frappe._dict(actual=0, reserved=0)},
                    receipts={"RM-1": {"2026_w45": 50.0}},
                    supply_breakdown={},
                ),
            ),
            patch.object(cockpit, "_fetch_open_sales_orders", return_value={}),
        ):
            res = cockpit.run_what_if_simulation(
                supply_shocks=[
                    {
                        "type": "delay_supply",
                        "item_code": "RM-1",
                        "target_week": "2026_w45",
                        "delay_weeks": 1,
                    }
                ]
            )

        self.assertEqual(len(res["material_deltas"]), 1)
        delta = res["material_deltas"][0]
        self.assertEqual(delta["baseline_net"], 0.0)
        self.assertEqual(delta["scenario_net"], 50.0)
        self.assertEqual(delta["scenario_shortage_week"], "2026-W45")


class TestMaterialTraceability(KTAUnitTestCase):
    def test_traceability_returns_chain_and_capacity_context(self):
        mock_res = MaterialRequirementResult(
            weeks=["2026_w45", "2026_w46"],
            materials={},
            pegging=[
                Pegging(
                    material="RM-1",
                    finished_item="FG-1",
                    bom="BOM-1",
                    item_name="Product 1",
                    customer_group="OEM",
                    weeks={"2026_w45": 20.0, "2026_w46": 10.0},
                )
            ],
        )
        mock_wos = {
            "FG-1": [
                {
                    "work_order": "WO-001",
                    "status": "In Process",
                    "qty": 20.0,
                    "produced_qty": 5.0,
                    "pending_qty": 15.0,
                    "planned_start_date": "2026-11-02",
                    "operations": [
                        {
                            "operation": "Kesim",
                            "completed_qty": 5.0,
                            "status": "Work in Progress",
                        }
                    ],
                    "material_item": {
                        "item_code": "RM-1",
                        "required_qty": 20.0,
                        "consumed_qty": 5.0,
                        "remaining_qty": 15.0,
                    },
                }
            ]
        }
        mock_sos = {
            "FG-1": [
                {
                    "sales_order": "SO-001",
                    "customer": "CUST-A",
                    "delivery_date": "2026-11-10",
                    "pending_qty": 20.0,
                    "delivery_week": "2026_w46",
                    "delivery_week_label": "2026-W46",
                }
            ]
        }
        mock_ctx = [
            {"item_group": "GRP-1", "group_capacity": 100, "bottleneck_weeks": []}
        ]

        with (
            patch.object(cockpit, "resolve_mrp_settings", return_value=MrpSettings()),
            patch.object(cockpit, "get_material_requirements", return_value=mock_res),
            patch.object(cockpit, "_fetch_open_work_orders", return_value=mock_wos),
            patch.object(cockpit, "_fetch_open_sales_orders", return_value=mock_sos),
            patch.object(cockpit, "_build_capacity_context", return_value=mock_ctx),
        ):
            out = cockpit.get_material_traceability("RM-1")

        self.assertEqual(out["item_code"], "RM-1")
        self.assertEqual(len(out["chain"]), 1)
        self.assertEqual(out["chain"][0]["finished_item"], "FG-1")
        self.assertEqual(out["chain"][0]["total"], 30.0)
        self.assertEqual(out["chain"][0]["work_orders"][0]["work_order"], "WO-001")
        self.assertEqual(out["chain"][0]["sales_orders"][0]["sales_order"], "SO-001")
        self.assertEqual(out["capacity_context"], mock_ctx)


class TestCreateDraftPurchaseOrders(KTAUnitTestCase):
    def test_permission_error_raised_when_unauthorized(self):
        with (
            patch.object(frappe, "has_permission", return_value=False),
            self.assertRaises(frappe.PermissionError),
        ):
            cockpit.create_draft_purchase_orders(
                [{"item_code": "RM-1", "qty": 10, "supplier": "SUP-A"}],
                doc_type="Purchase Order",
            )

    def test_groups_by_supplier_and_inserts_draft_only(self):
        inserted_docs = []

        def fake_new_doc(dt):
            doc = MagicMock()
            doc.doctype = dt
            doc.docstatus = 0
            doc.items = []
            doc.name = f"{dt}-DRAFT-{len(inserted_docs) + 1}"

            def _append(_field, row):
                doc.items.append(row)

            def _insert():
                inserted_docs.append(doc)

            doc.append.side_effect = _append
            doc.insert.side_effect = _insert
            return doc

        items = [
            {
                "item_code": "RM-1",
                "qty": 10,
                "supplier": "SUP-A",
                "schedule_date": "2026-11-10",
                "uom": "Nos",
            },
            {
                "item_code": "RM-2",
                "qty": 20,
                "supplier": "SUP-B",
                "schedule_date": "2026-11-12",
                "uom": "Kg",
            },
            {
                "item_code": "RM-3",
                "qty": 5,
                "supplier": "SUP-A",
                "schedule_date": "2026-11-08",
                "uom": "Nos",
            },
            {"item_code": "RM-ZERO", "qty": 0, "supplier": "SUP-A"},
        ]

        with (
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(frappe.defaults, "get_user_default", return_value="Test Co"),
            patch.object(cockpit, "get_available_warehouses", return_value=["WH-Main"]),
            patch.object(frappe, "new_doc", side_effect=fake_new_doc),
        ):
            res = cockpit.create_draft_purchase_orders(items, doc_type="Purchase Order")

        self.assertEqual(len(res["created"]), 2)
        self.assertEqual(res["created"][0]["supplier"], "SUP-A")
        self.assertEqual(res["created"][0]["item_count"], 2)
        self.assertEqual(res["created"][0]["total_qty"], 15.0)
        self.assertEqual(res["created"][1]["supplier"], "SUP-B")
        self.assertEqual(res["created"][1]["item_count"], 1)
        self.assertEqual(res["created"][1]["total_qty"], 20.0)

        for doc in inserted_docs:
            self.assertEqual(doc.docstatus, 0)
            doc.insert.assert_called_once()
            doc.submit.assert_not_called()

    def test_creates_single_draft_material_request(self):
        inserted_docs = []

        def fake_new_doc(dt):
            doc = MagicMock()
            doc.doctype = dt
            doc.docstatus = 0
            doc.items = []
            doc.name = "MR-DRAFT-1"
            doc.append.side_effect = lambda _f, r: doc.items.append(r)
            doc.insert.side_effect = lambda: inserted_docs.append(doc)
            return doc

        items = [
            {"item_code": "RM-1", "qty": 10, "schedule_date": "2026-11-10"},
            {"item_code": "RM-2", "qty": 15, "schedule_date": "2026-11-11"},
        ]

        with (
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(frappe.defaults, "get_user_default", return_value="Test Co"),
            patch.object(cockpit, "get_available_warehouses", return_value=["WH-Main"]),
            patch.object(frappe, "new_doc", side_effect=fake_new_doc),
        ):
            res = cockpit.create_draft_purchase_orders(
                items, doc_type="Material Request"
            )

        self.assertEqual(len(res["created"]), 1)
        self.assertEqual(res["created"][0]["doctype"], "Material Request")
        self.assertEqual(res["created"][0]["item_count"], 2)
        self.assertEqual(res["created"][0]["total_qty"], 25.0)
        self.assertEqual(inserted_docs[0].material_request_type, "Purchase")
        self.assertEqual(inserted_docs[0].docstatus, 0)
        inserted_docs[0].submit.assert_not_called()
