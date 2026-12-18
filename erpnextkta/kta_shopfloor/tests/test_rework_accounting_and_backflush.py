# Copyright (c) 2026, KTA and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.utils import add_days, cint, flt, nowdate

from erpnextkta.kta_shopfloor.api import submit_production_confirmation
from erpnextkta.kta_shopfloor.services.confirmation_service import ConfirmationService
from erpnextkta.kta_shopfloor.services.reversal_service import ReversalService
from erpnextkta.kta_shopfloor.services.rework_service import create_rework_work_order
from erpnextkta.kta_shopfloor.services.work_order_service import (
    set_work_order_item_alternative,
)
from erpnextkta.patches.v4_6.backfill_shopfloor_wip_account import (
    ensure_company_wip_field,
)
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    REWORK_OPERATION,
    REWORK_WORKSTATION,
)
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    execute as setup_shopfloor_rework,
)
from erpnextkta.tests.test_utils import (
    KTABaseTestCase,
    create_test_item_group,
    setup_test_fiscal_years,
)

ACCT_TEST_COMPANY = "_Test Rework Acct Co"
ACCT_TEST_ABBR = "TRAC"


class TestReworkAccountingAndBackflush(KTABaseTestCase):
    """Integration tests for 4-scenario Rework Backflush, 7/A Accounting, Multi-Op, and CORS Reversal."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        if not frappe.db.has_column("Company", "custom_wip_consumption_account"):
            ensure_company_wip_field()
        setup_shopfloor_rework()
        cls._setup_company_accounts_and_warehouses()
        cls._setup_operations()
        cls._setup_items_and_boms()
        cls._setup_quality_procedure()
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls):
        if getattr(
            cls, "_prev_rework_ws_hour_rate", None
        ) is not None and frappe.db.exists("Workstation", REWORK_WORKSTATION):
            frappe.db.set_value(
                "Workstation",
                REWORK_WORKSTATION,
                "hour_rate",
                cls._prev_rework_ws_hour_rate,
            )
            frappe.db.commit()
        super().tearDownClass()

    @classmethod
    def _setup_company_accounts_and_warehouses(cls):
        if not frappe.db.exists("Company", ACCT_TEST_COMPANY):
            frappe.get_doc(
                {
                    "doctype": "Company",
                    "company_name": ACCT_TEST_COMPANY,
                    "abbr": ACCT_TEST_ABBR,
                    "default_currency": "TRY",
                    "country": "Turkey",
                    "create_chart_of_accounts_based_on": "Standard Template",
                    "chart_of_accounts": "Standard",
                }
            ).insert(ignore_permissions=True)

        setup_test_fiscal_years(ACCT_TEST_COMPANY)

        cls.cost_center = cls._ensure_cost_center()
        assets_root = cls._ensure_root_account("Application of Funds (Assets)", "Asset")
        expenses_root = cls._ensure_root_account("Expenses", "Expense")

        cls.rm_stock_account = cls._ensure_account(
            "150.01.004 - Test Rework RM Stock",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="150.01.004",
        )
        cls.fg_stock_account = cls._ensure_account(
            "152.01 - Test Rework FG Stock",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="152.01",
        )
        cls.quarantine_stock_account = cls._ensure_account(
            "152.02 - Test Rework Quarantine Stock",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="152.02",
        )
        cls.wip_group_account = cls._ensure_account(
            "151.01 - Test Rework WIP Group",
            parent_account=assets_root,
            root_type="Asset",
            account_type="",
            is_group=1,
            account_number="151.01",
        )
        cls.wip_consumption_account = cls._ensure_account(
            "151.01.002 - Test Rework WIP Consumption",
            parent_account=cls.wip_group_account,
            root_type="Asset",
            account_type="",
            is_group=0,
            account_number="151.01.002",
        )
        cls.stock_adj_account = cls._ensure_account(
            "710.20 - Test Rework Stock Adj",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="Stock Adjustment",
            is_group=0,
            account_number="710.20",
        )
        cls.rework_expense_account = cls._ensure_account(
            "710.97 - Test Rework Quality Expense",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.97",
        )
        cls.rework_shortage_account = cls._ensure_account(
            "710.98 - Test Rework Shortage Expense",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.98",
        )

        frappe.db.set_value(
            "Company",
            ACCT_TEST_COMPANY,
            {
                "enable_perpetual_inventory": 1,
                "default_inventory_account": cls.rm_stock_account,
                "stock_adjustment_account": cls.stock_adj_account,
                "cost_center": cls.cost_center,
                "custom_wip_consumption_account": cls.wip_consumption_account,
                "custom_rework_expense_account": cls.rework_expense_account,
                "custom_rework_shortage_account": cls.rework_shortage_account,
            },
        )

        cls.wh_group = cls._ensure_warehouse("_Test Rework Acct Group", is_group=1)
        cls.wh_quarantine = cls._ensure_warehouse(
            "190-01 Test Rework Acct",
            parent=cls.wh_group,
            account=cls.quarantine_stock_account,
        )
        cls.wh_fg = cls._ensure_warehouse(
            "170-1 Test Rework Acct FG",
            parent=cls.wh_group,
            account=cls.fg_stock_account,
        )
        cls.wh_wip = cls._ensure_warehouse(
            "_Test Rework Acct WIP",
            parent=cls.wh_group,
            account=cls.rm_stock_account,
        )
        cls.wh_rm = cls._ensure_warehouse(
            "_Test Rework Acct RM",
            parent=cls.wh_group,
            account=cls.rm_stock_account,
        )

    @classmethod
    def _ensure_cost_center(cls) -> str:
        cc_name = f"Main - {ACCT_TEST_ABBR}"
        if frappe.db.exists("Cost Center", cc_name):
            return cc_name
        root_cc = frappe.db.get_value(
            "Cost Center",
            {"company": ACCT_TEST_COMPANY, "is_group": 1},
            "name",
        )
        if not root_cc:
            root_doc = frappe.get_doc(
                {
                    "doctype": "Cost Center",
                    "cost_center_name": ACCT_TEST_COMPANY,
                    "company": ACCT_TEST_COMPANY,
                    "is_group": 1,
                }
            )
            root_doc.insert(ignore_permissions=True)
            root_cc = root_doc.name

        cc_doc = frappe.get_doc(
            {
                "doctype": "Cost Center",
                "cost_center_name": "Main",
                "company": ACCT_TEST_COMPANY,
                "parent_cost_center": root_cc,
                "is_group": 0,
            }
        )
        cc_doc.insert(ignore_permissions=True)
        return cc_doc.name

    @classmethod
    def _ensure_root_account(cls, fallback_name: str, root_type: str) -> str:
        fullname = f"{fallback_name} - {ACCT_TEST_ABBR}"
        if frappe.db.exists("Account", fullname):
            return fullname

        rows = frappe.db.sql(
            """
            SELECT name
            FROM `tabAccount`
            WHERE company = %s
              AND root_type = %s
              AND is_group = 1
              AND IFNULL(parent_account, '') = ''
            LIMIT 1
            """,
            (ACCT_TEST_COMPANY, root_type),
            pluck=True,
        )
        if rows:
            return rows[0]

        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": ACCT_TEST_COMPANY,
                "account_name": fallback_name,
                "root_type": root_type,
                "report_type": "Balance Sheet"
                if root_type in ("Asset", "Liability", "Equity")
                else "Profit and Loss",
                "is_group": 1,
                "account_currency": "TRY",
            }
        )
        doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _ensure_account(
        cls,
        account_name: str,
        parent_account: str,
        root_type: str,
        account_type: str,
        is_group: int,
        account_number: str,
    ) -> str:
        existing = frappe.db.get_value(
            "Account",
            {"company": ACCT_TEST_COMPANY, "account_number": account_number},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": ACCT_TEST_COMPANY,
                "account_name": account_name,
                "account_number": account_number,
                "parent_account": parent_account,
                "root_type": root_type,
                "account_type": account_type,
                "is_group": is_group,
                "account_currency": "TRY",
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _ensure_warehouse(
        cls,
        warehouse_name: str,
        parent: str | None = None,
        is_group: int = 0,
        account: str | None = None,
    ) -> str:
        fullname = f"{warehouse_name} - {ACCT_TEST_ABBR}"
        if not frappe.db.exists("Warehouse", fullname):
            payload = {
                "doctype": "Warehouse",
                "warehouse_name": warehouse_name,
                "company": ACCT_TEST_COMPANY,
                "is_group": is_group,
            }
            if parent:
                payload["parent_warehouse"] = parent
            if account:
                payload["account"] = account
            doc = frappe.get_doc(payload)
            doc.insert(ignore_permissions=True)
            return doc.name
        if account:
            frappe.db.set_value("Warehouse", fullname, "account", account)
        return fullname

    @classmethod
    def _setup_operations(cls):
        cls.ws_bom = "_Test Rework Acct Workstation"
        if not frappe.db.exists("Workstation", cls.ws_bom):
            frappe.get_doc(
                {
                    "doctype": "Workstation",
                    "workstation_name": cls.ws_bom,
                    "production_capacity": 1,
                    "hour_rate": 0.0,
                }
            ).insert(ignore_permissions=True)
        else:
            frappe.db.set_value("Workstation", cls.ws_bom, "hour_rate", 0.0)

        cls._prev_rework_ws_hour_rate = None
        if frappe.db.exists("Workstation", REWORK_WORKSTATION):
            cls._prev_rework_ws_hour_rate = frappe.db.get_value(
                "Workstation", REWORK_WORKSTATION, "hour_rate"
            )
            frappe.db.set_value("Workstation", REWORK_WORKSTATION, "hour_rate", 0.0)

        cls.bom_op1 = "OP10 Test Acct"
        cls.bom_op2 = "OP20 Final Test Acct"
        for op_name in (cls.bom_op1, cls.bom_op2):
            if not frappe.db.exists("Operation", op_name):
                frappe.get_doc(
                    {
                        "doctype": "Operation",
                        "name": op_name,
                        "workstation": cls.ws_bom,
                    }
                ).insert(ignore_permissions=True)

    @classmethod
    def _setup_items_and_boms(cls):
        cls.item_group = create_test_item_group("_Test Rework Acct Group")

    @classmethod
    def _ensure_item(
        cls,
        item_code: str,
        has_batch_no: int = 0,
        create_new_batch: int = 0,
        batch_number_series: str | None = None,
    ) -> str:
        if not frappe.db.exists("Item", item_code):
            payload = {
                "doctype": "Item",
                "item_code": item_code,
                "item_name": item_code,
                "item_group": cls.item_group,
                "is_stock_item": 1,
                "stock_uom": "Nos",
                "has_batch_no": has_batch_no,
                "create_new_batch": create_new_batch,
                "has_serial_no": 0,
                "valuation_method": "FIFO",
            }
            if batch_number_series:
                payload["batch_number_series"] = batch_number_series
            doc = frappe.get_doc(payload)
            doc.flags.kta_skip_auto_naming = True
            doc.insert(ignore_permissions=True)
        else:
            vals = {
                "is_stock_item": 1,
                "stock_uom": "Nos",
                "has_batch_no": has_batch_no,
                "create_new_batch": create_new_batch,
                "has_serial_no": 0,
                "valuation_method": "FIFO",
            }
            if batch_number_series:
                vals["batch_number_series"] = batch_number_series
            frappe.db.set_value("Item", item_code, vals)
        return item_code

    @classmethod
    def _ensure_bom(cls, fg_item: str, raw_item: str) -> str:
        existing = frappe.db.get_value(
            "BOM",
            {
                "item": fg_item,
                "company": ACCT_TEST_COMPANY,
                "docstatus": 1,
                "is_active": 1,
            },
            "name",
        )
        if existing:
            return existing

        bom = frappe.new_doc("BOM")
        bom.item = fg_item
        bom.quantity = 1
        bom.company = ACCT_TEST_COMPANY
        bom.currency = "TRY"
        bom.conversion_rate = 1.0
        bom.rm_cost_as_per = "Valuation Rate"
        bom.is_active = 1
        bom.is_default = 1
        bom.with_operations = 1
        bom.transfer_material_against = "Work Order"
        bom.append(
            "operations",
            {
                "operation": cls.bom_op1,
                "workstation": cls.ws_bom,
                "time_in_mins": 15,
                "hour_rate": 0,
                "sequence_id": 1,
            },
        )
        bom.append(
            "operations",
            {
                "operation": cls.bom_op2,
                "workstation": cls.ws_bom,
                "time_in_mins": 20,
                "hour_rate": 0,
                "sequence_id": 2,
            },
        )
        bom.append(
            "items",
            {
                "item_code": raw_item,
                "qty": 1,
                "uom": "Nos",
                "stock_uom": "Nos",
                "rate": 10.0,
                "operation": cls.bom_op1,
                "source_warehouse": cls.wh_wip,
            },
        )
        bom.flags.ignore_mandatory = True
        bom.insert(ignore_permissions=True)
        bom.submit()
        return bom.name

    @classmethod
    def _setup_quality_procedure(cls):
        proc_name = "_Test Rework Acct Quality Procedure"
        if not frappe.db.exists("Quality Procedure", proc_name):
            frappe.get_doc(
                {
                    "doctype": "Quality Procedure",
                    "quality_procedure_name": proc_name,
                }
            ).insert(ignore_permissions=True)
        cls.quality_procedure = proc_name

    def _setup_test_items_and_boms(self):
        self.batch_fg_item = self._ensure_item(
            f"_TEST-ACCT-BFG-{self._tag}",
            has_batch_no=1,
            create_new_batch=1,
            batch_number_series="TRAC-FG-.#####",
        )
        self.plain_fg_item = self._ensure_item(
            f"_TEST-ACCT-PFG-{self._tag}",
            has_batch_no=0,
            create_new_batch=0,
        )
        self.bom_rm_item = self._ensure_item(f"_TEST-ACCT-RM-{self._tag}")
        self.extra_rm_a = self._ensure_item(f"_TEST-ACCT-EXA-{self._tag}")
        self.extra_rm_b = self._ensure_item(f"_TEST-ACCT-EXB-{self._tag}")

        self.batch_fg_bom = self._ensure_bom(self.batch_fg_item, self.bom_rm_item)
        self.plain_fg_bom = self._ensure_bom(self.plain_fg_item, self.bom_rm_item)

    def setUp(self):
        super().setUp()
        self._tag = frappe.generate_hash(length=6)
        self._setup_test_items_and_boms()
        self._prev_default_company = frappe.db.get_default("company")
        frappe.db.set_default("company", ACCT_TEST_COMPANY)

        self._prev_mfg_settings = {
            "material_consumption": frappe.db.get_single_value(
                "Manufacturing Settings", "material_consumption"
            ),
            "get_rm_cost_from_consumption_entry": frappe.db.get_single_value(
                "Manufacturing Settings", "get_rm_cost_from_consumption_entry"
            ),
            "disable_capacity_planning": frappe.db.get_single_value(
                "Manufacturing Settings", "disable_capacity_planning"
            ),
            "make_serial_no_batch_from_work_order": frappe.db.get_single_value(
                "Manufacturing Settings", "make_serial_no_batch_from_work_order"
            ),
            "default_fg_warehouse": frappe.db.get_single_value(
                "Manufacturing Settings", "default_fg_warehouse"
            ),
            "default_wip_warehouse": frappe.db.get_single_value(
                "Manufacturing Settings", "default_wip_warehouse"
            ),
        }
        frappe.db.set_single_value(
            "Manufacturing Settings",
            {
                "material_consumption": 1,
                "get_rm_cost_from_consumption_entry": 1,
                "disable_capacity_planning": 1,
                "make_serial_no_batch_from_work_order": 0,
                "default_fg_warehouse": self.wh_fg,
                "default_wip_warehouse": self.wh_wip,
            },
        )

        self._prev_stock_settings = {
            "auto_create_serial_and_batch_bundle_for_outward": frappe.db.get_single_value(
                "Stock Settings", "auto_create_serial_and_batch_bundle_for_outward"
            ),
            "pick_serial_and_batch_based_on": frappe.db.get_single_value(
                "Stock Settings", "pick_serial_and_batch_based_on"
            ),
            "allow_negative_stock": frappe.db.get_single_value(
                "Stock Settings", "allow_negative_stock"
            ),
        }
        frappe.db.set_single_value(
            "Stock Settings",
            {
                "auto_create_serial_and_batch_bundle_for_outward": 1,
                "pick_serial_and_batch_based_on": "FIFO",
                "allow_negative_stock": 0,
            },
        )

        frappe.db.set_value(
            "Company",
            ACCT_TEST_COMPANY,
            {
                "custom_wip_consumption_account": self.wip_consumption_account,
                "custom_rework_expense_account": self.rework_expense_account,
                "custom_rework_shortage_account": self.rework_shortage_account,
            },
        )

    def tearDown(self):
        frappe.db.set_single_value("Manufacturing Settings", self._prev_mfg_settings)
        frappe.db.set_single_value("Stock Settings", self._prev_stock_settings)
        if self._prev_default_company:
            frappe.db.set_default("company", self._prev_default_company)
        else:
            frappe.defaults.clear_default("company", parent="__default")
        frappe.db.commit()
        super().tearDown()

    def _create_nc(self, status: str = "Open") -> str:
        nc = frappe.get_doc(
            {
                "doctype": "Non Conformance",
                "subject": f"_Test Acct NC {self._tag}",
                "procedure": self.quality_procedure,
                "status": status,
            }
        )
        nc.insert(ignore_permissions=True)
        return nc.name

    def _ensure_batch(self, batch_id: str, item_code: str) -> str:
        if not frappe.db.exists("Batch", batch_id):
            doc = frappe.get_doc(
                {
                    "doctype": "Batch",
                    "batch_id": batch_id,
                    "item": item_code,
                    "batch_qty": 0,
                }
            )
            doc.flags.ignore_links = True
            doc.insert(ignore_permissions=True)
        return batch_id

    def _receive_stock(
        self,
        item_code: str,
        warehouse: str,
        qty: float,
        rate: float,
        batch_no: str | None = None,
        posting_date: str | None = None,
    ):
        row = {
            "item_code": item_code,
            "t_warehouse": warehouse,
            "qty": flt(qty),
            "uom": "Nos",
            "stock_uom": "Nos",
            "conversion_factor": 1.0,
            "basic_rate": flt(rate),
            "expense_account": self.stock_adj_account,
            "cost_center": self.cost_center,
        }
        if batch_no:
            self._ensure_batch(batch_no, item_code)
            row["batch_no"] = batch_no
            row["use_serial_batch_fields"] = 1

        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": ACCT_TEST_COMPANY,
                "posting_date": posting_date or add_days(nowdate(), -1),
                "posting_time": "10:00:00",
                "set_posting_time": 1,
                "to_warehouse": warehouse,
                "items": [row],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _create_standard_parent_wo(self, item_code: str, qty: float = 10.0):
        bom_name = (
            self.plain_fg_bom if item_code == self.plain_fg_item else self.batch_fg_bom
        )
        wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "production_item": item_code,
                "bom_no": bom_name,
                "qty": qty,
                "company": ACCT_TEST_COMPANY,
                "source_warehouse": self.wh_wip,
                "wip_warehouse": self.wh_wip,
                "fg_warehouse": self.wh_fg,
                "skip_transfer": 1,
                "use_multi_level_bom": 0,
                "transfer_material_against": "Work Order",
            }
        )
        wo.set_work_order_operations()
        wo.set_required_items()
        for row in wo.required_items:
            row.source_warehouse = self.wh_wip
        wo.insert(ignore_permissions=True)
        wo.submit()
        return wo

    def _submit_rework_wo(self, **kwargs):
        res = create_rework_work_order(company=ACCT_TEST_COMPANY, **kwargs)
        wo = frappe.get_doc("Work Order", res["name"])
        wo.submit()
        return wo

    def _get_se_outward_batches(self, se_name: str, item_code: str) -> list[dict]:
        rows = frappe.get_all(
            "Stock Entry Detail",
            filters={"parent": se_name, "item_code": item_code},
            fields=["batch_no", "serial_and_batch_bundle", "qty"],
        )
        allocs: list[dict] = []
        for row in rows:
            if row.serial_and_batch_bundle:
                entries = frappe.get_all(
                    "Serial and Batch Entry",
                    filters={"parent": row.serial_and_batch_bundle},
                    fields=["batch_no", "qty"],
                )
                for entry in entries:
                    allocs.append(
                        {"batch_no": entry.batch_no, "qty": abs(flt(entry.qty))}
                    )
            elif row.batch_no:
                allocs.append({"batch_no": row.batch_no, "qty": abs(flt(row.qty))})
        return allocs

    def _get_se_inward_batches(self, se_name: str, item_code: str) -> list[str]:
        rows = frappe.get_all(
            "Stock Entry Detail",
            filters={"parent": se_name, "item_code": item_code, "is_finished_item": 1},
            fields=["batch_no", "serial_and_batch_bundle"],
        )
        batches: list[str] = []
        for row in rows:
            if row.serial_and_batch_bundle:
                entries = frappe.get_all(
                    "Serial and Batch Entry",
                    filters={"parent": row.serial_and_batch_bundle, "is_outward": 0},
                    pluck="batch_no",
                )
                batches.extend(b for b in entries if b)
            elif row.batch_no:
                batches.append(row.batch_no)
        return batches

    def _sum_gl_for_vouchers(self, voucher_names: list[str], account: str) -> float:
        if not voucher_names:
            return 0.0
        rows = frappe.db.sql(
            """
            SELECT COALESCE(SUM(debit - credit), 0)
            FROM `tabGL Entry`
            WHERE voucher_type = 'Stock Entry'
              AND voucher_no IN %(vouchers)s
              AND account = %(account)s
              AND is_cancelled = 0
            """,
            {"vouchers": tuple(voucher_names), "account": account},
        )
        return flt(rows[0][0]) if rows else 0.0

    def test_finished_good_customer_eco_fifo_and_wip_zero_balance(self):
        """Finished Good x Customer / ECO consumes oldest FIFO batch + extra into WIP, receives new batch, leaves WIP 0.00."""
        batch_old = f"BATCH-OLD-{self._tag}"
        batch_new = f"BATCH-NEW-{self._tag}"
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            qty=5.0,
            rate=100.0,
            batch_no=batch_old,
            posting_date=add_days(nowdate(), -5),
        )
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            qty=5.0,
            rate=150.0,
            batch_no=batch_new,
            posting_date=add_days(nowdate(), -2),
        )
        self._receive_stock(
            self.extra_rm_a,
            self.wh_wip,
            qty=10.0,
            rate=20.0,
            posting_date=add_days(nowdate(), -2),
        )

        # source_batch omitted -> FIFO must select batch_old
        wo = self._submit_rework_wo(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=4.0,
            item_code=self.batch_fg_item,
            source_warehouse=self.wh_quarantine,
            fg_warehouse=self.wh_fg,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 4.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        res = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 4.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res.get("success"))
        cons_se = res.get("consumption_stock_entry")
        fg_se = res.get("stock_entry")
        self.assertTrue(cons_se)
        self.assertTrue(fg_se)
        self.assertNotEqual(cons_se, fg_se)
        self.assertIsNone(res.get("issue_stock_entry"))

        # Consumption must pick oldest FIFO batch (batch_old) and extra_rm_a into 151.01.002 WIP
        out_batches = self._get_se_outward_batches(cons_se, self.batch_fg_item)
        self.assertEqual(len(out_batches), 1)
        self.assertEqual(out_batches[0]["batch_no"], batch_old)
        self.assertAlmostEqual(out_batches[0]["qty"], 4.0, places=4)

        cons_doc = frappe.get_doc("Stock Entry", cons_se)
        self.assertEqual(cons_doc.stock_entry_type, "Rework Material Consumption")
        self.assertEqual(
            {d.item_code for d in cons_doc.items},
            {self.batch_fg_item, self.extra_rm_a},
        )
        for row in cons_doc.items:
            self.assertEqual(row.expense_account, self.wip_consumption_account)

        fg_doc = frappe.get_doc("Stock Entry", fg_se)
        self.assertEqual(fg_doc.stock_entry_type, "Rework Manufacture")

        # Manufacture creates a new FG batch in 170-1 (different from batch_old/batch_new)
        new_batches = self._get_se_inward_batches(fg_se, self.batch_fg_item)
        self.assertEqual(len(new_batches), 1)
        self.assertNotIn(new_batches[0], (batch_old, batch_new))

        # FG total cost = (4 * 100) + (4 * 20) = 480.00; WIP balance = 0.00
        fg_gl = self._sum_gl_for_vouchers([fg_se], self.fg_stock_account)
        self.assertAlmostEqual(fg_gl, 480.0, places=2)

        wip_net = self._sum_gl_for_vouchers(
            [cons_se, fg_se], self.wip_consumption_account
        )
        self.assertAlmostEqual(wip_net, 0.0, places=2)

        wo.reload()
        self.assertEqual(wo.status, "Completed")
        self.assertAlmostEqual(flt(wo.produced_qty), 4.0, places=4)

    def test_finished_good_quality_defect_explicit_batch_splits_wip_and_expense(self):
        """Finished Good x Quality Defect consumes explicit batch into WIP, issues extra to 710/730, and transfers only base FG cost."""
        batch_old = f"BATCH-QOLD-{self._tag}"
        batch_target = f"BATCH-QNEW-{self._tag}"
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            qty=5.0,
            rate=100.0,
            batch_no=batch_old,
            posting_date=add_days(nowdate(), -5),
        )
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            qty=3.0,
            rate=150.0,
            batch_no=batch_target,
            posting_date=add_days(nowdate(), -2),
        )
        self._receive_stock(
            self.extra_rm_a,
            self.wh_wip,
            qty=10.0,
            rate=25.0,
            posting_date=add_days(nowdate(), -2),
        )

        nc_name = self._create_nc("Open")
        wo = self._submit_rework_wo(
            rework_scope="Finished Good",
            rework_reason="Quality Defect / Repair",
            non_conformance=nc_name,
            qty=3.0,
            item_code=self.batch_fg_item,
            source_warehouse=self.wh_quarantine,
            source_batch=batch_target,
            fg_warehouse=self.wh_fg,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 6.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        # check_confirmation_materials must inspect explicit batch balance:
        # requesting 4 > batch_target(3) reports shortage even though Bin total is 8
        check_short = ConfirmationService.check_confirmation_materials(
            wo.name, REWORK_OPERATION, yield_qty=4.0, is_final_confirmation=0
        )
        self.assertTrue(check_short["has_shortage"])
        self.assertEqual(check_short["shortages"][0]["item_code"], self.batch_fg_item)
        self.assertAlmostEqual(
            flt(check_short["shortages"][0]["line_actual_qty"]), 3.0, places=4
        )

        check_ok = ConfirmationService.check_confirmation_materials(
            wo.name, REWORK_OPERATION, yield_qty=3.0, is_final_confirmation=1
        )
        self.assertFalse(check_ok["has_shortage"])

        res = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 3.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res.get("success"))
        cons_se = res.get("consumption_stock_entry")
        issue_se = res.get("issue_stock_entry")
        fg_se = res.get("stock_entry")
        self.assertTrue(cons_se)
        self.assertTrue(issue_se)
        self.assertTrue(fg_se)

        # Explicit batch_target (NOT batch_old) consumed into WIP
        out_batches = self._get_se_outward_batches(cons_se, self.batch_fg_item)
        self.assertEqual(len(out_batches), 1)
        self.assertEqual(out_batches[0]["batch_no"], batch_target)
        self.assertAlmostEqual(out_batches[0]["qty"], 3.0, places=4)

        # Issue SE has work_order=None, custom_rework_work_order=wo.name, confirmation ref, 710.97 expense
        issue_doc = frappe.get_doc("Stock Entry", issue_se)
        self.assertIsNone(issue_doc.work_order)
        self.assertEqual(issue_doc.custom_rework_work_order, wo.name)
        if issue_doc.meta.has_field("custom_confirmation"):
            self.assertEqual(issue_doc.custom_confirmation, res["confirmation"])
        else:
            self.assertIn(res["confirmation"], issue_doc.remarks or "")
        self.assertEqual(issue_doc.items[0].item_code, self.extra_rm_a)
        self.assertEqual(
            issue_doc.items[0].expense_account, self.rework_expense_account
        )

        # GL check: 710.97 = 6 * 25 = 150.00; 152.01 (FG) = 3 * 150 = 450.00 ONLY; 151.01.002 net = 0.00
        expense_gl = self._sum_gl_for_vouchers([issue_se], self.rework_expense_account)
        self.assertAlmostEqual(expense_gl, 150.0, places=2)

        fg_gl = self._sum_gl_for_vouchers([fg_se], self.fg_stock_account)
        self.assertAlmostEqual(fg_gl, 450.0, places=2)

        wip_net = self._sum_gl_for_vouchers(
            [cons_se, issue_se, fg_se], self.wip_consumption_account
        )
        self.assertAlmostEqual(wip_net, 0.0, places=2)

    def test_multi_op_issue_and_in_process_bom_final_op_no_fg(self):
        """Multi-op Quality Defect routes Op1 extras to Rework Material Issue (0 WIP leak), and In-Process with BOM final op skips Rework Manufacture."""
        # Part 1: Finished Good x Quality Defect with 2 operations
        self._receive_stock(self.plain_fg_item, self.wh_quarantine, qty=5.0, rate=100.0)
        self._receive_stock(self.extra_rm_a, self.wh_wip, qty=10.0, rate=15.0)
        self._receive_stock(self.extra_rm_b, self.wh_wip, qty=10.0, rate=30.0)

        nc1 = self._create_nc("Open")
        fg_wo = self._submit_rework_wo(
            rework_scope="Finished Good",
            rework_reason="Quality Defect / Repair",
            non_conformance=nc1,
            qty=2.0,
            item_code=self.plain_fg_item,
            source_warehouse=self.wh_quarantine,
            fg_warehouse=self.wh_fg,
            operations=[
                {"operation": REWORK_OPERATION, "sequence_id": 1},
                {"operation": self.bom_op2, "sequence_id": 2},
            ],
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 2.0,
                    "source_warehouse": self.wh_wip,
                    "operation": REWORK_OPERATION,
                },
                {
                    "item_code": self.extra_rm_b,
                    "qty": 4.0,
                    "source_warehouse": self.wh_wip,
                    "operation": self.bom_op2,
                },
            ],
        )

        # Confirm Op1 (REWORK): must consume base FG into WIP AND issue extra_rm_a to 710.97 (0 WIP leak!)
        res_op1 = ConfirmationService.confirm_operation(
            {
                "work_order": fg_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 0,
            }
        )
        self.assertTrue(res_op1.get("success"))
        cons_op1 = res_op1.get("consumption_stock_entry")
        issue_op1 = res_op1.get("issue_stock_entry")
        self.assertTrue(cons_op1)
        self.assertTrue(issue_op1)
        self.assertEqual(
            [d.item_code for d in frappe.get_doc("Stock Entry", cons_op1).items],
            [self.plain_fg_item],
        )
        self.assertEqual(
            [d.item_code for d in frappe.get_doc("Stock Entry", issue_op1).items],
            [self.extra_rm_a],
        )
        self.assertAlmostEqual(
            self._sum_gl_for_vouchers([issue_op1], self.wip_consumption_account),
            0.0,
            places=2,
        )
        self.assertAlmostEqual(
            self._sum_gl_for_vouchers([issue_op1], self.rework_expense_account),
            30.0,
            places=2,
        )

        # Confirm Op2 (milestone): must issue ONLY extra_rm_b (not double-issue extra_rm_a) & create Rework Manufacture
        res_op2 = ConfirmationService.confirm_operation(
            {
                "work_order": fg_wo.name,
                "operation": self.bom_op2,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res_op2.get("success"))
        self.assertIsNone(res_op2.get("consumption_stock_entry"))
        issue_op2 = res_op2.get("issue_stock_entry")
        fg_se = res_op2.get("stock_entry")
        self.assertTrue(issue_op2)
        self.assertTrue(fg_se)
        self.assertEqual(
            [d.item_code for d in frappe.get_doc("Stock Entry", issue_op2).items],
            [self.extra_rm_b],
        )
        # Rework Manufacture transfers ONLY base FG cost (2 * 100 = 200)
        self.assertAlmostEqual(
            self._sum_gl_for_vouchers([fg_se], self.fg_stock_account), 200.0, places=2
        )
        # Consumed qty on Work Order Items preserved for both extra items
        fg_wo.reload()
        consumed_map = {d.item_code: flt(d.consumed_qty) for d in fg_wo.required_items}
        self.assertAlmostEqual(consumed_map[self.plain_fg_item], 2.0, places=4)
        self.assertAlmostEqual(consumed_map[self.extra_rm_a], 2.0, places=4)
        self.assertAlmostEqual(consumed_map[self.extra_rm_b], 4.0, places=4)

        # Part 2: In-Process (WIP) Rework with BOM final op added -> zero Rework Manufacture & zero new Batch
        self._receive_stock(self.bom_rm_item, self.wh_wip, qty=10.0, rate=10.0)
        parent_wo = self._create_standard_parent_wo(self.batch_fg_item, qty=5.0)
        nc2 = self._create_nc("Open")
        wip_wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc2,
            qty=2.0,
            operations=[
                {"operation": REWORK_OPERATION, "sequence_id": 1},
                {"operation": self.bom_op2, "sequence_id": 2},
            ],
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 2.0,
                    "source_warehouse": self.wh_wip,
                    "operation": REWORK_OPERATION,
                },
                {
                    "item_code": self.extra_rm_b,
                    "qty": 2.0,
                    "source_warehouse": self.wh_wip,
                    "operation": self.bom_op2,
                },
            ],
        )

        before_batches = frappe.db.count("Batch", {"item": self.batch_fg_item})
        res_wip_1 = ConfirmationService.confirm_operation(
            {
                "work_order": wip_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 0,
            }
        )
        self.assertTrue(res_wip_1.get("success"))
        res_wip_2 = ConfirmationService.confirm_operation(
            {
                "work_order": wip_wo.name,
                "operation": self.bom_op2,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res_wip_2.get("success"))
        after_batches = frappe.db.count("Batch", {"item": self.batch_fg_item})

        self.assertEqual(before_batches, after_batches)
        self.assertEqual(
            frappe.db.count(
                "Stock Entry",
                {"work_order": wip_wo.name, "purpose": "Manufacture", "docstatus": 1},
            ),
            0,
        )
        self.assertTrue(res_wip_2.get("issue_stock_entry"))
        self.assertEqual(
            res_wip_2.get("stock_entry"), res_wip_2.get("issue_stock_entry")
        )
        wip_wo.reload()
        self.assertEqual(wip_wo.status, "Completed")
        self.assertAlmostEqual(flt(wip_wo.produced_qty), 2.0, places=4)

    def test_in_process_operational_shortage_account_and_labor_only_zero_se(self):
        """Operational Shortage posts to custom_rework_shortage_account (falling back when empty); labor-only In-Process closes Completed with 0 SEs."""
        self._receive_stock(self.extra_rm_a, self.wh_wip, qty=10.0, rate=40.0)
        parent_wo = self._create_standard_parent_wo(self.plain_fg_item, qty=10.0)

        # Case 1: custom_rework_shortage_account configured -> posts to 710.98
        wo_short = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=2.0,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 3.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )
        res1 = ConfirmationService.confirm_operation(
            {
                "work_order": wo_short.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )
        issue1 = res1.get("issue_stock_entry")
        self.assertTrue(issue1)
        self.assertEqual(
            frappe.get_doc("Stock Entry", issue1).items[0].expense_account,
            self.rework_shortage_account,
        )
        self.assertAlmostEqual(
            self._sum_gl_for_vouchers([issue1], self.rework_shortage_account),
            120.0,
            places=2,
        )

        # Case 2: custom_rework_shortage_account empty -> falls back to custom_rework_expense_account (710.97)
        frappe.db.set_value(
            "Company", ACCT_TEST_COMPANY, "custom_rework_shortage_account", None
        )
        wo_fallback = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=1.0,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 2.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )
        res2 = ConfirmationService.confirm_operation(
            {
                "work_order": wo_fallback.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 1.0,
                "is_final_confirmation": 1,
            }
        )
        issue2 = res2.get("issue_stock_entry")
        self.assertTrue(issue2)
        self.assertEqual(
            frappe.get_doc("Stock Entry", issue2).items[0].expense_account,
            self.rework_expense_account,
        )
        self.assertAlmostEqual(
            self._sum_gl_for_vouchers([issue2], self.rework_expense_account),
            80.0,
            places=2,
        )

        # Case 3: Labor-only In-Process (extra_items=[]) produces 0 Stock Entries and closes Completed
        wo_labor = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=3.0,
            extra_items=[],
        )
        res_labor = ConfirmationService.confirm_operation(
            {
                "work_order": wo_labor.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 3.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res_labor.get("success"))
        self.assertEqual(res_labor.get("stock_entries"), [])
        self.assertIsNone(res_labor.get("stock_entry"))
        self.assertEqual(
            frappe.db.count("Stock Entry", {"work_order": wo_labor.name}), 0
        )
        self.assertEqual(
            frappe.db.count("Stock Entry", {"custom_rework_work_order": wo_labor.name}),
            0,
        )
        wo_labor.reload()
        self.assertEqual(wo_labor.status, "Completed")
        self.assertAlmostEqual(flt(wo_labor.produced_qty), 3.0, places=4)

    def test_custom_stock_entry_types_preserved_on_submit(self):
        """Submitted Stock Entries retain exact Rework Material Consumption, Rework Material Issue, and Rework Manufacture types."""
        self._receive_stock(self.plain_fg_item, self.wh_quarantine, qty=5.0, rate=100.0)
        self._receive_stock(self.extra_rm_a, self.wh_wip, qty=5.0, rate=20.0)

        nc = self._create_nc("Open")
        wo = self._submit_rework_wo(
            rework_scope="Finished Good",
            rework_reason="Quality Defect / Repair",
            non_conformance=nc,
            qty=2.0,
            item_code=self.plain_fg_item,
            source_warehouse=self.wh_quarantine,
            fg_warehouse=self.wh_fg,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 2.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        res = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )
        cons_se = res["consumption_stock_entry"]
        issue_se = res["issue_stock_entry"]
        fg_se = res["stock_entry"]

        cons_row = frappe.db.get_value(
            "Stock Entry",
            cons_se,
            ["stock_entry_type", "purpose", "docstatus"],
            as_dict=True,
        )
        issue_row = frappe.db.get_value(
            "Stock Entry",
            issue_se,
            ["stock_entry_type", "purpose", "docstatus"],
            as_dict=True,
        )
        fg_row = frappe.db.get_value(
            "Stock Entry",
            fg_se,
            ["stock_entry_type", "purpose", "docstatus"],
            as_dict=True,
        )

        self.assertEqual(cons_row.docstatus, 1)
        self.assertEqual(cons_row.purpose, "Material Consumption for Manufacture")
        self.assertEqual(cons_row.stock_entry_type, "Rework Material Consumption")

        self.assertEqual(issue_row.docstatus, 1)
        self.assertEqual(issue_row.purpose, "Material Issue")
        self.assertEqual(issue_row.stock_entry_type, "Rework Material Issue")

        self.assertEqual(fg_row.docstatus, 1)
        self.assertEqual(fg_row.purpose, "Manufacture")
        self.assertEqual(fg_row.stock_entry_type, "Rework Manufacture")

    def test_cors_reversal_rolls_back_rework_issue_and_consumed_qty(self):
        """CORS cancellation cancels Rework Material Issue (work_order=None) and restores consumed_qty=0 & WO status."""
        self._receive_stock(self.extra_rm_a, self.wh_wip, qty=10.0, rate=30.0)
        parent_wo = self._create_standard_parent_wo(self.plain_fg_item, qty=10.0)
        nc = self._create_nc("Open")

        wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc,
            qty=4.0,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 4.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        res = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 4.0,
                "is_final_confirmation": 1,
            }
        )
        conf_name = res["confirmation"]
        issue_se = res["issue_stock_entry"]
        self.assertTrue(issue_se)

        wo.reload()
        self.assertEqual(wo.status, "Completed")
        self.assertAlmostEqual(flt(wo.produced_qty), 4.0, places=4)
        self.assertAlmostEqual(flt(wo.required_items[0].consumed_qty), 4.0, places=4)

        qty_after_issue = flt(
            frappe.db.get_value(
                "Bin",
                {"item_code": self.extra_rm_a, "warehouse": self.wh_wip},
                "actual_qty",
            )
        )
        self.assertAlmostEqual(qty_after_issue, 6.0, places=4)

        cancel_res = ReversalService.cancel_confirmation(
            conf_name, user="Administrator"
        )
        self.assertTrue(cancel_res.get("success"))
        self.assertIn(issue_se, cancel_res.get("cancelled_stock_entries") or [])

        self.assertEqual(
            frappe.db.get_value("KTA Production Confirmation", conf_name, "docstatus"),
            2,
        )
        self.assertEqual(frappe.db.get_value("Stock Entry", issue_se, "docstatus"), 2)

        wo.reload()
        self.assertAlmostEqual(flt(wo.required_items[0].consumed_qty), 0.0, places=4)
        self.assertAlmostEqual(flt(wo.produced_qty), 0.0, places=4)
        self.assertEqual(wo.status, "Not Started")

        qty_after_cancel = flt(
            frappe.db.get_value(
                "Bin",
                {"item_code": self.extra_rm_a, "warehouse": self.wh_wip},
                "actual_qty",
            )
        )
        self.assertAlmostEqual(qty_after_cancel, 10.0, places=4)
        self.assertAlmostEqual(
            self._sum_gl_for_vouchers([issue_se], self.rework_expense_account),
            0.0,
            places=2,
        )

    def test_parent_wo_completion_emits_non_blocking_warning_with_open_rework(self):
        """Final confirmation on parent WO succeeds with orange warning when open In-Process Rework exists."""
        self._receive_stock(self.bom_rm_item, self.wh_wip, qty=20.0, rate=10.0)
        parent_wo = self._create_standard_parent_wo(self.plain_fg_item, qty=5.0)
        nc = self._create_nc("Open")
        open_rework = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc,
            qty=2.0,
            extra_items=[],
        )

        frappe.clear_messages()
        with patch(
            "erpnextkta.kta_shopfloor.services.confirmation_service.frappe.msgprint",
            wraps=frappe.msgprint,
        ) as mock_msgprint:
            res = submit_production_confirmation(
                {
                    "work_order": parent_wo.name,
                    "operation": self.bom_op2,
                    "yield_qty": 5.0,
                    "is_final_confirmation": 1,
                }
            )

        self.assertTrue(res.get("success"))
        warnings = res.get("warnings") or []
        self.assertTrue(warnings)
        self.assertIn(open_rework.name, warnings[0])
        self.assertTrue(
            any(
                call.kwargs.get("indicator") == "orange"
                and open_rework.name in str(call.args[0])
                for call in mock_msgprint.call_args_list
                if call.args
            )
        )
        self.assertTrue(
            any(
                open_rework.name in str(msg.get("message") or "")
                for msg in (frappe.local.message_log or [])
            )
        )

        parent_wo.reload()
        self.assertEqual(parent_wo.status, "Completed")

        # Complete the rework WO and verify a clean parent WO has no warnings
        ConfirmationService.confirm_operation(
            {
                "work_order": open_rework.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )
        clean_parent = self._create_standard_parent_wo(self.plain_fg_item, qty=2.0)
        res_clean = submit_production_confirmation(
            {
                "work_order": clean_parent.name,
                "operation": self.bom_op2,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res_clean.get("success"))
        self.assertEqual(res_clean.get("warnings"), [])

    def test_intermediate_rework_reversal_resets_status_to_not_started(self):
        """Cancelling intermediate op confirmation on multi-op In-Process / labor-only WO resets status to Not Started."""
        self._receive_stock(self.extra_rm_a, self.wh_wip, qty=10.0, rate=20.0)
        parent_wo = self._create_standard_parent_wo(self.plain_fg_item, qty=5.0)
        nc = self._create_nc("Open")

        # Case 1: Multi-op In-Process (WIP) with Rework Material Issue (work_order=None) on Op1
        wip_wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc,
            qty=2.0,
            operations=[
                {"operation": REWORK_OPERATION, "sequence_id": 1},
                {"operation": self.bom_op2, "sequence_id": 2},
            ],
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 2.0,
                    "operation": REWORK_OPERATION,
                    "source_warehouse": self.wh_wip,
                },
                {
                    "item_code": self.extra_rm_b,
                    "qty": 1.0,
                    "operation": self.bom_op2,
                    "source_warehouse": self.wh_wip,
                },
            ],
        )
        self._receive_stock(self.extra_rm_b, self.wh_wip, qty=5.0, rate=20.0)
        res_issue = ConfirmationService.confirm_operation(
            {
                "work_order": wip_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 0,
            }
        )
        self.assertTrue(res_issue.get("success"))
        wip_wo.reload()
        self.assertEqual(wip_wo.status, "In Process")

        cancel_issue = ReversalService.cancel_confirmation(
            res_issue["confirmation"], user="Administrator"
        )
        self.assertTrue(cancel_issue.get("success"))
        wip_wo.reload()
        self.assertEqual(wip_wo.status, "Not Started")
        self.assertAlmostEqual(flt(wip_wo.produced_qty), 0.0, places=4)
        self.assertAlmostEqual(
            flt(wip_wo.required_items[0].consumed_qty), 0.0, places=4
        )

        # Case 2: Multi-op labor-only In-Process (WIP) with 0 Stock Entries
        labor_wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc,
            qty=2.0,
            operations=[
                {"operation": REWORK_OPERATION, "sequence_id": 1},
                {"operation": self.bom_op2, "sequence_id": 2},
            ],
            extra_items=[],
        )
        res_labor = ConfirmationService.confirm_operation(
            {
                "work_order": labor_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 0,
            }
        )
        self.assertTrue(res_labor.get("success"))
        self.assertEqual(res_labor.get("stock_entries"), [])
        labor_wo.reload()
        self.assertEqual(labor_wo.status, "In Process")

        cancel_labor = ReversalService.cancel_confirmation(
            res_labor["confirmation"], user="Administrator"
        )
        self.assertTrue(cancel_labor.get("success"))
        labor_wo.reload()
        self.assertEqual(labor_wo.status, "Not Started")

    def test_sync_rework_consumed_qty_with_item_alternative_swap(self):
        """sync_rework_consumed_qty preserves consumed_qty on Work Order Items swapped via custom_original_item."""
        frappe.db.set_value("Item", self.extra_rm_a, "allow_alternative_item", 1)
        alt_rm = self._ensure_item(f"_TEST-ACCT-ALT-{self._tag}")
        if not frappe.db.exists(
            "Item Alternative",
            {"item_code": self.extra_rm_a, "alternative_item_code": alt_rm},
        ):
            frappe.get_doc(
                {
                    "doctype": "Item Alternative",
                    "item_code": self.extra_rm_a,
                    "alternative_item_code": alt_rm,
                    "two_way": 0,
                }
            ).insert(ignore_permissions=True)

        self._receive_stock(self.plain_fg_item, self.wh_quarantine, qty=5.0, rate=100.0)
        self._receive_stock(alt_rm, self.wh_wip, qty=10.0, rate=20.0)

        nc = self._create_nc("Open")
        draft_res = create_rework_work_order(
            company=ACCT_TEST_COMPANY,
            rework_scope="Finished Good",
            rework_reason="Quality Defect / Repair",
            non_conformance=nc,
            qty=2.0,
            item_code=self.plain_fg_item,
            source_warehouse=self.wh_quarantine,
            fg_warehouse=self.wh_fg,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 4.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )
        wo = frappe.get_doc("Work Order", draft_res["name"])
        extra_row = next(
            d for d in wo.required_items if cint(d.custom_is_rework_base_item) == 0
        )
        set_work_order_item_alternative(wo.name, extra_row.name, alt_rm)
        wo.reload()
        wo.submit()

        # Partial confirmation (1 of 2): must issue 2.0 alt_rm and retain consumed_qty == 2.0
        res1 = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 1.0,
                "is_final_confirmation": 0,
            }
        )
        self.assertTrue(res1.get("success"))
        issue1_doc = frappe.get_doc("Stock Entry", res1["issue_stock_entry"])
        self.assertEqual(issue1_doc.items[0].item_code, alt_rm)
        self.assertAlmostEqual(flt(issue1_doc.items[0].qty), 2.0, places=4)

        wo.reload()
        extra_after_1 = next(d for d in wo.required_items if d.name == extra_row.name)
        self.assertEqual(extra_after_1.custom_original_item, self.extra_rm_a)
        self.assertAlmostEqual(flt(extra_after_1.consumed_qty), 2.0, places=4)

        # Final confirmation (remaining 1 of 2): must issue ONLY remaining 2.0 (not re-issue 4.0)
        res2 = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 1.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res2.get("success"))
        issue2_doc = frappe.get_doc("Stock Entry", res2["issue_stock_entry"])
        self.assertAlmostEqual(flt(issue2_doc.items[0].qty), 2.0, places=4)

        wo.reload()
        extra_after_2 = next(d for d in wo.required_items if d.name == extra_row.name)
        self.assertAlmostEqual(flt(extra_after_2.consumed_qty), 4.0, places=4)

        # Cancelling 2nd confirmation via CORS leaves 1st confirmation's consumed_qty == 2.0 intact
        ReversalService.cancel_confirmation(res2["confirmation"], user="Administrator")
        wo.reload()
        extra_after_cancel = next(
            d for d in wo.required_items if d.name == extra_row.name
        )
        self.assertAlmostEqual(flt(extra_after_cancel.consumed_qty), 2.0, places=4)

    def test_manual_fifo_split_raises_when_batch_stock_insufficient(self):
        """Manual FIFO split fallback throws ValidationError instead of silently under-consuming."""
        batch_1 = f"BATCH-SHORT1-{self._tag}"
        batch_2 = f"BATCH-SHORT2-{self._tag}"
        batch_3 = f"BATCH-SHORT3-{self._tag}"
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            qty=2.0,
            rate=100.0,
            batch_no=batch_1,
            posting_date=add_days(nowdate(), -3),
        )
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            qty=1.0,
            rate=120.0,
            batch_no=batch_2,
            posting_date=add_days(nowdate(), -2),
        )
        self._receive_stock(
            self.batch_fg_item,
            self.wh_quarantine,
            qty=2.0,
            rate=130.0,
            batch_no=batch_3,
            posting_date=add_days(nowdate(), -1),
        )
        # Force manual FIFO split path in _build_outward_item_rows
        frappe.db.set_single_value(
            "Stock Settings", "auto_create_serial_and_batch_bundle_for_outward", 0
        )

        wo = self._submit_rework_wo(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=5.0,
            item_code=self.batch_fg_item,
            source_warehouse=self.wh_quarantine,
            fg_warehouse=self.wh_fg,
            extra_items=[],
        )

        # Consume batch_3 elsewhere after WO submission so available batches (3.0) < WO qty (5.0)
        issue_se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Issue",
                "purpose": "Material Issue",
                "company": ACCT_TEST_COMPANY,
                "posting_date": nowdate(),
                "from_warehouse": self.wh_quarantine,
                "items": [
                    {
                        "item_code": self.batch_fg_item,
                        "s_warehouse": self.wh_quarantine,
                        "qty": 2.0,
                        "uom": "Nos",
                        "stock_uom": "Nos",
                        "conversion_factor": 1.0,
                        "batch_no": batch_3,
                        "use_serial_batch_fields": 1,
                        "expense_account": self.stock_adj_account,
                        "cost_center": self.cost_center,
                    }
                ],
            }
        )
        issue_se.insert(ignore_permissions=True)
        issue_se.submit()

        with self.assertRaises(frappe.ValidationError):
            ConfirmationService.confirm_operation(
                {
                    "work_order": wo.name,
                    "operation": REWORK_OPERATION,
                    "yield_qty": 5.0,
                    "is_final_confirmation": 1,
                }
            )

        self.assertEqual(
            frappe.db.count(
                "Stock Entry",
                {"work_order": wo.name, "docstatus": 1},
            ),
            0,
        )
        self.assertEqual(
            frappe.db.count(
                "KTA Production Confirmation",
                {"work_order": wo.name, "docstatus": 1},
            ),
            0,
        )

    def test_in_process_rework_releases_and_restores_reserved_qty_for_production(self):
        """Bin.reserved_qty_for_production tracks partial issue, clears on short-close Completed, and restores on CORS cancel."""
        self._receive_stock(self.extra_rm_a, self.wh_wip, qty=10.0, rate=20.0)
        parent_wo = self._create_standard_parent_wo(self.plain_fg_item, qty=10.0)
        nc = self._create_nc("Open")

        wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc,
            qty=5.0,
            operations=[
                {"operation": REWORK_OPERATION, "sequence_id": 1},
                {"operation": self.bom_op2, "sequence_id": 2},
            ],
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 5.0,
                    "operation": REWORK_OPERATION,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )

        def get_reserved() -> float:
            return flt(
                frappe.db.get_value(
                    "Bin",
                    {"item_code": self.extra_rm_a, "warehouse": self.wh_wip},
                    "reserved_qty_for_production",
                )
                or 0.0
            )

        # 1. On submit of In-Process (WIP) Rework WO (skip_transfer=1): full required_qty reserved
        self.assertAlmostEqual(get_reserved(), 5.0, places=4)

        # 2. Partial Op1 issue (2 of 5): reserved_qty_for_production decreases proportionally to 3.0
        res_op1 = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 0,
            }
        )
        self.assertTrue(res_op1.get("success"))
        self.assertAlmostEqual(get_reserved(), 3.0, places=4)

        # 3. Short-close final Op2 (labor-only milestone, yield=2 < WO qty=5 -> status='Completed'): clears to 0.0
        res_op2 = ConfirmationService.confirm_operation(
            {
                "work_order": wo.name,
                "operation": self.bom_op2,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )
        self.assertTrue(res_op2.get("success"))
        wo.reload()
        self.assertEqual(wo.status, "Completed")
        self.assertAlmostEqual(get_reserved(), 0.0, places=4)

        # 4. CORS cancel Op2 (reopens WO -> In Process): restores unconsumed reservation 3.0
        ReversalService.cancel_confirmation(
            res_op2["confirmation"], user="Administrator"
        )
        wo.reload()
        self.assertEqual(wo.status, "In Process")
        self.assertAlmostEqual(get_reserved(), 3.0, places=4)

        # 5. CORS cancel Op1 (cancels Rework Material Issue -> Not Started): restores full 5.0
        ReversalService.cancel_confirmation(
            res_op1["confirmation"], user="Administrator"
        )
        wo.reload()
        self.assertEqual(wo.status, "Not Started")
        self.assertAlmostEqual(get_reserved(), 5.0, places=4)
