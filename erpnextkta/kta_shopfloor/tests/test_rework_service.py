# Copyright (c) 2026, KTA and Contributors
# See license.txt

import json
from unittest.mock import patch

import frappe
from frappe.utils import flt, nowdate

from erpnextkta.kta_shopfloor import api as shopfloor_api
from erpnextkta.kta_shopfloor.services.rework_service import (
    create_rework_work_order,
    get_rework_defaults,
    get_rework_source_stock,
    search_active_parent_work_orders,
    search_open_non_conformances,
)
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    DEFAULT_REWORK_OPERATION_TIME_MINS,
    REWORK_NAMING_SERIES,
    REWORK_OPERATION,
    REWORK_WORKSTATION,
)
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    execute as setup_shopfloor_rework,
)
from erpnextkta.tests.test_utils import KTABaseTestCase, setup_test_fiscal_years

TEST_COMPANY = "_Test Rework Svc Co"
TEST_ABBR = "TRSC"


class TestReworkService(KTABaseTestCase):
    """Tests for rework_service and Shopfloor Hub rework APIs."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        setup_shopfloor_rework()
        cls._setup_company_and_accounts()
        cls._setup_warehouses()
        cls._setup_operations()
        cls._setup_items_and_boms()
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
            "710.97 - Test Rework Svc Expense",
            expenses_root,
            "710.97",
        )
        cls.rework_shortage_account = cls._ensure_account(
            "710.98 - Test Rework Svc Shortage",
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
        cls.wh_group = cls._ensure_warehouse("_Test Rework Svc Group", is_group=1)
        cls.wh_quarantine = cls._ensure_warehouse(
            "190-01 Test Rework Svc", parent=cls.wh_group
        )
        cls.wh_fg = cls._ensure_warehouse(
            "170-1 Test Rework Svc FG", parent=cls.wh_group
        )
        cls.wh_wip = cls._ensure_warehouse("_Test Rework Svc WIP", parent=cls.wh_group)
        cls.wh_alt = cls._ensure_warehouse("_Test Rework Svc Alt", parent=cls.wh_group)

    @classmethod
    def _ensure_warehouse(
        cls,
        warehouse_name: str,
        parent: str | None = None,
        is_group: int = 0,
    ) -> str:
        fullname = f"{warehouse_name} - {TEST_ABBR}"
        if frappe.db.exists("Warehouse", fullname):
            return fullname
        payload = {
            "doctype": "Warehouse",
            "warehouse_name": warehouse_name,
            "company": TEST_COMPANY,
            "is_group": is_group,
        }
        if parent:
            payload["parent_warehouse"] = parent
        doc = frappe.get_doc(payload)
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _setup_operations(cls):
        cls.ws_bom = "_Test Svc Bom Workstation"
        if not frappe.db.exists("Workstation", cls.ws_bom):
            frappe.get_doc(
                {
                    "doctype": "Workstation",
                    "workstation_name": cls.ws_bom,
                    "production_capacity": 1,
                }
            ).insert(ignore_permissions=True)

        cls.bom_op = "OP10 Test Svc"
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
        item_group = "_Test Rework Svc Group"
        if not frappe.db.exists("Item Group", item_group):
            frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": item_group,
                    "is_group": 0,
                    "parent_item_group": "All Item Groups",
                }
            ).insert(ignore_permissions=True)

        cls.fg_item = cls._ensure_item("_TEST-SVC-RWK-FG", item_group, has_batch_no=0)
        cls.batch_fg_item = cls._ensure_item(
            "_TEST-SVC-RWK-BATCH-FG", item_group, has_batch_no=1
        )
        cls.bom_raw_item = cls._ensure_item(
            "_TEST-SVC-RWK-BOM-RM", item_group, has_batch_no=0
        )
        cls.extra_raw_item = cls._ensure_item(
            "_TEST-SVC-RWK-EXTRA-RM", item_group, has_batch_no=0
        )

        cls.fg_bom = cls._ensure_bom(cls.fg_item, cls.bom_raw_item)
        cls.batch_fg_bom = cls._ensure_bom(cls.batch_fg_item, cls.bom_raw_item)

    @classmethod
    def _ensure_item(
        cls, item_code: str, item_group: str, has_batch_no: int = 0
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
                    "has_batch_no": has_batch_no,
                    "create_new_batch": 0,
                    "has_serial_no": 0,
                }
            )
            doc.flags.kta_skip_auto_naming = True
            doc.insert(ignore_permissions=True)
        else:
            frappe.db.set_value(
                "Item",
                item_code,
                {
                    "is_stock_item": 1,
                    "stock_uom": "Nos",
                    "has_batch_no": has_batch_no,
                    "create_new_batch": 0,
                    "has_serial_no": 0,
                },
            )
        return item_code

    @classmethod
    def _ensure_bom(cls, fg_item: str, raw_item: str) -> str:
        existing = frappe.db.get_value(
            "BOM",
            {"item": fg_item, "company": TEST_COMPANY, "docstatus": 1, "is_active": 1},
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
                "time_in_mins": 25,
                "hour_rate": 100,
                "sequence_id": 1,
            },
        )
        bom.append(
            "items",
            {
                "item_code": raw_item,
                "qty": 2,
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
    def _setup_quality_procedure(cls):
        proc_name = "_Test Rework Svc Procedure"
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

    def tearDown(self):
        prev_company = getattr(self, "_prev_default_company", None)
        if prev_company:
            frappe.db.set_default("company", prev_company)
        else:
            frappe.defaults.clear_default("company", parent="__default")
        super().tearDown()

    def _create_nc(self, status: str = "Open", subject: str | None = None) -> str:
        nc = frappe.get_doc(
            {
                "doctype": "Non Conformance",
                "subject": subject or f"_Test Svc NC ({status})",
                "procedure": self.quality_procedure,
                "status": status,
            }
        )
        nc.insert(ignore_permissions=True)
        return nc.name

    def _ensure_batch(
        self, batch_id: str, item_code: str, expiry_date: str | None = None
    ) -> str:
        if not frappe.db.exists("Batch", batch_id):
            payload = {
                "doctype": "Batch",
                "batch_id": batch_id,
                "item": item_code,
                "batch_qty": 0,
            }
            if expiry_date:
                payload["expiry_date"] = expiry_date
            doc = frappe.get_doc(payload)
            doc.flags.ignore_links = True
            doc.insert(ignore_permissions=True)
        elif expiry_date:
            frappe.db.set_value("Batch", batch_id, "expiry_date", expiry_date)
        return batch_id

    def _receive_stock(
        self,
        item_code: str,
        warehouse: str,
        qty: float,
        batch_no: str | None = None,
        expiry_date: str | None = None,
    ):
        row = {
            "item_code": item_code,
            "t_warehouse": warehouse,
            "qty": flt(qty),
            "uom": "Nos",
            "stock_uom": "Nos",
            "conversion_factor": 1.0,
            "basic_rate": 10.0,
        }
        if batch_no:
            self._ensure_batch(batch_no, item_code, expiry_date=expiry_date)
            row["batch_no"] = batch_no
            row["use_serial_batch_fields"] = 1

        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": TEST_COMPANY,
                "posting_date": nowdate(),
                "items": [row],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _create_standard_wo(
        self, qty: float = 10, submit: bool = True, status_override: str | None = None
    ):
        wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "naming_series": "MFG-WO-.YYYY.-",
                "production_item": self.fg_item,
                "bom_no": self.fg_bom,
                "qty": qty,
                "company": TEST_COMPANY,
                "source_warehouse": self.wh_wip,
                "wip_warehouse": self.wh_wip,
                "fg_warehouse": self.wh_fg,
                "skip_transfer": 1,
                "use_multi_level_bom": 0,
                "transfer_material_against": "Work Order",
                "custom_is_rework": 0,
                "operations": [
                    {
                        "operation": self.bom_op,
                        "workstation": self.ws_bom,
                        "time_in_mins": 25,
                        "sequence_id": 1,
                    }
                ],
            }
        )
        wo.flags.ignore_mandatory = True
        wo.insert(ignore_permissions=True)
        if submit:
            wo.submit()
            if status_override:
                frappe.db.set_value("Work Order", wo.name, "status", status_override)
            wo.reload()
        return wo

    def test_create_finished_good_rework_wo_with_base_item_and_extra_items(self):
        """Creates draft RWK-WO-.YYYY.- with default 190-01 base row, extra row, and default REWORK op."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 15)

        res = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=4,
            item_code=self.fg_item,
            extra_items=[
                {
                    "item_code": self.extra_raw_item,
                    "qty": 6,
                    "source_warehouse": self.wh_wip,
                }
            ],
            company=TEST_COMPANY,
        )

        self.assertTrue(res["name"].startswith("RWK-WO-"))
        self.assertEqual(res["docstatus"], 0)
        self.assertEqual(res["status"], "Draft")

        wo = frappe.get_doc("Work Order", res["name"])
        self.assertEqual(wo.naming_series, REWORK_NAMING_SERIES)
        self.assertEqual(wo.custom_is_rework, 1)
        self.assertEqual(wo.skip_transfer, 1)
        self.assertEqual(wo.bom_no, self.fg_bom)
        self.assertEqual(wo.custom_rework_scope, "Finished Good")
        self.assertEqual(wo.custom_rework_reason, "Customer / ECO Revision")
        self.assertEqual(wo.custom_rework_source_warehouse, self.wh_quarantine)
        self.assertEqual(wo.fg_warehouse, self.wh_fg)

        self.assertEqual(len(wo.operations), 1)
        self.assertEqual(wo.operations[0].operation, REWORK_OPERATION)
        self.assertEqual(wo.operations[0].workstation, REWORK_WORKSTATION)
        self.assertEqual(
            flt(wo.operations[0].time_in_mins),
            float(DEFAULT_REWORK_OPERATION_TIME_MINS),
        )

        self.assertEqual(len(wo.required_items), 2)
        base_row, extra_row = wo.required_items
        self.assertEqual(base_row.item_code, self.fg_item)
        self.assertEqual(base_row.custom_is_rework_base_item, 1)
        self.assertEqual(base_row.source_warehouse, self.wh_quarantine)
        self.assertEqual(flt(base_row.required_qty), 4.0)

        self.assertEqual(extra_row.item_code, self.extra_raw_item)
        self.assertEqual(extra_row.custom_is_rework_base_item, 0)
        self.assertEqual(extra_row.source_warehouse, self.wh_wip)
        self.assertEqual(flt(extra_row.required_qty), 6.0)
        self.assertEqual(extra_row.operation, REWORK_OPERATION)

        # Verify whitelisted API JSON string handling + custom BOM op + explicit batch/warehouse override
        self._receive_stock(
            self.batch_fg_item,
            self.wh_alt,
            8,
            batch_no="_TEST-SVC-BATCH-01",
        )
        open_nc = self._create_nc("Open")
        api_res = shopfloor_api.create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Quality Defect / Repair",
            qty=3,
            item_code=self.batch_fg_item,
            non_conformance=open_nc,
            source_warehouse=self.wh_alt,
            source_batch="_TEST-SVC-BATCH-01",
            fg_warehouse=self.wh_fg,
            operations=json.dumps(
                [
                    {"operation": REWORK_OPERATION, "time_in_mins": 20},
                    {"operation": self.bom_op},
                ]
            ),
            extra_items=json.dumps(
                [
                    {
                        "item_code": self.extra_raw_item,
                        "qty": 3,
                        "source_warehouse": self.wh_wip,
                        "operation": self.bom_op,
                    }
                ]
            ),
            company=TEST_COMPANY,
        )
        wo_multi = frappe.get_doc("Work Order", api_res["name"])
        self.assertEqual(wo_multi.custom_rework_source_warehouse, self.wh_alt)
        self.assertEqual(wo_multi.custom_rework_source_batch, "_TEST-SVC-BATCH-01")
        self.assertEqual(
            wo_multi.required_items[0].custom_source_batch, "_TEST-SVC-BATCH-01"
        )
        self.assertEqual(wo_multi.required_items[1].operation, self.bom_op)
        self.assertEqual(len(wo_multi.operations), 2)
        self.assertEqual(wo_multi.operations[0].operation, REWORK_OPERATION)
        self.assertEqual(flt(wo_multi.operations[0].time_in_mins), 20.0)
        self.assertEqual(wo_multi.operations[1].operation, self.bom_op)
        self.assertEqual(wo_multi.operations[1].workstation, self.ws_bom)
        self.assertEqual(flt(wo_multi.operations[1].time_in_mins), 25.0)
        self.assertEqual(wo_multi.operations[1].sequence_id, 2)

    def test_create_labor_only_rework_wo_in_both_scopes(self):
        """Passing extra_items=[] succeeds for Finished Good (base item only) and In-Process (empty required_items)."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 10)
        parent_wo = self._create_standard_wo(qty=10, submit=True)

        # 1. Finished Good labor-only: keeps base item row only
        fg_res = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2,
            item_code=self.fg_item,
            extra_items=[],
            company=TEST_COMPANY,
        )
        fg_wo = frappe.get_doc("Work Order", fg_res["name"])
        self.assertEqual(len(fg_wo.required_items), 1)
        self.assertEqual(fg_wo.required_items[0].custom_is_rework_base_item, 1)
        self.assertEqual(fg_wo.required_items[0].item_code, self.fg_item)

        # 2. In-Process (WIP) labor-only: auto-resolves item from parent WO and keeps required_items=[]
        wip_res = shopfloor_api.create_rework_work_order(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            qty=5,
            parent_work_order=parent_wo.name,
            extra_items="[]",
            company=TEST_COMPANY,
        )
        wip_wo = frappe.get_doc("Work Order", wip_res["name"])
        self.assertTrue(wip_wo.name.startswith("RWK-WO-"))
        self.assertEqual(wip_wo.production_item, parent_wo.production_item)
        self.assertEqual(wip_wo.custom_parent_work_order, parent_wo.name)
        self.assertIsNone(wip_wo.custom_rework_source_warehouse)
        self.assertEqual(wip_wo.required_items, [])

    def test_lookups_return_only_open_ncs_and_active_standard_parent_wos(self):
        """Lookups return only Open NCs, active standard parent WOs, FIFO source stock, and rework defaults."""
        # 1. Non Conformance lookup (service & API)
        open_nc = self._create_nc("Open", subject="_Test Svc Open Defect")
        resolved_nc = self._create_nc("Resolved", subject="_Test Svc Resolved Defect")
        cancelled_nc = self._create_nc(
            "Cancelled", subject="_Test Svc Cancelled Defect"
        )

        nc_results = search_open_non_conformances(query="_Test Svc")
        self.assertEqual(
            nc_results, shopfloor_api.search_open_non_conformances(query="_Test Svc")
        )
        nc_names = [row["name"] for row in nc_results]
        self.assertIn(open_nc, nc_names)
        self.assertNotIn(resolved_nc, nc_names)
        self.assertNotIn(cancelled_nc, nc_names)
        self.assertTrue(all(row["status"] == "Open" for row in nc_results))

        # 2. Active standard parent WO lookup
        wo_not_started = self._create_standard_wo(qty=10, submit=True)
        wo_in_process = self._create_standard_wo(
            qty=10, submit=True, status_override="In Process"
        )
        wo_draft = self._create_standard_wo(qty=10, submit=False)
        wo_completed = self._create_standard_wo(
            qty=10, submit=True, status_override="Completed"
        )
        wo_cancelled = self._create_standard_wo(qty=10, submit=True)
        wo_cancelled.cancel()

        self._receive_stock(self.fg_item, self.wh_quarantine, 10)
        rwk_res = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2,
            item_code=self.fg_item,
            company=TEST_COMPANY,
        )
        rwk_doc = frappe.get_doc("Work Order", rwk_res["name"])
        rwk_doc.submit()

        parent_rows = search_active_parent_work_orders(
            query=self.fg_item, company=TEST_COMPANY
        )
        self.assertEqual(
            [r["name"] for r in parent_rows],
            [
                r["name"]
                for r in shopfloor_api.search_active_parent_work_orders(
                    query=self.fg_item, company=TEST_COMPANY
                )
            ],
        )
        parent_names = [row["name"] for row in parent_rows]
        self.assertIn(wo_not_started.name, parent_names)
        self.assertIn(wo_in_process.name, parent_names)
        self.assertNotIn(wo_draft.name, parent_names)
        self.assertNotIn(wo_completed.name, parent_names)
        self.assertNotIn(wo_cancelled.name, parent_names)
        self.assertNotIn(rwk_doc.name, parent_names)

        # 3. Source stock & FIFO batches lookup
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            4,
            batch_no="_TEST-SVC-FIFO-1",
            expiry_date="2027-06-01",
        )
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            6,
            batch_no="_TEST-SVC-FIFO-2",
            expiry_date="2027-12-01",
        )
        stock_all = shopfloor_api.get_rework_source_stock(
            item_code=self.batch_fg_item, warehouse=self.wh_quarantine
        )
        self.assertEqual(flt(stock_all["actual_qty"]), 10.0)
        self.assertEqual(
            [b["batch_no"] for b in stock_all["batches"]],
            ["_TEST-SVC-FIFO-1", "_TEST-SVC-FIFO-2"],
        )
        self.assertEqual(flt(stock_all["batches"][0]["qty"]), 4.0)
        self.assertEqual(stock_all["batches"][0]["expiry_date"], "2027-06-01")

        stock_single = get_rework_source_stock(
            item_code=self.batch_fg_item,
            warehouse=self.wh_quarantine,
            batch_no="_TEST-SVC-FIFO-1",
        )
        self.assertEqual(flt(stock_single["actual_qty"]), 4.0)
        self.assertEqual(flt(stock_single["bin_actual_qty"]), 10.0)

        # 4. Rework defaults lookup (with and without item_code)
        base_defaults = get_rework_defaults(company=TEST_COMPANY)
        self.assertEqual(base_defaults["source_warehouse"], self.wh_quarantine)
        self.assertEqual(base_defaults["fg_warehouse"], self.wh_fg)
        self.assertIsNone(base_defaults["item_code"])
        self.assertEqual(base_defaults["bom_operations"], [])

        defaults = shopfloor_api.get_rework_defaults(
            item_code=self.fg_item, company=TEST_COMPANY
        )
        self.assertEqual(defaults["company"], TEST_COMPANY)
        self.assertEqual(defaults["naming_series"], REWORK_NAMING_SERIES)
        self.assertEqual(defaults["source_warehouse"], self.wh_quarantine)
        self.assertEqual(defaults["fg_warehouse"], self.wh_fg)
        self.assertEqual(defaults["default_operation"]["operation"], REWORK_OPERATION)
        self.assertEqual(
            defaults["default_operation"]["workstation"], REWORK_WORKSTATION
        )
        self.assertEqual(
            flt(defaults["default_operation"]["time_in_mins"]),
            float(DEFAULT_REWORK_OPERATION_TIME_MINS),
        )
        self.assertEqual(defaults["bom_no"], self.fg_bom)
        self.assertIn(
            self.bom_op, [op["operation"] for op in defaults["bom_operations"]]
        )

    def test_get_active_work_orders_rework_filter_and_fields(self):
        """get_active_work_orders and hub context filter standard/rework WOs and expose rework metadata."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 10)
        open_nc = self._create_nc("Open")
        parent_wo = self._create_standard_wo(qty=10, submit=True)

        fg_rwk_res = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2,
            item_code=self.fg_item,
            company=TEST_COMPANY,
        )
        fg_rwk_wo = frappe.get_doc("Work Order", fg_rwk_res["name"])
        fg_rwk_wo.submit()

        wip_rwk_res = create_rework_work_order(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            qty=3,
            parent_work_order=parent_wo.name,
            non_conformance=open_nc,
            extra_items=[],
            company=TEST_COMPANY,
        )
        wip_rwk_wo = frappe.get_doc("Work Order", wip_rwk_res["name"])
        wip_rwk_wo.submit()

        all_wos = shopfloor_api.get_active_work_orders(
            company=TEST_COMPANY, rework_filter="ALL"
        )
        all_names = [row["name"] for row in all_wos]
        self.assertIn(parent_wo.name, all_names)
        self.assertIn(fg_rwk_wo.name, all_names)
        self.assertIn(wip_rwk_wo.name, all_names)

        std_wos = shopfloor_api.get_active_work_orders(
            company=TEST_COMPANY, rework_filter="Standard"
        )
        std_names = [row["name"] for row in std_wos]
        self.assertIn(parent_wo.name, std_names)
        self.assertNotIn(fg_rwk_wo.name, std_names)
        self.assertNotIn(wip_rwk_wo.name, std_names)

        rwk_wos = shopfloor_api.get_active_work_orders(
            company=TEST_COMPANY, rework_filter="rework"
        )
        rwk_names = [row["name"] for row in rwk_wos]
        self.assertNotIn(parent_wo.name, rwk_names)
        self.assertIn(fg_rwk_wo.name, rwk_names)
        self.assertIn(wip_rwk_wo.name, rwk_names)

        with self.assertRaises(frappe.ValidationError):
            shopfloor_api.get_active_work_orders(
                company=TEST_COMPANY, rework_filter="invalid_filter"
            )

        parent_row = next(r for r in all_wos if r["name"] == parent_wo.name)
        self.assertEqual(parent_row["custom_is_rework"], 0)
        self.assertEqual(parent_row["open_linked_rework_wos"], [wip_rwk_wo.name])

        wip_row = next(r for r in all_wos if r["name"] == wip_rwk_wo.name)
        self.assertEqual(wip_row["custom_is_rework"], 1)
        self.assertEqual(wip_row["custom_rework_scope"], "In-Process (WIP)")
        self.assertEqual(wip_row["custom_rework_reason"], "Quality Defect / Repair")
        self.assertEqual(wip_row["custom_non_conformance"], open_nc)
        self.assertEqual(wip_row["custom_parent_work_order"], parent_wo.name)
        self.assertEqual(wip_row["open_linked_rework_wos"], [])

        # Context checks for both RWK-WO and standard parent WO
        rwk_ctx = shopfloor_api.get_shopfloor_hub_context(wip_rwk_wo.name)
        self.assertEqual(rwk_ctx["custom_is_rework"], 1)
        self.assertEqual(rwk_ctx["custom_rework_scope"], "In-Process (WIP)")
        self.assertEqual(rwk_ctx["custom_rework_reason"], "Quality Defect / Repair")
        self.assertEqual(rwk_ctx["custom_non_conformance"], open_nc)
        self.assertEqual(rwk_ctx["custom_parent_work_order"], parent_wo.name)
        self.assertEqual(rwk_ctx["open_linked_rework_wos"], [])

        parent_ctx = shopfloor_api.get_shopfloor_hub_context(parent_wo.name)
        self.assertEqual(parent_ctx["custom_is_rework"], 0)
        self.assertEqual(parent_ctx["open_linked_rework_wos"], [wip_rwk_wo.name])

    def test_rework_endpoints_enforce_permissions(self):
        """Rework creation and lookup endpoints enforce Work Order create/read permissions."""
        with patch(
            "erpnextkta.kta_shopfloor.services.rework_service.frappe.has_permission",
            side_effect=frappe.PermissionError,
        ):
            with self.assertRaises(frappe.PermissionError):
                shopfloor_api.create_rework_work_order(
                    rework_scope="Finished Good",
                    rework_reason="Customer / ECO Revision",
                    qty=1,
                    item_code=self.fg_item,
                    company=TEST_COMPANY,
                )
            with self.assertRaises(frappe.PermissionError):
                shopfloor_api.get_rework_source_stock(
                    item_code=self.fg_item, warehouse=self.wh_quarantine
                )
            with self.assertRaises(frappe.PermissionError):
                shopfloor_api.search_open_non_conformances()
            with self.assertRaises(frappe.PermissionError):
                shopfloor_api.search_active_parent_work_orders(company=TEST_COMPANY)
            with self.assertRaises(frappe.PermissionError):
                shopfloor_api.get_rework_defaults(
                    item_code=self.fg_item, company=TEST_COMPANY
                )

    def test_search_active_parent_work_orders_non_test_guard_for_test_user_default(
        self,
    ):
        """Outside unit-test mode, _Test user default company falls back to first real company."""
        prev_in_test = frappe.flags.in_test
        try:
            frappe.flags.in_test = False
            with (
                patch(
                    "erpnextkta.kta_shopfloor.services.rework_service.frappe.defaults.get_user_default",
                    return_value="_Test Company",
                ),
                patch(
                    "erpnextkta.kta_shopfloor.services.rework_service.frappe.db.get_value",
                    return_value="Real Company A.S.",
                ) as mock_get_value,
                patch(
                    "erpnextkta.kta_shopfloor.services.rework_service.frappe.get_all",
                    return_value=[],
                ) as mock_get_all,
            ):
                search_active_parent_work_orders()
                mock_get_value.assert_called_once_with(
                    "Company",
                    {"name": ["not like", "_Test%"], "is_group": 0},
                    "name",
                )
                self.assertEqual(
                    mock_get_all.call_args.kwargs["filters"]["company"],
                    "Real Company A.S.",
                )
        finally:
            frappe.flags.in_test = prev_in_test

    def test_create_rework_wo_rejects_extra_item_operation_absent_from_wo_operations(
        self,
    ):
        """Reject extra_items[].operation when that operation is not in the rework WO operations list."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 5)
        parent_wo = self._create_standard_wo(qty=5, submit=True)

        # Default operations=['REWORK'], but extra_items references 'OP10 Test Svc' -> ValidationError
        with self.assertRaises(frappe.ValidationError):
            create_rework_work_order(
                rework_scope="Finished Good",
                rework_reason="Customer / ECO Revision",
                qty=2,
                item_code=self.fg_item,
                extra_items=[
                    {
                        "item_code": self.extra_raw_item,
                        "qty": 2,
                        "source_warehouse": self.wh_wip,
                        "operation": self.bom_op,
                    }
                ],
                company=TEST_COMPANY,
            )

        with self.assertRaises(frappe.ValidationError):
            create_rework_work_order(
                rework_scope="In-Process (WIP)",
                rework_reason="Operational Shortage / Missing Component",
                qty=2,
                parent_work_order=parent_wo.name,
                operations=[{"operation": REWORK_OPERATION, "time_in_mins": 15}],
                extra_items=[
                    {
                        "item_code": self.extra_raw_item,
                        "qty": 2,
                        "source_warehouse": self.wh_wip,
                        "operation": self.bom_op,
                    }
                ],
                company=TEST_COMPANY,
            )

    def test_draft_and_released_rework_wo_cancel_and_delete(self):
        """Draft delete, Released cancel + delete, and atomic cancel_and_delete work for both FG and WIP Rework WOs."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 10)
        parent_wo = self._create_standard_wo(qty=10, submit=True)

        # 1. Draft FG + Draft WIP Rework delete
        fg_draft = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2,
            item_code=self.fg_item,
            company=TEST_COMPANY,
        )
        wip_draft = create_rework_work_order(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            qty=2,
            parent_work_order=parent_wo.name,
            company=TEST_COMPANY,
        )
        self.assertTrue(shopfloor_api.delete_work_order(fg_draft["name"])["success"])
        self.assertFalse(frappe.db.exists("Work Order", fg_draft["name"]))
        self.assertTrue(shopfloor_api.delete_work_order(wip_draft["name"])["success"])
        self.assertFalse(frappe.db.exists("Work Order", wip_draft["name"]))

        # 2. Released FG Rework cancel -> delete (cleans untouched Job Card)
        fg_rel = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2,
            item_code=self.fg_item,
            company=TEST_COMPANY,
        )
        shopfloor_api.release_work_order(fg_rel["name"], allow_shortage=1)
        fg_jcs = frappe.get_all(
            "Job Card", filters={"work_order": fg_rel["name"]}, pluck="name"
        )
        self.assertGreaterEqual(len(fg_jcs), 1)
        cancel_res = shopfloor_api.cancel_work_order(fg_rel["name"])
        self.assertEqual(cancel_res["docstatus"], 2)
        del_res = shopfloor_api.delete_work_order(fg_rel["name"])
        self.assertEqual(set(del_res["deleted_job_cards"]), set(fg_jcs))
        self.assertFalse(frappe.db.exists("Work Order", fg_rel["name"]))

        # 3. Released WIP Rework atomic cancel_and_delete
        wip_rel = create_rework_work_order(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            qty=2,
            parent_work_order=parent_wo.name,
            company=TEST_COMPANY,
        )
        shopfloor_api.release_work_order(wip_rel["name"], allow_shortage=1)
        cdel_res = shopfloor_api.cancel_and_delete_work_order(wip_rel["name"])
        self.assertTrue(cdel_res["success"])
        self.assertFalse(frappe.db.exists("Work Order", wip_rel["name"]))

    def test_rework_stock_entry_via_custom_rework_work_order_blocks_cancel_and_delete(
        self,
    ):
        """Stock Entry linked via custom_rework_work_order blocks cancel when submitted and blocks delete permanently."""
        if not frappe.db.has_column("Stock Entry", "custom_rework_work_order"):
            self.skipTest("Stock Entry.custom_rework_work_order column missing")

        self._receive_stock(self.fg_item, self.wh_quarantine, 5)
        self._receive_stock(self.extra_raw_item, self.wh_wip, 5)
        rwk = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2,
            item_code=self.fg_item,
            company=TEST_COMPANY,
        )
        shopfloor_api.release_work_order(rwk["name"], allow_shortage=1)

        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Issue",
                "company": TEST_COMPANY,
                "posting_date": nowdate(),
                "custom_rework_work_order": rwk["name"],
                "items": [
                    {
                        "item_code": self.extra_raw_item,
                        "s_warehouse": self.wh_wip,
                        "qty": 1,
                        "uom": "Nos",
                        "stock_uom": "Nos",
                        "conversion_factor": 1,
                    }
                ],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()

        ctx_sub = shopfloor_api.get_shopfloor_hub_context(rwk["name"])
        self.assertEqual(ctx_sub["lifecycle"]["submitted_stock_entries_count"], 1)
        self.assertIn(
            "submitted_stock_entries",
            [b["code"] for b in ctx_sub["lifecycle"]["cancel_blockers"]],
        )
        with self.assertRaises(frappe.ValidationError):
            shopfloor_api.cancel_work_order(rwk["name"])

        se.cancel()

        ctx_canc = shopfloor_api.get_shopfloor_hub_context(rwk["name"])
        self.assertEqual(ctx_canc["lifecycle"]["submitted_stock_entries_count"], 0)
        self.assertEqual(ctx_canc["lifecycle"]["total_stock_entries_count"], 1)
        self.assertTrue(ctx_canc["lifecycle"]["can_cancel_now"])
        self.assertIn(
            "stock_entries_history",
            [b["code"] for b in ctx_canc["lifecycle"]["delete_blockers"]],
        )

        self.assertEqual(shopfloor_api.cancel_work_order(rwk["name"])["docstatus"], 2)
        with self.assertRaises(frappe.ValidationError):
            shopfloor_api.delete_work_order(rwk["name"])

    def test_linked_rework_wo_blocks_parent_cancel_and_delete(self):
        """Submitted linked Rework WO blocks parent cancel+delete; cancelled Rework WO allows parent cancel but blocks delete."""
        parent_wo = self._create_standard_wo(qty=5, submit=True)
        rwk = create_rework_work_order(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            qty=2,
            parent_work_order=parent_wo.name,
            company=TEST_COMPANY,
        )
        shopfloor_api.release_work_order(rwk["name"], allow_shortage=1)

        ctx_parent_blocked = shopfloor_api.get_shopfloor_hub_context(parent_wo.name)
        self.assertFalse(ctx_parent_blocked["lifecycle"]["can_cancel_now"])
        self.assertIn(
            "linked_rework_work_orders",
            [b["code"] for b in ctx_parent_blocked["lifecycle"]["cancel_blockers"]],
        )
        self.assertIn(
            "linked_rework_history",
            [b["code"] for b in ctx_parent_blocked["lifecycle"]["delete_blockers"]],
        )
        with self.assertRaises(frappe.ValidationError):
            shopfloor_api.cancel_work_order(parent_wo.name)

        shopfloor_api.cancel_work_order(rwk["name"])

        ctx_parent_after_rwk_cancel = shopfloor_api.get_shopfloor_hub_context(
            parent_wo.name
        )
        self.assertTrue(ctx_parent_after_rwk_cancel["lifecycle"]["can_cancel_now"])
        self.assertIn(
            "linked_rework_history",
            [
                b["code"]
                for b in ctx_parent_after_rwk_cancel["lifecycle"]["delete_blockers"]
            ],
        )

        self.assertEqual(
            shopfloor_api.cancel_work_order(parent_wo.name)["docstatus"], 2
        )
        with self.assertRaises(frappe.ValidationError):
            shopfloor_api.delete_work_order(parent_wo.name)

    def test_get_active_work_orders_cancelled_includes_standard_and_rework_with_filter(
        self,
    ):
        """get_active_work_orders(status='Cancelled') returns cancelled Standard and Rework WOs respecting rework_filter."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 5)
        std_wo = self._create_standard_wo(qty=4, submit=True)
        rwk_wo = create_rework_work_order(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2,
            item_code=self.fg_item,
            company=TEST_COMPANY,
        )
        shopfloor_api.release_work_order(rwk_wo["name"], allow_shortage=1)

        shopfloor_api.cancel_work_order(std_wo.name)
        shopfloor_api.cancel_work_order(rwk_wo["name"])

        all_cancelled = [
            r["name"]
            for r in shopfloor_api.get_active_work_orders(
                status="Cancelled", company=TEST_COMPANY, rework_filter="all"
            )
        ]
        self.assertIn(std_wo.name, all_cancelled)
        self.assertIn(rwk_wo["name"], all_cancelled)

        std_cancelled = [
            r["name"]
            for r in shopfloor_api.get_active_work_orders(
                status="Cancelled", company=TEST_COMPANY, rework_filter="standard"
            )
        ]
        self.assertIn(std_wo.name, std_cancelled)
        self.assertNotIn(rwk_wo["name"], std_cancelled)

        rwk_cancelled = [
            r["name"]
            for r in shopfloor_api.get_active_work_orders(
                status="Cancelled", company=TEST_COMPANY, rework_filter="rework"
            )
        ]
        self.assertIn(rwk_wo["name"], rwk_cancelled)
        self.assertNotIn(std_wo.name, rwk_cancelled)

        for tab_status in ("All", "Draft", "Released"):
            names = [
                r["name"]
                for r in shopfloor_api.get_active_work_orders(
                    status=tab_status, include_drafts=1, company=TEST_COMPANY
                )
            ]
            self.assertNotIn(std_wo.name, names)
            self.assertNotIn(rwk_wo["name"], names)
