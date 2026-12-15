import frappe
from frappe import _
from frappe.utils import cint


def _fetch_wip_account_details(account_name: str):
    """Fetch core validation fields for an Account record."""
    return frappe.db.get_value(
        "Account",
        account_name,
        ["name", "company", "is_group", "account_type"],
        as_dict=True,
    )


def _is_valid_wip_account(acc, company: str) -> bool:
    """Return True if account dict exists, matches company, is non-group, and is not Stock type."""
    if not acc:
        return False
    if acc.company != company:
        return False
    if cint(acc.is_group):
        return False
    return (acc.account_type or "") != "Stock"


def _validate_company_account(
    doc, fieldname: str, field_label: str, stock_note: str = ""
) -> None:
    """Validate that an optional Account link on Company is same-company, non-group, and non-Stock."""
    account_name = doc.get(fieldname)
    if not account_name:
        return

    acc = _fetch_wip_account_details(account_name)
    if not acc or acc.company != doc.name:
        frappe.throw(
            _("{0} {1} must belong to Company {2}.").format(
                field_label, frappe.bold(account_name), frappe.bold(doc.name)
            ),
            frappe.ValidationError,
        )

    if cint(acc.is_group):
        frappe.throw(
            _("{0} {1} cannot be a Group account.").format(
                field_label, frappe.bold(account_name)
            ),
            frappe.ValidationError,
        )

    if (acc.account_type or "") == "Stock":
        suffix = f" {stock_note}" if stock_note else ""
        frappe.throw(
            _("{0} {1} cannot be a Stock-type account.{2}").format(
                field_label, frappe.bold(account_name), suffix
            ),
            frappe.ValidationError,
        )


def validate_wip_consumption_account(doc, method=None):
    """Validate Company.custom_wip_consumption_account on Company save/validate."""
    _validate_company_account(
        doc,
        "custom_wip_consumption_account",
        _("WIP Consumption Account"),
        stock_note=_(
            "ERPNext forbids Stock-type accounts as Difference Account, and 151 Stock warehouse accounts cannot be used."
        ),
    )


def validate_rework_accounts(doc, method=None) -> None:
    """Validate Company rework expense and shortage accounts on Company save/validate."""
    _validate_company_account(
        doc, "custom_rework_expense_account", _("Rework Expense Account")
    )
    _validate_company_account(
        doc, "custom_rework_shortage_account", _("Rework Shortage Account")
    )


def get_validated_rework_expense_account(
    company: str | None, rework_reason: str | None = None
) -> str:
    """Resolve and validate the rework expense account for a Company and rework reason."""
    if not company:
        frappe.throw(
            _("Company is required to resolve the Rework Expense Account."),
            frappe.ValidationError,
        )

    if not frappe.db.has_column("Company", "custom_rework_expense_account"):
        frappe.throw(
            _("Company {0} is missing Rework Expense Account configuration.").format(
                frappe.bold(company)
            ),
            frappe.ValidationError,
        )

    fields = ["custom_rework_expense_account"]
    if frappe.db.has_column("Company", "custom_rework_shortage_account"):
        fields.append("custom_rework_shortage_account")

    company_accounts = (
        frappe.db.get_value("Company", company, fields, as_dict=True) or frappe._dict()
    )

    acc_name = None
    if rework_reason == "Operational Shortage / Missing Component":
        acc_name = company_accounts.get("custom_rework_shortage_account")
    if not acc_name:
        acc_name = company_accounts.get("custom_rework_expense_account")

    if not acc_name:
        frappe.throw(
            _(
                "Rework Expense Account is not configured on Company {0}. Configure it before posting rework material issues."
            ).format(frappe.bold(company)),
            frappe.ValidationError,
        )

    acc = _fetch_wip_account_details(acc_name)
    if not _is_valid_wip_account(acc, company):
        frappe.throw(
            _(
                "Rework account {0} for Company {1} must belong to the company, be non-group, and not be Stock type."
            ).format(frappe.bold(acc_name), frappe.bold(company)),
            frappe.ValidationError,
        )

    return acc.name


def get_validated_wip_consumption_account(company: str | None) -> str | None:
    """Return validated WIP consumption account for a company, or None if unset/invalid."""
    if not company or not frappe.db.has_column(
        "Company", "custom_wip_consumption_account"
    ):
        return None

    acc_name = frappe.db.get_value("Company", company, "custom_wip_consumption_account")
    if not acc_name:
        return None

    acc = _fetch_wip_account_details(acc_name)
    if not _is_valid_wip_account(acc, company):
        return None

    return acc.name


def ensure_journal_entry_work_order_field() -> None:
    """Idempotently create Journal Entry Account.custom_work_order custom field."""
    if frappe.db.has_column("Journal Entry Account", "custom_work_order"):
        return

    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    custom_fields = {
        "Journal Entry Account": [
            {
                "fieldname": "custom_work_order",
                "label": "Work Order",
                "fieldtype": "Link",
                "options": "Work Order",
                "insert_after": "project",
                "module": "erpnextkta",
            }
        ]
    }
    create_custom_fields(custom_fields, ignore_validate=True)
    frappe.clear_cache(doctype="Journal Entry Account")
