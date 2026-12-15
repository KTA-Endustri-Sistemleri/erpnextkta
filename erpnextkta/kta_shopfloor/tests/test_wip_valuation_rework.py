# Copyright (c) 2026, KTA and Contributors
# See license.txt

import frappe
from frappe.utils import add_days, cint, flt, nowdate
from frappe.utils.xlsxutils import make_xlsx

from erpnextkta.kta_shopfloor.api import get_wip_valuation_report
from erpnextkta.kta_shopfloor.services.confirmation_service import ConfirmationService
from erpnextkta.kta_shopfloor.services.reversal_service import ReversalService
from erpnextkta.kta_shopfloor.services.rework_service import create_rework_work_order
from erpnextkta.kta_shopfloor.services.wip_valuation_service import (
    _build_flat_2d_xlsx_payload,
    get_columns,
    get_flat_2d_columns,
)
from erpnextkta.kta_shopfloor.services.wip_valuation_service import (
    execute as execute_wip_report,
)
from erpnextkta.overrides.company_wip_validation import (
    ensure_journal_entry_work_order_field,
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

WIP_REWORK_COMPANY = "_Test WIP Rework Rep Co"
WIP_REWORK_ABBR = "TWRR"


class TestWIPValuationRework(KTABaseTestCase):
    """Integration tests for KTA WIP Valuation Report rework visibility, filtering, and issue expense."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        if not frappe.db.has_column("Company", "custom_wip_consumption_account"):
            ensure_company_wip_field()
        if not frappe.db.has_column("Journal Entry Account", "custom_work_order"):
            ensure_journal_entry_work_order_field()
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
        if not frappe.db.exists("Company", WIP_REWORK_COMPANY):
            frappe.get_doc(
                {
                    "doctype": "Company",
                    "company_name": WIP_REWORK_COMPANY,
                    "abbr": WIP_REWORK_ABBR,
                    "default_currency": "TRY",
                    "country": "Turkey",
                    "create_chart_of_accounts_based_on": "Standard Template",
                    "chart_of_accounts": "Standard",
                }
            ).insert(ignore_permissions=True)

        setup_test_fiscal_years(WIP_REWORK_COMPANY)

        cls.cost_center = cls._ensure_cost_center()
        assets_root = cls._ensure_root_account("Application of Funds (Assets)", "Asset")
        expenses_root = cls._ensure_root_account("Expenses", "Expense")

        cls.rm_stock_account = cls._ensure_account(
            "150.01.004 - Test WIP Rwk RM Stock",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="150.01.004",
        )
        cls.fg_stock_account = cls._ensure_account(
            "152.01 - Test WIP Rwk FG Stock",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="152.01",
        )
        cls.quarantine_stock_account = cls._ensure_account(
            "152.02 - Test WIP Rwk Quarantine Stock",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="152.02",
        )
        cls.wip_group_account = cls._ensure_account(
            "151.01 - Test WIP Rwk Group",
            parent_account=assets_root,
            root_type="Asset",
            account_type="",
            is_group=1,
            account_number="151.01",
        )
        cls.wip_consumption_account = cls._ensure_account(
            "151.01.002 - Test WIP Rwk Consumption",
            parent_account=cls.wip_group_account,
            root_type="Asset",
            account_type="",
            is_group=0,
            account_number="151.01.002",
        )
        cls.stock_adj_account = cls._ensure_account(
            "710.20 - Test WIP Rwk Stock Adj",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="Stock Adjustment",
            is_group=0,
            account_number="710.20",
        )
        cls.rework_expense_account = cls._ensure_account(
            "710.97 - Test WIP Rwk Quality Expense",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.97",
        )
        cls.rework_shortage_account = cls._ensure_account(
            "710.98 - Test WIP Rwk Shortage Expense",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.98",
        )

        frappe.db.set_value(
            "Company",
            WIP_REWORK_COMPANY,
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

        cls.wh_group = cls._ensure_warehouse("_Test WIP Rwk Group", is_group=1)
        cls.wh_quarantine = cls._ensure_warehouse(
            "190-01 Test WIP Rwk",
            parent=cls.wh_group,
            account=cls.quarantine_stock_account,
        )
        cls.wh_fg = cls._ensure_warehouse(
            "170-1 Test WIP Rwk FG",
            parent=cls.wh_group,
            account=cls.fg_stock_account,
        )
        cls.wh_wip = cls._ensure_warehouse(
            "_Test WIP Rwk Floor",
            parent=cls.wh_group,
            account=cls.rm_stock_account,
        )

    @classmethod
    def _ensure_cost_center(cls) -> str:
        cc_name = f"Main - {WIP_REWORK_ABBR}"
        if frappe.db.exists("Cost Center", cc_name):
            return cc_name
        root_cc = frappe.db.get_value(
            "Cost Center",
            {"company": WIP_REWORK_COMPANY, "is_group": 1},
            "name",
        )
        if not root_cc:
            root_doc = frappe.get_doc(
                {
                    "doctype": "Cost Center",
                    "cost_center_name": WIP_REWORK_COMPANY,
                    "company": WIP_REWORK_COMPANY,
                    "is_group": 1,
                }
            )
            root_doc.insert(ignore_permissions=True)
            root_cc = root_doc.name

        cc_doc = frappe.get_doc(
            {
                "doctype": "Cost Center",
                "cost_center_name": "Main",
                "company": WIP_REWORK_COMPANY,
                "parent_cost_center": root_cc,
                "is_group": 0,
            }
        )
        cc_doc.insert(ignore_permissions=True)
        return cc_doc.name

    @classmethod
    def _ensure_root_account(cls, fallback_name: str, root_type: str) -> str:
        fullname = f"{fallback_name} - {WIP_REWORK_ABBR}"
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
            (WIP_REWORK_COMPANY, root_type),
            pluck=True,
        )
        if rows:
            return rows[0]

        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": WIP_REWORK_COMPANY,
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
            {"company": WIP_REWORK_COMPANY, "account_number": account_number},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": WIP_REWORK_COMPANY,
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
        fullname = f"{warehouse_name} - {WIP_REWORK_ABBR}"
        if not frappe.db.exists("Warehouse", fullname):
            payload = {
                "doctype": "Warehouse",
                "warehouse_name": warehouse_name,
                "company": WIP_REWORK_COMPANY,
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
        cls.ws_bom = "_Test WIP Rwk Workstation"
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

        cls.bom_op1 = "OP10 Test WIP Rwk"
        cls.bom_op2 = "OP20 Final Test WIP Rwk"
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
        cls.item_group = create_test_item_group("_Test WIP Rwk Item Group")

    @classmethod
    def _setup_quality_procedure(cls):
        proc_name = "_Test WIP Rwk Quality Procedure"
        if not frappe.db.exists("Quality Procedure", proc_name):
            frappe.get_doc(
                {
                    "doctype": "Quality Procedure",
                    "quality_procedure_name": proc_name,
                }
            ).insert(ignore_permissions=True)
        cls.quality_procedure = proc_name

    def _ensure_item(
        cls_or_self,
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
                "item_group": cls_or_self.item_group,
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
        return item_code

    def _ensure_bom(self, fg_item: str, raw_item: str) -> str:
        bom = frappe.new_doc("BOM")
        bom.item = fg_item
        bom.quantity = 1
        bom.company = WIP_REWORK_COMPANY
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
                "operation": self.bom_op1,
                "workstation": self.ws_bom,
                "time_in_mins": 15,
                "hour_rate": 0,
                "sequence_id": 1,
            },
        )
        bom.append(
            "operations",
            {
                "operation": self.bom_op2,
                "workstation": self.ws_bom,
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
                "operation": self.bom_op1,
                "source_warehouse": self.wh_wip,
            },
        )
        bom.flags.ignore_mandatory = True
        bom.insert(ignore_permissions=True)
        bom.submit()
        return bom.name

    def setUp(self):
        super().setUp()
        self._cleanup_company_transactions()
        self._tag = frappe.generate_hash(length=6)
        self._prev_default_company = frappe.db.get_default("company")
        frappe.db.set_default("company", WIP_REWORK_COMPANY)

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

        self.fg_item = self._ensure_item(f"_TEST-WRR-FG-{self._tag}")
        self.bom_rm = self._ensure_item(f"_TEST-WRR-RM-{self._tag}")
        self.extra_rm_a = self._ensure_item(f"_TEST-WRR-EXA-{self._tag}")
        self.extra_rm_b = self._ensure_item(f"_TEST-WRR-EXB-{self._tag}")
        self.fg_bom = self._ensure_bom(self.fg_item, self.bom_rm)

    def tearDown(self):
        self._cleanup_company_transactions()
        frappe.db.set_single_value("Manufacturing Settings", self._prev_mfg_settings)
        frappe.db.set_single_value("Stock Settings", self._prev_stock_settings)
        if self._prev_default_company:
            frappe.db.set_default("company", self._prev_default_company)
        else:
            frappe.defaults.clear_default("company", parent="__default")
        super().tearDown()

    def _cleanup_company_transactions(self):
        """Remove committed test transactions for the isolated test company."""
        for child_dt, parent_dt in (
            ("Stock Entry Detail", "Stock Entry"),
            ("Journal Entry Account", "Journal Entry"),
            ("Work Order Operation", "Work Order"),
            ("Work Order Item", "Work Order"),
            ("BOM Operation", "BOM"),
            ("BOM Item", "BOM"),
            ("Serial and Batch Entry", "Serial and Batch Bundle"),
        ):
            frappe.db.sql(
                f"""
                DELETE child FROM `tab{child_dt}` child
                INNER JOIN `tab{parent_dt}` parent ON parent.name = child.parent
                WHERE parent.company = %s
                """,
                (WIP_REWORK_COMPANY,),
            )

        frappe.db.sql(
            """
            DELETE kpc FROM `tabKTA Production Confirmation` kpc
            INNER JOIN `tabWork Order` wo ON wo.name = kpc.work_order
            WHERE wo.company = %s
            """,
            (WIP_REWORK_COMPANY,),
        )

        for dt in (
            "GL Entry",
            "Stock Ledger Entry",
            "Serial and Batch Bundle",
            "Stock Entry",
            "Journal Entry",
            "Job Card",
            "Work Order",
            "BOM",
        ):
            frappe.db.delete(dt, {"company": WIP_REWORK_COMPANY})

        frappe.db.delete(
            "Bin",
            {
                "warehouse": [
                    "in",
                    [self.wh_quarantine, self.wh_fg, self.wh_wip],
                ]
            },
        )
        frappe.db.delete("Non Conformance", {"procedure": self.quality_procedure})
        frappe.db.commit()

    def _create_nc(self, status: str = "Open") -> str:
        nc = frappe.get_doc(
            {
                "doctype": "Non Conformance",
                "subject": f"_Test WIP Rwk NC {self._tag}",
                "procedure": self.quality_procedure,
                "status": status,
            }
        )
        nc.insert(ignore_permissions=True)
        return nc.name

    def _receive_stock(
        self,
        item_code: str,
        warehouse: str,
        qty: float,
        rate: float,
        posting_date: str | None = None,
    ):
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": WIP_REWORK_COMPANY,
                "posting_date": posting_date or add_days(nowdate(), -5),
                "posting_time": "10:00:00",
                "set_posting_time": 1,
                "to_warehouse": warehouse,
                "items": [
                    {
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
                ],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _create_standard_parent_wo(self, qty: float = 5.0):
        wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "production_item": self.fg_item,
                "bom_no": self.fg_bom,
                "qty": qty,
                "company": WIP_REWORK_COMPANY,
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
        res = create_rework_work_order(company=WIP_REWORK_COMPANY, **kwargs)
        wo = frappe.get_doc("Work Order", res["name"])
        wo.submit()
        return wo

    def _seed_all_rework_scenarios(self):
        self._receive_stock(self.bom_rm, self.wh_wip, qty=20.0, rate=10.0)
        self._receive_stock(self.fg_item, self.wh_quarantine, qty=10.0, rate=100.0)
        self._receive_stock(self.extra_rm_a, self.wh_wip, qty=20.0, rate=25.0)
        self._receive_stock(self.extra_rm_b, self.wh_wip, qty=10.0, rate=40.0)

        # 1. Standard parent WO: op10 confirmed -> 50.0 in 151.01.002 WIP (remains In Process)
        parent_wo = self._create_standard_parent_wo(qty=5.0)
        ConfirmationService.confirm_operation(
            {
                "work_order": parent_wo.name,
                "operation": self.bom_op1,
                "yield_qty": 5.0,
                "is_final_confirmation": 0,
            }
        )

        # 2. Finished Good x Quality Defect (completed -> 0.00 WIP balance, 100.00 rework_issue_cost)
        nc_fg = self._create_nc("Open")
        fg_qd_wo = self._submit_rework_wo(
            rework_scope="Finished Good",
            rework_reason="Quality Defect / Repair",
            non_conformance=nc_fg,
            qty=2.0,
            item_code=self.fg_item,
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
        ConfirmationService.confirm_operation(
            {
                "work_order": fg_qd_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )

        # 3. Finished Good x Customer / ECO (multi-op partial -> 250.00 open in 151.01.002 WIP, 0.00 issue cost)
        fg_eco_wo = self._submit_rework_wo(
            rework_scope="Finished Good",
            rework_reason="Customer / ECO Revision",
            qty=2.0,
            item_code=self.fg_item,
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
                }
            ],
        )
        ConfirmationService.confirm_operation(
            {
                "work_order": fg_eco_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 0,
            }
        )

        # 4. In-Process (WIP) x Quality Defect (0 WIP, 75.00 rework_issue_cost in 710.97)
        nc_wip = self._create_nc("Open")
        wip_qd_wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc_wip,
            qty=2.0,
            extra_items=[
                {
                    "item_code": self.extra_rm_a,
                    "qty": 3.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )
        res_wip_qd = ConfirmationService.confirm_operation(
            {
                "work_order": wip_qd_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 2.0,
                "is_final_confirmation": 1,
            }
        )

        # 5. In-Process (WIP) x Operational Shortage (0 WIP, 80.00 rework_issue_cost in 710.98)
        wip_short_wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=1.0,
            extra_items=[
                {
                    "item_code": self.extra_rm_b,
                    "qty": 2.0,
                    "source_warehouse": self.wh_wip,
                }
            ],
        )
        ConfirmationService.confirm_operation(
            {
                "work_order": wip_short_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 1.0,
                "is_final_confirmation": 1,
            }
        )

        # 6. In-Process (WIP) Labor-Only (0 Stock Entries, 0 WIP, 0 issue cost)
        wip_labor_wo = self._submit_rework_wo(
            rework_scope="In-Process (WIP)",
            rework_reason="Quality Defect / Repair",
            parent_work_order=parent_wo.name,
            non_conformance=nc_wip,
            qty=1.0,
            extra_items=[],
        )
        ConfirmationService.confirm_operation(
            {
                "work_order": wip_labor_wo.name,
                "operation": REWORK_OPERATION,
                "yield_qty": 1.0,
                "is_final_confirmation": 1,
            }
        )

        return {
            "parent_wo": parent_wo,
            "fg_qd_wo": fg_qd_wo,
            "fg_eco_wo": fg_eco_wo,
            "wip_qd_wo": wip_qd_wo,
            "wip_qd_conf": res_wip_qd["confirmation"],
            "wip_short_wo": wip_short_wo,
            "wip_labor_wo": wip_labor_wo,
            "nc_fg": nc_fg,
            "nc_wip": nc_wip,
        }

    def test_rework_columns_exposed_in_tree_and_flat_2d_views(self):
        """Both Tree View and Flat 2D (Pivot) expose all 6 rework columns."""
        expected_rework_cols = {
            "is_rework",
            "rework_scope",
            "rework_reason",
            "parent_work_order",
            "non_conformance",
            "rework_issue_cost",
        }
        tree_cols = {c["fieldname"] for c in get_columns()}
        flat_cols = {c["fieldname"] for c in get_flat_2d_columns()}
        self.assertTrue(expected_rework_cols.issubset(tree_cols))
        self.assertTrue(expected_rework_cols.issubset(flat_cols))

        cols_exec_tree, _, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "view_mode": "Tree View",
            }
        )
        cols_exec_flat, _, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "view_mode": "Flat 2D (Pivot)",
            }
        )
        self.assertTrue(
            expected_rework_cols.issubset({c["fieldname"] for c in cols_exec_tree})
        )
        self.assertTrue(
            expected_rework_cols.issubset({c["fieldname"] for c in cols_exec_flat})
        )

    def test_wip_valuation_exposes_rework_badges_parent_wo_and_issue_expense(self):
        """All 4 rework scenarios + labor-only appear with exact rework metadata and untouched 151 WIP math."""
        ctx = self._seed_all_rework_scenarios()

        _, rows, _, _, summary, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "show_consumption_details": 0,
            }
        )
        l0_by_wo = {
            r["work_order"]: r for r in rows if r.get("row_type") == "work_order"
        }
        total_row = rows[-1]
        self.assertEqual(total_row["row_type"], "total")

        expected_wos = {
            ctx["parent_wo"].name,
            ctx["fg_qd_wo"].name,
            ctx["fg_eco_wo"].name,
            ctx["wip_qd_wo"].name,
            ctx["wip_short_wo"].name,
            ctx["wip_labor_wo"].name,
        }
        self.assertEqual(set(l0_by_wo.keys()), expected_wos)

        # Standard parent WO
        p_row = l0_by_wo[ctx["parent_wo"].name]
        self.assertEqual(cint(p_row["is_rework"]), 0)
        self.assertFalse(p_row.get("rework_scope"))
        self.assertFalse(p_row.get("rework_reason"))
        self.assertFalse(p_row.get("parent_work_order"))
        self.assertFalse(p_row.get("non_conformance"))
        self.assertEqual(flt(p_row["rework_issue_cost"], 2), 0.0)
        self.assertEqual(flt(p_row["consumed_value"], 2), 50.0)
        self.assertEqual(flt(p_row["wip_balance"], 2), 50.0)

        # Finished Good x Quality Defect
        fg_qd = l0_by_wo[ctx["fg_qd_wo"].name]
        self.assertEqual(cint(fg_qd["is_rework"]), 1)
        self.assertEqual(fg_qd["rework_scope"], "Finished Good")
        self.assertEqual(fg_qd["rework_reason"], "Quality Defect / Repair")
        self.assertFalse(fg_qd.get("parent_work_order"))
        self.assertEqual(fg_qd["non_conformance"], ctx["nc_fg"])
        self.assertEqual(flt(fg_qd["consumed_value"], 2), 200.0)
        self.assertEqual(flt(fg_qd["fg_transferred_value"], 2), 200.0)
        self.assertEqual(flt(fg_qd["wip_balance"], 2), 0.0)
        self.assertEqual(flt(fg_qd["wip_in_wip_account"], 2), 0.0)
        self.assertEqual(flt(fg_qd["rework_issue_cost"], 2), 100.0)

        # Finished Good x Customer / ECO
        fg_eco = l0_by_wo[ctx["fg_eco_wo"].name]
        self.assertEqual(cint(fg_eco["is_rework"]), 1)
        self.assertEqual(fg_eco["rework_scope"], "Finished Good")
        self.assertEqual(fg_eco["rework_reason"], "Customer / ECO Revision")
        self.assertEqual(flt(fg_eco["consumed_value"], 2), 250.0)
        self.assertEqual(flt(fg_eco["wip_balance"], 2), 250.0)
        self.assertEqual(flt(fg_eco["wip_in_wip_account"], 2), 250.0)
        self.assertEqual(flt(fg_eco["rework_issue_cost"], 2), 0.0)

        # In-Process (WIP) x Quality Defect
        wip_qd = l0_by_wo[ctx["wip_qd_wo"].name]
        self.assertEqual(cint(wip_qd["is_rework"]), 1)
        self.assertEqual(wip_qd["rework_scope"], "In-Process (WIP)")
        self.assertEqual(wip_qd["rework_reason"], "Quality Defect / Repair")
        self.assertEqual(wip_qd["parent_work_order"], ctx["parent_wo"].name)
        self.assertEqual(wip_qd["non_conformance"], ctx["nc_wip"])
        self.assertEqual(flt(wip_qd["consumed_value"], 2), 0.0)
        self.assertEqual(flt(wip_qd["fg_transferred_value"], 2), 0.0)
        self.assertEqual(flt(wip_qd["wip_balance"], 2), 0.0)
        self.assertEqual(flt(wip_qd["wip_in_wip_account"], 2), 0.0)
        self.assertEqual(flt(wip_qd["rework_issue_cost"], 2), 75.0)

        # In-Process (WIP) x Operational Shortage
        wip_short = l0_by_wo[ctx["wip_short_wo"].name]
        self.assertEqual(cint(wip_short["is_rework"]), 1)
        self.assertEqual(wip_short["rework_scope"], "In-Process (WIP)")
        self.assertEqual(
            wip_short["rework_reason"], "Operational Shortage / Missing Component"
        )
        self.assertEqual(wip_short["parent_work_order"], ctx["parent_wo"].name)
        self.assertFalse(wip_short.get("non_conformance"))
        self.assertEqual(flt(wip_short["consumed_value"], 2), 0.0)
        self.assertEqual(flt(wip_short["wip_balance"], 2), 0.0)
        self.assertEqual(flt(wip_short["rework_issue_cost"], 2), 80.0)

        # In-Process (WIP) Labor-Only
        wip_labor = l0_by_wo[ctx["wip_labor_wo"].name]
        self.assertEqual(cint(wip_labor["is_rework"]), 1)
        self.assertEqual(wip_labor["rework_scope"], "In-Process (WIP)")
        self.assertEqual(wip_labor["parent_work_order"], ctx["parent_wo"].name)
        self.assertEqual(flt(wip_labor["consumed_value"], 2), 0.0)
        self.assertEqual(flt(wip_labor["wip_balance"], 2), 0.0)
        self.assertEqual(flt(wip_labor["rework_issue_cost"], 2), 0.0)

        # Totals & 151 KPI summary remain strictly GL-reconciled (50 + 250 = 300 open WIP; 100 + 75 + 80 = 255 issue cost)
        self.assertEqual(flt(total_row["wip_balance"], 2), 300.0)
        self.assertEqual(flt(total_row["rework_issue_cost"], 2), 255.0)
        self.assertEqual(
            [s["key"] for s in summary],
            [
                "total_open_wip",
                "wip_account",
                "adjustment_account",
                "stopped_count",
                "stopped_value",
            ],
        )
        summary_map = {s["key"]: s for s in summary}
        self.assertEqual(flt(summary_map["total_open_wip"]["value"], 2), 300.0)
        self.assertEqual(flt(summary_map["wip_account"]["value"], 2), 300.0)

    def test_rework_filter_and_open_wip_lifecycle(self):
        """rework_filter isolates Standard/Rework/All and only_open_wip respects parent open WIP lifecycle."""
        ctx = self._seed_all_rework_scenarios()

        # 1. Invalid rework_filter throws ValidationError
        with self.assertRaises(frappe.ValidationError):
            execute_wip_report(
                {
                    "company": WIP_REWORK_COMPANY,
                    "as_of_date": nowdate(),
                    "rework_filter": "InvalidFilter",
                }
            )

        # 2. only_open_wip=0 + Standard / Rework / All
        for rf_val in ("All", "all", "", None):
            _, all_rows, _, _, _, _ = execute_wip_report(
                {
                    "company": WIP_REWORK_COMPANY,
                    "as_of_date": nowdate(),
                    "only_open_wip": 0,
                    "show_consumption_details": 0,
                    "rework_filter": rf_val,
                }
            )
            all_names = {
                r["work_order"] for r in all_rows if r.get("row_type") == "work_order"
            }
            self.assertEqual(len(all_names), 6)

        _, std_rows, _, _, std_summary, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "show_consumption_details": 0,
                "rework_filter": "Standard",
            }
        )
        std_names = {
            r["work_order"] for r in std_rows if r.get("row_type") == "work_order"
        }
        self.assertEqual(std_names, {ctx["parent_wo"].name})
        self.assertEqual(
            flt(
                {s["key"]: s for s in std_summary}["total_open_wip"]["value"],
                2,
            ),
            50.0,
        )

        _, rwk_rows, _, _, rwk_summary, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "show_consumption_details": 0,
                "rework_filter": "Rework",
            }
        )
        rwk_names = {
            r["work_order"] for r in rwk_rows if r.get("row_type") == "work_order"
        }
        self.assertEqual(
            rwk_names,
            {
                ctx["fg_qd_wo"].name,
                ctx["fg_eco_wo"].name,
                ctx["wip_qd_wo"].name,
                ctx["wip_short_wo"].name,
                ctx["wip_labor_wo"].name,
            },
        )
        self.assertEqual(
            flt(
                {s["key"]: s for s in rwk_summary}["total_open_wip"]["value"],
                2,
            ),
            250.0,
        )

        # 3. only_open_wip=1 while parent_wo is open: keeps open WIP + active/open-parent In-Process WOs, hides closed FG QD
        _, open_rows, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 1,
                "show_consumption_details": 0,
                "rework_filter": "All",
            }
        )
        open_names = {
            r["work_order"] for r in open_rows if r.get("row_type") == "work_order"
        }
        self.assertIn(ctx["parent_wo"].name, open_names)
        self.assertIn(ctx["fg_eco_wo"].name, open_names)
        self.assertIn(ctx["wip_qd_wo"].name, open_names)
        self.assertIn(ctx["wip_short_wo"].name, open_names)
        self.assertNotIn(ctx["fg_qd_wo"].name, open_names)

        # Also check rework_filter="Rework" with only_open_wip=1 returns In-Process WOs while parent is open
        _, open_rwk_rows, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 1,
                "show_consumption_details": 0,
                "rework_filter": "Rework",
            }
        )
        open_rwk_names = {
            r["work_order"] for r in open_rwk_rows if r.get("row_type") == "work_order"
        }
        self.assertIn(ctx["wip_qd_wo"].name, open_rwk_names)
        self.assertIn(ctx["fg_eco_wo"].name, open_rwk_names)
        self.assertNotIn(ctx["fg_qd_wo"].name, open_rwk_names)

        # 4. Complete parent_wo -> now parent_wo + its completed In-Process WOs close out under only_open_wip=1
        ConfirmationService.confirm_operation(
            {
                "work_order": ctx["parent_wo"].name,
                "operation": self.bom_op2,
                "yield_qty": 5.0,
                "is_final_confirmation": 1,
            }
        )
        _, after_close_open, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 1,
                "show_consumption_details": 0,
            }
        )
        after_close_names = {
            r["work_order"]
            for r in after_close_open
            if r.get("row_type") == "work_order"
        }
        self.assertEqual(after_close_names, {ctx["fg_eco_wo"].name})

    def test_rework_tree_breakdown_flat_2d_excel_search_cutoff_and_cors(self):
        """Tree breakdown, Flat 2D, XLSX export, search, as_of_date cutoff, and CORS reversal work cleanly for rework."""
        ctx = self._seed_all_rework_scenarios()

        # 1. Tree View 3-level reconciliation for Finished Good x Quality Defect & In-Process x Quality Defect
        _, tree_rows, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "show_consumption_details": 1,
                "rework_filter": "Rework",
            }
        )

        # Finished Good x Quality Defect breakdown
        fg_l0 = next(
            r
            for r in tree_rows
            if r.get("row_type") == "work_order"
            and r["work_order"] == ctx["fg_qd_wo"].name
        )
        fg_l1 = [
            r
            for r in tree_rows
            if r.get("row_type") == "operation"
            and r.get("work_order_ref") == ctx["fg_qd_wo"].name
        ]
        fg_l2 = [
            r
            for r in tree_rows
            if r.get("row_type") == "material"
            and r.get("work_order_ref") == ctx["fg_qd_wo"].name
        ]
        self.assertEqual(len(fg_l1), 1)
        self.assertEqual(len(fg_l2), 2)
        self.assertEqual(flt(fg_l1[0]["consumed_value"], 2), 200.0)
        self.assertEqual(flt(fg_l1[0]["rework_issue_cost"], 2), 100.0)
        self.assertEqual(flt(fg_l1[0]["wip_balance"], 2), 0.0)

        fg_l2_by_item = {r["material_item"]: r for r in fg_l2}
        self.assertEqual(flt(fg_l2_by_item[self.fg_item]["consumed_value"], 2), 200.0)
        self.assertEqual(flt(fg_l2_by_item[self.fg_item]["rework_issue_cost"], 2), 0.0)
        self.assertEqual(flt(fg_l2_by_item[self.extra_rm_a]["consumed_qty"], 4), 4.0)
        self.assertEqual(flt(fg_l2_by_item[self.extra_rm_a]["consumed_value"], 2), 0.0)
        self.assertEqual(
            flt(fg_l2_by_item[self.extra_rm_a]["rework_issue_cost"], 2), 100.0
        )
        self.assertEqual(flt(fg_l2_by_item[self.extra_rm_a]["wip_qty"], 4), 0.0)
        self.assertEqual(flt(fg_l2_by_item[self.extra_rm_a]["wip_balance"], 2), 0.0)
        self.assertEqual(flt(fg_l2_by_item[self.extra_rm_a]["unit_rate"], 4), 25.0)
        self.assertEqual(
            flt(sum(flt(r["consumed_value"]) for r in fg_l2), 2),
            flt(fg_l0["consumed_value"], 2),
        )
        self.assertEqual(
            flt(sum(flt(r["rework_issue_cost"]) for r in fg_l2), 2),
            flt(fg_l0["rework_issue_cost"], 2),
        )

        # In-Process x Quality Defect breakdown (0 WIP, 75 issue cost, op confirmed_qty=2.0, wip_qty=0.0)
        wip_l1 = [
            r
            for r in tree_rows
            if r.get("row_type") == "operation"
            and r.get("work_order_ref") == ctx["wip_qd_wo"].name
        ]
        wip_l2 = [
            r
            for r in tree_rows
            if r.get("row_type") == "material"
            and r.get("work_order_ref") == ctx["wip_qd_wo"].name
        ]
        self.assertEqual(len(wip_l1), 1)
        self.assertEqual(flt(wip_l1[0]["produced_qty"], 4), 2.0)
        self.assertEqual(flt(wip_l1[0]["wip_qty"], 4), 0.0)
        self.assertEqual(flt(wip_l1[0]["consumed_value"], 2), 0.0)
        self.assertEqual(flt(wip_l1[0]["rework_issue_cost"], 2), 75.0)
        self.assertEqual(flt(wip_l1[0]["wip_balance"], 2), 0.0)
        self.assertEqual(len(wip_l2), 1)
        self.assertEqual(flt(wip_l2[0]["consumed_qty"], 4), 3.0)
        self.assertEqual(flt(wip_l2[0]["rework_issue_cost"], 2), 75.0)
        self.assertEqual(flt(wip_l2[0]["wip_qty"], 4), 0.0)
        self.assertEqual(flt(wip_l2[0]["wip_balance"], 2), 0.0)

        # 2. Flat 2D (Pivot) + API filter_options + XLSX export
        api_flat = get_wip_valuation_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "view_mode": "Flat 2D (Pivot)",
                "rework_filter": "Rework",
            }
        )
        wo_option_names = {w["name"] for w in api_flat["filter_options"]["work_orders"]}
        self.assertIn(ctx["wip_qd_wo"].name, wo_option_names)
        self.assertIn(ctx["fg_qd_wo"].name, wo_option_names)

        flat_wip_qd = next(
            r for r in api_flat["rows"] if r["work_order"] == ctx["wip_qd_wo"].name
        )
        self.assertEqual(cint(flat_wip_qd["is_rework"]), 1)
        self.assertEqual(flat_wip_qd["rework_scope"], "In-Process (WIP)")
        self.assertEqual(flat_wip_qd["rework_reason"], "Quality Defect / Repair")
        self.assertEqual(flat_wip_qd["parent_work_order"], ctx["parent_wo"].name)
        self.assertEqual(flat_wip_qd["non_conformance"], ctx["nc_wip"])
        self.assertEqual(flt(flat_wip_qd["rework_issue_cost"], 2), 75.0)
        self.assertEqual(flt(flat_wip_qd["raw_material_value"], 2), 75.0)
        self.assertEqual(flt(flat_wip_qd["raw_material_wip_value"], 2), 0.0)
        self.assertEqual(
            flat_wip_qd["consumption_source"], frappe._("Rework Material Issue")
        )

        xlsx_data, col_widths = _build_flat_2d_xlsx_payload(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "rework_filter": "Rework",
            }
        )
        self.assertIn(frappe._("Rework Issue Cost"), xlsx_data[0])
        self.assertIn(frappe._("Parent Work Order"), xlsx_data[0])
        xlsx_bytes = make_xlsx(
            xlsx_data, "KTA WIP Valuation 2D", column_widths=col_widths
        ).getvalue()
        self.assertTrue(xlsx_bytes.startswith(b"PK"))

        # 3. Search matches Non Conformance & Parent Work Order
        res_nc = get_wip_valuation_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "search": ctx["nc_fg"],
            }
        )
        nc_l0 = [
            r["work_order"] for r in res_nc["rows"] if r.get("row_type") == "work_order"
        ]
        self.assertEqual(nc_l0, [ctx["fg_qd_wo"].name])

        res_parent_search = get_wip_valuation_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "search": ctx["parent_wo"].name,
            }
        )
        parent_search_l0 = {
            r["work_order"]
            for r in res_parent_search["rows"]
            if r.get("row_type") == "work_order"
        }
        self.assertEqual(
            parent_search_l0,
            {
                ctx["parent_wo"].name,
                ctx["wip_qd_wo"].name,
                ctx["wip_short_wo"].name,
                ctx["wip_labor_wo"].name,
            },
        )

        res_rm_issue_search = get_wip_valuation_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "show_consumption_details": 0,
                "search": self.extra_rm_b,
            }
        )
        rm_issue_l0 = [
            r["work_order"]
            for r in res_rm_issue_search["rows"]
            if r.get("row_type") == "work_order"
        ]
        self.assertEqual(rm_issue_l0, [ctx["wip_short_wo"].name])

        # 4. as_of_date cutoff before today excludes today's rework postings
        _, past_rows, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": add_days(nowdate(), -1),
                "only_open_wip": 0,
                "rework_filter": "Rework",
            }
        )
        self.assertEqual(past_rows, [])

        # 5. CORS reversal drops rework_issue_cost back to 0.00
        ReversalService.cancel_confirmation(ctx["wip_qd_conf"], user="Administrator")
        _, after_cors_rows, _, _, _, _ = execute_wip_report(
            {
                "company": WIP_REWORK_COMPANY,
                "as_of_date": nowdate(),
                "only_open_wip": 0,
                "show_consumption_details": 0,
                "work_order": ctx["wip_qd_wo"].name,
            }
        )
        cors_l0 = next(r for r in after_cors_rows if r.get("row_type") == "work_order")
        self.assertEqual(flt(cors_l0["rework_issue_cost"], 2), 0.0)
