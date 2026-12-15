import frappe
from erpnext.accounts.utils import get_fiscal_year
from frappe.utils import flt

from erpnextkta.patches.v4_6.post_2026_accounting_reclassifications import (
    _get_target_companies,
    _resolve_company_context,
    _resolve_effective_posting_date,
)

PATCH_TAG = "[KTA-RECLASS-2026-DN-RETURN-INCOME]"
PATCH_REMARK = (
    "[KTA-RECLASS-2026-DN-RETURN-INCOME] "
    "Post-Nov-2026 Delivery Note return income-account COGS reclassification (-> 620.01)"
)
PRIOR_DN_INCOME_TAG = "[KTA-RECLASS-2026-DN-INCOME]"
DEFAULT_AFTER_DATE = "2026-11-29"


def _find_existing_patch_je(company: str) -> str | None:
    """Return existing submitted Journal Entry name for this patch tag if already posted."""
    rows = frappe.db.sql(
        """
        SELECT name
        FROM `tabJournal Entry`
        WHERE docstatus = 1
          AND company = %s
          AND user_remark LIKE %s
        ORDER BY creation ASC
        LIMIT 1
        """,
        (company, f"%{PATCH_TAG}%"),
        pluck=True,
    )
    return rows[0] if rows else None


def _resolve_cutoff_after_date(company: str, after_date: str | None) -> str:
    """Resolve exclusive cutoff posting_date from explicit arg, prior DN income JE, or default."""
    if after_date:
        return str(after_date)

    rows = frappe.db.sql(
        """
        SELECT posting_date
        FROM `tabJournal Entry`
        WHERE docstatus = 1
          AND company = %s
          AND user_remark LIKE %s
        ORDER BY posting_date DESC, creation DESC
        LIMIT 1
        """,
        (company, f"%{PRIOR_DN_INCOME_TAG}%"),
        pluck=True,
    )
    if rows and rows[0]:
        return str(rows[0])

    return DEFAULT_AFTER_DATE


def _query_post_cutoff_dn_income_rows(
    company: str, after_date: str, end_date: str
) -> list[dict]:
    """Query net Delivery Note GL balances posted to Income accounts after cutoff date."""
    return frappe.db.sql(
        """
        SELECT
            gle.account AS account,
            acc.account_currency AS account_currency,
            ROUND(SUM(gle.credit - gle.debit), 2) AS net_cr_try,
            ROUND(SUM(gle.credit_in_account_currency - gle.debit_in_account_currency), 2) AS net_cr_ac
        FROM `tabGL Entry` gle
        INNER JOIN `tabAccount` acc ON acc.name = gle.account
        WHERE gle.is_cancelled = 0
          AND gle.company = %s
          AND gle.voucher_type = 'Delivery Note'
          AND gle.posting_date > %s
          AND gle.posting_date <= %s
          AND acc.root_type = 'Income'
        GROUP BY gle.account, acc.account_currency
        HAVING ABS(SUM(gle.credit - gle.debit)) > 0.01
        ORDER BY gle.account ASC
        """,
        (company, after_date, end_date),
        as_dict=True,
    )


def _build_reclass_lines(
    rows: list[dict], company_currency: str
) -> tuple[list[dict], float, bool]:
    """Build offsetting Income account JE lines and net 620.01 credit delta."""
    lines: list[dict] = []
    total_net_to_620_credit = 0.0
    is_multi_currency = False

    for row in rows:
        acc_cur = row.get("account_currency") or company_currency
        net_cr_try = flt(row.get("net_cr_try"), 2)
        net_cr_ac = flt(row.get("net_cr_ac"), 2)
        if abs(net_cr_try) <= 0.01:
            continue

        if acc_cur == company_currency:
            ex_rate = 1.0
            amt_ac = abs(net_cr_try)
            amt_try = abs(net_cr_try)
        else:
            is_multi_currency = True
            amt_ac = abs(net_cr_ac)
            if amt_ac <= 0:
                continue
            ex_rate = abs(net_cr_try) / amt_ac
            amt_try = flt(amt_ac * ex_rate, 2)

        if net_cr_try > 0:
            debit_ac = flt(amt_ac, 2)
            credit_ac = 0.0
            total_net_to_620_credit = flt(total_net_to_620_credit + amt_try, 2)
        else:
            debit_ac = 0.0
            credit_ac = flt(amt_ac, 2)
            total_net_to_620_credit = flt(total_net_to_620_credit - amt_try, 2)

        lines.append(
            {
                "account": row["account"],
                "account_currency": acc_cur,
                "debit_in_account_currency": debit_ac,
                "credit_in_account_currency": credit_ac,
                "exchange_rate": ex_rate,
                "amount_try": amt_try,
            }
        )

    return (lines, total_net_to_620_credit, is_multi_currency)


