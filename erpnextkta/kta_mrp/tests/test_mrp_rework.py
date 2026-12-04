# Copyright (c) 2026, KTA Endüstri Sistemleri and Contributors
# See license.txt

from pathlib import Path

import frappe
from frappe.utils import add_days, flt, getdate, nowdate

from erpnextkta.kta_mrp.mrp_engine.lead_time import resolve_lead_time
from erpnextkta.kta_mrp.mrp_engine.settings import (
    WO_STRATEGY_CAPACITY_LEVELED,
    WO_STRATEGY_CLASSIC,
)
from erpnextkta.kta_mrp.report.capacity_planning_report import (
    capacity_planning_report,
)
from erpnextkta.kta_mrp.report.material_requirement import material_requirement
from erpnextkta.kta_mrp.report.mrp_analysis import mrp_analysis
from erpnextkta.kta_mrp.report.periodic_sales_orders import periodic_sales_orders
from erpnextkta.kta_mrp.report.production_pipeline_analysis import (
    production_pipeline_analysis,
)
from erpnextkta.kta_mrp.report.production_start_week import production_start_week
from erpnextkta.kta_mrp.report.work_order_planning import work_order_planning
from erpnextkta.kta_shopfloor.services.rework_service import create_rework_work_order
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    execute as setup_shopfloor_rework,
)
from erpnextkta.tests.test_utils import KTABaseTestCase, setup_test_fiscal_years

TEST_COMPANY = "_Test MRP Rework Co"
TEST_ABBR = "TMRW"
TEST_ITEM_GROUP = "_Test MRP Rework Group"


