# Copyright (c) 2026, KTA Endüstri Sistemleri and Contributors
# See license.txt

import json
import os
from unittest.mock import patch

import frappe
from frappe import _
from frappe.utils import getdate

from erpnextkta.kta_stock.report.transit_ve_antrepo_hammadde_raporu.transit_ve_antrepo_hammadde_raporu import (
    AMOUNT_VISIBLE_ROLES,
    can_view_amounts,
    execute,
    get_columns,
)
from erpnextkta.tests.test_utils import (
    KTABaseTestCase,
    create_test_company,
    create_test_item,
    create_test_item_group,
    create_test_warehouse,
    setup_test_fiscal_years,
)


class TestTransitVeAntrepoHammaddeRaporu(KTABaseTestCase):
    def setUp(self):
        super().setUp()
        self.created_prs = []
        self.po_req_setting = frappe.db.get_single_value(
            "Buying Settings", "po_required"
        )
        frappe.db.set_single_value("Buying Settings", "po_required", "No")

        self.company = create_test_company()
        setup_test_fiscal_years(self.company)
        self.item_group = create_test_item_group()
        self.warehouse = create_test_warehouse(self.company)

        self.item_a = create_test_item(self.item_group, "_Test Transit Item A")
        self.item_b = create_test_item(self.item_group, "_Test Transit Item B")
        frappe.db.set_value(
            "Item", self.item_a, {"has_batch_no": 0, "has_serial_no": 0}
        )
        frappe.db.set_value(
            "Item", self.item_b, {"has_batch_no": 0, "has_serial_no": 0}
        )

        self.supplier_a = self._ensure_supplier("_Test Transit Supplier A")
        self.supplier_b = self._ensure_supplier("_Test Transit Supplier B")

    def tearDown(self):
        if self.created_prs:
            frappe.db.delete(
                "Purchase Receipt Item", {"parent": ["in", self.created_prs]}
            )
            frappe.db.delete("Purchase Receipt", {"name": ["in", self.created_prs]})
        if getattr(self, "po_req_setting", None) is not None:
            frappe.db.set_single_value(
                "Buying Settings", "po_required", self.po_req_setting
            )
        super().tearDown()

    def _ensure_supplier(self, supplier_name: str) -> str:
        if not frappe.db.exists("Supplier", supplier_name):
            supplier_group = (
                frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
                or "_Test Supplier Group"
            )
            frappe.get_doc(
                {
                    "doctype": "Supplier",
                    "supplier_name": supplier_name,
                    "supplier_group": supplier_group,
                    "supplier_type": "Company",
                }
            ).insert(ignore_permissions=True)
        return supplier_name

    def _create_pr(
        self,
        workflow_state: str,
        supplier: str | None = None,
        item_code: str | None = None,
        **extra_fields,
    ):
        default_currency = (
            frappe.db.get_value("Company", self.company, "default_currency") or "TRY"
        )
        buying_price_list = (
            frappe.db.get_value("Price List", {"buying": 1}, "name")
            or "Standard Buying"
        )
        posting_date = frappe.utils.nowdate()

        pr = frappe.new_doc("Purchase Receipt")
        pr.company = self.company
        pr.supplier = supplier or self.supplier_a
        pr.posting_date = posting_date
        pr.posting_time = frappe.utils.nowtime()
        pr.set_posting_time = 1
        pr.currency = default_currency
        pr.conversion_rate = 1.0
        pr.buying_price_list = buying_price_list
        pr.price_list_currency = default_currency
        pr.plc_conversion_rate = 1.0
        pr.irsaliye_tarihi = posting_date
        pr.irsaliye_no = "TEST-TRANSIT-001"
        pr.workflow_state = "Mal Girişe Hazır"

        for field, value in extra_fields.items():
            setattr(pr, field, value)

        pr.append(
            "items",
            {
                "item_code": item_code or self.item_a,
                "qty": 10,
                "rate": 50.0,
                "uom": "Nos",
                "stock_uom": "Nos",
                "conversion_factor": 1.0,
                "warehouse": self.warehouse,
            },
        )
        pr.calculate_taxes_and_totals()
        pr.insert(ignore_permissions=True)
        self.created_prs.append(pr.name)
        if workflow_state != "Mal Girişe Hazır":
            pr.db_set("workflow_state", workflow_state, update_modified=False)
            pr.reload()
            pr.save(ignore_permissions=True)
        return pr

    def test_columns_include_new_date_fields(self):
        """get_columns() yeni ETA ve gümrükleme başlama tarihi kolonlarını Date olarak ve toplam 15 kolon içermelidir."""
        columns = get_columns()
        self.assertEqual(len(columns), 15)
        col_map = {c["fieldname"]: c for c in columns}

        self.assertIn("tahmini_varis_tarihi", col_map)
        self.assertEqual(col_map["tahmini_varis_tarihi"]["fieldtype"], "Date")
        self.assertIn("custom_gumruk_islem_baslama_tarihi", col_map)
        self.assertEqual(
            col_map["custom_gumruk_islem_baslama_tarihi"]["fieldtype"], "Date"
        )

        fieldnames = [c["fieldname"] for c in columns]
        self.assertEqual(
            fieldnames[:4],
            [
                "yukleme_tarihi",
                "tahmini_varis_tarihi",
                "gumruge_gelis_tarihi",
                "custom_gumruk_islem_baslama_tarihi",
            ],
        )

    def test_included_workflow_states_and_fields(self):
        """Yolda, Antrepoda, Gümrüklemede ve ithalat Mal Kabul Uyuşmazlığı kayıtları tüm meta alanlarla rapora dahil edilmelidir."""
        pr_yolda = self._create_pr(
            "Yolda",
            is_import_purchase_receipt=1,
            yukleme_tarihi="2026-11-01",
            tahmini_varis_tarihi="2026-11-15",
            konsimento_no="KON-001",
            arac_no="34ABC123",
        )
        pr_antrepo = self._create_pr(
            "Antrepoda",
            is_import_purchase_receipt=1,
            is_antrepo_purchase_receipt=1,
            yukleme_tarihi="2026-11-02",
            tahmini_varis_tarihi="2026-11-12",
            gumruge_gelis_tarihi="2026-11-13",
        )
        pr_antrepo.db_set("antrepo_beyanname_no", "ANT-BEY-001", update_modified=False)
        pr_gumruk = self._create_pr(
            "Gümrüklemede",
            is_import_purchase_receipt=1,
            is_antrepo_purchase_receipt=1,
            yukleme_tarihi="2026-11-03",
            tahmini_varis_tarihi="2026-11-10",
            gumruge_gelis_tarihi="2026-11-11",
            custom_gumruk_islem_baslama_tarihi="2026-11-14",
        )
        pr_gumruk.db_set("gumruk_beyannamesi_no", "GUM-BEY-001", update_modified=False)
        pr_gumruk.db_set(
            "custom_gumruk_mudurlugu", "TEST-GUMRUK-MUD", update_modified=False
        )
        pr_uyusmazlik = self._create_pr(
            "Mal Kabul Uyuşmazlığı",
            is_import_purchase_receipt=1,
            yukleme_tarihi="2026-11-04",
            tahmini_varis_tarihi="2026-11-09",
            gumruge_gelis_tarihi="2026-11-10",
            custom_gumruk_islem_baslama_tarihi="2026-11-12",
            custom_uyusmazlik_nedeni="Evrak / İrsaliye Uyuşmazlığı",
            custom_uyusmazlik_aciklamasi="Test ithalat uyuşmazlığı açıklaması",
        )

        _cols, data = execute({"supplier": self.supplier_a})
        rows_by_pr = {row.purchase_receipt: row for row in data}

        self.assertIn(pr_yolda.name, rows_by_pr)
        yolda_row = rows_by_pr[pr_yolda.name]
        self.assertEqual(
            getdate(yolda_row.tahmini_varis_tarihi),
            getdate("2026-11-15"),
        )
        self.assertEqual(yolda_row.workflow_state, _("Yolda"))
        self.assertEqual(yolda_row.workflow_state_raw, "Yolda")
        self.assertEqual(yolda_row.konsimento_no, "KON-001")
        self.assertEqual(yolda_row.arac_no, "34ABC123")

        self.assertIn(pr_antrepo.name, rows_by_pr)
        antrepo_row = rows_by_pr[pr_antrepo.name]
        self.assertEqual(
            getdate(antrepo_row.tahmini_varis_tarihi),
            getdate("2026-11-12"),
        )
        self.assertEqual(antrepo_row.workflow_state, _("Antrepoda"))
        self.assertEqual(antrepo_row.workflow_state_raw, "Antrepoda")
        self.assertEqual(antrepo_row.antrepo_beyanname_no, "ANT-BEY-001")

        self.assertIn(pr_gumruk.name, rows_by_pr)
        gumruk_row = rows_by_pr[pr_gumruk.name]
        self.assertEqual(
            getdate(gumruk_row.custom_gumruk_islem_baslama_tarihi),
            getdate("2026-11-14"),
        )
        self.assertEqual(gumruk_row.workflow_state, _("Gümrüklemede"))
        self.assertEqual(gumruk_row.workflow_state_raw, "Gümrüklemede")
        self.assertEqual(gumruk_row.gumruk_beyannamesi_no, "GUM-BEY-001")
        self.assertEqual(gumruk_row.custom_gumruk_mudurlugu, "TEST-GUMRUK-MUD")

        self.assertIn(pr_uyusmazlik.name, rows_by_pr)
        uyusmazlik_row = rows_by_pr[pr_uyusmazlik.name]
        self.assertEqual(
            getdate(uyusmazlik_row.custom_gumruk_islem_baslama_tarihi),
            getdate("2026-11-12"),
        )
        self.assertEqual(uyusmazlik_row.workflow_state, _("Mal Kabul Uyuşmazlığı"))
        self.assertEqual(uyusmazlik_row.workflow_state_raw, "Mal Kabul Uyuşmazlığı")
        self.assertEqual(
            uyusmazlik_row.custom_uyusmazlik_nedeni, "Evrak / İrsaliye Uyuşmazlığı"
        )
        self.assertEqual(
            uyusmazlik_row.custom_uyusmazlik_aciklamasi,
            "Test ithalat uyuşmazlığı açıklaması",
        )

    def test_excluded_workflow_states_and_submitted(self):
        """Yerli uyuşmazlık, Mal Girişe Hazır, Mal Giriş ve docstatus=1 kayıtları raporda yer almamalıdır."""
        pr_yerli_uyusmazlik = self._create_pr(
            "Mal Kabul Uyuşmazlığı",
            is_import_purchase_receipt=0,
            custom_uyusmazlik_nedeni="Eksik / Yanlış Malzeme",
            custom_uyusmazlik_aciklamasi="Yerli irsaliye uyuşmazlığı",
        )
        pr_hazir = self._create_pr("Mal Girişe Hazır", is_import_purchase_receipt=1)
        pr_mal_giris = self._create_pr("Mal Giriş", is_import_purchase_receipt=1)
        pr_submitted = self._create_pr(
            "Yolda",
            is_import_purchase_receipt=1,
            tahmini_varis_tarihi="2026-11-20",
        )
        frappe.db.set_value(
            "Purchase Receipt", pr_submitted.name, "docstatus", 1, update_modified=False
        )

        _cols, data = execute({"supplier": self.supplier_a})
        returned_prs = {row.purchase_receipt for row in data}

        self.assertNotIn(pr_yerli_uyusmazlik.name, returned_prs)
        self.assertNotIn(pr_hazir.name, returned_prs)
        self.assertNotIn(pr_mal_giris.name, returned_prs)
        self.assertNotIn(pr_submitted.name, returned_prs)

    def test_supplier_and_item_filters(self):
        """supplier ve item_code filtreleri sonuçları doğru şekilde daraltmalıdır."""
        pr_a = self._create_pr(
            "Yolda",
            supplier=self.supplier_a,
            item_code=self.item_a,
            is_import_purchase_receipt=1,
            tahmini_varis_tarihi="2026-11-15",
        )
        pr_b = self._create_pr(
            "Antrepoda",
            supplier=self.supplier_b,
            item_code=self.item_b,
            is_import_purchase_receipt=1,
            is_antrepo_purchase_receipt=1,
        )

        _cols, supplier_rows = execute({"supplier": self.supplier_a})
        supplier_pr_names = {r.purchase_receipt for r in supplier_rows}
        self.assertIn(pr_a.name, supplier_pr_names)
        self.assertNotIn(pr_b.name, supplier_pr_names)
        for r in supplier_rows:
            self.assertEqual(r.supplier, self.supplier_a)

        _cols, item_rows = execute({"item_code": self.item_b})
        item_pr_names = {r.purchase_receipt for r in item_rows}
        self.assertIn(pr_b.name, item_pr_names)
        self.assertNotIn(pr_a.name, item_pr_names)
        for r in item_rows:
            self.assertEqual(r.item_code, self.item_b)

    def test_report_json_includes_customs_role(self):
        """Rapor JSON tanımı KTA Gümrük Sorumlusu rolünü içermelidir."""
        report_json_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "report",
            "transit_ve_antrepo_hammadde_raporu",
            "transit_ve_antrepo_hammadde_raporu.json",
        )
        with open(report_json_path, encoding="utf-8") as f:
            report_meta = json.load(f)

        roles = [r.get("role") for r in report_meta.get("roles", [])]
        self.assertIn("KTA Gümrük Sorumlusu", roles)
        for expected_role in (
            "Stock Manager",
            "Stock User",
            "Manufacturing Manager",
            "Manufacturing User",
        ):
            self.assertIn(expected_role, roles)

    def test_amount_columns_hidden_for_unauthorized_roles(self):
        """Saf Manufacturing User, Manufacturing Manager ve Stock User fiyat/tutar alanlarını görememelidir."""
        pr = self._create_pr(
            "Yolda",
            is_import_purchase_receipt=1,
            tahmini_varis_tarihi="2026-11-15",
        )
        price_fields = ("rate", "amount", "currency", "grand_total")
        orig_user = frappe.session.user

        try:
            frappe.session.user = "_test_restricted@example.com"
            for role in ("Manufacturing User", "Manufacturing Manager", "Stock User"):
                with patch("frappe.get_roles", return_value=[role]):
                    self.assertFalse(can_view_amounts())
                    cols, data = execute({"supplier": self.supplier_a})

                    self.assertEqual(len(cols), 11)
                    col_names = {c["fieldname"] for c in cols}
                    for pf in price_fields:
                        self.assertNotIn(pf, col_names)

                    rows_by_pr = {row.purchase_receipt: row for row in data}
                    self.assertIn(pr.name, rows_by_pr)
                    for row in data:
                        for pf in price_fields:
                            self.assertNotIn(pf, row)
        finally:
            frappe.session.user = orig_user

    def test_amount_columns_visible_for_authorized_roles_and_admin(self):
        """AMOUNT_VISIBLE_ROLES rolleri, karma yetkili roller ve Administrator tüm fiyat/tutar alanlarını görmelidir."""
        pr = self._create_pr(
            "Yolda",
            is_import_purchase_receipt=1,
            tahmini_varis_tarihi="2026-11-15",
        )
        price_fields = ("rate", "amount", "currency", "grand_total")

        role_sets = [[r] for r in sorted(AMOUNT_VISIBLE_ROLES)] + [
            ["Manufacturing User", "Purchase User"]
        ]
        orig_user = frappe.session.user

        try:
            frappe.session.user = "_test_authorized@example.com"
            for roles in role_sets:
                with patch("frappe.get_roles", return_value=roles):
                    self.assertTrue(can_view_amounts())
                    cols, data = execute({"supplier": self.supplier_a})

                    self.assertEqual(len(cols), 15)
                    col_names = {c["fieldname"] for c in cols}
                    for pf in price_fields:
                        self.assertIn(pf, col_names)

                    rows_by_pr = {row.purchase_receipt: row for row in data}
                    self.assertIn(pr.name, rows_by_pr)
                    for pf in price_fields:
                        self.assertIn(pf, rows_by_pr[pr.name])

            frappe.session.user = "Administrator"
            with patch("frappe.get_roles", return_value=[]):
                self.assertTrue(can_view_amounts())
                cols, data = execute({"supplier": self.supplier_a})
                self.assertEqual(len(cols), 15)
                rows_by_pr = {row.purchase_receipt: row for row in data}
                self.assertIn(pr.name, rows_by_pr)
                for pf in price_fields:
                    self.assertIn(pf, rows_by_pr[pr.name])
        finally:
            frappe.session.user = orig_user
