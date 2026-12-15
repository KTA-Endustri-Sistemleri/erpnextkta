import frappe
from frappe.utils import cint

from erpnextkta.overrides.company_wip_validation import (
    get_validated_rework_expense_account,
)
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    DEFAULT_REWORK_OPERATION_TIME_MINS,
    REWORK_NAMING_SERIES,
    REWORK_OPERATION,
    REWORK_STOCK_ENTRY_TYPES,
    REWORK_WORKSTATION,
)
from erpnextkta.patches.v4_16_0.setup_shopfloor_rework import (
    execute as setup_shopfloor_rework,
)
from erpnextkta.tests.test_utils import KTABaseTestCase, setup_test_fiscal_years

REWORK_TEST_COMPANY = "_Test Rework Company"
REWORK_TEST_ABBR = "TRWK"


class TestReworkSetupAndCompany(KTABaseTestCase):
    """Tests for shopfloor rework schema/master data setup and Company account guards."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        setup_shopfloor_rework()
        cls._ensure_rework_test_company()
        frappe.db.commit()

    @classmethod
    def _ensure_rework_test_company(cls):
        """Create isolated test company with valid and invalid rework candidate accounts."""
        if not frappe.db.exists("Company", REWORK_TEST_COMPANY):
            frappe.get_doc(
                {
                    "doctype": "Company",
                    "company_name": REWORK_TEST_COMPANY,
                    "abbr": REWORK_TEST_ABBR,
                    "default_currency": "TRY",
                    "country": "Turkey",
                    "create_chart_of_accounts_based_on": "Standard Template",
                    "chart_of_accounts": "Standard",
                }
            ).insert(ignore_permissions=True)

        setup_test_fiscal_years(REWORK_TEST_COMPANY)

        assets_root = cls._ensure_root_account("Application of Funds (Assets)", "Asset")
        expenses_root = cls._ensure_root_account("Expenses", "Expense")

        cls.stock_account = cls._ensure_account(
            "150 - Test Rework Stock",
            parent_account=assets_root,
            root_type="Asset",
            account_type="Stock",
            is_group=0,
            account_number="150.99",
        )
        cls.group_expense_account = cls._ensure_account(
            "710 - Test Rework Group",
            parent_account=expenses_root,
            root_type="Expense",
            account_type="",
            is_group=1,
            account_number="710.90",
        )
        cls.rework_expense_account = cls._ensure_account(
            "710.91 - Test Rework Expense",
            parent_account=cls.group_expense_account,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.91",
        )
        cls.rework_shortage_account = cls._ensure_account(
            "710.92 - Test Rework Shortage",
            parent_account=cls.group_expense_account,
            root_type="Expense",
            account_type="",
            is_group=0,
            account_number="710.92",
        )

    @classmethod
    def _ensure_root_account(cls, account_name: str, root_type: str) -> str:
        existing = frappe.db.get_value(
            "Account",
            {"company": REWORK_TEST_COMPANY, "root_type": root_type, "is_group": 1},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": REWORK_TEST_COMPANY,
                "account_name": account_name,
                "root_type": root_type,
                "is_group": 1,
            }
        )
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
            {"company": REWORK_TEST_COMPANY, "account_number": account_number},
            "name",
        )
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Account",
                "company": REWORK_TEST_COMPANY,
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

    def test_setup_creates_master_data_and_custom_fields_idempotently(self):
        """Running setup twice creates and preserves all rework master data and custom fields."""
        setup_shopfloor_rework()
        setup_shopfloor_rework()

        self.assertEqual(DEFAULT_REWORK_OPERATION_TIME_MINS, 15)
        self.assertEqual(REWORK_NAMING_SERIES, "RWK-WO-.YYYY.-")

        wo_meta = frappe.get_meta("Work Order")
        naming_options = (wo_meta.get_field("naming_series").options or "").splitlines()
        self.assertIn("MFG-WO-.YYYY.-", naming_options)
        self.assertIn("RWK-WO-.YYYY.-", naming_options)

        self.assertTrue(
            frappe.db.exists("Workstation", "50-0000 Rework / Tamir İstasyonu")
        )
        self.assertTrue(frappe.db.exists("Operation", "REWORK"))
        self.assertEqual(
            frappe.db.get_value("Operation", "REWORK", "workstation"),
            "50-0000 Rework / Tamir İstasyonu",
        )
        self.assertEqual(REWORK_WORKSTATION, "50-0000 Rework / Tamir İstasyonu")
        self.assertEqual(REWORK_OPERATION, "REWORK")

        expected_se_types = {
            "Rework Material Consumption": (
                "Material Consumption for Manufacture",
                0,
                None,
            ),
            "Rework Material Issue": ("Material Issue", 0, None),
            "Rework Manufacture": ("Manufacture", 1, "İş Emri Etiketi"),
        }
        self.assertEqual(len(REWORK_STOCK_ENTRY_TYPES), 3)
        for se_type_name, (purpose, printable, template) in expected_se_types.items():
            row = frappe.db.get_value(
                "Stock Entry Type",
                se_type_name,
                [
                    "name",
                    "purpose",
                    "is_standard",
                    "custom_etiket_basilabilir",
                    "custom_etiket_sablonu",
                ],
                as_dict=True,
            )
            self.assertIsNotNone(row, f"Missing Stock Entry Type: {se_type_name}")
            self.assertEqual(row.purpose, purpose)
            self.assertEqual(cint(row.is_standard), 0)
            self.assertEqual(cint(row.custom_etiket_basilabilir), printable)
            if template is not None:
                self.assertEqual(row.custom_etiket_sablonu, template)

        company_meta = frappe.get_meta("Company")
        self.assertIsNotNone(company_meta.get_field("custom_rework_expense_account"))
        self.assertIsNotNone(company_meta.get_field("custom_rework_shortage_account"))

        expected_wo_fields = [
            "custom_is_rework",
            "custom_rework_scope",
            "custom_rework_reason",
            "custom_non_conformance",
            "custom_parent_work_order",
            "custom_rework_source_warehouse",
            "custom_rework_source_batch",
        ]
        for fieldname in expected_wo_fields:
            self.assertIsNotNone(
                wo_meta.get_field(fieldname), f"Missing Work Order.{fieldname}"
            )
        self.assertEqual(
            wo_meta.get_field("custom_rework_reason").options,
            "\nCustomer / ECO Revision\nQuality Defect / Repair\nOperational Shortage / Missing Component",
        )
        self.assertEqual(
            wo_meta.get_field("custom_rework_scope").options,
            "\nFinished Good\nIn-Process (WIP)",
        )

        wo_item_meta = frappe.get_meta("Work Order Item")
        self.assertIsNotNone(wo_item_meta.get_field("custom_is_rework_base_item"))
        self.assertIsNotNone(wo_item_meta.get_field("custom_source_batch"))

        se_meta = frappe.get_meta("Stock Entry")
        rework_wo_field = se_meta.get_field("custom_rework_work_order")
        self.assertIsNotNone(rework_wo_field)
        self.assertEqual(cint(rework_wo_field.read_only), 1)

    def test_company_validates_rework_expense_and_shortage_accounts(self):
        """Reject Stock-type, group, and cross-company accounts for both rework account fields."""
        other_acc = frappe.db.get_value(
            "Account",
            {
                "company": ["!=", REWORK_TEST_COMPANY],
                "is_group": 0,
                "account_type": ["!=", "Stock"],
            },
            "name",
        )

        for fieldname in (
            "custom_rework_expense_account",
            "custom_rework_shortage_account",
        ):
            for invalid_acc in (self.stock_account, self.group_expense_account):
                company_doc = frappe.get_doc("Company", REWORK_TEST_COMPANY)
                company_doc.set(fieldname, invalid_acc)
                with self.assertRaises(frappe.ValidationError):
                    company_doc.save(ignore_permissions=True)

            if other_acc:
                company_doc = frappe.get_doc("Company", REWORK_TEST_COMPANY)
                company_doc.set(fieldname, other_acc)
                with self.assertRaises(frappe.ValidationError):
                    company_doc.save(ignore_permissions=True)

        company_doc = frappe.get_doc("Company", REWORK_TEST_COMPANY)
        company_doc.custom_rework_expense_account = self.rework_expense_account
        company_doc.custom_rework_shortage_account = self.rework_shortage_account
        company_doc.save(ignore_permissions=True)

        self.assertEqual(
            frappe.db.get_value(
                "Company", REWORK_TEST_COMPANY, "custom_rework_expense_account"
            ),
            self.rework_expense_account,
        )
        self.assertEqual(
            frappe.db.get_value(
                "Company", REWORK_TEST_COMPANY, "custom_rework_shortage_account"
            ),
            self.rework_shortage_account,
        )

    def test_get_validated_rework_expense_account_resolution_and_fallback(self):
        """Operational Shortage falls back to rework expense account; missing account throws."""
        frappe.db.set_value(
            "Company",
            REWORK_TEST_COMPANY,
            {
                "custom_rework_expense_account": self.rework_expense_account,
                "custom_rework_shortage_account": self.rework_shortage_account,
            },
        )
        self.assertEqual(
            get_validated_rework_expense_account(
                REWORK_TEST_COMPANY, "Quality Defect / Repair"
            ),
            self.rework_expense_account,
        )
        self.assertEqual(
            get_validated_rework_expense_account(
                REWORK_TEST_COMPANY, "Operational Shortage / Missing Component"
            ),
            self.rework_shortage_account,
        )

        # Fallback when shortage account is unset
        frappe.db.set_value(
            "Company", REWORK_TEST_COMPANY, "custom_rework_shortage_account", ""
        )
        self.assertEqual(
            get_validated_rework_expense_account(
                REWORK_TEST_COMPANY, "Operational Shortage / Missing Component"
            ),
            self.rework_expense_account,
        )

        # Missing required expense account must raise ValidationError (never fall back to 620.01/710.20)
        frappe.db.set_value(
            "Company", REWORK_TEST_COMPANY, "custom_rework_expense_account", ""
        )
        with self.assertRaises(frappe.ValidationError):
            get_validated_rework_expense_account(
                REWORK_TEST_COMPANY, "Quality Defect / Repair"
            )
        with self.assertRaises(frappe.ValidationError):
            get_validated_rework_expense_account(
                REWORK_TEST_COMPANY, "Operational Shortage / Missing Component"
            )
        with self.assertRaises(frappe.ValidationError):
            get_validated_rework_expense_account(None, "Quality Defect / Repair")

        # Invalid account stored directly in DB must also raise ValidationError
        frappe.db.set_value(
            "Company",
            REWORK_TEST_COMPANY,
            "custom_rework_expense_account",
            self.stock_account,
        )
        with self.assertRaises(frappe.ValidationError):
            get_validated_rework_expense_account(
                REWORK_TEST_COMPANY, "Quality Defect / Repair"
            )