class TestMrpReworkIntegration(KTABaseTestCase):
    """Tests for Shopfloor Rework integration in MRP, Capacity Planning, and Supply reports."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        setup_shopfloor_rework()
        cls._setup_company_and_accounts()
        cls._setup_warehouses()
        cls._setup_operations()
        cls._setup_items_and_boms()
        cls._setup_customer_and_sevk()
        cls._setup_quality_procedure()
        frappe.db.commit()

    @classmethod
    def _setup_company_and_accounts(cls):
        if not frappe.db.exists("Company", TEST_COMPANY):
            frappe.get_doc(
                {
                    "doctype": "Company",
                    "company_name": TEST_COMPANY,
                    "abbr": TEST_ABBR,
                    "default_currency": "TRY",
                    "country": "Turkey",
                    "create_chart_of_accounts_based_on": "Standard Template",
                    "chart_of_accounts": "Standard",
                }
            ).insert(ignore_permissions=True)
        setup_test_fiscal_years(TEST_COMPANY)
        frappe.db.set_value("Company", TEST_COMPANY, "enable_perpetual_inventory", 0)

        expenses_root = frappe.db.get_value(
            "Account",
            {"company": TEST_COMPANY, "root_type": "Expense", "is_group": 1},
            "name",
        )
        if not expenses_root:
            root_doc = frappe.get_doc(
                {
                    "doctype": "Account",
                    "company": TEST_COMPANY,
                    "account_name": "Expenses",
                    "root_type": "Expense",
                    "is_group": 1,
                }
            )
            root_doc.insert(ignore_permissions=True)
            expenses_root = root_doc.name

        cls.rework_expense_account = cls._ensure_account(
            "710.97 - Test MRP Rework Expense",
            expenses_root,
            "710.97",
        )
        cls.rework_shortage_account = cls._ensure_account(
            "710.98 - Test MRP Rework Shortage",
            expenses_root,
            "710.98",
        )

    @classmethod
    def _ensure_account(
        cls, account_name: str, parent_account: str, account_number: str
    ) -> str:
        existing = frappe.db.get_value(
            "Account",
            {"company": TEST_COMPANY, "account_number": account_number},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": TEST_COMPANY,
                "account_name": account_name,
                "account_number": account_number,
                "parent_account": parent_account,
                "root_type": "Expense",
                "account_type": "",
                "is_group": 0,
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _setup_warehouses(cls):
        if not frappe.db.exists("Warehouse Type", "Kullanılabilir Stok"):
            frappe.get_doc(
                {"doctype": "Warehouse Type", "name": "Kullanılabilir Stok"}
            ).insert(ignore_permissions=True)

        cls.wh_group = cls._ensure_warehouse("_Test MRP Rework WH Group", is_group=1)
        cls.wh_quarantine = cls._ensure_warehouse(
            "190-01 Test MRP Rework",
            parent=cls.wh_group,
            is_rejected_warehouse=1,
        )
        cls.wh_fg = cls._ensure_warehouse(
            "170-1 Test MRP Rework FG",
            parent=cls.wh_group,
            is_rejected_warehouse=0,
            warehouse_type="Kullanılabilir Stok",
        )
        cls.wh_wip = cls._ensure_warehouse(
            "_Test MRP Rework WIP",
            parent=cls.wh_group,
            is_rejected_warehouse=0,
            warehouse_type="Kullanılabilir Stok",
        )

    @classmethod
    def _ensure_warehouse(
        cls,
        warehouse_name: str,
        parent: str | None = None,
        is_group: int = 0,
        is_rejected_warehouse: int = 0,
        warehouse_type: str | None = None,
    ) -> str:
        fullname = f"{warehouse_name} - {TEST_ABBR}"
        if frappe.db.exists("Warehouse", fullname):
            frappe.db.set_value(
                "Warehouse",
                fullname,
                {
                    "is_rejected_warehouse": is_rejected_warehouse,
                    "warehouse_type": warehouse_type,
                },
            )
            return fullname
        payload = {
            "doctype": "Warehouse",
            "warehouse_name": warehouse_name,
            "company": TEST_COMPANY,
            "is_group": is_group,
            "is_rejected_warehouse": is_rejected_warehouse,
        }
        if parent:
            payload["parent_warehouse"] = parent
        if warehouse_type:
            payload["warehouse_type"] = warehouse_type
        doc = frappe.get_doc(payload)
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _setup_operations(cls):
        cls.ws_bom = "_Test MRP Rework Bom WS"
        if not frappe.db.exists("Workstation", cls.ws_bom):
            frappe.get_doc(
                {
                    "doctype": "Workstation",
                    "workstation_name": cls.ws_bom,
                    "production_capacity": 1,
                }
            ).insert(ignore_permissions=True)

        cls.bom_op = "OP10 Test MRP Rework"
        if not frappe.db.exists("Operation", cls.bom_op):
            frappe.get_doc(
                {
                    "doctype": "Operation",
                    "name": cls.bom_op,
                    "workstation": cls.ws_bom,
                }
            ).insert(ignore_permissions=True)

    @classmethod
    def _setup_items_and_boms(cls):
        for uom_name in ("Nos", "Adet"):
            if not frappe.db.exists("UOM", uom_name):
                frappe.get_doc({"doctype": "UOM", "uom_name": uom_name}).insert(
                    ignore_permissions=True
                )

        for amg in ("HAMMADDE", "ÜRÜN"):
            if not frappe.db.exists("KTA Ara Malzeme Grubu", amg):
                frappe.get_doc(
                    {
                        "doctype": "KTA Ara Malzeme Grubu",
                        "kta_ara_malzeme_grubu": amg,
                    }
                ).insert(ignore_permissions=True)

        if not frappe.db.exists("Item Group", TEST_ITEM_GROUP):
            frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": TEST_ITEM_GROUP,
                    "is_group": 0,
                    "parent_item_group": "All Item Groups",
                }
            ).insert(ignore_permissions=True)

        cls.fg_item = cls._ensure_item(
            "_TEST-MRP-RWK-FG", TEST_ITEM_GROUP, ara_grup="ÜRÜN", weekly_prod=500
        )
        cls.fg_mr_item = cls._ensure_item(
            "_TEST-MRP-RWK-MR-FG", TEST_ITEM_GROUP, ara_grup="ÜRÜN", weekly_prod=500
        )
        cls.fg_iso_item = cls._ensure_item(
            "_TEST-MRP-RWK-ISO-FG", TEST_ITEM_GROUP, ara_grup="ÜRÜN", weekly_prod=500
        )
        cls.bom_rm = cls._ensure_item(
            "_TEST-MRP-RWK-BOM-RM", TEST_ITEM_GROUP, ara_grup="HAMMADDE"
        )
        cls.mr_bom_rm = cls._ensure_item(
            "_TEST-MRP-RWK-MR-BOM-RM", TEST_ITEM_GROUP, ara_grup="HAMMADDE"
        )
        cls.shared_extra_rm = cls._ensure_item(
            "_TEST-MRP-RWK-SHARED-RM", TEST_ITEM_GROUP, ara_grup="HAMMADDE"
        )
        cls.iso_bom_rm = cls._ensure_item(
            "_TEST-MRP-RWK-ISO-BOM-RM", TEST_ITEM_GROUP, ara_grup="HAMMADDE"
        )
        cls.extra_only_rm = cls._ensure_item(
            "_TEST-MRP-RWK-EXTRA-RM", TEST_ITEM_GROUP, ara_grup="HAMMADDE"
        )
        cls.extra_wip_rm = cls._ensure_item(
            "_TEST-MRP-RWK-WIP-EXTRA-RM", TEST_ITEM_GROUP, ara_grup="HAMMADDE"
        )

        cls.fg_bom = cls._ensure_bom(
            cls.fg_item,
            [
                {"item_code": cls.bom_rm, "qty": 2},
                {"item_code": cls.shared_extra_rm, "qty": 1},
            ],
        )
        cls.fg_mr_bom = cls._ensure_bom(
            cls.fg_mr_item,
            [{"item_code": cls.mr_bom_rm, "qty": 2}],
        )
        cls.fg_iso_bom = cls._ensure_bom(
            cls.fg_iso_item,
            [{"item_code": cls.iso_bom_rm, "qty": 3}],
        )

    @classmethod
    def _ensure_item(
        cls,
        item_code: str,
        item_group: str,
        ara_grup: str,
        weekly_prod: float = 0,
    ) -> str:
        if not frappe.db.exists("Item", item_code):
            doc = frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": item_code,
                    "item_name": item_code,
                    "item_group": item_group,
                    "is_stock_item": 1,
                    "stock_uom": "Nos",
                    "has_batch_no": 0,
                    "create_new_batch": 0,
                    "has_serial_no": 0,
                    "custom_ara_malzeme_grubu": ara_grup,
                    "custom_weekly_production": weekly_prod,
                }
            )
            doc.flags.kta_skip_auto_naming = True
            doc.insert(ignore_permissions=True)
        else:
            frappe.db.set_value(
                "Item",
                item_code,
                {
                    "item_group": item_group,
                    "is_stock_item": 1,
                    "stock_uom": "Nos",
                    "disabled": 0,
                    "custom_ara_malzeme_grubu": ara_grup,
                    "custom_weekly_production": weekly_prod,
                },
            )
        return item_code

    @classmethod
    def _ensure_bom(cls, fg_item: str, items: list[dict]) -> str:
        existing = frappe.db.get_value(
            "BOM",
            {
                "item": fg_item,
                "company": TEST_COMPANY,
                "docstatus": 1,
                "is_active": 1,
                "is_default": 1,
            },
            "name",
        )
        if existing:
            return existing

        bom = frappe.new_doc("BOM")
        bom.item = fg_item
        bom.quantity = 1
        bom.company = TEST_COMPANY
        bom.currency = "TRY"
        bom.conversion_rate = 1.0
        bom.is_active = 1
        bom.is_default = 1
        bom.with_operations = 1
        bom.transfer_material_against = "Work Order"
        bom.append(
            "operations",
            {
                "operation": cls.bom_op,
                "workstation": cls.ws_bom,
                "time_in_mins": 20,
                "hour_rate": 100,
                "sequence_id": 1,
            },
        )
        for row in items:
            bom.append(
                "items",
                {
                    "item_code": row["item_code"],
                    "qty": row["qty"],
                    "uom": "Nos",
                    "stock_uom": "Nos",
                    "rate": 10,
                    "operation": cls.bom_op,
                    "source_warehouse": cls.wh_wip,
                },
            )
        bom.flags.ignore_mandatory = True
        bom.insert(ignore_permissions=True)
        bom.submit()
        return bom.name

    @classmethod
    def _setup_customer_and_sevk(cls):
        cls.customer = "_Test MRP Rework Customer"
        if not frappe.db.exists("Customer", cls.customer):
            cg = (
                frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
                or "All Customer Groups"
            )
            terr = (
                frappe.db.get_value("Territory", {"is_group": 0}, "name")
                or "All Territories"
            )
            frappe.get_doc(
                {
                    "doctype": "Customer",
                    "customer_name": cls.customer,
                    "customer_group": cg,
                    "territory": terr,
                    "default_currency": "TRY",
                }
            ).insert(ignore_permissions=True)

        addr_name = frappe.db.get_value(
            "Address", {"address_title": cls.customer}, "name"
        )
        if not addr_name:
            addr = frappe.get_doc(
                {
                    "doctype": "Address",
                    "address_title": cls.customer,
                    "address_type": "Shipping",
                    "address_line1": "Test Line 1",
                    "city": "Istanbul",
                    "country": "Turkey",
                    "links": [
                        {
                            "link_doctype": "Customer",
                            "link_name": cls.customer,
                        }
                    ],
                }
            ).insert(ignore_permissions=True)
            addr_name = addr.name
        cls.customer_address = addr_name

        if not frappe.db.exists(
            "KTA Sevk Parametreleri",
            {"customer_name": cls.customer, "customer_address": cls.customer_address},
        ):
            frappe.get_doc(
                {
                    "doctype": "KTA Sevk Parametreleri",
                    "customer_name": cls.customer,
                    "customer_address": cls.customer_address,
                    "production_time": 0,
                    "delivery_time": 0,
                }
            ).insert(ignore_permissions=True)

    @classmethod
    def _setup_quality_procedure(cls):
        proc_name = "_Test MRP Rework Procedure"
        if not frappe.db.exists("Quality Procedure", proc_name):
            frappe.get_doc(
                {
                    "doctype": "Quality Procedure",
                    "quality_procedure_name": proc_name,
                }
            ).insert(ignore_permissions=True)
        cls.quality_procedure = proc_name

    def setUp(self):
        super().setUp()
        frappe.db.savepoint("mrp_rework_test")
        self._prev_default_company = frappe.db.get_default("company")
        frappe.db.set_default("company", TEST_COMPANY)
        frappe.db.set_single_value(
            "Manufacturing Settings", "disable_capacity_planning", 1
        )
        frappe.db.set_single_value(
            "Manufacturing Settings", "make_serial_no_batch_from_work_order", 0
        )
        frappe.db.set_value(
            "Company",
            TEST_COMPANY,
            {
                "custom_rework_expense_account": self.rework_expense_account,
                "custom_rework_shortage_account": self.rework_shortage_account,
            },
        )

        self.current_monday = capacity_planning_report.get_monday_of_current_week()
        self.target_monday = add_days(self.current_monday, 7)
        iso_year, iso_week, _ = getdate(self.target_monday).isocalendar()
        self.target_week_field = f"{iso_year}_w{iso_week:02d}"
        self.target_week_label = f"{iso_year}-W{iso_week:02d}"
        self.from_date_str = str(self.current_monday)
        self.to_date_str = str(add_days(self.current_monday, 45))

    def tearDown(self):
        prev_company = getattr(self, "_prev_default_company", None)
        if prev_company:
            frappe.db.set_default("company", prev_company)
        else:
            frappe.defaults.clear_default("company", parent="__default")
        frappe.db.rollback(save_point="mrp_rework_test")
        super().tearDown()

    def _receive_stock(self, item_code: str, warehouse: str, qty: float):
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": TEST_COMPANY,
                "posting_date": nowdate(),
                "items": [
                    {
                        "item_code": item_code,
                        "t_warehouse": warehouse,
                        "qty": flt(qty),
                        "uom": "Nos",
                        "stock_uom": "Nos",
                        "conversion_factor": 1.0,
                        "basic_rate": 10.0,
                    }
                ],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _create_standard_wo(
        self,
        item_code: str,
        bom_no: str,
        qty: float,
        start_date: str,
        submit: bool = True,
    ):
        wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "naming_series": "MFG-WO-.YYYY.-",
                "production_item": item_code,
                "bom_no": bom_no,
                "qty": qty,
                "company": TEST_COMPANY,
                "source_warehouse": self.wh_wip,
                "wip_warehouse": self.wh_wip,
                "fg_warehouse": self.wh_fg,
                "skip_transfer": 1,
                "use_multi_level_bom": 0,
                "transfer_material_against": "Work Order",
                "planned_start_date": start_date,
                "planned_end_date": add_days(start_date, 2),
                "custom_is_rework": 0,
                "operations": [
                    {
                        "operation": self.bom_op,
                        "workstation": self.ws_bom,
                        "time_in_mins": 20,
                        "sequence_id": 1,
                    }
                ],
            }
        )
        wo.flags.ignore_mandatory = True
        wo.insert(ignore_permissions=True)
        if submit:
            wo.submit()
            wo.reload()
        return wo

    def _create_fg_rework_wo(
        self,
        item_code: str,
        qty: float,
        start_date: str,
        extra_items: list[dict] | None = None,
        submit: bool = True,
    ):
        res = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=qty,
            item_code=item_code,
            source_warehouse=self.wh_quarantine,
            fg_warehouse=self.wh_fg,
            extra_items=extra_items or [],
            planned_start_date=start_date,
            planned_end_date=add_days(start_date, 2),
            company=TEST_COMPANY,
        )
        wo = frappe.get_doc("Work Order", res["name"])
        if submit:
            wo.submit()
            wo.reload()
        return wo

    def _create_wip_rework_wo(
        self,
        parent_wo_name: str,
        qty: float,
        start_date: str,
        extra_items: list[dict] | None = None,
        submit: bool = True,
    ):
        res = create_rework_work_order(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            qty=qty,
            parent_work_order=parent_wo_name,
            extra_items=extra_items or [],
            planned_start_date=start_date,
            planned_end_date=add_days(start_date, 2),
            company=TEST_COMPANY,
        )
        wo = frappe.get_doc("Work Order", res["name"])
        if submit:
            wo.submit()
            wo.reload()
        return wo

    def _create_sales_order(self, item_code: str, qty: float, delivery_date: str):
        so = frappe.get_doc(
            {
                "doctype": "Sales Order",
                "company": TEST_COMPANY,
                "customer": self.customer,
                "shipping_address_name": self.customer_address,
                "transaction_date": nowdate(),
                "delivery_date": delivery_date,
                "currency": "TRY",
                "conversion_rate": 1.0,
                "price_list_currency": "TRY",
                "plc_conversion_rate": 1.0,
                "items": [
                    {
                        "item_code": item_code,
                        "qty": qty,
                        "rate": 100.0,
                        "delivery_date": delivery_date,
                        "warehouse": self.wh_fg,
                    }
                ],
            }
        )
        so.insert(ignore_permissions=True)
        so.submit()
        return so

    def _create_manufacture_mr(self, item_code: str, qty: float, schedule_date: str):
        mr = frappe.get_doc(
            {
                "doctype": "Material Request",
                "material_request_type": "Manufacture",
                "company": TEST_COMPANY,
                "transaction_date": nowdate(),
                "schedule_date": schedule_date,
                "items": [
                    {
                        "item_code": item_code,
                        "qty": qty,
                        "schedule_date": schedule_date,
                        "warehouse": self.wh_fg,
                    }
                ],
            }
        )
        mr.insert(ignore_permissions=True)
        mr.submit()
        return mr

    def test_build_rework_wo_sql_condition_and_orm_filters(self):
        """Shared SQL/ORM helpers normalize filters, always exclude In-Process (WIP), and reject invalid values."""
        from erpnextkta.kta_mrp.report.report_utils import (
            build_rework_wo_orm_filters,
            build_rework_wo_sql_condition,
        )

        sql_all, params_all = build_rework_wo_sql_condition(None, alias="")
        self.assertIn(
            "NOT (COALESCE(custom_is_rework, 0) = 1 AND COALESCE(custom_rework_scope, '') = %(rework_wip_scope)s)",
            sql_all,
        )
        self.assertEqual(params_all["rework_wip_scope"], "In-Process (WIP)")
        self.assertNotIn("rework_is_rework", params_all)

        sql_std, params_std = build_rework_wo_sql_condition("Standart", alias="wo")
        self.assertIn("wo.custom_is_rework", sql_std)
        self.assertIn("wo.custom_rework_scope", sql_std)
        self.assertEqual(params_std["rework_is_rework"], 0)

        sql_rwk, params_rwk = build_rework_wo_sql_condition("Rework", alias="wo.")
        self.assertIn("wo.custom_is_rework", sql_rwk)
        self.assertEqual(params_rwk["rework_is_rework"], 1)

        orm_all_f, orm_all_or = build_rework_wo_orm_filters("All")
        self.assertEqual(orm_all_f, {})
        self.assertTrue(orm_all_or)

        orm_std_f, orm_std_or = build_rework_wo_orm_filters("Standard")
        self.assertEqual(orm_std_f, {})
        self.assertEqual(len(orm_std_or), 2)

        orm_rwk_f, orm_rwk_or = build_rework_wo_orm_filters("Rework")
        self.assertEqual(orm_rwk_f["custom_is_rework"], 1)
        self.assertEqual(orm_rwk_f["custom_rework_scope"], ["!=", "In-Process (WIP)"])
        self.assertIsNone(orm_rwk_or)

        with self.assertRaises(frappe.ValidationError):
            build_rework_wo_sql_condition("invalid_mode")

    def test_capacity_planning_includes_finished_good_and_excludes_in_process_rework(
        self,
    ):
        """Finished Good RWK-WO appears under All/Rework and is omitted under Standard; In-Process (WIP) never appears."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 50)
        start_date_str = str(self.target_monday)

        std_wo = self._create_standard_wo(self.fg_item, self.fg_bom, 40, start_date_str)
        self._create_fg_rework_wo(self.fg_item, 15, start_date_str)
        self._create_wip_rework_wo(std_wo.name, 25, start_date_str)

        base_filters = {
            "from_date": self.from_date_str,
            "to_date": self.to_date_str,
            "item_group": TEST_ITEM_GROUP,
        }

        # 1. All (default): 40 (Standard) + 15 (Finished Good RWK) = 55; In-Process (25) excluded
        res_all = capacity_planning_report.execute(
            {**base_filters, "rework_filter": "All"}
        )
        row_all = next(r for r in res_all[1] if r.get("item_code") == self.fg_item)
        self.assertEqual(row_all.get(self.target_week_field), 55)
        self.assertEqual(row_all.get("total"), 55)
        self.assertEqual(res_all[5][2][self.fg_item][self.target_week_field], 55)

        # 2. Standard: 40 only; Finished Good RWK (15) & In-Process (25) omitted
        res_std = capacity_planning_report.execute(
            {**base_filters, "rework_filter": "Standard"}
        )
        row_std = next(r for r in res_std[1] if r.get("item_code") == self.fg_item)
        self.assertEqual(row_std.get(self.target_week_field), 40)
        self.assertEqual(row_std.get("total"), 40)
        self.assertEqual(res_std[5][2][self.fg_item][self.target_week_field], 40)

        # 3. Rework (isolated even when an SO exists): 15 only; Standard (40) & SO & In-Process (25) omitted
        self._create_sales_order(self.fg_item, 100, start_date_str)
        res_rwk = capacity_planning_report.execute(
            {**base_filters, "rework_filter": "Rework"}
        )
        row_rwk = next(r for r in res_rwk[1] if r.get("item_code") == self.fg_item)
        self.assertEqual(row_rwk.get(self.target_week_field), 15)
        self.assertEqual(row_rwk.get("total"), 15)
        self.assertEqual(res_rwk[5][2][self.fg_item][self.target_week_field], 15)

    def test_material_requirement_excludes_rework_wo_from_wo_plan_deduction(self):
        """Classic mode preserves SO BOM demand & Bin reserve deduction; capacity-leveled mode explodes rework extra items without base FG or full BOM."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 150)
        self._receive_stock(self.fg_mr_item, self.wh_quarantine, 150)
        self._receive_stock(self.fg_iso_item, self.wh_quarantine, 80)
        self._receive_stock(self.shared_extra_rm, self.wh_wip, 60)
        self._receive_stock(self.extra_only_rm, self.wh_wip, 30)
        self._receive_stock(self.extra_wip_rm, self.wh_wip, 20)

        start_date_str = str(self.target_monday)

        # Concurrent 100 SO + 100 Finished Good RWK-WO on fg_item (same week)
        self._create_sales_order(self.fg_item, 100, start_date_str)
        self._create_fg_rework_wo(
            self.fg_item,
            100,
            start_date_str,
            extra_items=[
                {
                    "item_code": self.shared_extra_rm,
                    "qty": 15,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        # Concurrent 100 Manufacture MR + 100 Finished Good RWK-WO on fg_mr_item (same week)
        self._create_manufacture_mr(
            self.fg_mr_item, 100, str(add_days(start_date_str, 14))
        )
        self._create_fg_rework_wo(self.fg_mr_item, 100, start_date_str)

        # Isolated 50 Finished Good RWK-WO on fg_iso_item (NO SO / NO Manufacture MR)
        self._create_fg_rework_wo(
            self.fg_iso_item,
            50,
            start_date_str,
            extra_items=[
                {
                    "item_code": self.extra_only_rm,
                    "qty": 7,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        # 1. Classic reservation mode: SO & MR keep full BOM demand, FG RWK-WO has zero BOM explosion, extra Bin reserve is deducted
        classic_filters = {
            "from_date": self.from_date_str,
            "to_date": self.to_date_str,
            "item_group": TEST_ITEM_GROUP,
            "group_by": "Sadece Hammadde",
            "rework_filter": "All",
            "wo_consumption_strategy": WO_STRATEGY_CLASSIC,
        }
        _, mr_data, *_ = material_requirement.execute(classic_filters)

        # Caller dict must not be mutated
        self.assertEqual(classic_filters["rework_filter"], "All")

        rows_by_item = {r.get("hammadde"): r for r in mr_data if r.get("hammadde")}

        # 100 SO qty * 2 bom_rm = 200 (NOT suppressed by concurrent 100 RWK-WO)
        self.assertIn(self.bom_rm, rows_by_item)
        self.assertEqual(flt(rows_by_item[self.bom_rm].get("brut_ihtiyac")), 200.0)
        self.assertEqual(flt(rows_by_item[self.mr_bom_rm].get("brut_ihtiyac")), 200.0)

        # 100 SO qty * 1 shared_extra_rm = 100 gross; 60 stock - 15 RWK reservation = 45 free -> 55 net
        self.assertIn(self.shared_extra_rm, rows_by_item)
        shared_row = rows_by_item[self.shared_extra_rm]
        self.assertEqual(flt(shared_row.get("brut_ihtiyac")), 100.0)
        self.assertEqual(flt(shared_row.get("stok")), 60.0)
        self.assertEqual(flt(shared_row.get("rezerve_stok")), 15.0)
        self.assertEqual(flt(shared_row.get("serbest_stok")), 45.0)
        self.assertEqual(flt(shared_row.get("net_ihtiyac")), 55.0)

        # Isolated FG RWK-WO triggers zero full-BOM explosion
        self.assertNotIn(self.iso_bom_rm, rows_by_item)
        self.assertNotIn(self.extra_only_rm, rows_by_item)

        # 2. Capacity-leveled mode (default): FG RWK-WO extra items enter gross without base FG item or full-BOM explosion
        leveled_filters = {
            "from_date": self.from_date_str,
            "to_date": self.to_date_str,
            "item_group": TEST_ITEM_GROUP,
            "group_by": "Sadece Hammadde",
            "rework_filter": "All",
            "wo_consumption_strategy": WO_STRATEGY_CAPACITY_LEVELED,
        }
        _, mr_leveled_data, *_ = material_requirement.execute(leveled_filters)
        self.assertEqual(leveled_filters["rework_filter"], "All")
        leveled_by_item = {
            r.get("hammadde"): r for r in mr_leveled_data if r.get("hammadde")
        }

        # Quarantine FG base rows must never create FG demand
        self.assertNotIn(self.fg_item, leveled_by_item)
        self.assertNotIn(self.fg_mr_item, leveled_by_item)
        self.assertNotIn(self.fg_iso_item, leveled_by_item)

        # Isolated FG RWK-WO has zero full-BOM explosion; Manufacture MR keeps exact 200 demand (no MR double-count)
        self.assertNotIn(self.bom_rm, leveled_by_item)
        self.assertNotIn(self.iso_bom_rm, leveled_by_item)
        self.assertEqual(
            flt(leveled_by_item[self.mr_bom_rm].get("brut_ihtiyac")), 200.0
        )
        self.assertEqual(
            flt(leveled_by_item[self.shared_extra_rm].get("brut_ihtiyac")), 15.0
        )
        self.assertEqual(
            flt(leveled_by_item[self.extra_only_rm].get("brut_ihtiyac")), 7.0
        )

        # 3. Open In-Process (WIP) Rework WO extra items enter capacity-leveled MRP (All/Rework) and are excluded under Standard
        std_wo_for_wip = self._create_standard_wo(
            self.fg_iso_item, self.fg_iso_bom, 20, start_date_str
        )
        self._create_wip_rework_wo(
            std_wo_for_wip.name,
            10,
            start_date_str,
            extra_items=[
                {
                    "item_code": self.extra_wip_rm,
                    "qty": 9,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        _, mr_with_wip_data, *_ = material_requirement.execute(leveled_filters)
        with_wip_by_item = {
            r.get("hammadde"): r for r in mr_with_wip_data if r.get("hammadde")
        }
        self.assertEqual(
            flt(with_wip_by_item[self.iso_bom_rm].get("brut_ihtiyac")), 60.0
        )
        self.assertEqual(
            flt(with_wip_by_item[self.extra_wip_rm].get("brut_ihtiyac")), 9.0
        )

        # Standard filter excludes both FG and In-Process (WIP) Rework WO extra items
        _, mr_std_data, *_ = material_requirement.execute(
            {**leveled_filters, "rework_filter": "Standard"}
        )
        std_by_item = {r.get("hammadde"): r for r in mr_std_data if r.get("hammadde")}
        self.assertNotIn(self.extra_only_rm, std_by_item)
        self.assertNotIn(self.extra_wip_rm, std_by_item)
        self.assertEqual(flt(std_by_item[self.iso_bom_rm].get("brut_ihtiyac")), 60.0)

        # Isolated RWK-WO extra raw material reserves Bin.reserved_qty_for_production and enters mrp_analysis
        extra_reserved = frappe.db.get_value(
            "Bin",
            {"item_code": self.extra_only_rm, "warehouse": self.wh_wip},
            "reserved_qty_for_production",
        )
        self.assertEqual(flt(extra_reserved), 7.0)

        _, mrp_rows, *_ = mrp_analysis.execute(
            {
                "sifir_tuketimi_goster": 1,
                "item_group": TEST_ITEM_GROUP,
            }
        )
        extra_mrp_row = next(
            (r for r in mrp_rows if r.get("hammadde_kodu") == self.extra_only_rm),
            None,
        )
        self.assertIsNotNone(extra_mrp_row)
        self.assertEqual(flt(extra_mrp_row.get("depo_stok")), 30.0)
        self.assertEqual(flt(extra_mrp_row.get("rezerve_stok")), 7.0)
        self.assertEqual(flt(extra_mrp_row.get("serbest_stok")), 23.0)

    def test_supply_and_pipeline_reports_respect_rework_scope_and_filter(self):
        """work_order_planning, production_start_week, production_pipeline_analysis, and periodic_sales_orders exclude WIP rework and respect rework_filter."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 100)
        start_date_str = str(self.target_monday)

        std_wo = self._create_standard_wo(self.fg_item, self.fg_bom, 40, start_date_str)
        self._create_fg_rework_wo(self.fg_item, 15, start_date_str)
        self._create_wip_rework_wo(std_wo.name, 25, start_date_str)

        # Also create draft FG RWK-WO (5) and draft WIP RWK-WO (10) to verify Periodic Sales Orders draft exclusion
        self._create_fg_rework_wo(self.fg_item, 5, start_date_str, submit=False)
        self._create_wip_rework_wo(std_wo.name, 10, start_date_str, submit=False)

        # 1. Production Pipeline Analysis (without SO first, testing open_work_orders + wip stage)
        for rf, expected_wip in (("All", 55.0), ("Standard", 40.0), ("Rework", 15.0)):
            _, ppa_data, *_ = production_pipeline_analysis.execute(
                {
                    "from_date": self.from_date_str,
                    "to_date": self.to_date_str,
                    "item_group": TEST_ITEM_GROUP,
                    "rework_filter": rf,
                }
            )
            wip_row = next(
                r for r in ppa_data if "Devam Eden Üretim" in str(r.get("stage") or "")
            )
            self.assertEqual(flt(wip_row.get("total")), expected_wip)

        # Create SO (100 qty) scheduled so its backward PSW lands in target_monday
        lt = resolve_lead_time(
            delivery_date=self.target_monday,
            item_code=self.fg_item,
            customer=self.customer,
            address=self.customer_address,
        )
        so_delivery_date = str(add_days(self.target_monday, lt.total_days))
        self._create_sales_order(self.fg_item, 100, so_delivery_date)

        # 2. Work Order Planning
        for rf, exp_open, exp_sales, exp_req in (
            ("All", 55, 45, 45),
            ("Standard", 40, 60, 60),
            ("Rework", 15, 0, 0),
        ):
            _, wop_data, *_ = work_order_planning.execute(
                {
                    "from_date": self.from_date_str,
                    "to_date": self.to_date_str,
                    "item_group": TEST_ITEM_GROUP,
                    "rework_filter": rf,
                }
            )
            wop_row = next(
                r
                for r in wop_data
                if r.get("item_code") == self.fg_item
                and r.get("week") == self.target_week_label
            )
            self.assertEqual(wop_row.get("open_workorder_qty"), exp_open)
            self.assertEqual(wop_row.get("planned_qty"), exp_sales)
            self.assertEqual(wop_row.get("required_workorder_qty"), exp_req)

        # 3. Production Start Week
        for rf, exp_wip_cov, exp_to_prod in (
            ("All", 55, 45),
            ("Standard", 40, 60),
            ("Rework", 15, 85),
        ):
            _, psw_data, *_ = production_start_week.execute(
                {
                    "from_date": self.from_date_str,
                    "to_date": self.to_date_str,
                    "item_group": TEST_ITEM_GROUP,
                    "group_by_item_only": 1,
                    "rework_filter": rf,
                }
            )
            psw_row = next(r for r in psw_data if r.get("item_code") == self.fg_item)
            self.assertEqual(psw_row.get("wip_covered"), exp_wip_cov)
            self.assertEqual(psw_row.get("to_produce"), exp_to_prod)

        # 4. Periodic Sales Orders (submitted + draft open_wo_qty, excluding both submitted & draft In-Process WIP)
        for rf, exp_disp in (("All", "55 (5)"), ("Standard", 40), ("Rework", "15 (5)")):
            _, pso_data, *_ = periodic_sales_orders.execute(
                {
                    "from_date": self.from_date_str,
                    "to_date": self.to_date_str,
                    "range": "Weekly",
                    "tree_type": "Müşteri",
                    "tree_key": self.customer,
                    "show_pending_only": 1,
                    "value_quantity": "Quantity",
                    "rework_filter": rf,
                }
            )
            pso_row = next(r for r in pso_data if r.get("item_code") == self.fg_item)
            self.assertEqual(pso_row.get("open_wo_qty"), exp_disp)

        # 5. Production Pipeline Analysis historical capacity excludes completed In-Process (WIP) RWK-WO
        hist_std_wo = self._create_standard_wo(
            self.fg_iso_item, self.fg_iso_bom, 30, start_date_str
        )
        hist_wip_rwk = self._create_wip_rework_wo(hist_std_wo.name, 20, start_date_str)
        frappe.db.set_value(
            "Work Order",
            hist_wip_rwk.name,
            {"status": "Completed", "produced_qty": 20, "actual_end_date": nowdate()},
        )
        frappe.db.set_value(
            "Work Order",
            hist_std_wo.name,
            {"status": "Completed", "produced_qty": 30, "actual_end_date": nowdate()},
        )
        self.assertEqual(
            production_pipeline_analysis.get_historical_capacity(TEST_ITEM_GROUP),
            30,
        )

    def test_js_filter_definitions_include_rework_filter(self):
        """MRP/supply report JS filter definitions expose rework_filter (All/Standard/Rework) except material_requirement."""
        report_root = Path(__file__).resolve().parents[1] / "report"
        for report_dir in (
            "capacity_planning_report",
            "work_order_planning",
            "production_start_week",
            "production_pipeline_analysis",
            "periodic_sales_orders",
        ):
            js_content = (report_root / report_dir / f"{report_dir}.js").read_text(
                encoding="utf-8"
            )
            self.assertIn(
                '"rework_filter"',
                js_content,
                f"Missing rework_filter in {report_dir}.js",
            )
            for option_val in ('"All"', '"Standard"', '"Rework"'):
                self.assertIn(
                    option_val,
                    js_content,
                    f"Missing {option_val} option in {report_dir}.js",
                )

        mr_js_content = (
            report_root / "material_requirement" / "material_requirement.js"
        ).read_text(encoding="utf-8")
        self.assertNotIn('"rework_filter"', mr_js_content)
