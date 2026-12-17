from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class KTACalismaKartiAltOperasyonlari(Document):
    def validate(self):
        self._validate_qr_rules()

    def before_update_after_submit(self):
        self._validate_qr_rules()

    def _validate_qr_rules(self):
        if cint(getattr(self, "qr_integration_enabled", 0) or 0) != 1:
            return

        self._validate_qr_numeric_bounds()
        self._validate_single_active_qr_subop()

    def _validate_qr_numeric_bounds(self):
        expected_length = cint(getattr(self, "qr_expected_length", 0) or 0)
        if expected_length < 0:
            frappe.throw(
                _("Beklenen QR uzunluğu negatif olamaz."),
                frappe.ValidationError,
            )

        item_code_length = cint(getattr(self, "qr_item_code_length", 0) or 0)
        if item_code_length <= 0:
            frappe.throw(
                _("Ürün kodu uzunluğu 0'dan büyük olmalıdır."),
                frappe.ValidationError,
            )

        position = (getattr(self, "qr_item_code_position", None) or "").strip()
        if position == "Range":
            item_code_start = cint(getattr(self, "qr_item_code_start", 0) or 0)
            if item_code_start < 0:
                frappe.throw(
                    _("Ürün kodu başlangıç indeksi negatif olamaz."),
                    frappe.ValidationError,
                )

    def _validate_single_active_qr_subop(self):
        if cint(getattr(self, "is_active", 0) or 0) != 1:
            return
        if cint(getattr(self, "docstatus", 0) or 0) >= 2:
            return

        parent_operation = getattr(self, "parent_operation", None)
        if not parent_operation:
            return

        filters = {
            "parent_operation": parent_operation,
            "is_active": 1,
            "docstatus": ["<", 2],
            "qr_integration_enabled": 1,
        }
        doc_name = getattr(self, "name", None)
        if doc_name:
            filters["name"] = ["!=", doc_name]

        existing = frappe.get_all(
            "KTA Calisma Karti Alt Operasyonlari",
            filters=filters,
            fields=["name", "title"],
            limit=1,
        )
        if existing:
            conflict_name = (
                existing[0].get("name")
                if isinstance(existing[0], dict)
                else getattr(existing[0], "name", existing[0])
            )
            frappe.throw(
                _(
                    "Ana operasyon ({0}) altında zaten aktif bir QR alt operasyonu ({1}) tanımlı. "
                    "Aynı anda yalnızca bir aktif QR alt operasyonuna izin verilir."
                ).format(parent_operation, conflict_name),
                frappe.ValidationError,
            )
