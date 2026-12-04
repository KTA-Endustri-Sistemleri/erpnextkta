# Copyright (c) 2026, KTA Endüstri Sistemleri and Contributors
# See license.txt

import frappe
import frappe.client
import frappe.model.workflow
from frappe.model.workflow import get_workflow, is_transition_condition_satisfied
from frappe.utils import add_days, cint, nowdate, nowtime

from erpnextkta.tests.test_utils import (
    KTABaseTestCase,
    create_test_company,
    create_test_item,
    create_test_item_group,
    create_test_warehouse,
    setup_test_fiscal_years,
)


class TestPurchaseReceiptWorkflow(KTABaseTestCase):
    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def _ensure_test_user(self, email: str, first_name: str, roles: list[str]) -> str:
        """Create or update an isolated test user with the specified roles."""
        if frappe.db.exists("User", email):
            user = frappe.get_doc("User", email)
            user.enabled = 1
            user.set("roles", [{"role": r} for r in roles])
            user.save(ignore_permissions=True)
        else:
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "enabled": 1,
                    "send_welcome_email": 0,
                    "roles": [{"role": r} for r in roles],
                }
            ).insert(ignore_permissions=True)

        frappe.clear_cache(user=email)
        return email

    def test_kta_gumruk_sorumlusu_role_exists(self):
        """KTA Gümrük Sorumlusu rolü veritabanında mevcut olmalıdır."""
        self.assertTrue(
            frappe.db.exists("Role", "KTA Gümrük Sorumlusu"),
            "KTA Gümrük Sorumlusu rolü mevcut değil!",
        )

    def test_purchase_receipt_dispute_fields_exist(self):
        """Purchase Receipt üzerinde uyuşmazlık alanları tanımlı olmalıdır."""
        meta = frappe.get_meta("Purchase Receipt")
        self.assertTrue(
            meta.has_field("custom_uyusmazlik_nedeni"),
            "custom_uyusmazlik_nedeni alanı mevcut değil!",
        )
        self.assertTrue(
            meta.has_field("custom_uyusmazlik_aciklamasi"),
            "custom_uyusmazlik_aciklamasi alanı mevcut değil!",
        )

    def test_workflow_state_mal_kabul_uyusmazligi_exists(self):
        """Mal Kabul Uyuşmazlığı iş akışı statüsü mevcut olmalıdır."""
        self.assertTrue(
            frappe.db.exists("Workflow State", "Mal Kabul Uyuşmazlığı"),
            "Mal Kabul Uyuşmazlığı workflow state mevcut değil!",
        )

    def test_workflow_states_allow_edit_isolation(self):
        """Gümrük ve uyuşmazlık statülerinde allow_edit KTA Gümrük Sorumlusu olmalıdır."""
        wf = frappe.get_doc("Workflow", "KTA Mal Giris Sureci")
        states_map = {s.state: s.allow_edit for s in wf.states}

        self.assertEqual(
            states_map.get("Yolda"),
            "KTA Gümrük Sorumlusu",
            "Yolda statüsü allow_edit KTA Gümrük Sorumlusu olmalıdır!",
        )
        self.assertEqual(
            states_map.get("Antrepoda"),
            "KTA Gümrük Sorumlusu",
            "Antrepoda statüsü allow_edit KTA Gümrük Sorumlusu olmalıdır!",
        )
        self.assertEqual(
            states_map.get("Gümrüklemede"),
            "KTA Gümrük Sorumlusu",
            "Gümrüklemede statüsü allow_edit KTA Gümrük Sorumlusu olmalıdır!",
        )
        self.assertIn(
            "Mal Kabul Uyuşmazlığı",
            states_map,
            "Mal Kabul Uyuşmazlığı statüsü workflow'da bulunamadı!",
        )

    def test_customs_transitions_restricted_to_kta_gumruk_sorumlusu(self):
        """Transit ve gümrük aşamalarındaki geçişler yalnızca KTA Gümrük Sorumlusu rolüne izin vermelidir."""
        wf = frappe.get_doc("Workflow", "KTA Mal Giris Sureci")

        for t in wf.transitions:
            if t.state == "Mal Girişe Hazır" and t.action == "İthalat Başlat":
                self.assertEqual(
                    t.allowed,
                    "KTA Gümrük Sorumlusu",
                    "İthalat Başlat geçişi KTA Gümrük Sorumlusu rolüne kilitli olmalı!",
                )
            elif t.state in ("Yolda", "Antrepoda", "Gümrüklemede"):
                self.assertEqual(
                    t.allowed,
                    "KTA Gümrük Sorumlusu",
                    f"{t.state} -> {t.action} geçişi KTA Gümrük Sorumlusu rolüne kilitli olmalı! (Mevcut: {t.allowed})",
                )

    def test_step_by_step_rollback_transitions(self):
        """Geri dönüş zinciri adım adım geriye işlemelidir."""
        wf = frappe.get_doc("Workflow", "KTA Mal Giris Sureci")
        rollback_map = {
            (t.state, t.action): t.next_state
            for t in wf.transitions
            if t.action in ("Reject", "Gümrüğe İade")
        }

        # Gümrüklemede Reject -> Antrepoda
        self.assertEqual(
            rollback_map.get(("Gümrüklemede", "Reject")),
            "Antrepoda",
            "Gümrüklemede Reject işlemi Antrepoda statüsüne dönmelidir!",
        )
        # Antrepoda Reject -> Yolda
        self.assertEqual(
            rollback_map.get(("Antrepoda", "Reject")),
            "Yolda",
            "Antrepoda Reject işlemi Yolda statüsüne dönmelidir!",
        )
        # Yolda Reject -> Mal Girişe Hazır
        self.assertEqual(
            rollback_map.get(("Yolda", "Reject")),
            "Mal Girişe Hazır",
            "Yolda Reject işlemi Mal Girişe Hazır statüsüne dönmelidir!",
        )

    def test_mal_giris_reject_replaced_with_uyusmazlik(self):
        """Mal Giriş aşamasında doğrudan Yolda'ya ret olmamalı, Uyuşmazlık Bildir ile Mal Kabul Uyuşmazlığı'na geçilmelidir."""
        wf = frappe.get_doc("Workflow", "KTA Mal Giris Sureci")
        mal_giris_transitions = [t for t in wf.transitions if t.state == "Mal Giriş"]

        # Hiçbir geçiş doğrudan Yolda'ya gitmemelidir
        yolda_targets = [t for t in mal_giris_transitions if t.next_state == "Yolda"]
        self.assertEqual(
            len(yolda_targets),
            0,
            "Mal Giriş aşamasından doğrudan Yolda'ya ret geçişi bulunmamalıdır!",
        )

        # Uyuşmazlık Bildir geçişi bulunmalıdır
        uyusmazlik_trans = [
            t for t in mal_giris_transitions if t.action == "Uyuşmazlık Bildir"
        ]
        self.assertTrue(
            len(uyusmazlik_trans) > 0,
            "Mal Giriş aşamasında Uyuşmazlık Bildir geçişi bulunamadı!",
        )
        self.assertEqual(
            uyusmazlik_trans[0].next_state,
            "Mal Kabul Uyuşmazlığı",
            "Uyuşmazlık Bildir hedefi Mal Kabul Uyuşmazlığı olmalıdır!",
        )
        self.assertEqual(
            uyusmazlik_trans[0].allowed,
            "Stock User",
            "Uyuşmazlık Bildir Stock User tarafından yapılabilmelidir!",
        )

    def test_mal_kabul_uyusmazligi_transitions(self):
        """Mal Kabul Uyuşmazlığı çıkış rotaları doğrulanmalıdır."""
        wf = frappe.get_doc("Workflow", "KTA Mal Giris Sureci")
        dispute_transitions = [
            t for t in wf.transitions if t.state == "Mal Kabul Uyuşmazlığı"
        ]

        # 1. İthalat için Sorun Çözüldü -> KTA Gümrük Sorumlusu
        import_resolved = [
            t
            for t in dispute_transitions
            if t.action == "Sorun Çözüldü" and t.allowed == "KTA Gümrük Sorumlusu"
        ]
        self.assertTrue(
            len(import_resolved) > 0,
            "İthalat için Sorun Çözüldü (KTA Gümrük Sorumlusu) geçişi bulunamadı!",
        )
        self.assertIn("is_import_purchase_receipt", import_resolved[0].condition)
        self.assertEqual(import_resolved[0].next_state, "Mal Giriş")

        # 2. Yurtiçi için Sorun Çözüldü -> Purchase User
        domestic_resolved = [
            t
            for t in dispute_transitions
            if t.action == "Sorun Çözüldü" and t.allowed == "Purchase User"
        ]
        self.assertTrue(
            len(domestic_resolved) > 0,
            "Yurtiçi için Sorun Çözüldü (Purchase User) geçişi bulunamadı!",
        )
        self.assertIn("is_import_purchase_receipt", domestic_resolved[0].condition)
        self.assertEqual(domestic_resolved[0].next_state, "Mal Giriş")

        # 3. Gümrüğe İade -> KTA Gümrük Sorumlusu
        gumruk_iade = [
            t
            for t in dispute_transitions
            if t.action == "Gümrüğe İade" and t.allowed == "KTA Gümrük Sorumlusu"
        ]
        self.assertTrue(
            len(gumruk_iade) > 0,
            "Gümrüğe İade (KTA Gümrük Sorumlusu) geçişi bulunamadı!",
        )

    def test_role_authorization_enforcement(self):
        """Depocu transit/gümrük adımlarını tetikleyememeli, yalnızca gümrük sorumlusu tetikleyebilmelidir."""
        warehouse_user = self._ensure_test_user(
            "_test_pr_warehouse@example.com",
            "Test Warehouse",
            ["Stock User", "Purchase User"],
        )
        customs_user = self._ensure_test_user(
            "_test_pr_customs@example.com",
            "Test Customs",
            ["KTA Gümrük Sorumlusu"],
        )
        frappe.set_user("Administrator")

        wf = get_workflow("Purchase Receipt")

        def get_allowed_actions_for_user(user, state, is_import=1, is_antrepo=1):
            frappe.set_user(user)
            roles = frappe.get_roles()
            doc = frappe.new_doc("Purchase Receipt")
            doc.workflow_state = state
            doc.is_return = 0
            doc.is_import_purchase_receipt = is_import
            doc.is_antrepo_purchase_receipt = is_antrepo
            return [
                t.action
                for t in wf.transitions
                if t.state == state
                and t.allowed in roles
                and is_transition_condition_satisfied(t, doc)
            ]

        # 1. Depo kullanıcısı (Stock User, Purchase User) Yolda, Antrepoda, Gümrüklemede hiçbir aksiyon göremez
        self.assertEqual(
            get_allowed_actions_for_user(warehouse_user, "Yolda"),
            [],
            "Depocu Yolda statüsünde aksiyon görememelidir!",
        )
        self.assertEqual(
            get_allowed_actions_for_user(warehouse_user, "Antrepoda"),
            [],
            "Depocu Antrepoda statüsünde aksiyon görememelidir!",
        )
        self.assertEqual(
            get_allowed_actions_for_user(warehouse_user, "Gümrüklemede"),
            [],
            "Depocu Gümrüklemede statüsünde aksiyon görememelidir!",
        )

        # 2. Gümrük sorumlusu (KTA Gümrük Sorumlusu) tüm bu statülerde aksiyonları görebilir
        customs_yolda = get_allowed_actions_for_user(customs_user, "Yolda")
        self.assertIn("Antrepoya Al", customs_yolda)
        self.assertIn("İthalatı Gerçekleştir", customs_yolda)
        self.assertIn("Reject", customs_yolda)

        customs_antrepo = get_allowed_actions_for_user(customs_user, "Antrepoda")
        self.assertIn("İşlem Başlat", customs_antrepo)
        self.assertIn("Reject", customs_antrepo)

        customs_gumruk = get_allowed_actions_for_user(customs_user, "Gümrüklemede")
        self.assertIn("Antrepodan Çek", customs_gumruk)
        self.assertIn("Reject", customs_gumruk)

        # 3. İthalat uyuşmazlığında depocu işlem yapamaz, gümrük sorumlusu yapabilir
        self.assertEqual(
            get_allowed_actions_for_user(
                warehouse_user,
                "Mal Kabul Uyuşmazlığı",
                is_import=1,
            ),
            [],
            "Depocu ithalat uyuşmazlığında işlem yapamamalıdır!",
        )
        customs_uyusmazlik = get_allowed_actions_for_user(
            customs_user,
            "Mal Kabul Uyuşmazlığı",
            is_import=1,
            is_antrepo=1,
        )
        self.assertIn("Sorun Çözüldü", customs_uyusmazlik)
        self.assertIn("Gümrüğe İade", customs_uyusmazlik)

    def test_validate_dispute_fields_mandatory(self):
        """Mal Kabul Uyuşmazlığı durumunda uyuşmazlık nedeni ve açıklaması zorunlu olmalıdır."""
        pr = frappe.new_doc("Purchase Receipt")
        pr.workflow_state = "Mal Kabul Uyuşmazlığı"

        # Her iki alan da boşken hata fırlatmalıdır
        with self.assertRaises(frappe.ValidationError):
            pr._validate_dispute_fields()

        # Yalnızca neden varken, açıklama yokken hata fırlatmalıdır
        pr.custom_uyusmazlik_nedeni = "Evrak / İrsaliye Uyuşmazlığı"
        pr.custom_uyusmazlik_aciklamasi = ""
        with self.assertRaises(frappe.ValidationError):
            pr._validate_dispute_fields()

        # Her iki alan da doluyken başarıyla geçmelidir
        pr.custom_uyusmazlik_aciklamasi = "İrsaliye ve fatura kalem adetleri uyuşmuyor."
        pr._validate_dispute_fields()

        # Başka bir statüdeyken (örneğin Mal Giriş) bu alanlar zorunlu değildir
        pr.workflow_state = "Mal Giriş"
        pr.custom_uyusmazlik_nedeni = ""
        pr.custom_uyusmazlik_aciklamasi = ""
        pr._validate_dispute_fields()

    def test_import_start_transition_requires_and_accepts_eta(self):
        """Mal Girişe Hazır -> İthalat Başlat -> Yolda geçişi ETA zorunluluğunu uygulamalı ve kaydedilen ETA ile geçmelidir."""
        customs_user = self._ensure_test_user(
            "_test_pr_import_customs@example.com",
            "Test Import Customs",
            ["KTA Gümrük Sorumlusu", "Purchase User"],
        )
        frappe.set_user("Administrator")

        original_po_required = frappe.db.get_single_value(
            "Buying Settings", "po_required"
        )
        frappe.db.set_single_value("Buying Settings", "po_required", "No")

        try:
            company = create_test_company()
            setup_test_fiscal_years(company)
            item_group = create_test_item_group()
            item = create_test_item(item_group)
            warehouse = create_test_warehouse(company)

            supplier = "_Test Supplier"
            if not frappe.db.exists("Supplier", supplier):
                frappe.get_doc(
                    {
                        "doctype": "Supplier",
                        "supplier_name": supplier,
                        "supplier_group": "All Supplier Groups",
                        "supplier_type": "Company",
                    }
                ).insert(ignore_permissions=True)

            default_currency = (
                frappe.db.get_value("Company", company, "default_currency") or "TRY"
            )
            buying_price_list = (
                frappe.db.get_value("Price List", {"buying": 1}, "name")
                or "Standard Buying"
            )
            cost_center = frappe.db.get_value(
                "Cost Center", {"company": company, "is_group": 0}, "name"
            )

            posting_date = str(nowdate())
            loading_date = posting_date
            eta_date = str(add_days(posting_date, 5))

            pr = frappe.new_doc("Purchase Receipt")
            pr.company = company
            pr.supplier = supplier
            pr.posting_date = posting_date
            pr.posting_time = nowtime()
            pr.set_posting_time = 1
            pr.currency = default_currency
            pr.conversion_rate = 1.0
            pr.buying_price_list = buying_price_list
            pr.price_list_currency = default_currency
            pr.plc_conversion_rate = 1.0
            pr.irsaliye_tarihi = posting_date
            pr.irsaliye_no = "TEST-IMPORT-WAYBILL-001"
            pr.append(
                "items",
                {
                    "item_code": item,
                    "qty": 5,
                    "rate": 100.0,
                    "uom": "Nos",
                    "stock_uom": "Nos",
                    "conversion_factor": 1.0,
                    "warehouse": warehouse,
                    "cost_center": cost_center,
                },
            )
            pr.calculate_taxes_and_totals()
            pr.insert(ignore_permissions=True)

            self.assertEqual(pr.workflow_state, "Mal Girişe Hazır")
            self.assertEqual(cint(pr.is_import_purchase_receipt), 0)
            self.assertFalse(pr.tahmini_varis_tarihi)

            frappe.set_user(customs_user)

            with self.assertRaises(frappe.ValidationError):
                frappe.model.workflow.apply_workflow(pr.as_dict(), "İthalat Başlat")

            frappe.client.set_value(
                "Purchase Receipt",
                pr.name,
                {
                    "tahmini_varis_tarihi": eta_date,
                    "yukleme_tarihi": loading_date,
                },
            )

            pr.reload()
            updated_doc = frappe.model.workflow.apply_workflow(
                pr.as_dict(), "İthalat Başlat"
            )
            self.assertEqual(updated_doc.workflow_state, "Yolda")

            pr.reload()
            self.assertEqual(pr.workflow_state, "Yolda")
            self.assertEqual(cint(pr.is_import_purchase_receipt), 1)
            self.assertEqual(str(pr.tahmini_varis_tarihi), eta_date)
            self.assertEqual(str(pr.yukleme_tarihi), loading_date)
        finally:
            frappe.set_user("Administrator")
            if original_po_required is not None:
                frappe.db.set_single_value(
                    "Buying Settings", "po_required", original_po_required
                )
