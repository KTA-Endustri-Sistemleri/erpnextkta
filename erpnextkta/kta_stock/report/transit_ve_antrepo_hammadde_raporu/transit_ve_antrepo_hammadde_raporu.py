import frappe
from frappe import _

AMOUNT_VISIBLE_ROLES = frozenset(
    {
        "System Manager",
        "KTA Gümrük Sorumlusu",
        "Purchase Manager",
        "Purchase User",
        "Accounts Manager",
        "Accounts User",
        "Stock Manager",
    }
)


def can_view_amounts(user: str | None = None) -> bool:
    target_user = user or frappe.session.user
    if target_user == "Administrator":
        return True
    user_roles = set(frappe.get_roles(target_user) or [])
    return bool(user_roles & AMOUNT_VISIBLE_ROLES)


def execute(filters=None):
    show_amounts = can_view_amounts()
    columns = get_columns(show_amounts=show_amounts)
    data = get_data(filters, show_amounts=show_amounts)
    return columns, data


def get_columns(show_amounts=None):
    if show_amounts is None:
        show_amounts = can_view_amounts()

    columns = [
        {
            "fieldname": "yukleme_tarihi",
            "label": _("Yükleme Tarihi"),
            "fieldtype": "Date",
            "width": 120,
        },
        {
            "fieldname": "tahmini_varis_tarihi",
            "label": _("Tahmini Varış Tarihi"),
            "fieldtype": "Date",
            "width": 130,
        },
        {
            "fieldname": "gumruge_gelis_tarihi",
            "label": _("Gümrüğe Geliş Tarihi"),
            "fieldtype": "Date",
            "width": 130,
        },
        {
            "fieldname": "custom_gumruk_islem_baslama_tarihi",
            "label": _("Gümrükleme Başlama Tarihi"),
            "fieldtype": "Date",
            "width": 140,
        },
        {
            "fieldname": "workflow_state",
            "label": _("Status"),
            "fieldtype": "Data",
            "width": 150,
        },
        {
            "fieldname": "supplier",
            "label": _("Supplier"),
            "fieldtype": "Link",
            "options": "Supplier",
            "width": 250,
        },
        {
            "fieldname": "item_code",
            "label": _("Item"),
            "fieldtype": "Link",
            "options": "Item",
            "width": 150,
        },
        {
            "fieldname": "item_name",
            "label": _("Item Name"),
            "fieldtype": "Data",
            "width": 200,
        },
        {"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 100},
        {"fieldname": "uom", "label": _("UOM"), "fieldtype": "Data", "width": 100},
        {
            "fieldname": "purchase_receipt",
            "label": _("Purchase Receipt"),
            "fieldtype": "Link",
            "options": "Purchase Receipt",
            "width": 150,
        },
    ]

    if show_amounts:
        columns.extend(
            [
                {
                    "fieldname": "rate",
                    "label": _("Rate"),
                    "fieldtype": "Currency",
                    "options": "currency",
                    "width": 120,
                },
                {
                    "fieldname": "amount",
                    "label": _("Amount"),
                    "fieldtype": "Currency",
                    "options": "currency",
                    "width": 120,
                },
                {
                    "fieldname": "currency",
                    "label": _("Currency"),
                    "fieldtype": "Data",
                    "width": 80,
                },
                {
                    "fieldname": "grand_total",
                    "label": _("Grand Total"),
                    "fieldtype": "Currency",
                    "options": "currency",
                    "width": 130,
                },
            ]
        )

    return columns


def get_data(filters, show_amounts=None):
    if show_amounts is None:
        show_amounts = can_view_amounts()

    conditions = ""
    values = {}

    if filters and filters.get("supplier"):
        conditions += " AND pr.supplier = %(supplier)s"
        values["supplier"] = filters.get("supplier")

    if filters and filters.get("item_code"):
        conditions += " AND pri.item_code = %(item_code)s"
        values["item_code"] = filters.get("item_code")

    select_fields = [
        "pr.yukleme_tarihi",
        "pr.tahmini_varis_tarihi",
        "pr.gumruge_gelis_tarihi",
        "pr.custom_gumruk_islem_baslama_tarihi",
        "pr.supplier",
        "pr.supplier_name",
        "pri.item_code",
        "pri.item_name",
        "pri.qty",
        "pri.uom",
        "pr.name AS purchase_receipt",
        "pr.workflow_state",
        "pr.workflow_state AS workflow_state_raw",
        "pr.custom_uyusmazlik_nedeni",
        "pr.custom_uyusmazlik_aciklamasi",
        "pr.antrepo_beyanname_no",
        "pr.gumruk_beyannamesi_no",
        "pr.custom_gumruk_mudurlugu",
        "pr.konsimento_no",
        "pr.arac_no",
    ]
    if show_amounts:
        select_fields.extend(
            [
                "pri.rate",
                "pri.amount",
                "pr.grand_total",
                "pr.currency",
            ]
        )

    select_clause = ",\n            ".join(select_fields)

    query = f"""
        SELECT
            {select_clause}
        FROM
            `tabPurchase Receipt` pr
        INNER JOIN
            `tabPurchase Receipt Item` pri ON pri.parent = pr.name
        WHERE
            (
                pr.workflow_state IN ('Yolda', 'Antrepoda', 'Gümrüklemede')
                OR (
                    pr.workflow_state = 'Mal Kabul Uyuşmazlığı'
                    AND IFNULL(pr.is_import_purchase_receipt, 0) = 1
                )
            )
            AND pr.docstatus = 0
            {conditions}
        ORDER BY
            pr.yukleme_tarihi DESC, pr.name DESC
    """

    data = frappe.db.sql(query, values, as_dict=1)

    # Translate workflow states so they appear correctly in all languages
    state_labels = {
        "Yolda": _("Yolda"),
        "Antrepoda": _("Antrepoda"),
        "Gümrüklemede": _("Gümrüklemede"),
        "Mal Kabul Uyuşmazlığı": _("Mal Kabul Uyuşmazlığı"),
    }
    for row in data:
        if row.workflow_state in state_labels:
            row.workflow_state = state_labels[row.workflow_state]

    return data