def _submit_return_reclass_je(
    company: str,
    eff_date: str,
    acc_620: str,
    cost_center: str | None,
    lines: list[dict],
    total_net_to_620_credit: float,
    is_multi_currency: bool,
) -> str:
    """Create and submit the reclassification Journal Entry transferring Income balances to 620.01."""
    je = frappe.new_doc("Journal Entry")
    je.voucher_type = "Journal Entry"
    je.company = company
    je.posting_date = eff_date
    je.multi_currency = 1 if is_multi_currency else 0
    je.user_remark = PATCH_REMARK
    if is_multi_currency:
        je.flags.ignore_exchange_rate = True

    for line in lines:
        je.append(
            "accounts",
            {
                "account": line["account"],
                "debit_in_account_currency": line["debit_in_account_currency"],
                "credit_in_account_currency": line["credit_in_account_currency"],
                "exchange_rate": line["exchange_rate"],
                "cost_center": cost_center,
            },
        )

    amt_620 = abs(flt(total_net_to_620_credit, 2))
    je.append(
        "accounts",
        {
            "account": acc_620,
            "debit_in_account_currency": amt_620
            if total_net_to_620_credit < 0
            else 0.0,
            "credit_in_account_currency": amt_620
            if total_net_to_620_credit > 0
            else 0.0,
            "exchange_rate": 1.0,
            "cost_center": cost_center,
        },
    )

    je.insert(ignore_permissions=True)
    je.submit()
    return je.name


def _process_company_return_reclass(
    company: str,
    posting_date: str | None,
    after_date: str | None,
    dry_run: bool,
) -> dict:
    """Plan or apply post-cutoff Delivery Note return Income->620.01 reclassification for a company."""
    existing = _find_existing_patch_je(company)
    if existing:
        return {
            "status": "skipped",
            "reason": "already_posted",
            "journal_entry": existing,
        }

    eff_date, clamped, date_err = _resolve_effective_posting_date(company, posting_date)
    if date_err:
        return {"status": "error", "error": date_err}

    ctx = _resolve_company_context(company)
    acc_620 = ctx["accounts"].get("620.01")
    if not acc_620:
        return {"status": "skipped", "reason": "missing_accounts"}

    cutoff_date = _resolve_cutoff_after_date(company, after_date)
    fy = get_fiscal_year(eff_date, company=company, as_dict=True)
    end_date = max(str(eff_date), str(fy.year_end_date))

    rows = _query_post_cutoff_dn_income_rows(company, cutoff_date, end_date)
    lines, total_net_to_620_credit, is_multi_currency = _build_reclass_lines(
        rows, ctx["company_currency"]
    )
    if abs(total_net_to_620_credit) <= 0.01 or not lines:
        return {
            "status": "skipped",
            "reason": "zero_amount",
            "after_date": cutoff_date,
            "amount": 0.0,
            "accounts": [],
        }

    amount = abs(flt(total_net_to_620_credit, 2))
    direction_620 = "credit" if total_net_to_620_credit > 0 else "debit"
    if dry_run:
        return {
            "status": "planned",
            "after_date": cutoff_date,
            "posting_date": eff_date,
            "clamped_by_lock": clamped,
            "amount": amount,
            "direction_620": direction_620,
            "multi_currency": is_multi_currency,
            "accounts": lines,
        }

    je_name = _submit_return_reclass_je(
        company=company,
        eff_date=eff_date,
        acc_620=acc_620,
        cost_center=ctx["cost_center"],
        lines=lines,
        total_net_to_620_credit=total_net_to_620_credit,
        is_multi_currency=is_multi_currency,
    )
    return {
        "status": "applied",
        "after_date": cutoff_date,
        "posting_date": eff_date,
        "clamped_by_lock": clamped,
        "amount": amount,
        "direction_620": direction_620,
        "multi_currency": is_multi_currency,
        "accounts": lines,
        "journal_entry": je_name,
    }


def reclassify_post_nov_dn_return_income(
    company: str | None = None,
    posting_date: str | None = None,
    after_date: str | None = None,
    dry_run: bool = False,
) -> dict:
    """Reclassify post-Nov-2026 Delivery Note Income GL postings to 620.01 idempotently."""
    target_companies = _get_target_companies(company)
    summary = {
        "dry_run": bool(dry_run),
        "companies": {},
        "total_journal_entries_created": 0,
        "errors": [],
    }

    for comp in target_companies:
        try:
            res = _process_company_return_reclass(
                comp,
                posting_date=posting_date,
                after_date=after_date,
                dry_run=dry_run,
            )
        except Exception as exc:  # noqa: BLE001
            res = {"status": "error", "error": str(exc)}

        summary["companies"][comp] = res
        if res.get("status") == "applied" and res.get("journal_entry"):
            summary["total_journal_entries_created"] += 1
        elif res.get("status") == "error":
            summary["errors"].append({"company": comp, "error": res.get("error")})

    if not dry_run and not frappe.flags.in_test:
        frappe.db.commit()

    return summary


def execute() -> None:
    """Patch entrypoint: reclassify post-Nov-2026 Delivery Note return income postings to 620.01."""
    result = reclassify_post_nov_dn_return_income(dry_run=False)
    print(
        "[reclassify_post_nov_dn_return_income] "
        f"companies={len(result['companies'])} "
        f"journal_entries_created={result['total_journal_entries_created']} "
        f"errors={len(result['errors'])}"
    )
