import frappe
from erpnext.manufacturing.doctype.work_order.work_order import (
    close_work_order,
    stop_unstop,
)
from frappe.utils import flt, nowdate

from erpnextkta.overrides import work_order as work_order_override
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

TEST_COMPANY = "_Test Rework WO Co"
TEST_ABBR = "TRWO"
OTHER_COMPANY = "_Test Rework Other Co"
OTHER_ABBR = "TROC"


class TestReworkWorkOrder(KTABaseTestCase):
    """Tests for KTAWorkOrder rework validation, stock sufficiency, and parent WO lifecycle."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        setup_shopfloor_rework()
        cls._setup_companies_and_accounts()
        cls._setup_warehouses()
        cls._setup_items_and_boms()
        cls._setup_quality_procedure()
        frappe.db.commit()

    @classmethod
    def _setup_companies_and_accounts(cls):
        for comp_name, abbr in (
            (TEST_COMPANY, TEST_ABBR),
            (OTHER_COMPANY, OTHER_ABBR),
        ):
            if not frappe.db.exists("Company", comp_name):
                frappe.get_doc(
                    {
                        "doctype": "Company",
                        "company_name": comp_name,
                        "abbr": abbr,
                        "default_currency": "TRY",
                        "country": "Turkey",
                        "create_chart_of_accounts_based_on": "Standard Template",
                        "chart_of_accounts": "Standard",
                    }
                ).insert(ignore_permissions=True)
            setup_test_fiscal_years(comp_name)
            frappe.db.set_value("Company", comp_name, "enable_perpetual_inventory", 0)

        expenses_root = cls._ensure_root_account(TEST_COMPANY, "Expenses", "Expense")
        cls.rework_expense_account = cls._ensure_account(
            TEST_COMPANY,
            "710.95 - Test Rework WO Expense",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.95",
        )
        cls.rework_shortage_account = cls._ensure_account(
            TEST_COMPANY,
            "710.96 - Test Rework WO Shortage",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.96",
        )

    @classmethod
    def _ensure_root_account(
        cls, company: str, fallback_name: str, root_type: str
    ) -> str:
        existing = frappe.db.get_value(
            "Account",
            {"company": company, "root_type": root_type, "is_group": 1},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": company,
                "account_name": fallback_name,
                "root_type": root_type,
                "is_group": 1,
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _ensure_account(
        cls,
        company: str,
        account_name: str,
        parent_account: str,
        root_type: str,
        account_type: str,
        is_group: int,
        account_number: str,
    ) -> str:
        existing = frappe.db.get_value(
            "Account",
            {"company": company, "account_number": account_number},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": company,
                "account_name": account_name,
                "account_number": account_number,
                "parent_account": parent_account,
                "root_type": root_type,
                "account_type": account_type,
                "is_group": is_group,
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _setup_warehouses(cls):
        cls.wh_group = cls._ensure_warehouse(
            TEST_COMPANY, TEST_ABBR, "_Test Rework Group", is_group=1
        )
        cls.wh_quarantine = cls._ensure_warehouse(
            TEST_COMPANY, TEST_ABBR, "190-01 Test Rework", parent=cls.wh_group
        )
        cls.wh_alt = cls._ensure_warehouse(
            TEST_COMPANY, TEST_ABBR, "_Test Rework Alt", parent=cls.wh_group
        )
        cls.wh_fg = cls._ensure_warehouse(
            TEST_COMPANY, TEST_ABBR, "170-1 Test Rework FG", parent=cls.wh_group
        )
        cls.wh_wip = cls._ensure_warehouse(
            TEST_COMPANY, TEST_ABBR, "_Test Rework WIP", parent=cls.wh_group
        )
        cls.wh_other_company = cls._ensure_warehouse(
            OTHER_COMPANY, OTHER_ABBR, "_Test Other Co WH"
        )

    @classmethod
    def _ensure_warehouse(
        cls,
        company: str,
        abbr: str,
        warehouse_name: str,
        parent: str | None = None,
        is_group: int = 0,
    ) -> str:
        fullname = f"{warehouse_name} - {abbr}"
        if frappe.db.exists("Warehouse", fullname):
            return fullname
        payload = {
            "doctype": "Warehouse",
            "warehouse_name": warehouse_name,
            "company": company,
            "is_group": is_group,
        }
        if parent:
            payload["parent_warehouse"] = parent
        doc = frappe.get_doc(payload)
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _setup_items_and_boms(cls):
        item_group = "_Test Rework WO Group"
        if not frappe.db.exists("Item Group", item_group):
            frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": item_group,
                    "is_group": 0,
                    "parent_item_group": "All Item Groups",
                }
            ).insert(ignore_permissions=True)

        cls.fg_item = cls._ensure_item("_TEST-RWK-FG-01", item_group, has_batch_no=0)
        cls.batch_fg_item = cls._ensure_item(
            "_TEST-RWK-BATCH-FG", item_group, has_batch_no=1
        )
        cls.other_batch_item = cls._ensure_item(
            "_TEST-RWK-OTHER-BATCH", item_group, has_batch_no=1
        )
        cls.bom_raw_item = cls._ensure_item(
            "_TEST-RWK-BOM-RM", item_group, has_batch_no=0
        )
        cls.extra_raw_item = cls._ensure_item(
            "_TEST-RWK-EXTRA-RM", item_group, has_batch_no=0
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
        bom.with_operations = 1
        bom.transfer_material_against = "Work Order"
        bom.append(
            "operations",
            {
                "operation": REWORK_OPERATION,
                "workstation": REWORK_WORKSTATION,
                "time_in_mins": 20,
                "hour_rate": 100,
            },
        )
        bom.append(
            "items",
            {
                "item_code": raw_item,
                "qty": 3,
                "uom": "Nos",
                "stock_uom": "Nos",
                "rate": 10,
                "operation": REWORK_OPERATION,
                "source_warehouse": cls.wh_wip,
            },
        )
        bom.flags.ignore_mandatory = True
        bom.insert(ignore_permissions=True)
        bom.submit()
        return bom.name

    @classmethod
    def _setup_quality_procedure(cls):
        proc_name = "_Test Rework Quality Procedure"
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

    def _create_nc(self, status: str = "Open") -> str:
        nc = frappe.get_doc(
            {
                "doctype": "Non Conformance",
                "subject": f"_Test Rework NC ({status})",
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
        batch_no: str | None = None,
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
            self._ensure_batch(batch_no, item_code)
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

    def _issue_stock(
        self,
        item_code: str,
        warehouse: str,
        qty: float,
        batch_no: str | None = None,
    ):
        row = {
            "item_code": item_code,
            "s_warehouse": warehouse,
            "qty": flt(qty),
            "uom": "Nos",
            "stock_uom": "Nos",
            "conversion_factor": 1.0,
            "basic_rate": 10.0,
        }
        if batch_no:
            row["batch_no"] = batch_no
            row["use_serial_batch_fields"] = 1

        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Issue",
                "purpose": "Material Issue",
                "company": TEST_COMPANY,
                "posting_date": nowdate(),
                "items": [row],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _create_standard_wo(self, qty: float = 10, submit: bool = True):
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
                        "operation": REWORK_OPERATION,
                        "workstation": REWORK_WORKSTATION,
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

    def _make_rework_wo(
        self,
        *,
        scope: str | None = "Finished Good",
        reason: str | None = "Customer / ECO Revision",
        non_conformance: str | None = None,
        parent_work_order: str | None = None,
        source_warehouse: str | None = None,
        source_batch: str | None = None,
        item_code: str | None = None,
        bom_no: str | None = None,
        qty: float = 5,
        required_items: list[dict] | None = None,
        insert: bool = True,
        submit: bool = False,
    ):
        target_item = item_code or self.fg_item
        target_bom = bom_no or (
            self.batch_fg_bom if target_item == self.batch_fg_item else self.fg_bom
        )
        payload = {
            "doctype": "Work Order",
            "naming_series": REWORK_NAMING_SERIES,
            "production_item": target_item,
            "bom_no": target_bom,
            "qty": qty,
            "company": TEST_COMPANY,
            "fg_warehouse": self.wh_fg,
            "skip_transfer": 1,
            "use_multi_level_bom": 0,
            "transfer_material_against": "Work Order",
            "custom_is_rework": 1,
            "custom_rework_scope": scope,
            "custom_rework_reason": reason,
            "custom_non_conformance": non_conformance,
            "custom_parent_work_order": parent_work_order,
            "custom_rework_source_warehouse": source_warehouse,
            "custom_rework_source_batch": source_batch,
            "operations": [
                {
                    "operation": REWORK_OPERATION,
                    "workstation": REWORK_WORKSTATION,
                    "time_in_mins": DEFAULT_REWORK_OPERATION_TIME_MINS,
                    "sequence_id": 1,
                }
            ],
        }
        if required_items is not None:
            payload["required_items"] = required_items

        wo = frappe.get_doc(payload)
        wo.flags.ignore_mandatory = True
        if insert:
            wo.insert(ignore_permissions=True)
        if submit:
            wo.submit()
            wo.reload()
        return wo

    def test_scope_reason_matrix_and_required_fields(self):
        """Enforce Scope x Reason matrix, mandatory NC/parent links, and company rework account config."""
        open_nc = self._create_nc("Open")
        parent_wo = self._create_standard_wo(qty=10, submit=True)
        self._receive_stock(self.fg_item, self.wh_quarantine, 10)

        # 1. Missing scope or reason -> ValidationError
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope=None,
                reason="Customer / ECO Revision",
                source_warehouse=self.wh_quarantine,
            )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason=None,
                source_warehouse=self.wh_quarantine,
            )

        # 2. Disallowed Scope x Reason combinations -> ValidationError
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Customer / ECO Revision",
                parent_work_order=parent_wo.name,
            )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Operational Shortage / Missing Component",
                source_warehouse=self.wh_quarantine,
            )

        # 3. Quality Defect without NC -> ValidationError (both scopes)
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Quality Defect / Repair",
                non_conformance=None,
                source_warehouse=self.wh_quarantine,
            )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Quality Defect / Repair",
                non_conformance=None,
                parent_work_order=parent_wo.name,
            )

        # 4. Finished Good with custom_parent_work_order -> ValidationError
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Customer / ECO Revision",
                parent_work_order=parent_wo.name,
                source_warehouse=self.wh_quarantine,
            )

        # 5. In-Process without custom_parent_work_order or invalid parent states -> ValidationError
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Operational Shortage / Missing Component",
                parent_work_order=None,
            )

        draft_parent = self._create_standard_wo(qty=5, submit=False)
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Operational Shortage / Missing Component",
                parent_work_order=draft_parent.name,
            )

        completed_parent = self._create_standard_wo(qty=5, submit=True)
        frappe.db.set_value("Work Order", completed_parent.name, "status", "Completed")
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Operational Shortage / Missing Component",
                parent_work_order=completed_parent.name,
            )

        # Rework WO cannot be chosen as parent of another Rework WO
        valid_fg_rework = self._make_rework_wo(
            scope="Finished Good",
            reason="Customer / ECO Revision",
            source_warehouse=self.wh_quarantine,
            qty=2,
            submit=True,
        )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Operational Shortage / Missing Component",
                parent_work_order=valid_fg_rework.name,
            )

        # 6. Operational Shortage without NC passes (draft + submit)
        shortage_wo = self._make_rework_wo(
            scope="In-Process (WIP)",
            reason="Operational Shortage / Missing Component",
            non_conformance=None,
            parent_work_order=parent_wo.name,
            qty=3,
            submit=True,
        )
        self.assertEqual(shortage_wo.docstatus, 1)

        # 7. Quality Defect with Open NC passes (both scopes)
        quality_wip_wo = self._make_rework_wo(
            scope="In-Process (WIP)",
            reason="Quality Defect / Repair",
            non_conformance=open_nc,
            parent_work_order=parent_wo.name,
            qty=2,
            submit=True,
        )
        self.assertEqual(quality_wip_wo.docstatus, 1)

        # 8. Missing Company rework expense account must fail loudly at WO creation for Quality/Shortage
        frappe.db.set_value(
            "Company", TEST_COMPANY, "custom_rework_expense_account", ""
        )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Quality Defect / Repair",
                non_conformance=open_nc,
                parent_work_order=parent_wo.name,
            )

        # Operational Shortage uses custom_rework_shortage_account when configured, and fails if both are unset
        shortage_with_dedicated_acc = self._make_rework_wo(
            scope="In-Process (WIP)",
            reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=1,
        )
        self.assertEqual(shortage_with_dedicated_acc.docstatus, 0)

        frappe.db.set_value(
            "Company", TEST_COMPANY, "custom_rework_shortage_account", ""
        )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="In-Process (WIP)",
                reason="Operational Shortage / Missing Component",
                parent_work_order=parent_wo.name,
            )

    def test_non_conformance_must_be_open_on_create_and_submit_only(self):
        """Reject Resolved/Cancelled NC on create/submit, but allow post-submit WO lifecycle updates once NC is Resolved."""
        open_nc = self._create_nc("Open")
        resolved_nc = self._create_nc("Resolved")
        cancelled_nc = self._create_nc("Cancelled")
        self._receive_stock(self.fg_item, self.wh_quarantine, 10)

        # 1. Draft creation with Resolved or Cancelled NC raises ValidationError
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Quality Defect / Repair",
                non_conformance=resolved_nc,
                source_warehouse=self.wh_quarantine,
            )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Customer / ECO Revision",
                non_conformance=cancelled_nc,
                source_warehouse=self.wh_quarantine,
            )

        # 2. Draft created with Open NC, then NC becomes Resolved before save/submit -> raises ValidationError
        wo = self._make_rework_wo(
            scope="Finished Good",
            reason="Quality Defect / Repair",
            non_conformance=open_nc,
            source_warehouse=self.wh_quarantine,
            qty=2,
            submit=False,
        )
        frappe.db.set_value("Non Conformance", open_nc, "status", "Resolved")

        wo.qty = 3
        with self.assertRaises(frappe.ValidationError):
            wo.save(ignore_permissions=True)

        wo.reload()
        with self.assertRaises(frappe.ValidationError):
            wo.submit()

        # 3. Re-open NC, submit WO -> succeeds
        frappe.db.set_value("Non Conformance", open_nc, "status", "Open")
        wo.reload()
        wo.submit()
        wo.reload()
        self.assertEqual(wo.docstatus, 1)

        # 4. After submit, Quality resolves NC: post-submit validates, stops, resumes, and closes must NOT fail
        frappe.db.set_value("Non Conformance", open_nc, "status", "Resolved")
        wo.reload()
        wo.validate()

        stop_unstop(wo.name, "Stopped")
        self.assertEqual(
            frappe.db.get_value("Work Order", wo.name, "status"), "Stopped"
        )

        stop_unstop(wo.name, "Resumed")
        self.assertEqual(
            frappe.db.get_value("Work Order", wo.name, "status"), "Not Started"
        )

        wo.reload()
        wo.db_set("produced_qty", wo.qty)
        wo.update_status()
        self.assertEqual(
            frappe.db.get_value("Work Order", wo.name, "status"), "Completed"
        )
        close_work_order(wo.name, "Closed")
        self.assertEqual(frappe.db.get_value("Work Order", wo.name, "status"), "Closed")

        # 5. Changing custom_non_conformance on an existing submitted doc to a Resolved NC still raises ValidationError
        wo.reload()
        wo.custom_non_conformance = resolved_nc
        with self.assertRaises(frappe.ValidationError):
            wo.validate()

    def test_finished_good_requires_sufficient_source_warehouse_and_batch_stock(self):
        """Enforce Finished Good source warehouse validity, Bin qty, and optional Batch qty at create and submit."""
        # 1. Missing / group / cross-company warehouse -> ValidationError
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Customer / ECO Revision",
                source_warehouse=None,
                qty=2,
            )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Customer / ECO Revision",
                source_warehouse=self.wh_group,
                qty=2,
            )
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Customer / ECO Revision",
                source_warehouse=self.wh_other_company,
                qty=2,
            )

        # 2. Insufficient Bin qty on draft create -> ValidationError
        self._receive_stock(self.fg_item, self.wh_quarantine, 4)
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                scope="Finished Good",
                reason="Customer / ECO Revision",
                source_warehouse=self.wh_quarantine,
                qty=5,
            )

        # 3. Draft succeeds when Bin has 4, then stock drops to 1 before submit -> submit raises ValidationError
        wo_draft = self._make_rework_wo(
            scope="Finished Good",
            reason="Customer / ECO Revision",
            source_warehouse=self.wh_quarantine,
            qty=4,
            submit=False,
        )
        self._issue_stock(self.fg_item, self.wh_quarantine, 3)
        wo_draft.reload()
        with self.assertRaises(frappe.ValidationError):
            wo_draft.submit()

        # 4. Alternative non-group company warehouse with stock succeeds
        self._receive_stock(self.fg_item, self.wh_alt, 6)
        wo_alt = self._make_rework_wo(
            scope="Finished Good",
            reason="Customer / ECO Revision",
            source_warehouse=self.wh_alt,
            qty=6,
            submit=True,
        )
        self.assertEqual(wo_alt.docstatus, 1)

        # Post-submit validation/completion succeeds even after source stock is consumed
        self._issue_stock(self.fg_item, self.wh_alt, 6)
        wo_alt.reload()
        wo_alt.validate()
        wo_alt.db_set("produced_qty", wo_alt.qty)
        wo_alt.update_status()
        self.assertEqual(wo_alt.status, "Completed")

        # 5. Batch item: Batch A = 4, Batch B = 6 in wh_alt (total Bin = 10)
        self._receive_stock(
            self.batch_fg_item, self.wh_alt, 4, batch_no="_TEST-BATCH-FG-A"
        )
        self._receive_stock(
            self.batch_fg_item, self.wh_alt, 6, batch_no="_TEST-BATCH-FG-B"
        )
        wrong_item_batch = self._ensure_batch(
            "_TEST-BATCH-OTHER", self.other_batch_item
        )

        # Batch belonging to a different item -> ValidationError
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                item_code=self.batch_fg_item,
                scope="Finished Good",
                reason="Customer / ECO Revision",
                source_warehouse=self.wh_alt,
                source_batch=wrong_item_batch,
                qty=2,
            )

        # Specifying Batch A (4) when requesting 5 -> ValidationError even though total Bin is 10
        with self.assertRaises(frappe.ValidationError):
            self._make_rework_wo(
                item_code=self.batch_fg_item,
                scope="Finished Good",
                reason="Customer / ECO Revision",
                source_warehouse=self.wh_alt,
                source_batch="_TEST-BATCH-FG-A",
                qty=5,
            )

        # Specifying Batch B (6) when requesting 5 -> succeeds
        wo_batch_b = self._make_rework_wo(
            item_code=self.batch_fg_item,
            scope="Finished Good",
            reason="Customer / ECO Revision",
            source_warehouse=self.wh_alt,
            source_batch="_TEST-BATCH-FG-B",
            qty=5,
            submit=True,
        )
        self.assertEqual(wo_batch_b.docstatus, 1)

        # Leaving source_batch blank (FIFO mode) when requesting 8 across batches -> succeeds
        wo_fifo = self._make_rework_wo(
            item_code=self.batch_fg_item,
            scope="Finished Good",
            reason="Customer / ECO Revision",
            source_warehouse=self.wh_alt,
            source_batch=None,
            qty=8,
            submit=True,
        )
        self.assertEqual(wo_fifo.docstatus, 1)

    def test_multiple_in_process_reworks_and_parent_cancel_block(self):
        """Allow multiple In-Process Rework WOs on one parent WO and block parent cancel until all are cancelled."""
        parent_wo = self._create_standard_wo(qty=10, submit=True)

        rwk_1 = self._make_rework_wo(
            scope="In-Process (WIP)",
            reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=2,
            submit=True,
        )
        rwk_2 = self._make_rework_wo(
            scope="In-Process (WIP)",
            reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=3,
            submit=True,
        )

        open_linked = work_order_override.get_open_linked_rework_work_orders(
            parent_wo.name
        )
        self.assertEqual(set(open_linked), {rwk_1.name, rwk_2.name})

        # Parent cannot be cancelled while submitted Rework WOs exist
        parent_wo.reload()
        with self.assertRaises(frappe.ValidationError):
            parent_wo.cancel()

        # Marking rwk_1 Completed removes it from open linked list, but still blocks parent cancel (docstatus=1)
        frappe.db.set_value("Work Order", rwk_1.name, "status", "Completed")
        self.assertEqual(
            work_order_override.get_open_linked_rework_work_orders(parent_wo.name),
            [rwk_2.name],
        )
        parent_wo.reload()
        with self.assertRaises(frappe.ValidationError):
            parent_wo.cancel()

        # Even if parent WO transitions to Completed, completing rwk_2 post-submit must succeed
        frappe.db.set_value("Work Order", parent_wo.name, "status", "Completed")
        rwk_2.reload()
        rwk_2.validate()
        rwk_2.db_set("produced_qty", rwk_2.qty)
        rwk_2.update_status()
        self.assertEqual(rwk_2.status, "Completed")
        rwk_2.db_set({"produced_qty": 0, "status": "Not Started"})
        frappe.db.set_value("Work Order", parent_wo.name, "status", "Not Started")

        # Cancel rwk_1 -> rwk_2 still blocks parent cancel
        rwk_1.reload()
        rwk_1.cancel()
        parent_wo.reload()
        with self.assertRaises(frappe.ValidationError):
            parent_wo.cancel()

        # Cancel rwk_2 -> now parent cancel succeeds
        rwk_2.reload()
        rwk_2.cancel()
        self.assertEqual(
            work_order_override.get_open_linked_rework_work_orders(parent_wo.name),
            [],
        )
        parent_wo.reload()
        parent_wo.cancel()
        self.assertEqual(parent_wo.docstatus, 2)

    def test_set_required_items_preserves_rework_rows_on_qty_update(self):
        """Rescaling or submitting a custom_is_rework=1 WO preserves manual/rework rows without exploding BOM."""
        self._receive_stock(self.fg_item, self.wh_quarantine, 20)
        parent_wo = self._create_standard_wo(qty=10, submit=True)

        # Case A: Finished Good rework with base FG row + manual extra row
        wo_fg = self._make_rework_wo(
            scope="Finished Good",
            reason="Customer / ECO Revision",
            source_warehouse=self.wh_quarantine,
            qty=5,
            required_items=[
                {
                    "item_code": self.fg_item,
                    "source_warehouse": self.wh_quarantine,
                    "required_qty": 5,
                    "custom_is_rework_base_item": 1,
                    "operation": REWORK_OPERATION,
                },
                {
                    "item_code": self.extra_raw_item,
                    "source_warehouse": self.wh_wip,
                    "required_qty": 2,
                    "custom_is_rework_base_item": 0,
                    "operation": REWORK_OPERATION,
                },
                {
                    "item_code": self.bom_raw_item,
                    "source_warehouse": self.wh_wip,
                    "required_qty": 1,
                    "custom_is_rework_base_item": 0,
                    "operation": REWORK_OPERATION,
                },
            ],
            submit=False,
        )

        self.assertEqual(
            [(d.item_code, flt(d.required_qty)) for d in wo_fg.required_items],
            [
                (self.fg_item, 5.0),
                (self.extra_raw_item, 2.0),
                (self.bom_raw_item, 1.0),
            ],
        )

        # Rescale qty 5 -> 10 via save (calls validate -> set_required_items)
        wo_fg.qty = 10
        wo_fg.save(ignore_permissions=True)
        wo_fg.reload()

        self.assertEqual(
            [(d.item_code, flt(d.required_qty)) for d in wo_fg.required_items],
            [
                (self.fg_item, 10.0),
                (self.extra_raw_item, 4.0),
                (self.bom_raw_item, 2.0),
            ],
        )

        # Direct call to set_required_items(reset_only_qty=False) must still preserve rework rows
        wo_fg.set_required_items(reset_only_qty=False)
        self.assertEqual(
            [(d.item_code, flt(d.required_qty)) for d in wo_fg.required_items],
            [
                (self.fg_item, 10.0),
                (self.extra_raw_item, 4.0),
                (self.bom_raw_item, 2.0),
            ],
        )

        wo_fg.submit()
        wo_fg.reload()
        self.assertEqual(
            [(d.item_code, flt(d.required_qty)) for d in wo_fg.required_items],
            [
                (self.fg_item, 10.0),
                (self.extra_raw_item, 4.0),
                (self.bom_raw_item, 2.0),
            ],
        )

        # Case B: Labor-only In-Process rework (required_items=[]) with bom_no set must stay empty
        wo_labor = self._make_rework_wo(
            scope="In-Process (WIP)",
            reason="Operational Shortage / Missing Component",
            parent_work_order=parent_wo.name,
            qty=4,
            required_items=[],
            submit=False,
        )
        self.assertEqual(wo_labor.required_items, [])

        wo_labor.qty = 8
        wo_labor.save(ignore_permissions=True)
        wo_labor.submit()
        wo_labor.reload()
        self.assertEqual(wo_labor.required_items, [])

    def test_in_process_rework_rejects_mismatched_parent_production_item(self):
        """Direct Work Order insert/validate must reject In-Process rework whose production_item differs from parent."""
        parent_wo = self._create_standard_wo(qty=10, submit=True)

        mismatched_wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "naming_series": REWORK_NAMING_SERIES,
                "production_item": self.batch_fg_item,
                "bom_no": self.batch_fg_bom,
                "qty": 2,
                "company": TEST_COMPANY,
                "fg_warehouse": self.wh_fg,
                "skip_transfer": 1,
                "use_multi_level_bom": 0,
                "transfer_material_against": "Work Order",
                "custom_is_rework": 1,
                "custom_rework_scope": "In-Process (WIP)",
                "custom_rework_reason": "Operational Shortage / Missing Component",
                "custom_parent_work_order": parent_wo.name,
                "operations": [
                    {
                        "operation": REWORK_OPERATION,
                        "workstation": REWORK_WORKSTATION,
                        "time_in_mins": DEFAULT_REWORK_OPERATION_TIME_MINS,
                        "sequence_id": 1,
                    }
                ],
            }
        )
        mismatched_wo.flags.ignore_mandatory = True

        with self.assertRaises(frappe.ValidationError) as exc_ctx:
            mismatched_wo.validate()
        self.assertIn(
            f"Selected item ({self.batch_fg_item}) must match Parent Work Order item ({self.fg_item}).",
            str(exc_ctx.exception),
        )

        with self.assertRaises(frappe.ValidationError):
            mismatched_wo.insert(ignore_permissions=True)

        matched_wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "naming_series": REWORK_NAMING_SERIES,
                "production_item": self.fg_item,
                "bom_no": self.fg_bom,
                "qty": 2,
                "company": TEST_COMPANY,
                "fg_warehouse": self.wh_fg,
                "skip_transfer": 1,
                "use_multi_level_bom": 0,
                "transfer_material_against": "Work Order",
                "custom_is_rework": 1,
                "custom_rework_scope": "In-Process (WIP)",
                "custom_rework_reason": "Operational Shortage / Missing Component",
                "custom_parent_work_order": parent_wo.name,
                "operations": [
                    {
                        "operation": REWORK_OPERATION,
                        "workstation": REWORK_WORKSTATION,
                        "time_in_mins": DEFAULT_REWORK_OPERATION_TIME_MINS,
                        "sequence_id": 1,
                    }
                ],
            }
        )
        matched_wo.flags.ignore_mandatory = True
        matched_wo.insert(ignore_permissions=True)
        self.assertEqual(matched_wo.production_item, parent_wo.production_item)
