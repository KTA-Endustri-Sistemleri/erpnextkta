import erpnext
import frappe
from erpnext.setup.doctype.item_group.item_group import get_item_group_defaults
from erpnext.stock.doctype.item.item import get_item_defaults
from frappe.utils import cint


def resolve_stock_adjustment_for_cogs(
    company: str | None,
    account: str | None,
    purpose: str | None,
    is_opening: str | None = "No",
) -> str | None:
    """Return company Stock Adjustment account when a non-Issue Stock Entry uses a COGS account."""
    if (
        not company
        or not account
        or purpose == "Material Issue"
        or is_opening == "Yes"
        or not cint(erpnext.is_perpetual_inventory_enabled(company))
    ):
        return None

    if (
        frappe.get_cached_value("Account", account, "account_type")
        != "Cost of Goods Sold"
    ):
        return None

    return (
        frappe.get_cached_value("Company", company, "stock_adjustment_account") or None
    )


def replace_non_issue_cogs_accounts(doc) -> None:
    """Replace COGS expense_account rows with Stock Adjustment on non-Issue Stock Entries."""
    company = doc.get("company")
    if not company:
        return

    purpose = doc.get("purpose")
    is_opening = doc.get("is_opening") or "No"
    for d in doc.get("items") or []:
        replacement = resolve_stock_adjustment_for_cogs(
            company,
            d.get("expense_account"),
            purpose,
            is_opening,
        )
        if replacement:
            d.expense_account = replacement


def resolve_non_income_expense_account(
    item_code: str | None, company: str | None
) -> str | None:
    """Resolve the first non-Income expense account from Item, Item Group, or Company defaults."""
    if not company:
        return None

    candidates: list[str | None] = []
    if item_code:
        candidates.append(
            (get_item_defaults(item_code, company) or {}).get("expense_account")
        )
        candidates.append(
            (get_item_group_defaults(item_code, company) or {}).get("expense_account")
        )
    candidates.append(
        frappe.get_cached_value("Company", company, "default_expense_account")
    )

    for acc in candidates:
        if acc and frappe.get_cached_value("Account", acc, "root_type") != "Income":
            return acc

    return None


def fix_income_expense_accounts(doc) -> None:
    """Replace Income-root expense_account rows with a valid non-Income expense account."""
    company = doc.get("company")
    if not company or not cint(erpnext.is_perpetual_inventory_enabled(company)):
        return

    for d in doc.get("items") or []:
        expense_account = d.get("expense_account")
        if not expense_account:
            continue
        if frappe.get_cached_value("Account", expense_account, "root_type") == "Income":
            replacement = resolve_non_income_expense_account(
                d.get("item_code"), company
            )
            if replacement:
                d.expense_account = replacement


def resolve_sales_return_income_account(company: str | None) -> str | None:
    """Resolve the sales return income account (610.01 or first 610.%) for a company."""
    if not company:
        return None

    exact = frappe.db.get_value(
        "Account",
        {"company": company, "is_group": 0, "account_number": "610.01"},
        "name",
    )
    if exact:
        return exact

    matches = frappe.get_all(
        "Account",
        filters={
            "company": company,
            "is_group": 0,
            "account_number": ["like", "610.%"],
        },
        order_by="account_number asc",
        limit=1,
        pluck="name",
    )
    return matches[0] if matches else None


def apply_sales_return_income_accounts(doc) -> None:
    """Route non-610 income_account rows on return Sales Invoices to the 610 return account."""
    company = doc.get("company")
    if not cint(doc.get("is_return")) or not company:
        return

    return_acc = resolve_sales_return_income_account(company)
    if not return_acc:
        return

    for d in doc.get("items") or []:
        income_account = d.get("income_account")
        acc_num = (
            frappe.get_cached_value("Account", income_account, "account_number") or ""
            if income_account
            else ""
        )
        if not str(acc_num).startswith("610"):
            d.income_account = return_acc
