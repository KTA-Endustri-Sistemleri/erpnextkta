import frappe
from erpnext.stock.doctype.delivery_note.delivery_note import (
    make_sales_return as make_dn_return,
)
from frappe.utils import flt

from erpnextkta.overrides.accounting_guards import (
    apply_sales_return_income_accounts,
    replace_non_issue_cogs_accounts,
    resolve_sales_return_income_account,
    resolve_stock_adjustment_for_cogs,
)
from erpnextkta.overrides.company_wip_validation import (
    ensure_journal_entry_work_order_field,
)
from erpnextkta.patches.v4_6.backfill_shopfloor_wip_account import (
    ensure_company_wip_field,
)
from erpnextkta.patches.v4_15_1.reclassify_post_nov_dn_return_income import (
    PATCH_TAG,
    PRIOR_DN_INCOME_TAG,
    _resolve_cutoff_after_date,
    reclassify_post_nov_dn_return_income,
)
from erpnextkta.tests.test_utils import (
    KTABaseTestCase,
    setup_test_fiscal_years,
)

AG_TEST_COMPANY = "_Test Accounting Guards Co"
AG_TEST_ABBR = "TAG"


class TestAccountingGuards(KTABaseTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        if not frappe.db.has_column("Company", "custom_wip_consumption_account"):
            ensure_company_wip_field()
        if not frappe.db.has_column("Journal Entry Account", "custom_work_order"):
            ensure_journal_entry_work_order_field()

        cls._ensure_test_company_and_masters()
        frappe.db.commit()

    @classmethod
    def _ensure_test_company_and_masters(cls):
        """Create an isolated perpetual-inventory test company with Turkish CoA accounts."""
        if not frappe.db.exists("Company", AG_TEST_COMPANY):
            frappe.get_doc(
                {
                    "doctype": "Company",
                    "company_name": AG_TEST_COMPANY,
                    "abbr": AG_TEST_ABBR,
                    "default_currency": "TRY",
                    "country": "Turkey",
                    "create_chart_of_accounts_based_on": "Standard Template",
                    "chart_of_accounts": "Standard",
                }
            ).insert(ignore_permissions=True)

        setup_test_fiscal_years(AG_TEST_COMPANY)

        cls.cost_center = cls._ensure_cost_center()
        assets_root = cls._ensure_root_account("Application of Funds (Assets)", "Asset")
        income_root = cls._ensure_root_account("Income", "Income")
        expenses_root = cls._ensure_root_account("Expenses", "Expense")

        cls.receivable_account = cls._ensure_account(
            "120.01 - Alicilar",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Receivable",
            is_group=0,
            account_number="120.01",
        )
        cls.rm_stock_account = cls._ensure_account(
            "150 - Hammadde Stok",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="150",
        )
        cls.wip_group_account = cls._ensure_account(
            "Yari Mamuller",
            parent_account=assets_root,
            root_type="Asset",
            account_type="",
            is_group=1,
            account_number="151.01",
        )
        cls.wip_consumption_account = cls._ensure_account(
            "URETIM SURECINDEKI TUKETIMLER (WIP)",
            parent_account=cls.wip_group_account,
            root_type="Asset",
            account_type="",
            is_group=0,
            account_number="151.01.002",
        )
        cls.fg_stock_account = cls._ensure_account(
            "152.01 - Mamul Stok",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="152.01",
        )
        cls.merch_stock_account = cls._ensure_account(
            "152.02 - Ticari Mal Stok",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="152.02",
        )
        cls.temp_opening_account = cls._ensure_account(
            "Temporary Opening AG",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Temporary",
            is_group=0,
            account_number="199.01",
        )
        cls.sales_income_account = cls._ensure_account(
            "Yurtici Satislar",
            parent_account=income_root,
            root_type="Income",
            account_type="Income Account",
            is_group=0,
            account_number="600.01",
        )
        cls.export_income_eur_account = cls._ensure_account(
            "Yurtdisi Satislar EUR",
            parent_account=income_root,
            root_type="Income",
            account_type="Income Account",
            is_group=0,
            account_number="601.01",
            account_currency="EUR",
        )
        cls.sales_return_610_01 = cls._ensure_account(
            "Satistan Iadeler",
            parent_account=income_root,
            root_type="Income",
            account_type="Income Account",
            is_group=0,
            account_number="610.01",
        )
        cls.sales_return_610_02 = cls._ensure_account(
            "Diger Satistan Iadeler",
            parent_account=income_root,
            root_type="Income",
            account_type="Income Account",
            is_group=0,
            account_number="610.02",
        )
        cls.fg_cogs_account = cls._ensure_account(
            "Satilan Mamuller Maliyeti",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="Cost of Goods Sold",
            is_group=0,
            account_number="620.01",
        )
        cls.rm_cogs_account = cls._ensure_account(
            "Satilan Ticari Mallar Maliyeti",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="Cost of Goods Sold",
            is_group=0,
            account_number="621.01",
        )
        cls.stock_adj_account = cls._ensure_account(
            "Envanter Duzeltme",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="Stock Adjustment",
            is_group=0,
            account_number="710.20",
        )

        frappe.db.set_value(
            "Company",
            AG_TEST_COMPANY,
            {
                "enable_perpetual_inventory": 1,
                "default_inventory_account": cls.rm_stock_account,
                "stock_adjustment_account": cls.stock_adj_account,
                "default_expense_account": cls.rm_cogs_account,
                "default_income_account": cls.sales_income_account,
                "default_receivable_account": cls.receivable_account,
                "cost_center": cls.cost_center,
                "custom_wip_consumption_account": cls.wip_consumption_account,
            },
        )

        cls.rm_warehouse = cls._ensure_warehouse("_Test AG RM", cls.rm_stock_account)
        cls.fg_warehouse = cls._ensure_warehouse("_Test AG FG", cls.fg_stock_account)
        cls.other_warehouse = cls._ensure_warehouse(
            "_Test AG Other", cls.merch_stock_account
        )

        cls.fg_item_group = cls._ensure_item_group(
            "_Test AG FG Group", expense_account=cls.fg_cogs_account
        )
        cls.rm_item_group = cls._ensure_item_group(
            "_Test AG RM Group", expense_account=None
        )
        cls.customer = cls._ensure_customer("_Test AG Customer")
        cls.price_list = cls._ensure_price_list("_Test AG Selling TRY")

    @classmethod
    def _ensure_cost_center(cls) -> str:
        cc_name = f"Main - {AG_TEST_ABBR}"
        if frappe.db.exists("Cost Center", cc_name):
            return cc_name
        root_cc = frappe.db.get_value(
            "Cost Center", {"company": AG_TEST_COMPANY, "is_group": 1}, "name"
        )
        if not root_cc:
            root_doc = frappe.get_doc(
                {
                    "doctype": "Cost Center",
                    "cost_center_name": AG_TEST_COMPANY,
                    "company": AG_TEST_COMPANY,
                    "is_group": 1,
                }
            )
            root_doc.insert(ignore_permissions=True)
            root_cc = root_doc.name
        cc_doc = frappe.get_doc(
            {
                "doctype": "Cost Center",
                "cost_center_name": "Main",
                "company": AG_TEST_COMPANY,
                "parent_cost_center": root_cc,
                "is_group": 0,
            }
        )
        cc_doc.insert(ignore_permissions=True)
        return cc_doc.name

    @classmethod
    def _ensure_root_account(cls, fallback_name: str, root_type: str) -> str:
        fullname = f"{fallback_name} - {AG_TEST_ABBR}"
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
            (AG_TEST_COMPANY, root_type),
            pluck=True,
        )
        if rows:
            return rows[0]

        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": AG_TEST_COMPANY,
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
        account_currency: str = "TRY",
    ) -> str:
        existing = frappe.db.get_value(
            "Account",
            {"company": AG_TEST_COMPANY, "account_number": account_number},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": AG_TEST_COMPANY,
                "account_name": account_name,
                "account_number": account_number,
                "parent_account": parent_account,
                "root_type": root_type,
                "account_type": account_type,
                "is_group": is_group,
                "account_currency": account_currency,
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _ensure_warehouse(cls, warehouse_name: str, account: str) -> str:
        fullname = f"{warehouse_name} - {AG_TEST_ABBR}"
        if not frappe.db.exists("Warehouse", fullname):
            doc = frappe.get_doc(
                {
                    "doctype": "Warehouse",
                    "warehouse_name": warehouse_name,
                    "company": AG_TEST_COMPANY,
                    "account": account,
                }
            )
            doc.insert(ignore_permissions=True)
            return doc.name
        frappe.db.set_value("Warehouse", fullname, "account", account)
        return fullname

    @classmethod
    def _ensure_item_group(cls, name: str, expense_account: str | None) -> str:
        if not frappe.db.exists("Item Group", name):
            doc = frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": name,
                    "parent_item_group": "All Item Groups",
                    "is_group": 0,
                }
            )
            doc.insert(ignore_permissions=True)
        else:
            doc = frappe.get_doc("Item Group", name)

        doc.set("item_group_defaults", [])
        if expense_account:
            row = doc.append(
                "item_group_defaults",
                {
                    "company": AG_TEST_COMPANY,
                    "expense_account": expense_account,
                },
            )
            row.default_warehouse = ""
        doc.save(ignore_permissions=True)
        frappe.clear_cache(doctype="Item Group")
        return doc.name

    @classmethod
    def _ensure_customer(cls, customer_name: str) -> str:
        if frappe.db.exists("Customer", customer_name):
            return customer_name
        doc = frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": customer_name,
                "customer_type": "Company",
                "customer_group": "_Test Customer Group",
                "territory": "All Territories",
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    @classmethod
    def _ensure_price_list(cls, price_list_name: str) -> str:
        if frappe.db.exists("Price List", price_list_name):
            return price_list_name
        doc = frappe.get_doc(
            {
                "doctype": "Price List",
                "price_list_name": price_list_name,
                "currency": "TRY",
                "selling": 1,
                "enabled": 1,
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    def setUp(self):
        super().setUp()
        self.company = AG_TEST_COMPANY
        self._tag = frappe.generate_hash(length=6)
        self.fg_item = self._make_item(f"FG-{self._tag}", self.fg_item_group)
        self.rm_item = self._make_item(f"RM-{self._tag}", self.rm_item_group)
        frappe.clear_messages()

    def _make_item(self, code: str, item_group: str) -> str:
        full_code = f"_Test AG {code}"
        doc = frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": full_code,
                "item_name": full_code,
                "item_group": item_group,
                "is_stock_item": 1,
                "stock_uom": "Nos",
                "has_batch_no": 0,
                "has_serial_no": 0,
                "valuation_method": "Moving Average",
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    def _receive_stock(
        self,
        item_code: str,
        warehouse: str,
        qty: float = 10.0,
        rate: float = 50.0,
        expense_account: str | None = None,
        posting_date: str = "2026-11-15",
    ):
        se = frappe.new_doc("Stock Entry")
        se.purpose = "Material Receipt"
        se.stock_entry_type = "Material Receipt"
        se.company = self.company
        se.posting_date = posting_date
        se.set_posting_time = 1
        se.to_warehouse = warehouse
        se.append(
            "items",
            {
                "item_code": item_code,
                "qty": qty,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1.0,
                "t_warehouse": warehouse,
                "basic_rate": rate,
                "cost_center": self.cost_center,
                "expense_account": expense_account or self.stock_adj_account,
            },
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _get_gl_sum(self, voucher_type: str, voucher_no: str, account: str) -> float:
        rows = frappe.get_all(
            "GL Entry",
            filters={
                "voucher_type": voucher_type,
                "voucher_no": voucher_no,
                "account": account,
                "is_cancelled": 0,
            },
            fields=["debit", "credit"],
        )
        return flt(sum(flt(r.debit) - flt(r.credit) for r in rows), 2)

    def test_stock_entry_get_item_details_redirects_cogs_except_material_issue(self):
        """get_item_details returns 710.20 for non-Issue Stock Entries and preserves 620.01 for Material Issue."""
        self._receive_stock(self.fg_item, self.fg_warehouse, qty=10.0, rate=40.0)

        for purpose in ("Material Transfer", "Material Receipt", "Repack"):
            se = frappe.new_doc("Stock Entry")
            se.purpose = purpose
            se.stock_entry_type = purpose
            se.company = self.company
            se.posting_date = "2026-11-16"
            details = se.get_item_details(
                {
                    "item_code": self.fg_item,
                    "qty": 1,
                    "warehouse": self.fg_warehouse,
                }
            )
            self.assertEqual(
                details.get("expense_account"),
                self.stock_adj_account,
                f"Expected Stock Adjustment account for {purpose}",
            )

        issue_se = frappe.new_doc("Stock Entry")
        issue_se.purpose = "Material Issue"
        issue_se.stock_entry_type = "Material Issue"
        issue_se.company = self.company
        issue_se.posting_date = "2026-11-16"
        issue_details = issue_se.get_item_details(
            {
                "item_code": self.fg_item,
                "qty": 1,
                "warehouse": self.fg_warehouse,
            }
        )
        self.assertEqual(issue_details.get("expense_account"), self.fg_cogs_account)

    def test_stock_entry_validate_and_submit_guards(self):
        """Non-Issue COGS is redirected to 710.20 without warning; Material Issue, WIP, and is_opening stay intact."""
        self._receive_stock(self.fg_item, self.fg_warehouse, qty=20.0, rate=40.0)
        frappe.clear_messages()

        # 1. Material Receipt with COGS -> redirects to 710.20, zero COGS warnings, GL hits 710.20
        receipt = frappe.new_doc("Stock Entry")
        receipt.purpose = "Material Receipt"
        receipt.stock_entry_type = "Material Receipt"
        receipt.company = self.company
        receipt.posting_date = "2026-11-16"
        receipt.set_posting_time = 1
        receipt.append(
            "items",
            {
                "item_code": self.fg_item,
                "qty": 5.0,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1.0,
                "t_warehouse": self.fg_warehouse,
                "basic_rate": 40.0,
                "cost_center": self.cost_center,
                "expense_account": self.fg_cogs_account,
            },
        )
        receipt.insert(ignore_permissions=True)
        self.assertEqual(receipt.items[0].expense_account, self.stock_adj_account)
        self.assertEqual(frappe.message_log, [])
        receipt.submit()
        self.assertEqual(
            self._get_gl_sum("Stock Entry", receipt.name, self.stock_adj_account),
            -200.0,
        )
        self.assertEqual(
            self._get_gl_sum("Stock Entry", receipt.name, self.fg_cogs_account),
            0.0,
        )

        # 2. Material Transfer with COGS -> redirects to 710.20 without warning
        frappe.clear_messages()
        transfer = frappe.new_doc("Stock Entry")
        transfer.purpose = "Material Transfer"
        transfer.stock_entry_type = "Material Transfer"
        transfer.company = self.company
        transfer.posting_date = "2026-11-16"
        transfer.set_posting_time = 1
        transfer.append(
            "items",
            {
                "item_code": self.fg_item,
                "qty": 2.0,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1.0,
                "s_warehouse": self.fg_warehouse,
                "t_warehouse": self.other_warehouse,
                "cost_center": self.cost_center,
                "expense_account": self.fg_cogs_account,
            },
        )
        transfer.insert(ignore_permissions=True)
        self.assertEqual(transfer.items[0].expense_account, self.stock_adj_account)
        self.assertEqual(frappe.message_log, [])
        transfer.submit()

        # 3. Material Issue preserves 620.01 COGS
        issue = frappe.new_doc("Stock Entry")
        issue.purpose = "Material Issue"
        issue.stock_entry_type = "Material Issue"
        issue.company = self.company
        issue.posting_date = "2026-11-16"
        issue.set_posting_time = 1
        issue.append(
            "items",
            {
                "item_code": self.fg_item,
                "qty": 3.0,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1.0,
                "s_warehouse": self.fg_warehouse,
                "cost_center": self.cost_center,
                "expense_account": self.fg_cogs_account,
            },
        )
        issue.insert(ignore_permissions=True)
        self.assertEqual(issue.items[0].expense_account, self.fg_cogs_account)
        issue.submit()
        self.assertEqual(
            self._get_gl_sum("Stock Entry", issue.name, self.fg_cogs_account),
            120.0,
        )

        # 4. WIP account (151.01.002) is preserved untouched
        wip_receipt = frappe.new_doc("Stock Entry")
        wip_receipt.purpose = "Material Receipt"
        wip_receipt.stock_entry_type = "Material Receipt"
        wip_receipt.company = self.company
        wip_receipt.posting_date = "2026-11-16"
        wip_receipt.set_posting_time = 1
        wip_receipt.append(
            "items",
            {
                "item_code": self.rm_item,
                "qty": 4.0,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1.0,
                "t_warehouse": self.rm_warehouse,
                "basic_rate": 10.0,
                "cost_center": self.cost_center,
                "expense_account": self.wip_consumption_account,
            },
        )
        wip_receipt.insert(ignore_permissions=True)
        self.assertEqual(
            wip_receipt.items[0].expense_account, self.wip_consumption_account
        )

        # 5. is_opening="Yes" is preserved untouched
        self.assertIsNone(
            resolve_stock_adjustment_for_cogs(
                self.company,
                self.fg_cogs_account,
                "Material Receipt",
                is_opening="Yes",
            )
        )
        opening_doc = frappe._dict(
            {
                "company": self.company,
                "purpose": "Material Receipt",
                "is_opening": "Yes",
                "items": [frappe._dict({"expense_account": self.fg_cogs_account})],
            }
        )
        replace_non_issue_cogs_accounts(opening_doc)
        self.assertEqual(opening_doc["items"][0].expense_account, self.fg_cogs_account)

        opening_se = frappe.new_doc("Stock Entry")
        opening_se.purpose = "Material Receipt"
        opening_se.stock_entry_type = "Material Receipt"
        opening_se.is_opening = "Yes"
        opening_se.company = self.company
        opening_se.posting_date = "2026-11-16"
        opening_se.set_posting_time = 1
        opening_se.append(
            "items",
            {
                "item_code": self.fg_item,
                "qty": 1.0,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1.0,
                "t_warehouse": self.fg_warehouse,
                "basic_rate": 40.0,
                "cost_center": self.cost_center,
                "expense_account": self.temp_opening_account,
            },
        )
        opening_se.insert(ignore_permissions=True)
        self.assertEqual(opening_se.items[0].expense_account, self.temp_opening_account)

    def test_delivery_note_fixes_income_expense_accounts_and_preserves_valid_ones(self):
        """Delivery Note (normal and return) replaces Income expense_account with 620.01/621.01 and posts GL to COGS."""
        self._receive_stock(self.fg_item, self.fg_warehouse, qty=10.0, rate=50.0)
        self._receive_stock(self.rm_item, self.rm_warehouse, qty=10.0, rate=20.0)

        # 1. Normal Delivery Note with Income account (600.01) in expense_account
        dn = frappe.new_doc("Delivery Note")
        dn.company = self.company
        dn.customer = self.customer
        dn.posting_date = "2026-11-17"
        dn.set_posting_time = 1
        dn.currency = "TRY"
        dn.conversion_rate = 1.0
        dn.selling_price_list = self.price_list
        dn.price_list_currency = "TRY"
        dn.plc_conversion_rate = 1.0
        dn.append(
            "items",
            {
                "item_code": self.fg_item,
                "qty": 2.0,
                "rate": 100.0,
                "warehouse": self.fg_warehouse,
                "cost_center": self.cost_center,
                "expense_account": self.sales_income_account,
            },
        )
        dn.append(
            "items",
            {
                "item_code": self.rm_item,
                "qty": 3.0,
                "rate": 40.0,
                "warehouse": self.rm_warehouse,
                "cost_center": self.cost_center,
                "expense_account": self.sales_income_account,
            },
        )
        dn.insert(ignore_permissions=True)
        self.assertEqual(dn.items[0].expense_account, self.fg_cogs_account)
        self.assertEqual(dn.items[1].expense_account, self.rm_cogs_account)
        dn.submit()
        self.assertEqual(
            self._get_gl_sum("Delivery Note", dn.name, self.fg_cogs_account), 100.0
        )
        self.assertEqual(
            self._get_gl_sum("Delivery Note", dn.name, self.rm_cogs_account), 60.0
        )
        self.assertEqual(
            self._get_gl_sum("Delivery Note", dn.name, self.sales_income_account), 0.0
        )

        # 2. Return Delivery Note simulating a legacy original DN that had 600.01 in DB
        frappe.db.set_value(
            "Delivery Note Item",
            dn.items[0].name,
            "expense_account",
            self.sales_income_account,
        )
        frappe.db.set_value(
            "Delivery Note Item",
            dn.items[1].name,
            "expense_account",
            self.sales_income_account,
        )
        dn_ret = make_dn_return(dn.name)
        dn_ret.posting_date = "2026-11-18"
        dn_ret.set_posting_time = 1
        dn_ret.items[0].qty = -1.0
        dn_ret.items[1].qty = -1.0
        dn_ret.insert(ignore_permissions=True)
        self.assertEqual(dn_ret.items[0].expense_account, self.fg_cogs_account)
        self.assertEqual(dn_ret.items[1].expense_account, self.rm_cogs_account)
        dn_ret.submit()
        self.assertEqual(
            self._get_gl_sum("Delivery Note", dn_ret.name, self.fg_cogs_account), -50.0
        )
        self.assertEqual(
            self._get_gl_sum("Delivery Note", dn_ret.name, self.rm_cogs_account), -20.0
        )
        self.assertEqual(
            self._get_gl_sum("Delivery Note", dn_ret.name, self.sales_income_account),
            0.0,
        )

        # 3. Already non-Income expense_account (710.20) is preserved
        dn_non_inc = frappe.new_doc("Delivery Note")
        dn_non_inc.company = self.company
        dn_non_inc.customer = self.customer
        dn_non_inc.posting_date = "2026-11-18"
        dn_non_inc.set_posting_time = 1
        dn_non_inc.currency = "TRY"
        dn_non_inc.conversion_rate = 1.0
        dn_non_inc.selling_price_list = self.price_list
        dn_non_inc.price_list_currency = "TRY"
        dn_non_inc.plc_conversion_rate = 1.0
        dn_non_inc.append(
            "items",
            {
                "item_code": self.fg_item,
                "qty": 1.0,
                "rate": 100.0,
                "warehouse": self.fg_warehouse,
                "cost_center": self.cost_center,
                "expense_account": self.stock_adj_account,
            },
        )
        dn_non_inc.insert(ignore_permissions=True)
        self.assertEqual(dn_non_inc.items[0].expense_account, self.stock_adj_account)

    def _ensure_item_price(self, item_code: str, rate: float = 100.0):
        if not frappe.db.exists(
            "Item Price",
            {"item_code": item_code, "price_list": self.price_list, "selling": 1},
        ):
            frappe.get_doc(
                {
                    "doctype": "Item Price",
                    "item_code": item_code,
                    "price_list": self.price_list,
                    "selling": 1,
                    "currency": "TRY",
                    "price_list_rate": rate,
                    "valid_from": "2026-01-01",
                }
            ).insert(ignore_permissions=True)

    def _make_sales_invoice(
        self,
        is_return: int = 0,
        update_stock: int = 0,
        income_account: str | None = None,
        expense_account: str | None = None,
        qty: float = 1.0,
        item_code: str | None = None,
        warehouse: str | None = None,
    ):
        si = frappe.new_doc("Sales Invoice")
        si.company = self.company
        si.customer = self.customer
        si.is_return = is_return
        si.update_stock = update_stock
        si.posting_date = "2026-11-19"
        si.set_posting_time = 1
        si.currency = "TRY"
        si.conversion_rate = 1.0
        si.selling_price_list = self.price_list
        si.price_list_currency = "TRY"
        si.plc_conversion_rate = 1.0
        si.debit_to = self.receivable_account
        si.append(
            "items",
            {
                "item_code": item_code or self.fg_item,
                "qty": qty,
                "rate": 100.0,
                "warehouse": warehouse or self.fg_warehouse,
                "cost_center": self.cost_center,
                "income_account": income_account or self.sales_income_account,
                "expense_account": expense_account or self.fg_cogs_account,
            },
        )
        return si

    def test_sales_invoice_return_income_and_update_stock_expense_guards(self):
        """Return Sales Invoice routes 600.01->610.01, preserves 610.02, keeps normal 600.01, handles missing 610, and fixes update_stock expense_account."""
        self._receive_stock(self.fg_item, self.fg_warehouse, qty=10.0, rate=50.0)
        self._ensure_item_price(self.fg_item, 100.0)

        # 1. Return SI with 600.01 -> routes to 610.01 without polluting Item Default
        si_ret = self._make_sales_invoice(
            is_return=1,
            qty=-1.0,
            income_account=self.sales_income_account,
        )
        si_ret.insert(ignore_permissions=True)
        self.assertEqual(si_ret.items[0].income_account, self.sales_return_610_01)
        self.assertEqual(si_ret.against_income_account, self.sales_return_610_01)
        si_ret.submit()
        self.assertEqual(
            self._get_gl_sum("Sales Invoice", si_ret.name, self.sales_return_610_01),
            100.0,
        )
        self.assertEqual(
            self._get_gl_sum("Sales Invoice", si_ret.name, self.sales_income_account),
            0.0,
        )

        fg_doc = frappe.get_doc("Item", self.fg_item)
        item_def_income = next(
            (
                d.income_account
                for d in fg_doc.item_defaults
                if d.company == self.company
            ),
            None,
        )
        self.assertNotEqual(item_def_income, self.sales_return_610_01)

        # 2. Manual 610.02 on return SI is preserved
        si_ret_610_02 = self._make_sales_invoice(
            is_return=1,
            qty=-1.0,
            income_account=self.sales_return_610_02,
        )
        si_ret_610_02.insert(ignore_permissions=True)
        self.assertEqual(
            si_ret_610_02.items[0].income_account, self.sales_return_610_02
        )

        # 3. Normal SI (is_return=0) preserves 600.01
        si_normal = self._make_sales_invoice(
            is_return=0,
            qty=1.0,
            income_account=self.sales_income_account,
        )
        si_normal.insert(ignore_permissions=True)
        self.assertEqual(si_normal.items[0].income_account, self.sales_income_account)

        # 4. Company without 610 account does not raise an error
        self.assertIsNone(resolve_sales_return_income_account("_Test Company"))
        no_610_doc = frappe._dict(
            {
                "company": "_Test Company",
                "is_return": 1,
                "items": [frappe._dict({"income_account": "Sales - _TC"})],
            }
        )
        apply_sales_return_income_accounts(no_610_doc)
        self.assertEqual(no_610_doc["items"][0].income_account, "Sales - _TC")

        # 5. update_stock=1 with 600.01 in expense_account -> fixes to 620.01 (FG) and posts GL to COGS
        si_stock = self._make_sales_invoice(
            is_return=0,
            update_stock=1,
            qty=1.0,
            income_account=self.sales_income_account,
            expense_account=self.sales_income_account,
        )
        si_stock.insert(ignore_permissions=True)
        self.assertEqual(si_stock.items[0].expense_account, self.fg_cogs_account)
        self.assertEqual(si_stock.items[0].income_account, self.sales_income_account)
        si_stock.submit()
        self.assertEqual(
            self._get_gl_sum("Sales Invoice", si_stock.name, self.fg_cogs_account), 50.0
        )
        self.assertEqual(
            self._get_gl_sum("Sales Invoice", si_stock.name, self.sales_income_account),
            -100.0,
        )

    def _insert_dn_gl_pair(
        self,
        voucher_no: str,
        posting_date: str,
        income_account: str,
        account_currency: str,
        credit_try: float,
        debit_try: float,
        credit_ac: float,
        debit_ac: float,
    ) -> None:
        """Insert a balanced synthetic Delivery Note GL Entry pair for patch testing."""
        net_try = flt(credit_try - debit_try, 2)
        stock_debit = net_try if net_try > 0 else 0.0
        stock_credit = abs(net_try) if net_try < 0 else 0.0
        entries = [
            {
                "account": income_account,
                "against": self.fg_stock_account,
                "account_currency": account_currency,
                "debit": debit_try,
                "credit": credit_try,
                "debit_in_account_currency": debit_ac,
                "credit_in_account_currency": credit_ac,
            },
            {
                "account": self.fg_stock_account,
                "against": income_account,
                "account_currency": "TRY",
                "debit": stock_debit,
                "credit": stock_credit,
                "debit_in_account_currency": stock_debit,
                "credit_in_account_currency": stock_credit,
            },
        ]
        for row in entries:
            gle = frappe.get_doc(
                {
                    "doctype": "GL Entry",
                    "posting_date": posting_date,
                    "company": self.company,
                    "voucher_type": "Delivery Note",
                    "voucher_no": voucher_no,
                    "cost_center": self.cost_center,
                    "fiscal_year": "2026",
                    "is_opening": "No",
                    "is_advance": "No",
                    "is_cancelled": 0,
                    **row,
                }
            )
            gle.db_insert()

    def test_reclassify_post_nov_dn_return_income_patch(self):
        """Patch reclassifies post-Nov-2026 DN Income GL (TRY + EUR) to 620.01 idempotently and respects cutoff."""
        self.assertEqual(_resolve_cutoff_after_date(self.company, None), "2026-11-29")

        prior_je = frappe.get_doc(
            {
                "doctype": "Journal Entry",
                "voucher_type": "Journal Entry",
                "company": self.company,
                "posting_date": "2026-11-29",
                "user_remark": f"{PRIOR_DN_INCOME_TAG} Prior DN income reclass",
                "accounts": [
                    {
                        "account": self.fg_cogs_account,
                        "debit_in_account_currency": 900.0,
                        "credit_in_account_currency": 0.0,
                        "cost_center": self.cost_center,
                    },
                    {
                        "account": self.sales_income_account,
                        "debit_in_account_currency": 0.0,
                        "credit_in_account_currency": 900.0,
                        "cost_center": self.cost_center,
                    },
                ],
            }
        )
        prior_je.insert(ignore_permissions=True)
        prior_je.submit()
        self.assertEqual(_resolve_cutoff_after_date(self.company, None), "2026-11-29")

        # On-cutoff DN GL on 2026-11-29 (must be ignored by patch)
        self._insert_dn_gl_pair(
            voucher_no=f"DN-PRE-{self._tag}",
            posting_date="2026-11-29",
            income_account=self.sales_income_account,
            account_currency="TRY",
            credit_try=0.0,
            debit_try=900.0,
            credit_ac=0.0,
            debit_ac=900.0,
        )

        # Post-cutoff DN return GLs: 250 TRY in 600.01 + 100 EUR (5000 TRY) in 601.01
        self._insert_dn_gl_pair(
            voucher_no=f"DN-RET-TRY-{self._tag}",
            posting_date="2026-12-02",
            income_account=self.sales_income_account,
            account_currency="TRY",
            credit_try=250.0,
            debit_try=0.0,
            credit_ac=250.0,
            debit_ac=0.0,
        )
        self._insert_dn_gl_pair(
            voucher_no=f"DN-RET-EUR-{self._tag}",
            posting_date="2026-12-03",
            income_account=self.export_income_eur_account,
            account_currency="EUR",
            credit_try=5000.0,
            debit_try=0.0,
            credit_ac=100.0,
            debit_ac=0.0,
        )

        # 1. Dry-run plans 5250.00 credit to 620.01 without creating a Journal Entry
        dry_res = reclassify_post_nov_dn_return_income(
            company=self.company,
            posting_date="2026-12-15",
            dry_run=True,
        )
        self.assertEqual(dry_res["total_journal_entries_created"], 0)
        self.assertEqual(dry_res["errors"], [])
        comp_dry = dry_res["companies"][self.company]
        self.assertEqual(comp_dry["status"], "planned")
        self.assertEqual(comp_dry["after_date"], "2026-11-29")
        self.assertEqual(comp_dry["amount"], 5250.0)
        self.assertEqual(comp_dry["direction_620"], "credit")
        self.assertTrue(comp_dry["multi_currency"])
        self.assertEqual(len(comp_dry["accounts"]), 2)
        self.assertFalse(
            frappe.db.exists(
                "Journal Entry",
                {"company": self.company, "user_remark": ["like", f"%{PATCH_TAG}%"]},
            )
        )

        # 2. Live run creates & submits JE debiting 600.01 (250) & 601.01 (100 EUR / 5000 TRY) and crediting 620.01 (5250)
        live_res = reclassify_post_nov_dn_return_income(
            company=self.company,
            posting_date="2026-12-15",
            dry_run=False,
        )
        self.assertEqual(live_res["total_journal_entries_created"], 1)
        self.assertEqual(live_res["errors"], [])
        comp_live = live_res["companies"][self.company]
        self.assertEqual(comp_live["status"], "applied")
        je_name = comp_live["journal_entry"]
        self.assertTrue(je_name)

        self.assertEqual(
            self._get_gl_sum("Journal Entry", je_name, self.sales_income_account),
            250.0,
        )
        self.assertEqual(
            self._get_gl_sum("Journal Entry", je_name, self.export_income_eur_account),
            5000.0,
        )
        self.assertEqual(
            self._get_gl_sum("Journal Entry", je_name, self.fg_cogs_account),
            -5250.0,
        )

        eur_gle = frappe.db.get_value(
            "GL Entry",
            {
                "voucher_type": "Journal Entry",
                "voucher_no": je_name,
                "account": self.export_income_eur_account,
                "is_cancelled": 0,
            },
            ["debit_in_account_currency", "credit_in_account_currency"],
            as_dict=True,
        )
        self.assertEqual(flt(eur_gle.debit_in_account_currency, 2), 100.0)
        self.assertEqual(flt(eur_gle.credit_in_account_currency, 2), 0.0)

        # 3. Second run is idempotent (skips already_posted)
        second_res = reclassify_post_nov_dn_return_income(
            company=self.company,
            posting_date="2026-12-15",
            dry_run=False,
        )
        self.assertEqual(second_res["total_journal_entries_created"], 0)
        self.assertEqual(second_res["errors"], [])
        comp_second = second_res["companies"][self.company]
        self.assertEqual(comp_second["status"], "skipped")
        self.assertEqual(comp_second["reason"], "already_posted")
        self.assertEqual(comp_second["journal_entry"], je_name)
